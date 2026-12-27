"""The application: one process that shows the window and sends reminders."""

from datetime import date, datetime, timedelta
from gettext import gettext as _
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from . import background, money, texts
from .preferences import PreferencesDialog
from .reminders import effective_day, is_reminder_due
from .store import Store
from .window import Window

CHECK_INTERVAL = 60  # seconds; the timer stands still during suspend


class Application(Adw.Application):
    def __init__(self, app_id, version, command):
        super().__init__(application_id=app_id)
        self._version = version
        self._command = command
        self._holding = False
        self._last_day = date.today()

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.settings = Gio.Settings(schema_id=self.get_application_id())
        self.store = Store(
            Path(GLib.get_user_data_dir(), "owed", "owed.db")
        )

        self._add_action("quit", lambda *_args: self.quit())
        self._add_action("about", self._on_about)
        self._add_action("preferences", self._on_preferences)
        # Used by the notifications; the parameter is the id of the entry
        self._add_action("show-entry", self._on_show_entry, "x")
        self._add_action("settle", self._on_settle, "x")
        self._add_action("snooze", self._on_snooze, "x")
        self.set_accels_for_action("app.quit", ["<primary>q"])
        self.set_accels_for_action("app.preferences", ["<primary>comma"])
        self.set_accels_for_action("win.new", ["<primary>n"])
        self.set_accels_for_action("win.search", ["<primary>f"])
        self.set_accels_for_action("window.close", ["<primary>w"])

        self.store.connect("changed", self._on_store_changed)
        self.settings.connect("changed::background", self._on_background)
        for key in ("reminder-hour", "repeat-days"):
            self.settings.connect(f"changed::{key}", self._check_reminders)

        self._update_background()
        self._check_reminders()
        self._update_installed = False
        background.watch_updates(self._on_update_installed)
        self.connect("window-removed", self._on_window_removed)
        GLib.timeout_add_seconds(CHECK_INTERVAL, self._on_timer)

    def do_activate(self):
        window = self.props.active_window or Window(self)
        window.present()
        return window

    def _add_action(self, name, callback, parameter=None):
        action = Gio.SimpleAction.new(
            name, GLib.VariantType(parameter) if parameter else None
        )
        action.connect("activate", callback)
        self.add_action(action)

    def default_currency(self):
        """The one used last, or the one of the user's country."""
        currency = self.settings.get_string("currency")
        if currency in money.CURRENCIES:
            return currency
        return money.locale_currency()

    # Reminders

    def _on_timer(self):
        if date.today() != self._last_day:
            self._last_day = date.today()
            for window in self.get_windows():
                if isinstance(window, Window):
                    window.refresh()  # "Due tomorrow" is now "Due today"
        self._check_reminders()
        return GLib.SOURCE_CONTINUE

    def _check_reminders(self, *_args):
        day = effective_day(
            datetime.now(), self.settings.get_int("reminder-hour")
        )
        repeat_days = self.settings.get_int("repeat-days")
        for entry in self.store.open_entries():
            if is_reminder_due(entry, day, repeat_days):
                self._notify(entry)
                self.store.mark_notified(entry.id, day)

    def _notify(self, entry):
        target = GLib.Variant("x", entry.id)
        notification = Gio.Notification.new(texts.reminder_title(entry))
        notification.set_body(texts.reminder_body(entry))
        notification.set_default_action_and_target("app.show-entry", target)
        notification.add_button_with_target(
            texts.settle_label(entry), "app.settle", target
        )
        notification.add_button_with_target(
            _("Remind Me Tomorrow"), "app.snooze", target
        )
        self.send_notification(f"entry-{entry.id}", notification)

    def _on_store_changed(self, _store):
        # Take back notifications that no longer apply
        open_ids = {entry.id for entry in self.store.open_entries()}
        for entry_id in getattr(self, "_open_ids", set()) - open_ids:
            self.withdraw_notification(f"entry-{entry_id}")
        self._open_ids = open_ids
        self._update_background()
        self._check_reminders()

    def _on_show_entry(self, _action, parameter):
        entry = self.store.get(parameter.unpack())
        window = self.do_activate()
        if entry:
            window.edit(entry)

    def _on_settle(self, _action, parameter):
        self.store.set_settled(parameter.unpack(), date.today())

    def _on_snooze(self, _action, parameter):
        entry_id = parameter.unpack()
        self.store.snooze(entry_id, date.today() + timedelta(days=1))
        self.withdraw_notification(f"entry-{entry_id}")

    # Running in the background

    def _update_background(self):
        """Stay alive without a window only while there is something to
        remind about."""
        wanted = self.settings.get_boolean("background") and any(
            entry.due_on and entry.remind_days is not None
            for entry in self.store.open_entries()
        )
        if wanted and not self._holding:
            self.hold()
        elif self._holding and not wanted:
            self.release()
        self._holding = wanted

        # Register for login once, when the first reminder is created
        if wanted and not self.settings.get_boolean("autostart-requested"):
            self._set_autostart(True)

    def _on_update_installed(self):
        self._update_installed = True
        self._restart_if_idle()

    def _on_window_removed(self, _app, _window):
        GLib.idle_add(self._restart_if_idle)

    def _restart_if_idle(self):
        """Switch to the new version, but not while a window is open. Only
        needed while running in the background: otherwise the app ends when
        its window is closed, and the next start is the new version."""
        if not (self._update_installed and self._holding):
            return GLib.SOURCE_REMOVE
        if any(isinstance(w, Window) for w in self.get_windows()):
            return GLib.SOURCE_REMOVE
        if background.start_latest_version(Path(self._command).name):
            self._update_installed = False
            self.release()
            self._holding = False
            self.quit()
        return GLib.SOURCE_REMOVE

    def _on_background(self, *_args):
        self._update_background()
        if not self.settings.get_boolean("background"):
            self._set_autostart(False)

    def _set_autostart(self, enabled):
        self.settings.set_boolean("autostart-requested", enabled)

        def on_done(success):
            window = self.props.active_window
            if enabled and not success and isinstance(window, Window):
                window.toast(Adw.Toast(
                    title=_("Reminders only arrive while Owed is running")
                ))

        background.set_autostart(
            self.get_application_id(), self._command, enabled, on_done
        )

    # Dialogs

    def _on_preferences(self, *_args):
        PreferencesDialog(self).present(self.do_activate())

    def _on_about(self, *_args):
        Adw.AboutDialog(
            application_name=_("Owed"),
            application_icon=self.get_application_id(),
            version=self._version,
            comments=_("Keep track of what you lend and borrow"),
            license_type=Gtk.License.GPL_3_0,
        ).present(self.do_activate())
