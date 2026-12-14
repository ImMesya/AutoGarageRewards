"""Claim earned crew, companion, and Battle Pass rewards in the garage."""

import logging

from adisp import adisp_process
from helpers import dependency


_LOGGER = logging.getLogger('AutoGarageRewards')


def _reward_processor(processor_class, can_claim, *args):
    from gui.shared.gui_items.processors import Processor, makeError

    class RewardProcessor(processor_class):
        # Retain response data for our own notification and leave the stock UI alone.
        _successHandler = Processor._successHandler
        _errorHandler = Processor._errorHandler

        def _request(self, callback):
            if can_claim():
                super(RewardProcessor, self)._request(callback)
            else:
                callback(makeError())

    return RewardProcessor(*args)


@adisp_process
def _crew_books(can_claim, notify, done):
    try:
        from gui.shared.gui_items.processors.common import ClaimRewardForPostProgression
        from skeletons.gui.lobby_context import ILobbyContext
        from skeletons.gui.shared import IItemsCache

        server_settings = dependency.instance(ILobbyContext).getServerSettings()
        required_xp = server_settings.xppToConvert()
        stats = dependency.instance(IItemsCache).items.stats
        if not can_claim() or required_xp <= 0 or stats.postProgressionXP < required_xp:
            return

        processor = _reward_processor(ClaimRewardForPostProgression, can_claim, required_xp)
        result = yield processor.request()
        if result is not None and result.success:
            count = int((result.auxData or {}).get('count') or 0)
            if count > 0:
                notify(count)
    except Exception:
        _LOGGER.exception('Could not collect crew post-progression books')
    finally:
        done()


def _active_pet():
    from skeletons.gui.pet_system import IPetSystemController

    controller = dependency.instance(IPetSystemController)
    if controller.isEnabled:
        pet_id = controller.getActivePet()
        if pet_id and pet_id in controller.getUnlockedPets():
            return controller, pet_id
    return controller, None


@adisp_process
def _pet_gifts(can_claim, notify, done):
    try:
        from gui.pet_system.processor import PetEventOpenProcessor

        controller, pet_id = _active_pet()
        event_id = controller.getActiveEvent()
        if not can_claim() or not pet_id or not event_id:
            return

        def gift_available():
            return (can_claim() and controller.getActivePet() == pet_id
                    and controller.getActiveEvent() == event_id)

        result = yield _reward_processor(PetEventOpenProcessor, gift_available).request()
        if result is not None and result.success and any((result.auxData or {}).get('bonus') or ()):
            notify(1)
    except Exception:
        _LOGGER.exception('Could not collect the companion gift')
    finally:
        done()


@adisp_process
def _pet_bonus(can_claim, notify, done):
    try:
        from gui.pet_system.processor import FirstClickSynergyProcessor
        from pet_system_common.pet_constants import PetStateBehavior

        controller, pet_id = _active_pet()

        def bonus_available():
            return (can_claim() and pet_id and controller.getActivePet() == pet_id
                    and controller.canInteractInHangar and not controller.isInStorage
                    and controller.getStateBehavior() != PetStateBehavior.HIDDEN
                    and controller.isFirstClickEnable())

        if not bonus_available():
            return

        result = yield _reward_processor(FirstClickSynergyProcessor, bonus_available, pet_id).request()
        if result is not None and result.success:
            notify(1)
    except Exception:
        _LOGGER.exception('Could not collect the companion interaction bonus')
    finally:
        done()


@adisp_process
def _elite_vouchers(can_claim, notify, done):
    try:
        from battle_pass_common import BATTLE_PASS_TICKETS_EVENT
        from gui.lootbox_system.base.utils import getOpeningOptions
        from gui.shared.gui_items.processors.loot_boxes import LootBoxSystemOpenProcessor
        from skeletons.gui.game_control import ILootBoxSystemController

        loot_boxes = dependency.instance(ILootBoxSystemController)
        event_name = BATTLE_PASS_TICKETS_EVENT
        if not can_claim() or not loot_boxes.isAvailable(event_name):
            return

        for box in loot_boxes.getActiveBoxes(event_name):
            if not can_claim():
                return
            if box.getType() != event_name or not box.isEnabled() or box.isRerollable():
                continue

            opening_options = getOpeningOptions(event_name, box.getCategory())
            count = max([0] + [n for n in opening_options if 0 < n <= box.getInventoryCount()])
            if not count:
                continue

            def vouchers_available():
                return (can_claim() and loot_boxes.isAvailable(event_name) and box.isEnabled()
                        and box.getInventoryCount() >= count)

            processor = _reward_processor(LootBoxSystemOpenProcessor, vouchers_available, box, count)
            result = yield processor.request()
            if result is not None and result.success:
                notify(count)
    except Exception:
        _LOGGER.exception('Could not scratch Battle Pass vouchers')
    finally:
        done()


def create_sources():
    return [
        ('crew_books', _crew_books),
        ('pet_gifts', _pet_gifts),
        ('pet_bonus', _pet_bonus),
        ('elite_vouchers', _elite_vouchers),
    ]
