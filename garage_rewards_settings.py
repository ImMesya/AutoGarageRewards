# -*- coding: utf-8 -*-
"""Persist reward options and open the settings and history windows."""

import json
import logging
import os
import tempfile
from xml.sax.saxutils import escape

import BigWorld
from gui.impl.gen.resources import R
from gui.impl.pub.dialog_window import DialogButtons
from gui.impl.pub.simple_dialog_window import SimpleDialogWindow
from helpers import getPreferencesDirPath

from garage_rewards_i18n import get_text


_LOGGER = logging.getLogger('AutoGarageRewards')
_MOD_ID = 'autogaragerewards.collector'
_MENU_ICON = 'gui/maps/icons/autogaragerewards/mods-list-icon.png'
_HISTORY_PAGE_SIZE = 6


def get_storage_dir():
    return os.path.join(getPreferencesDirPath(), _MOD_ID)


def _as_unicode(value):
    if isinstance(value, bytes):
        return value.decode('utf-8', 'replace')
    return unicode(value)


class Settings(object):
    def __init__(self, options, on_change, can_open, history_text=None):
        self.options = tuple(options)
        self._defaults = dict(self.options)
        self._values = dict(self._defaults)
        self._on_change = on_change
        self._can_open = can_open
        self._history_text = history_text
        self._started = False
        self._window = None
        self._mods_list = None

    @property
    def has_mods_menu(self):
        return self._mods_list is not None

    def start(self):
        if self._started:
            return
        self._load()
        self._started = True
        self._register_mods_menu()

    def stop(self):
        self._started = False
        if self._mods_list is not None:
            try:
                self._mods_list.removeModification(_MOD_ID)
            except Exception:
                _LOGGER.exception('Unable to remove the Modifications list entry')
            self._mods_list = None
        self.close()

    def _register_mods_menu(self):
        try:
            from gui.modsListApi import g_modsListApi
        except (ImportError, SystemExit):
            return
        except Exception:
            _LOGGER.exception('Unable to load ModsList API')
            return

        text = get_text()
        try:
            g_modsListApi.addModification(
                id=_MOD_ID, name=text('mod_title').encode('utf-8'),
                description=text('mods_list_description').encode('utf-8'),
                icon=_MENU_ICON, enabled=True, login=False, lobby=True, callback=self.open)
        except Exception:
            _LOGGER.exception('Unable to add the Modifications list entry')
        else:
            self._mods_list = g_modsListApi

    def get(self, option):
        return self._values[option]

    def open(self):
        if not self._started or self._window is not None or not self._can_open():
            return
        try:
            from garage_rewards_panel import SettingsPanel

            window = SettingsPanel(self)
            self._window = window
            window.load()
            BigWorld.callback(5.0, lambda: self._check_panel(window))
            return
        except (ImportError, AttributeError, ValueError):
            _LOGGER.info('Gameface settings layout is unavailable, using the standard dialog')
            self.close()
        except Exception:
            _LOGGER.exception('Unable to open the Gameface settings list')
            self.close()
        self._open_standard_dialog()

    def _check_panel(self, window):
        if self._window is window and not window.panel_ready:
            _LOGGER.warning('Gameface settings did not render, using the standard dialog')
            self.close()
            if self._can_open():
                self._open_standard_dialog()

    def _open_standard_dialog(self):
        try:
            self._window = _SettingsWindow(self)
            self._window.load()
        except Exception:
            _LOGGER.exception('Unable to open the rewards window')
            self.close()

    def close(self):
        window = self._window
        self._window = None
        if window is not None:
            window.destroy()

    def _window_closed(self, window):
        if window is self._window:
            self._window = None

    def _load(self):
        try:
            path = os.path.join(get_storage_dir(), 'settings.json')
            for candidate in (path, path + '.bak'):
                if not os.path.isfile(candidate):
                    continue
                try:
                    with open(candidate, 'r') as input_file:
                        values = json.load(input_file)
                    if not isinstance(values, dict):
                        raise ValueError('Settings must be a JSON object')
                except (IOError, ValueError):
                    _LOGGER.exception('Unable to read rewards settings from %s', candidate)
                    continue
                self._values.update({key: values[key] for key in self._defaults
                                     if isinstance(values.get(key), bool)})
                break
        except Exception:
            _LOGGER.exception('Unable to locate the rewards settings')

    def _save(self, values):
        if self._values == values:
            return
        folder = get_storage_dir()
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, 'settings.json')
        backup = path + '.bak'
        descriptor, pending = tempfile.mkstemp(dir=folder, prefix='settings-', suffix='.tmp')
        try:
            with os.fdopen(descriptor, 'w') as output:
                json.dump(values, output, sort_keys=True, indent=2)
                output.write('\n')
            # Python 2 cannot replace an existing file with os.rename on Windows.
            if os.path.isfile(path):
                if os.path.isfile(backup):
                    os.remove(backup)
                os.rename(path, backup)
            try:
                os.rename(pending, path)
            except OSError:
                if os.path.isfile(backup) and not os.path.exists(path):
                    os.rename(backup, path)
                raise
        finally:
            if os.path.isfile(pending):
                os.remove(pending)
        self._values = dict(values)
        try:
            self._on_change()
        except Exception:
            _LOGGER.exception('Unable to apply updated rewards settings')

    def _get_history_lines(self):
        if self._history_text is None:
            return []
        result = self._history_text()
        if result is None:
            return []
        if isinstance(result, basestring):
            return [line for line in _as_unicode(result).splitlines() if line.strip()]
        return [_as_unicode(line) for line in result if line]


class _SettingsWindow(SimpleDialogWindow):
    def __init__(self, settings):
        super(_SettingsWindow, self).__init__()
        self._settings = settings
        self._text = get_text()
        self._draft = {key: settings.get(key) for key, _ in settings.options}
        self._option_index = 0
        self._history_index = 0
        self._history = False
        self._history_lines = []

    def _initialize(self):
        super(_SettingsWindow, self)._initialize()
        with self.viewModel.transaction():
            for action, label in ((DialogButtons.CANCEL, 'previous'), (DialogButtons.RESEARCH, 'next'),
                                  (DialogButtons.PURCHASE, 'settings'), (DialogButtons.SUBMIT, 'save')):
                self._addButton(action, R.invalid(), isFocused=action == DialogButtons.SUBMIT,
                                rawLabel=self._text(label).encode('utf-8'))
            self._render()
            # WULF does not publish array additions to the button renderer until invalidated.
            self.viewModel.buttons.invalidate()

    def _finalize(self):
        try:
            self._settings._window_closed(self)
        finally:
            super(_SettingsWindow, self)._finalize()

    def _set_button(self, action, label, enabled=True):
        button = self._getButton(action)
        with button.transaction() as model:
            model.setRawLabel(label.encode('utf-8'))
            model.setIsEnabled(enabled)

    def _render(self, error=False):
        title = self._text('mod_title')
        previous = self._text('previous')
        following = self._text('next')
        self.setFormattedTitle(title.encode('utf-8'))
        if self._history:
            self._render_history(previous, following)
            return

        options = self._settings.options
        key, _ = options[self._option_index]
        name = escape(self._text(key))
        if self._draft[key]:
            status = self._text('status_on')
            toggle = self._text('turn_off')
        else:
            status = self._text('status_off')
            toggle = self._text('turn_on')
        message = u'<b>{}</b> — {}'.format(name, escape(status))
        hint = escape(self._text('save_error' if error else 'discard_hint'))
        message += u'\n\n{} / {}\n{}'.format(self._option_index + 1, len(options), hint)
        self.setFormattedMessage(message.encode('utf-8'))
        self._set_button(DialogButtons.CANCEL, previous if self._option_index else self._text('reward_history'))
        self._set_button(DialogButtons.RESEARCH, following, self._option_index + 1 < len(options))
        self._set_button(DialogButtons.PURCHASE, toggle)
        self._set_button(DialogButtons.SUBMIT, self._text('save'))

    def _render_history(self, previous, following):
        lines = self._history_lines
        page_count = max(1, (len(lines) + _HISTORY_PAGE_SIZE - 1) // _HISTORY_PAGE_SIZE)
        first = self._history_index * _HISTORY_PAGE_SIZE
        shown = lines[first:first + _HISTORY_PAGE_SIZE]
        message = u'<b>{}</b>\n\n'.format(escape(self._text('reward_history')))
        message += u'\n'.join(escape(line) for line in (shown or [self._text('empty_history')]))
        message += u'\n\n{} / {}'.format(self._history_index + 1, page_count)
        self.setFormattedMessage(message.encode('utf-8'))
        self._set_button(DialogButtons.CANCEL, previous, self._history_index > 0)
        self._set_button(DialogButtons.RESEARCH, following, self._history_index + 1 < page_count)
        self._set_button(DialogButtons.PURCHASE, self._text('settings'))
        self._set_button(DialogButtons.SUBMIT, self._text('done'))

    def _onButtonClick(self, item):
        if not item.getIsEnabled():
            return
        action = item.getName()
        if self._history:
            self._history_action(action)
            return
        if action == DialogButtons.SUBMIT:
            try:
                self._settings._save(self._draft)
            except (OSError, IOError):
                _LOGGER.exception('Unable to save rewards settings')
                self._render(error=True)
                return
            self.destroy()
            return
        if action == DialogButtons.CANCEL:
            if self._option_index:
                self._option_index -= 1
            else:
                self._history = True
                self._history_index = 0
                self._history_lines = self._settings._get_history_lines()
        elif action == DialogButtons.RESEARCH:
            self._option_index += 1
        elif action == DialogButtons.PURCHASE:
            key = self._settings.options[self._option_index][0]
            self._draft[key] = not self._draft[key]
        self._render()

    def _history_action(self, action):
        if action in (DialogButtons.SUBMIT, DialogButtons.PURCHASE):
            self._history = False
        elif action == DialogButtons.CANCEL:
            self._history_index -= 1
        elif action == DialogButtons.RESEARCH:
            self._history_index += 1
        self._render()
