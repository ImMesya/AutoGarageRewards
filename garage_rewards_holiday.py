"""Claim available Holiday Ops rewards through the garage client's processors."""

from functools import wraps
import logging

from adisp import adisp_process
from helpers import dependency, time_utils


_LOGGER = logging.getLogger('AutoGarageRewards.holiday')
_FRIEND_LIST_REFRESH = 180
_HOLIDAY_CHECKS = ('holiday_own', 'holiday_friends', 'holiday_milestones', 'holiday_cat',
                   'holiday_gift_terminal')


def _reward_source(collect):
    @wraps(collect)
    @adisp_process
    def run(can_claim, notify, done):
        steps = collect(can_claim, notify)
        try:
            request = next(steps) if can_claim() else None
            while request is not None and can_claim():
                response = yield request
                request = steps.send(response)
        except StopIteration:
            pass
        except Exception:
            _LOGGER.exception('Could not check or collect %s', collect.__name__)
        finally:
            try:
                steps.close()
            finally:
                done()

    return run


def _holiday():
    from holiday_ops.skeletons.game_control import IHolidayOpsController

    return dependency.instance(IHolidayOpsController)


def _friends():
    from holiday_ops.skeletons.game_control import IFriendServiceController

    return dependency.instance(IFriendServiceController)


def _terminal_ready(terminal):
    # The machine screen sets its state only after it has been opened.
    return not terminal.isGiftMachineBusy and (terminal.machineState is None or terminal.canApplyCoin)


class HolidayRewardEvents(object):
    def __init__(self, queue_checks, collecting_terminal):
        from holiday_ops.skeletons.game_control import IGiftMachineController

        self._holiday = _holiday()
        self._friends = _friends()
        self._terminal = dependency.instance(IGiftMachineController)
        self._queue_checks = queue_checks
        self._collecting_terminal = collecting_terminal
        self._enabled = self._holiday.isEnabled()

    def listeners(self):
        holiday = self._holiday
        terminal = self._terminal
        return (
            (holiday.onStateInitialized, self._on_state_change),
            (holiday.onStateChanged, self._on_state_change),
            (holiday.onServerSettingsChanged, self._check_all),
            (self._friends.onFriendHangarExit, self._check_all),
            (holiday.sacksHelper.onUpdated, self._check_sacks),
            (holiday.currencies.onHOCoinsUpdate, self._check_terminal),
            (terminal.onRedButtonStateChanged, self._on_terminal_ready),
            (terminal.onSkipAnimStateChanged, self._on_terminal_ready),
        )

    def on_milestone_tokens_update(self, changes):
        if not self._holiday.isEnabled():
            return
        for milestone in self._holiday.serverSettings.getPiggyBank().getItems():
            if any(token in changes for token in milestone.getDependencies().get('token', {})):
                self._queue_checks(('holiday_milestones',), 1.0)
                return

    def _on_state_change(self):
        enabled = self._holiday.isEnabled()
        opened = enabled and not self._enabled
        self._enabled = enabled
        if opened:
            self._check_all()
        elif enabled:
            # The hidden reward quests can finish syncing after the progress tokens.
            self._queue_checks(('holiday_milestones',), 1.0)

    def _check_all(self):
        if self._holiday.isEnabled():
            self._queue_checks(_HOLIDAY_CHECKS, 1.0)

    def _check_sacks(self):
        if self._holiday.isEnabled():
            self._queue_checks(('holiday_cat',), 1.0)

    def _check_terminal(self):
        if self._holiday.isEnabled():
            self._queue_checks(('holiday_gift_terminal',), 1.0)

    def _on_terminal_ready(self):
        # Our own request also toggles the button. Stock updates drive the next token.
        if not self._collecting_terminal() and self._terminal.isEnable and _terminal_ready(self._terminal):
            self._check_terminal()


@_reward_source
def _own_village(can_claim, notify):
    if not _holiday().isEnabled() or _friends().isInFriendHangar:
        return

    from holiday_ops.helpers.ho_resource_collecting_helper import isCollectingAvailable
    from holiday_ops.processor import CollectingResourcesProcessor

    if can_claim() and isCollectingAvailable(forceFriend=False):
        result = yield CollectingResourcesProcessor().request()
        if result is not None and result.success:
            notify()


class _FriendVillages(object):
    def __init__(self):
        self._account_id = None
        self._next_refresh = 0

    def source(self):
        return _reward_source(self._collect)

    def _collect(self, can_claim, notify):
        import BigWorld
        from gui.wgcg.friends_service.contexts import (FriendListCtx, FriendStateCtx,
                                                       GatherFriendsResourcesCtx)
        from holiday_ops.gui.game_control.friend_service_controller import (BestFriendsDataKeys,
                                                                            FriendHangarDataKeys)
        from skeletons.gui.web import IWebController

        def is_available():
            return (can_claim() and holiday.isEnabled() and friends.isServiceEnabled
                    and not friends.isInFriendHangar and web.isAvailable())

        holiday = _holiday()
        friends = _friends()
        web = dependency.instance(IWebController)
        if not is_available():
            return

        account_id = BigWorld.player().databaseID
        now = time_utils.getServerUTCTime()
        if account_id == self._account_id and now < self._next_refresh:
            return

        self._account_id = account_id
        self._next_refresh = now + _FRIEND_LIST_REFRESH
        response = yield web.sendRequest(ctx=FriendListCtx(), allowDelay=True)
        if response is None or not response.isSuccess():
            return

        entries = (response.getData() or {}).get('best_friends') or ()
        favorites = [entry for entry in entries if not entry.get(BestFriendsDataKeys.IS_REMOVED)]
        for favorite in favorites[:2]:
            if not is_available():
                break
            cooldown = favorite.get(BestFriendsDataKeys.RESOURCES_COOLDOWN) or 0
            if cooldown > time_utils.getServerUTCTime():
                continue

            # Query the same village state as the game's Visit action before claiming.
            friend_id = int(favorite[BestFriendsDataKeys.SPA_ID])
            response = yield web.sendRequest(ctx=FriendStateCtx(friend_id), allowDelay=True)
            if response is None or not response.isSuccess() or not is_available():
                continue
            state = response.getData()
            if not state:
                continue
            cooldown = state.get(FriendHangarDataKeys.RESOURCES_COOLDOWN) or 0
            if cooldown > time_utils.getServerUTCTime():
                continue

            response = yield web.sendRequest(ctx=GatherFriendsResourcesCtx(friend_id), allowDelay=True)
            if response is not None and response.isSuccess():
                notify()


@_reward_source
def _ferdinand(can_claim, notify):
    holiday = _holiday()
    if not holiday.isEnabled() or _friends().isInFriendHangar:
        return

    from holiday_ops.helpers.celebrity_quests_helpers import getSackOwnerLevel
    from holiday_ops.processor import HOLootBoxOpenProcessor
    from holiday_ops_common.ho_constants import SACK_CATEGORY_TO_LEVEL

    eligible_level = getSackOwnerLevel(hoController=holiday) + 1
    sack = next((box for box in holiday.sacksHelper.getAllBoxes()
                 if box.getInventoryCount() > 0
                 and SACK_CATEGORY_TO_LEVEL.get(box.getCategory(), 1) == eligible_level), None)
    if sack is not None and can_claim():
        result = yield HOLootBoxOpenProcessor(sack, 1).request()
        if result is not None and result.success:
            notify()


@_reward_source
def _advent(can_claim, notify):
    from advent_calendar.gui.feature.processor import AdventCalendarDoorsProcessor
    from advent_calendar.gui.impl.gen.view_models.views.lobby.door_view_model import DoorState
    from advent_calendar.gui.impl.lobby.feature.advent_helper import getDoorState
    from advent_calendar.skeletons.game_controller import IAdventCalendarController

    calendar = dependency.instance(IAdventCalendarController)
    if not calendar.isAvailableAndActivePhase():
        return

    today = calendar.getCurrentDayNumber()
    for day in range(max(1, today - 1), min(today, calendar.config.doorsCount) + 1):
        if not can_claim() or not calendar.isAvailableAndActivePhase():
            break
        if getDoorState(day, adventController=calendar) != DoorState.READY_TO_OPEN:
            continue
        result = yield AdventCalendarDoorsProcessor(day).request()  # Empty currency during the free phase.
        if result is not None and result.success:
            notify()


@_reward_source
def _collection_milestones(can_claim, notify):
    holiday = _holiday()
    if not holiday.isEnabled() or _friends().isInFriendHangar:
        return

    from holiday_ops.processor import PiggyBankRewardsProcessor
    from skeletons.gui.server_events import IEventsCache
    from skeletons.gui.shared import IItemsCache

    hidden_quests = dependency.instance(IEventsCache).getHiddenQuests()
    tokens = dependency.instance(IItemsCache).items.tokens
    for milestone in holiday.serverSettings.getPiggyBank().getItems():
        requirements = milestone.getDependencies().get('token', {})
        if not requirements or any(tokens.getTokenCount(token) < count for token, count in requirements.items()):
            continue
        reward_quests = milestone.getRewards().get('tokens', {})
        if not any(quest_id in hidden_quests and not hidden_quests[quest_id].isCompleted()
                   for quest_id in reward_quests):
            continue
        if can_claim():
            result = yield PiggyBankRewardsProcessor().request()
            if result is not None and result.success:
                notify()
        break


@_reward_source
def _gift_terminal(can_claim, notify):
    holiday = _holiday()
    if not holiday.isEnabled() or _friends().isInFriendHangar:
        return

    from holiday_ops.processor import ApplyHOCoinProcessor
    from holiday_ops.skeletons.game_control import IGiftMachineController

    terminal = dependency.instance(IGiftMachineController)
    coins = holiday.currencies.getCoins()
    if coins is None or coins.getInventoryCount() <= 0 or not terminal.isEnable or not can_claim():
        return
    if not _terminal_ready(terminal):
        return

    terminal.setInRequestState(True)
    try:
        result = yield ApplyHOCoinProcessor(coins, 1).request()
        if result is not None and result.success:
            notify()
    finally:
        terminal.setInRequestState(False)


def create_sources():
    return [
        ('holiday_own', _own_village),
        ('holiday_friends', _FriendVillages().source()),
        ('holiday_cat', _ferdinand),
        ('holiday_advent', _advent),
        ('holiday_milestones', _collection_milestones),
        ('holiday_gift_terminal', _gift_terminal),
    ]
