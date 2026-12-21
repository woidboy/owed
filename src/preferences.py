from datetime import time
from gettext import gettext as _

from gi.repository import Adw, Gio, Gtk

REPEAT_DAYS = [0, 1, 7]


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, app):
        super().__init__(title=_("Preferences"))
        settings = app.settings
        group = Adw.PreferencesGroup(title=_("Reminders"))

        background = Adw.SwitchRow(
            title=_("Remind in Background"),
            subtitle=_("Keep running when closed and start at login, so that"
                       " reminders arrive on time"),
        )
        settings.bind("background", background, "active",
                      Gio.SettingsBindFlags.DEFAULT)
        group.add(background)

        hour = Adw.ComboRow(
            title=_("Time of Day"),
            model=Gtk.StringList.new(
                [time(h).strftime("%H:%M") for h in range(24)]
            ),
            selected=settings.get_int("reminder-hour"),
        )
        hour.connect(
            "notify::selected",
            lambda row, _p: settings.set_int("reminder-hour",
                                             row.get_selected()),
        )
        group.add(hour)

        repeat = Adw.ComboRow(
            title=_("Repeat When Overdue"),
            model=Gtk.StringList.new(
                [_("Never"), _("Every Day"), _("Every Week")]
            ),
        )
        if settings.get_int("repeat-days") in REPEAT_DAYS:
            repeat.set_selected(
                REPEAT_DAYS.index(settings.get_int("repeat-days"))
            )
        repeat.connect(
            "notify::selected",
            lambda row, _p: settings.set_int(
                "repeat-days", REPEAT_DAYS[row.get_selected()]),
        )
        group.add(repeat)

        page = Adw.PreferencesPage()
        page.add(group)
        self.add(page)
