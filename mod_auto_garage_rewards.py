# -*- coding: utf-8 -*-
import logging
import time
from collections import Counter, deque

import BigWorld
from adisp import adisp_process
from battle_pass_common import BATTLE_PASS_TICKETS_EVENT
from constants import LOOTBOX_TOKEN_PREFIX
from gui import SystemMessages
from gui.ClientUpdateManager import g_clientUpdateManager
from gui.Scaleform.daapi.view.lobby.clans.clan_helpers import getClanSupplyEnabled
from gui.clans.clan_cache import g_clanCache
from gui.clans.data_wrapper.clan_supply import QuestStatus
from gui.pet_system.constants import PS_PDATA_KEYS
from gui.wgcg.clan_supply.contexts import ClaimRewardsCtx, PostQuestsInfoCtx, QuestsInfoCtx
from gui.wgnc import g_wgncEvents
from gui.wgnc.settings import WGNC_DATA_PROXY_TYPE
from helpers import dependency
from pet_system_common.pet_constants import PETS_SYSTEM_PDATA_KEY
from skeletons.gui.app_loader import GuiGlobalSpaceID, IAppLoader
from skeletons.gui.game_control import ILootBoxSystemController
from skeletons.gui.pet_system import IPetSystemController
from skeletons.gui.shared import IItemsCache
from skeletons.gui.web import IWebController

from garage_rewards_history import RewardHistory
from garage_rewards_holiday import HolidayRewardEvents, create_sources as holiday_sources
from garage_rewards_i18n import get_text
from garage_rewards_regular import create_sources as regular_sources
from garage_rewards_settings import Settings


_LOGGER = logging.getLogger('AutoGarageRewards')
_POLL_INTERVALS = {
    'holiday_own': 45.0,
    'holiday_friends': 45.0,
    'holiday_advent': 120.0,
}
_STARTUP_RETRY_DELAY = 45.0
_SOURCE_TIMEOUT = 75.0
_TOUR_RETRY_DELAY = 15.0
_OPTIONS = (
    ('enabled', True),
    ('notifications', False),
    ('tour', True),
    ('crew_books', True),
    ('pet_gifts', True),
    ('pet_bonus', True),
    ('elite_vouchers', True),
    ('holiday_advent', True),
    ('holiday_own', True),
    ('holiday_friends', True),
    ('holiday_milestones', True),
    ('holiday_cat', True),
    ('holiday_gift_terminal', True),
)


class TourMissions(object):
    _web = dependency.descriptor(IWebController)

    def __init__(self, after_previous, retry):
        self._after_previous = after_previous
        self._retry = retry
        self.reset()

    def reset(self):
        self._cycle_end = None
        self._claimed = set()

    def _can_request(self, can_claim):
        if not can_claim() or not g_clanCache.isInClan or not getClanSupplyEnabled():
            return False
        if not self._web.isAvailable():
            self._retry()
            return False
        return True

    def _received_quests(self, response, can_claim):
        if not can_claim():
            return False
        if response is None or not response.isSuccess():
            self._retry()
            return False
        return True

    @adisp_process
    def run(self, can_claim, notify, done):
        try:
            if not self._can_request(can_claim):
                return

            ctx = QuestsInfoCtx()
            response = yield self._web.sendRequest(ctx=ctx, allowDelay=True)
            if not self._received_quests(response, can_claim):
                return
            data = ctx.getDataObj(response.data)
            if not data.quests:
                if not self._can_request(can_claim):
                    return
                ctx = PostQuestsInfoCtx()
                response = yield self._web.sendRequest(ctx=ctx, allowDelay=True)
                if not self._received_quests(response, can_claim):
                    return
                data = ctx.getDataObj(response.data)

            if not data.enabled:
                return
            if data.cycle_end != self._cycle_end:
                self._cycle_end = data.cycle_end
                self._claimed.clear()

            # The game claims the previous cycle before current missions.
            previous = any((data.previous_rewards or {}).values())
            if previous:
                available = {('previous',)}
            else:
                available = {('mission', quest.name) for quest in data.quests
                             if quest.status == QuestStatus.REWARD_AVAILABLE}
            if not available.difference(self._claimed) or not self._can_request(can_claim):
                return

            response = yield self._web.sendRequest(ctx=ClaimRewardsCtx(), allowDelay=True)
            if response is not None and response.isSuccess():
                if notify(len(available)):
                    self._claimed.update(available)
                    if previous:
                        self._after_previous()
            elif can_claim():
                _LOGGER.warning('Tour of Duty claim failed (code %s)',
                                response.getCode() if response is not None else 'no response')
                self._retry()
        except Exception:
            _LOGGER.exception('Unable to collect Tour of Duty rewards')
            if can_claim():
                self._retry()
        finally:
            done()


class GarageRewards(object):
    _app_loader = dependency.descriptor(IAppLoader)
    _items_cache = dependency.descriptor(IItemsCache)
    _loot_boxes = dependency.descriptor(ILootBoxSystemController)
    _pets = dependency.descriptor(IPetSystemController)

    def __init__(self):
        self._tour = TourMissions(self._after_previous_tour, self._retry_tour)
        self._tour_retried = False
        self._history = RewardHistory()
        self._settings = Settings(_OPTIONS, self._on_settings_changed, self._in_garage,
                                  history_text=self._history_text)
        self._sources = []
        self._queue = deque()
        self._next_check = {}
        self._notices = Counter()
        self._startup_announced = False
        self._lobby_open = False
        self._garage_visit = None
        self._garage_listeners = []
        self._holiday_events = None
        self._timer = None
        self._check_at = 0.0
        self._active = None
        self._timeout = None

    def start(self):
        self._settings.start()
        self._sources = [('tour', self._tour.run)]
        for create_sources in (regular_sources, holiday_sources):
            try:
                self._sources.extend(create_sources())
            except Exception:
                _LOGGER.exception('Unable to register reward sources from %s', create_sources.__module__)
        g_wgncEvents.onProxyDataItemShowByDefault += self._on_quest_update
        g_clientUpdateManager.addCallbacks({
            'stats.XPpp': self._on_crew_xp_update,
            'tokens': self._on_tokens_update,
            PETS_SYSTEM_PDATA_KEY: self._on_pet_data_update,
        })
        g_clientUpdateManager.addCallback('tokens', self._on_holiday_tokens_update)
        self._loot_boxes.onStatusChanged += self._on_voucher_availability_change
        self._loot_boxes.onBoxesAvailabilityChanged += self._on_voucher_availability_change
        _LOGGER.info('Loaded reward sources: %s', ', '.join(key for key, _ in self._sources))

    def stop(self):
        self.disconnect()
        self._settings.stop()
        g_wgncEvents.onProxyDataItemShowByDefault -= self._on_quest_update
        g_clientUpdateManager.removeObjectCallbacks(self)
        self._loot_boxes.onStatusChanged -= self._on_voucher_availability_change
        self._loot_boxes.onBoxesAvailabilityChanged -= self._on_voucher_availability_change

    def enter_lobby(self):
        if self._lobby_open:
            return
        self._garage_visit = object()
        self._tour_retried = False
        self._lobby_open = True
        self._listen_in_garage()
        self._queue_checks(self._event_sources(), 3.0)
        if not self._startup_announced or self._notices or any(self._enabled_sources()):
            self._schedule(3.0)

    def leave_lobby(self):
        self._lobby_open = False
        self._garage_visit = None
        for event, callback in self._garage_listeners:
            event -= callback
        self._garage_listeners = []
        self._holiday_events = None
        for key in self._event_sources():
            self._next_check.pop(key, None)
        self._queue.clear()
        self._settings.close()
        self._cancel_timer()

    def _listen_in_garage(self):
        listeners = [(self._pets.onUpdateCanInteractInHangar, self._on_pet_available),
                     (self._pets.onUpdatePrefab, self._on_pet_available)]
        try:
            holiday = HolidayRewardEvents(self._queue_checks, self._collecting_terminal)
            listeners.extend(holiday.listeners())
            self._holiday_events = holiday
        except Exception:
            _LOGGER.exception('Unable to subscribe to Holiday Ops reward events')
        for event, callback in listeners:
            event += callback
        self._garage_listeners = listeners

    def _event_sources(self):
        return (key for key, _ in self._sources if key not in _POLL_INTERVALS)

    def _cancel_timer(self):
        if self._timer is not None:
            BigWorld.cancelCallback(self._timer)
            self._timer = None

    def disconnect(self):
        self.leave_lobby()
        self._cancel_timeout()
        self._active = None
        self._next_check.clear()
        self._notices.clear()
        self._startup_announced = False
        self._tour.reset()
        self._history.set_account(None)

    def _in_garage(self):
        return self._lobby_open and self._app_loader.getSpaceID() == GuiGlobalSpaceID.LOBBY

    def _account_id(self):
        return getattr(BigWorld.player(), 'databaseID', None) if self._in_garage() else None

    def _on_settings_changed(self):
        if not self._settings.get('notifications'):
            self._notices.clear()
        self._tour_retried = False
        for key in self._event_sources():
            if not self._settings.get('enabled') or not self._settings.get(key):
                self._next_check.pop(key, None)
        self._queue_checks(self._event_sources(), 1.0)
        if not self._startup_announced or any(self._enabled_sources()):
            self._schedule(1.0)
        else:
            self._queue.clear()
            self._cancel_timer()
            self._flush_notifications()

    def _enabled_sources(self):
        if self._settings.get('enabled'):
            for source in self._sources:
                if self._settings.get(source[0]):
                    yield source

    def _on_quest_update(self, _, item):
        if (item.getType() == WGNC_DATA_PROXY_TYPE.CLAN_SUPPLY_QUEST_UPDATE
                and item.getStatus() == QuestStatus.REWARD_AVAILABLE):
            self._tour_retried = False
            self._queue_checks(('tour',), 1.0)

    def _on_crew_xp_update(self, xp):
        if xp > 0:
            self._queue_checks(('crew_books',), 1.0)

    def _on_tokens_update(self, changes):
        if not self._lobby_open or not self._settings.get('enabled') or not self._settings.get('elite_vouchers'):
            return
        tokens = self._items_cache.items.tokens
        for token in changes:
            if token.startswith(LOOTBOX_TOKEN_PREFIX):
                box = tokens.getLootBoxByTokenID(token)
                if box is not None and box.getType() == BATTLE_PASS_TICKETS_EVENT and box.getInventoryCount() > 0:
                    self._queue_checks(('elite_vouchers',), 1.0)
                    return

    def _on_holiday_tokens_update(self, changes):
        if (self._holiday_events is not None and self._settings.get('enabled')
                and self._settings.get('holiday_milestones')):
            self._holiday_events.on_milestone_tokens_update(changes)

    def _on_voucher_availability_change(self):
        self._queue_checks(('elite_vouchers',), 1.0)

    def _on_pet_data_update(self, changes):
        fields = {key[0] if isinstance(key, tuple) else key for key in changes}
        if PS_PDATA_KEYS.ACTIVE_PETID in fields or PS_PDATA_KEYS.UNLOCKED_PETS_IDS in fields:
            self._queue_checks(('pet_gifts', 'pet_bonus'), 1.0)
            return
        if PS_PDATA_KEYS.EVENTS_DATA in fields:
            self._queue_checks(('pet_gifts',), 1.0)
        if PS_PDATA_KEYS.ACTIVE_STATE_BEHAVIOR in fields or PS_PDATA_KEYS.SYNERGY_FIRST_CLICK in fields:
            self._queue_checks(('pet_bonus',), 1.0)

    def _on_pet_available(self, available):
        if available:
            self._queue_checks(('pet_bonus',), 1.0)

    def _collecting_terminal(self):
        return self._active is not None and self._active[0] == 'holiday_gift_terminal'

    def _after_previous_tour(self):
        self._queue_checks(('tour',), 5.0)

    def _retry_tour(self):
        if not self._tour_retried:
            self._tour_retried = True
            self._queue_checks(('tour',), _TOUR_RETRY_DELAY)

    def _queue_checks(self, keys, delay):
        if not self._lobby_open or not self._settings.get('enabled'):
            return
        check_at = time.time() + delay
        deadlines = []
        for key in keys:
            if self._settings.get(key):
                deadline = min(self._next_check.get(key, check_at), check_at)
                self._next_check[key] = deadline
                deadlines.append(deadline)
        if deadlines:
            self._schedule(max(0.0, min(deadlines) - time.time()))

    def _source_deadline(self, key):
        return self._next_check.get(key, 0 if key in _POLL_INTERVALS else None)

    def _schedule(self, delay):
        if not self._lobby_open:
            return
        check_at = time.time() + delay
        if self._timer is not None:
            if self._check_at <= check_at:
                return
            self._cancel_timer()
        self._timer = BigWorld.callback(delay, self._tick)
        self._check_at = check_at

    def _tick(self):
        self._timer = None
        account_id = self._account_id()
        if not account_id:
            self._schedule(5.0)
            return
        self._announce_startup()
        if self._active is None:
            self._history.set_account(account_id)
            self._flush_notifications()
            self._queue.extend(self._enabled_sources())
            self._run_next(account_id)

    def _run_next(self, account_id):
        if self._account_id() != account_id or not self._settings.get('enabled'):
            self._queue.clear()
        while self._queue:
            key, run = self._queue.popleft()
            check_at = self._source_deadline(key)
            if not self._settings.get(key) or check_at is None or time.time() < check_at:
                continue

            token = (key, object())
            garage_visit = self._garage_visit
            self._active = token
            interval = _POLL_INTERVALS.get(key)
            if interval is None:
                self._next_check.pop(key)
            else:
                self._next_check[key] = time.time() + interval

            def can_claim():
                return (self._active is token and self._garage_visit is garage_visit
                        and self._account_id() == account_id
                        and self._settings.get('enabled') and self._settings.get(key))

            def notify(count=1):
                if self._active is not token:
                    return False
                self._history.record(key, count)
                if self._settings.get('notifications'):
                    self._notices[key] += count
                return True

            def done():
                self._finish_source(token, account_id)

            def timed_out():
                self._timeout = None
                _LOGGER.warning('Timed out checking source %s', key)
                if key == 'tour':
                    if can_claim():
                        self._retry_tour()
                elif interval is not None:
                    self._next_check[key] = time.time() + interval
                done()

            self._timeout = BigWorld.callback(_SOURCE_TIMEOUT, timed_out)
            try:
                run(can_claim, notify, done)
            except Exception:
                _LOGGER.exception('Unable to check reward source %s', key)
                done()
            return
        self._flush_notifications()
        if self._account_id() == account_id:
            self._schedule_next_check()

    def _schedule_next_check(self):
        deadlines = [self._source_deadline(key) for key, _ in self._enabled_sources()]
        deadlines = [deadline for deadline in deadlines if deadline is not None]
        if deadlines:
            self._schedule(max(0.0, min(deadlines) - time.time()))
        elif not self._startup_announced:
            self._schedule(_STARTUP_RETRY_DELAY)

    def _cancel_timeout(self):
        if self._timeout is not None:
            BigWorld.cancelCallback(self._timeout)
            self._timeout = None

    def _finish_source(self, token, account_id):
        if self._active is token:
            self._cancel_timeout()
            self._active = None
            self._run_next(account_id)

    def _announce_startup(self):
        if self._startup_announced:
            return
        text = get_text()
        title = text('mod_title')
        lines = [u'<b>{}</b>'.format(title), text('started')]
        if self._settings.has_mods_menu:
            lines.append(text('mods_list_hint').format(name=title))
        else:
            lines.append(text('mods_list_required'))
        try:
            SystemMessages.pushMessage(u'<br/>'.join(lines), type=SystemMessages.SM_TYPE.Information)
        except Exception:
            _LOGGER.exception('Unable to show the startup notification')
        else:
            self._startup_announced = True

    def _flush_notifications(self):
        if not self._notices or not self._in_garage():
            return
        text = get_text()
        details = u'<br/>'.join(u'{} ×{}'.format(text(key), self._notices[key])
                                for key, _ in self._sources if key in self._notices)
        try:
            SystemMessages.pushMessage(u'<b>{}</b><br/>{}'.format(text('mod_title'), details),
                                       type=SystemMessages.SM_TYPE.Information)
        except Exception:
            _LOGGER.exception('Unable to show the collection notification')
        else:
            self._notices.clear()

    def _history_text(self):
        account_id = self._account_id()
        if self._active is None:
            self._history.set_account(account_id)
        text = get_text()
        labels = {key: text(key) for key, _ in _OPTIONS}
        return self._history.format(labels, text)


_collector = GarageRewards()


def init():
    _collector.start()


def fini():
    _collector.stop()


def onAccountShowGUI(_):
    _collector.enter_lobby()


def onAccountBecomeNonPlayer():
    _collector.leave_lobby()


def onAvatarBecomePlayer():
    _collector.leave_lobby()


def onDisconnected():
    _collector.disconnect()
