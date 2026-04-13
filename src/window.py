# MIT License
#
# Copyright (c) 2026 Felix
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# SPDX-License-Identifier: MIT

from datetime import datetime
from gettext import gettext as _
import threading

from gi.repository import Adw
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from .firmware import MissingDependencyError
from .firmware import SurfaceLaptop7FirmwareManager
from .firmware import get_missing_dependency_prompt

@Gtk.Template(resource_path='/dev/niederer/Companion/window.ui')
class Mssl7CompanionWindow(Adw.ApplicationWindow):
    __gtype_name__ = 'Mssl7CompanionWindow'

    content_stack = Gtk.Template.Child()
    firmware_page = Gtk.Template.Child()
    firmware_install_button = Gtk.Template.Child()
    firmware_update_button = Gtk.Template.Child()
    firmware_progress = Gtk.Template.Child()
    firmware_status_label = Gtk.Template.Child()
    firmware_log_view = Gtk.Template.Child()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.settings = Gio.Settings.new('dev.niederer.Companion')
        self._worker = None
        firmware_stack_page = self.content_stack.get_page(self.firmware_page)
        firmware_stack_page.set_name('firmware')
        firmware_stack_page.set_title(_('Firmware'))
        self.firmware_install_button.connect('clicked', self.on_install_clicked)
        self.firmware_update_button.connect('clicked', self.on_update_clicked)
        self.firmware_progress.set_show_text(True)
        self.firmware_progress.set_fraction(0.0)
        self.firmware_progress.set_text(_('Idle'))
        self.firmware_status_label.set_label(
            _('Ready to install or update Surface Laptop 7 firmware.')
        )
        self._append_log(_('Firmware management page initialized.'))

        dependency_prompt = get_missing_dependency_prompt()
        if dependency_prompt is None:
            self._append_log(_('Required tools detected.'))
        else:
            self.firmware_status_label.set_label(
                _('Missing required tools. Install the dependencies before running firmware actions.')
            )
            self._append_log(dependency_prompt.body)

    def on_install_clicked(self, _button):
        self.start_firmware_operation('install')

    def on_update_clicked(self, _button):
        self.start_firmware_operation('update')

    def start_firmware_operation(self, action):
        if self._worker and self._worker.is_alive():
            return

        dependency_prompt = get_missing_dependency_prompt()
        if dependency_prompt is not None:
            self.show_message_dialog(dependency_prompt.heading, dependency_prompt.body)
            return

        self._clear_log()
        self._append_log(
            _('Running firmware %(action)s.') % {'action': action}
        )
        self._set_busy(
            True,
            _('Starting firmware %(action)s...') % {'action': action},
            0.0,
        )
        dry_run = self.settings.get_boolean('dry-run')
        self._worker = threading.Thread(
            target=self._run_firmware_operation,
            args=(action, dry_run),
            daemon=True,
        )
        self._worker.start()

    def _run_firmware_operation(self, action, dry_run):
        manager = SurfaceLaptop7FirmwareManager(
            self._queue_log_update,
            self._queue_progress_update,
        )

        try:
            result = manager.run(
                action=action,
                dry_run=dry_run,
            )
        except MissingDependencyError as error:
            GLib.idle_add(self._finish_with_dependency_error, error.prompt)
            return
        except Exception as error:  # pragma: no cover - UI callback path
            GLib.idle_add(self._finish_with_error, str(error))
            return

        GLib.idle_add(self._finish_with_success, result)

    def _queue_log_update(self, message):
        GLib.idle_add(self._append_log_idle, message)

    def _append_log_idle(self, message):
        self._append_log(message)
        return False

    def _queue_progress_update(self, fraction, status):
        GLib.idle_add(self._set_progress_idle, fraction, status)

    def _set_progress_idle(self, fraction, status):
        self._set_progress(fraction, status)
        return False

    def _finish_with_dependency_error(self, prompt):
        self._worker = None
        self._set_busy(False, _('Blocked by missing dependencies.'), 0.0)
        self.show_message_dialog(prompt.heading, prompt.body)
        return False

    def _finish_with_error(self, message):
        self._worker = None
        self._set_busy(False, _('Firmware operation failed.'), 0.0)
        self.show_message_dialog(_('Firmware Operation Failed'), message)
        return False

    def _finish_with_success(self, result):
        self._worker = None
        self._set_busy(False, _('Firmware %(action)s complete.') % {
            'action': result.action
        }, 1.0)
        self.show_message_dialog(result.summary_heading, result.summary_body)
        return False

    def _set_busy(self, busy, status, fraction):
        self.firmware_install_button.set_sensitive(not busy)
        self.firmware_update_button.set_sensitive(not busy)
        self._set_progress(fraction, status)

    def _set_progress(self, fraction, status):
        self.firmware_progress.set_fraction(fraction)
        progress_text = f'{int(fraction * 100)}%'
        if fraction <= 0.0:
            progress_text = _('Idle')
        self.firmware_progress.set_text(progress_text)
        self.firmware_status_label.set_label(status)

    def _append_log(self, message):
        buffer_ = self.firmware_log_view.get_buffer()
        timestamp = datetime.now().strftime('%H:%M:%S')
        end_iter = buffer_.get_end_iter()
        buffer_.insert(end_iter, f'[{timestamp}] {message}\n')
        mark = buffer_.create_mark(None, buffer_.get_end_iter(), False)
        self.firmware_log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def _clear_log(self):
        self.firmware_log_view.get_buffer().set_text('')

    def show_message_dialog(self, heading, body):
        dialog = Adw.MessageDialog.new(self, heading, body)
        dialog.add_response('close', _('Close'))
        dialog.set_default_response('close')
        dialog.set_close_response('close')
        dialog.present()
