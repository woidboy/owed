"""The form for adding and editing an entry."""

import copy
from datetime import date, timedelta
from gettext import gettext as _

from gi.repository import Adw, GLib, GObject, Gtk, Pango

from . import money
from .store import BORROWED, ITEM, LENT, MONEY, REMIND_DAYS, Entry
from .texts import format_date


class Choice(Gtk.Box):
    """Two linked toggle buttons, exactly one of which is active."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, options, value):
        super().__init__(homogeneous=True, css_classes=["linked"])
        self.value = value
        first = None
        for option, label in options:
            button = Gtk.ToggleButton(
                label=label, group=first, active=option == value
            )
            button.connect("toggled", self._on_toggled, option)
            first = first or button
            self.append(button)

    def _on_toggled(self, button, option):
        if button.get_active():
            self.value = option
            self.emit("changed")


class EntryDialog(Adw.Dialog):
    __gsignals__ = {
        "saved": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "delete": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, entry, people, direction, currency):
        super().__init__(content_width=420, content_height=640)
        self._is_new = entry is None
        self._default_currency = currency
        self._entry = entry or Entry(
            direction=direction, kind=ITEM, person="", currency=currency,
            remind_days=0,
        )
        self.set_title(_("New Entry") if self._is_new else _("Edit Entry"))

        header = Adw.HeaderBar(
            show_start_title_buttons=False, show_end_title_buttons=False
        )
        cancel = Gtk.Button(label=_("_Cancel"), use_underline=True)
        cancel.connect("clicked", lambda _button: self.close())
        header.pack_start(cancel)
        self._save_button = Gtk.Button(
            label=_("_Add") if self._is_new else _("_Save"),
            use_underline=True,
            css_classes=["suggested-action"],
        )
        self._save_button.connect("clicked", self._on_save)
        header.pack_end(self._save_button)

        page = Adw.PreferencesPage()
        page.add(self._build_choices())
        page.add(self._build_details(people))
        page.add(self._build_due())
        if not self._is_new:
            page.add(self._build_delete())

        view = Adw.ToolbarView(content=page)
        view.add_top_bar(header)
        self.set_child(view)

        self._update()
        self._original = self._form_state()
        self.connect("close-attempt", self._on_close_attempt)
        if self._is_new:
            self.set_focus(self._person)

    # Building the form

    def _build_choices(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._direction = Choice(
            [(LENT, _("They Owe Me")), (BORROWED, _("I Owe Them"))],
            self._entry.direction,
        )
        self._kind = Choice(
            [(ITEM, _("Item")), (MONEY, _("Money"))], self._entry.kind
        )
        for choice in (self._direction, self._kind):
            choice.connect("changed", self._update)
            box.append(choice)
        group = Adw.PreferencesGroup()
        group.add(box)
        return group

    def _build_details(self, people):
        group = Adw.PreferencesGroup()

        self._person = Adw.EntryRow(
            title=_("Person"),
            text=self._entry.person,
            input_purpose=Gtk.InputPurpose.NAME,
        )
        self._person.connect("changed", self._update)
        self._person.connect("entry-activated", self._on_save)
        if people:
            self._person.add_suffix(self._build_people_button(people))
        group.add(self._person)

        self._amount = Adw.EntryRow(
            title=_("Amount"), input_purpose=Gtk.InputPurpose.NUMBER
        )
        if self._entry.amount:
            self._amount.set_text(
                money.format_plain(self._entry.amount, self._entry.currency)
            )
        self._amount.connect("changed", self._update)
        self._amount.connect("entry-activated", self._on_save)
        # Items have no currency; offer the usual one if it becomes money
        currency = self._entry.currency or self._default_currency
        self._currency = Gtk.DropDown(
            model=Gtk.StringList.new(money.CURRENCIES),
            selected=money.CURRENCIES.index(currency),
            enable_search=True,
            expression=Gtk.PropertyExpression.new(
                Gtk.StringObject, None, "string"
            ),
            valign=Gtk.Align.CENTER,
            tooltip_text=_("Currency"),
            css_classes=["flat"],
        )
        self._currency.connect("notify::selected", self._update)
        self._amount.add_suffix(self._currency)
        group.add(self._amount)

        self._description = Adw.EntryRow(text=self._entry.description)
        self._description.connect("changed", self._update)
        self._description.connect("entry-activated", self._on_save)
        group.add(self._description)
        return group

    def _build_people_button(self, people):
        button = Gtk.MenuButton(
            icon_name="view-list-symbolic",
            valign=Gtk.Align.CENTER,
            tooltip_text=_("Choose a Person"),
            css_classes=["flat"],
        )
        names = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.NONE, css_classes=["menu"]
        )
        for name in people:
            label = Gtk.Label(
                label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24,
                margin_top=9, margin_bottom=9, margin_start=6, margin_end=6,
            )
            names.append(label)

        def on_chosen(_list, row):
            self._person.set_text(people[row.get_index()])
            button.popdown()

        names.connect("row-activated", on_chosen)
        button.set_popover(
            Gtk.Popover(
                child=Gtk.ScrolledWindow(
                    child=names,
                    hscrollbar_policy=Gtk.PolicyType.NEVER,
                    propagate_natural_height=True,
                    propagate_natural_width=True,
                    max_content_height=280,
                )
            )
        )
        return button

    def _build_due(self):
        group = Adw.PreferencesGroup()
        due_on = self._entry.due_on
        self._due = Adw.ExpanderRow(
            show_enable_switch=True, enable_expansion=due_on is not None
        )
        self._due.connect("notify::enable-expansion", self._update)

        day = due_on or date.today() + timedelta(days=7)
        self._calendar = Gtk.Calendar(
            margin_top=6, margin_bottom=6, margin_start=6, margin_end=6
        )
        self._calendar.select_day(
            GLib.DateTime.new_local(day.year, day.month, day.day, 12, 0, 0)
        )
        for name in ("day-selected", "notify::day", "notify::month",
                     "notify::year"):
            self._calendar.connect(name, self._update)
        self._due.add_row(
            Gtk.ListBoxRow(child=self._calendar, activatable=False)
        )
        group.add(self._due)

        self._remind = Adw.ComboRow(
            title=_("Remind Me"),
            model=Gtk.StringList.new([
                _("On the Day"), _("1 Day Before"), _("3 Days Before"),
                _("1 Week Before"), _("Never"),
            ]),
            selected=REMIND_DAYS.index(self._entry.remind_days),
        )
        self._remind.connect("notify::selected", self._update)
        group.add(self._remind)
        return group

    def _build_delete(self):
        button = Gtk.Button(
            label=_("_Delete Entry"),
            use_underline=True,
            halign=Gtk.Align.CENTER,
            css_classes=["destructive-action", "pill"],
        )

        def on_clicked(_button):
            self.emit("delete", self._entry)
            self.force_close()

        button.connect("clicked", on_clicked)
        group = Adw.PreferencesGroup()
        group.add(button)
        return group

    # Reading the form

    def _selected_day(self):
        day = self._calendar.get_date()
        return date(day.get_year(), day.get_month(), day.get_day_of_month())

    def _form_state(self):
        has_due = self._due.get_enable_expansion()
        return (
            self._direction.value,
            self._kind.value,
            self._person.get_text(),
            self._description.get_text(),
            self._amount.get_text(),
            self._currency.get_selected(),
            self._selected_day() if has_due else None,
            self._remind.get_selected() if has_due else None,
        )

    def _parsed_amount(self):
        currency = money.CURRENCIES[self._currency.get_selected()]
        return money.parse_amount(self._amount.get_text(), currency)

    def _is_valid(self):
        if not self._person.get_text().strip():
            return False
        if self._kind.value == MONEY:
            return self._parsed_amount() is not None
        return bool(self._description.get_text().strip())

    def _update(self, *_args):
        """Adapt the form to what has been entered."""
        if not hasattr(self, "_remind"):
            return  # still being built
        is_money = self._kind.value == MONEY
        self._amount.set_visible(is_money)
        self._description.set_title(
            _("What For (Optional)") if is_money else _("Item")
        )
        wrong = (
            is_money
            and self._amount.get_text() != ""
            and self._parsed_amount() is None
        )
        if wrong:
            self._amount.add_css_class("error")
        else:
            self._amount.remove_css_class("error")

        has_due = self._due.get_enable_expansion()
        self._due.set_title(_("Pay Back By") if is_money else _("Return By"))
        self._due.set_subtitle(
            format_date(self._selected_day()) if has_due else _("No date")
        )
        self._remind.set_visible(has_due)

        self._save_button.set_sensitive(self._is_valid())
        if hasattr(self, "_original"):
            # Ask before a swipe or tap outside throws away the input
            self.set_can_close(self._form_state() == self._original)

    def _on_save(self, *_args):
        if not self._is_valid():
            return
        entry = copy.copy(self._entry)
        entry.direction = self._direction.value
        entry.kind = self._kind.value
        entry.person = self._person.get_text().strip()
        entry.description = self._description.get_text().strip()
        if entry.kind == MONEY:
            entry.amount = self._parsed_amount()
            entry.currency = money.CURRENCIES[self._currency.get_selected()]
        else:
            entry.amount = entry.currency = None
        if self._due.get_enable_expansion():
            entry.due_on = self._selected_day()
            entry.remind_days = REMIND_DAYS[self._remind.get_selected()]
        else:
            entry.due_on = entry.remind_days = None

        old = self._entry
        if (entry.due_on, entry.remind_days) != (old.due_on, old.remind_days):
            entry.notified_on = entry.snoozed_until = None
        self.emit("saved", entry)
        self.force_close()

    def _on_close_attempt(self, _dialog):
        alert = Adw.AlertDialog(
            heading=_("Discard Changes?"),
            body=_("What you have entered will be lost."),
            default_response="cancel",
            close_response="cancel",
        )
        alert.add_response("cancel", _("_Keep Editing"))
        alert.add_response("discard", _("_Discard"))
        alert.set_response_appearance(
            "discard", Adw.ResponseAppearance.DESTRUCTIVE
        )
        alert.connect("response::discard", lambda *_args: self.force_close())
        alert.present(self)
