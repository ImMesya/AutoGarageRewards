"""The Garage settings list and history rendered by the client's Gameface view."""

import json
import logging

from frameworks.wulf import ViewFlags, ViewModel, ViewSettings, WindowFlags, WindowLayer
from gui.impl.gen import R
from gui.impl.pub import ViewImpl, WindowImpl
from helpers import getClientLanguage

from garage_rewards_i18n import get_text


_LOGGER = logging.getLogger('AutoGarageRewards')
_GROUPS = (
    ('group_general', ('enabled', 'notifications')),
    ('group_garage', ('tour', 'crew_books', 'pet_gifts', 'pet_bonus', 'elite_vouchers')),
)
_LABELS = ('mod_title', 'settings', 'reward_history', 'cancel', 'save', 'save_error',
           'empty_history', 'totals', 'recent')


class _PanelModel(ViewModel):
    __slots__ = ('_payload', 'onSave', 'onClose', 'onPanelReady')

    def __init__(self, payload):
        self._payload = payload
        super(_PanelModel, self).__init__(properties=2, commands=3)

    def _initialize(self):
        super(_PanelModel, self)._initialize()
        self._addStringProperty('payload', self._payload)
        self._addStringProperty('error', '')
        self.onSave = self._addCommand('onSave')
        self.onClose = self._addCommand('onClose')
        self.onPanelReady = self._addCommand('onPanelReady')

    def set_error(self, message):
        self._setString(1, message.encode('utf-8'))


class _PanelView(ViewImpl):
    def __init__(self, layout_id, settings):
        self._settings = settings
        self._text = get_text()
        registered = [key for key, _ in settings.options]
        sections = list(_GROUPS)
        garage_keys = {key for _, keys in sections for key in keys}
        holiday_keys = [key for key in registered if key not in garage_keys]
        sections.append(('group_holiday', holiday_keys))
        payload = {
            'language': getClientLanguage() or 'en',
            'history': settings._get_history_lines(),
            'labels': {key: self._text(key) for key in _LABELS},
            'sections': [
                {'label': self._text(title), 'options': [
                    {'key': key, 'label': self._text(key), 'enabled': settings.get(key)}
                    for key in keys if key in registered]}
                for title, keys in sections
            ],
        }
        model = _PanelModel(json.dumps(payload, ensure_ascii=True))
        super(_PanelView, self).__init__(ViewSettings(layout_id, flags=ViewFlags.VIEW, model=model))

    def _getEvents(self):
        model = self.getViewModel()
        return ((model.onSave, self._on_save), (model.onClose, self._on_close),
                (model.onPanelReady, self._on_panel_ready))

    def _on_panel_ready(self, _=None):
        self.getParentWindow().panel_ready = True

    def _on_close(self, _=None):
        self.destroyWindow()

    def _on_save(self, args):
        if not self._settings._can_open():
            self.destroyWindow()
            return
        try:
            values = json.loads(args.get('values', ''))
            keys = {key for key, _ in self._settings.options}
            if (not isinstance(values, dict) or set(values) != keys
                    or not all(isinstance(value, bool) for value in values.values())):
                raise ValueError('Invalid reward options')
            self._settings._save(values)
        except (IOError, OSError, ValueError, TypeError):
            _LOGGER.exception('Unable to save rewards settings')
            self.getViewModel().set_error(self._text('save_error'))
            return
        self.destroyWindow()


class SettingsPanel(WindowImpl):
    def __init__(self, settings):
        self._settings = settings
        self.panel_ready = False
        layout_id = R.mods.autogaragerewards.collector.views.SettingsPanel()
        if layout_id == R.invalid():
            raise ValueError('Gameface settings layout is unavailable')
        super(SettingsPanel, self).__init__(
            wndFlags=WindowFlags.WINDOW | WindowFlags.WINDOW_FULLSCREEN,
            layer=WindowLayer.TOP_WINDOW, content=_PanelView(layout_id, settings))

    def _finalize(self):
        try:
            self._settings._window_closed(self)
        finally:
            super(SettingsPanel, self)._finalize()
