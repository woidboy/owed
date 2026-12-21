"""The main window: what others owe me, what I owe, and the history."""

import logging
from collections import defaultdict
from datetime import date
from gettext import gettext as _
from gettext import ngettext

from gi.repository import Adw, Gio, GLib, GObject, Gtk

from . import backup, money
from .entry_dialog import EntryDialog
from .store import BORROWED, LENT, MONEY
from .texts import due_text, format_date, settle_label, what_text

log = logging.getLogger(__name__)


class EntryRow(Adw.ActionRow):
    def __init__(self, entry, window):
        super().__init__(
            use_markup=False,
            title=entry.person,
            title_lines=1,
            subtitle_lines=3,
            activatable=True,
        )
        self.connect("activated", lambda _row: window.edit(entry))
        self.add_prefix(
            Adw.Avatar(size=36, text=entry.person, show_initials=True)
        )

        button = Gtk.Button(
            valign=Gtk.Align.CENTER, css_classes=["circular", "flat"]
        )
        details = [what_text(entry)]
        if entry.settled_on:
            # Translators: %s is a date
            details.append(_("Settled %s") % format_date(entry.settled_on))
            button.set_icon_name("edit-undo-symbolic")
            button.set_tooltip_text(_("Reopen"))
        else:
            if entry.due_on:
                details.append(due_text(entry))
            button.set_icon_name("object-select-symbolic")
            button.set_tooltip_text(settle_label(entry))
        self.set_subtitle("\n".join(details))
        button.connect("clicked", lambda _button: window.toggle(entry))
        self.add_suffix(button)


class EntryList(Adw.Bin):
    """A scrolling list of entries in titled groups, with a placeholder."""

    def __init__(self, window, icon, title, description):
        super().__init__()
        self._window = window
        self._empty = Adw.StatusPage(
            icon_name=icon, title=title, description=description
        )
        self._no_results = Adw.StatusPage(
            icon_name="system-search-symbolic", title=_("No Results Found")
        )

    def show(self, groups, searching):
        """groups: a list of (title, entries); empty ones are left out."""
        groups = [group for group in groups if group[1]]
        if not groups:
            self.set_child(self._no_results if searching else self._empty)
            return

        # Keep the scroll position when the list is rebuilt
        page = Adw.PreferencesPage()
        for title, entries in groups:
            group = Adw.PreferencesGroup(title=GLib.markup_escape_text(title))
            for entry in entries:
                group.add(EntryRow(entry, self._window))
            page.add(group)
        old = self._scroller(self.get_child())
        offset = old.get_vadjustment().get_value() if old else 0
        self.set_child(page)
        if offset:
            GLib.idle_add(self._scroll_to, page, offset)

    def _scroll_to(self, page, offset):
        self._scroller(page).get_vadjustment().set_value(offset)
        return GLib.SOURCE_REMOVE

    def _scroller(self, widget):
        """Find the scrolled window inside a preferences page."""
        if widget is None or isinstance(widget, Gtk.ScrolledWindow):
            return widget
        child = widget.get_first_child()
        while child:
            found = self._scroller(child)
            if found:
                return found
            child = child.get_next_sibling()
        return None


def total_text(entries):
    sums = defaultdict(int)
    for entry in entries:
        if entry.kind == MONEY:
            sums[entry.currency] += entry.amount
    return " · ".join(
        money.format_amount(amount, currency)
        for currency, amount in sorted(sums.items())
    )


def matches(entry, query):
    text = f"{entry.person} {what_text(entry)}".casefold()
    return all(word in text for word in query.casefold().split())


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(
            application=app,
            title=_("Owed"),
            default_width=app.settings.get_int("window-width"),
            default_height=app.settings.get_int("window-height"),
            width_request=320,
            height_request=294,
        )
        self._app = app
        self._store = app.store
        self._toast = None
        # Shipped with the app, so it exists whatever icon theme is in use
        symbolic_icon = f"{app.get_application_id()}-symbolic"
        self._lists = {
            LENT: EntryList(
                self, symbolic_icon, _("Nobody Owes You"),
                _("Add items and money you have lent to someone"),
            ),
            BORROWED: EntryList(
                self, symbolic_icon, _("You Owe Nothing"),
                _("Add items and money you have borrowed"),
            ),
        }
        self._history = EntryList(
            self, "document-open-recent-symbolic", _("No History Yet"),
            _("Entries appear here once they are settled"),
        )

        self._navigation = Adw.NavigationView()
        self._navigation.add(self._build_main_page())
        self._toasts = Adw.ToastOverlay(child=self._navigation)
        self.set_content(self._toasts)

        self._add_action("new", self._on_new)
        self._add_action("search", lambda *_args: self._search.set_search_mode(
            not self._search.get_search_mode()))
        self._add_action("history", self._on_history)
        self._add_action("import", self._on_import)
        self._add_action("export", self._on_export)

        changed_id = self._store.connect("changed", lambda _s: self.refresh())

        def on_close(_window):
            self._store.disconnect(changed_id)
            width, height = self.get_default_size()
            app.settings.set_int("window-width", width)
            app.settings.set_int("window-height", height)
            return False

        self.connect("close-request", on_close)
        self.refresh()

    def _add_action(self, name, callback):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)

    def _build_main_page(self):
        self._stack = Adw.ViewStack()
        self._stack.add_titled_with_icon(
            self._lists[LENT], LENT, _("They Owe Me"), "go-down-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._lists[BORROWED], BORROWED, _("I Owe"), "go-up-symbolic"
        )
        self._stack.connect("notify::visible-child", self._update_total)

        menu = Gio.Menu()
        section = Gio.Menu()
        section.append(_("_History"), "win.history")
        menu.append_section(None, section)
        section = Gio.Menu()
        section.append(_("_Import…"), "win.import")
        section.append(_("_Export…"), "win.export")
        menu.append_section(None, section)
        section = Gio.Menu()
        section.append(_("_Preferences"), "app.preferences")
        section.append(_("_About Owed"), "app.about")
        menu.append_section(None, section)

        self._title = Adw.WindowTitle(title=_("Owed"))
        switcher = Adw.ViewSwitcher(
            stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE
        )
        header = Adw.HeaderBar(title_widget=switcher)
        header.pack_start(
            Gtk.Button(
                icon_name="list-add-symbolic",
                tooltip_text=_("New Entry"),
                action_name="win.new",
            )
        )
        header.pack_end(
            Gtk.MenuButton(
                icon_name="open-menu-symbolic",
                menu_model=menu,
                primary=True,
                tooltip_text=_("Main Menu"),
            )
        )
        search_button = Gtk.ToggleButton(
            icon_name="system-search-symbolic", tooltip_text=_("Search")
        )
        header.pack_end(search_button)

        entry = Gtk.SearchEntry(
            placeholder_text=_("Search people and items"), hexpand=True
        )
        entry.connect("search-changed", lambda _entry: self.refresh())
        self._search_entry = entry
        self._search = Gtk.SearchBar(
            child=Adw.Clamp(child=entry, maximum_size=400),
            key_capture_widget=self,
        )
        self._search.connect_entry(entry)
        search_button.bind_property(
            "active", self._search, "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL,
        )

        self._total = Gtk.Label(
            css_classes=["heading"], wrap=True, justify=Gtk.Justification.CENTER,
            margin_top=9, margin_bottom=9, margin_start=12, margin_end=12,
        )
        bar = Adw.ViewSwitcherBar(stack=self._stack)

        view = Adw.ToolbarView(content=self._stack)
        view.add_top_bar(header)
        view.add_top_bar(self._search)
        view.add_bottom_bar(self._total)
        view.add_bottom_bar(bar)

        # On narrow screens the switcher moves to the bottom
        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 550sp")
        )
        breakpoint.add_setter(header, "title-widget", self._title)
        breakpoint.add_setter(bar, "reveal", True)
        self.add_breakpoint(breakpoint)
        return Adw.NavigationPage(title=_("Owed"), tag="main", child=view)

    # Showing entries

    def refresh(self):
        searching = self._search.get_search_mode()
        query = self._search_entry.get_text() if searching else ""
        today = date.today()
        self._shown = {LENT: [], BORROWED: []}
        for entry in self._store.open_entries():
            if matches(entry, query):
                self._shown[entry.direction].append(entry)
        for direction, entries in self._shown.items():
            self._lists[direction].show(
                [
                    (_("Overdue"),
                     [e for e in entries if e.due_on and e.due_on < today]),
                    (_("Upcoming"),
                     [e for e in entries if e.due_on and e.due_on >= today]),
                    (_("No Date"), [e for e in entries if not e.due_on]),
                ],
                bool(query),
            )
        settled = self._store.settled_entries()
        self._history.show(
            [
                (_("They Owed Me"),
                 [e for e in settled if e.direction == LENT]),
                (_("I Owed"),
                 [e for e in settled if e.direction == BORROWED]),
            ],
            False,
        )
        self._update_total()

    def _update_total(self, *_args):
        if not hasattr(self, "_shown"):
            return
        total = total_text(self._shown[self._stack.get_visible_child_name()])
        # Translators: %s is a sum of money
        self._total.set_label(_("Total: %s") % total if total else "")
        self._total.set_visible(bool(total))

    # Acting on entries

    def _on_new(self, *_args):
        self._open_dialog(None)

    def edit(self, entry):
        self._stack.set_visible_child_name(entry.direction)
        self._open_dialog(entry)

    def _open_dialog(self, entry):
        if self.get_visible_dialog():
            return
        dialog = EntryDialog(
            entry,
            self._store.people(),
            self._stack.get_visible_child_name(),
            self._app.default_currency(),
        )
        dialog.connect("saved", self._on_saved)
        dialog.connect("delete", self._on_delete)
        dialog.present(self)

    def _on_saved(self, _dialog, entry):
        if entry.kind == MONEY:
            self._app.settings.set_string("currency", entry.currency)
        self._store.save(entry)
        self._stack.set_visible_child_name(entry.direction)

    def _on_delete(self, _dialog, entry):
        self._store.delete(entry.id)
        self._undo_toast(
            _("Entry deleted"), lambda: self._store.save(entry)
        )

    def toggle(self, entry):
        """Settle an open entry, or reopen a settled one."""
        day = None if entry.settled_on else date.today()
        self._store.set_settled(entry.id, day)
        self._undo_toast(
            _("Moved to history") if day else _("Entry reopened"),
            lambda: self._store.set_settled(entry.id, entry.settled_on),
        )

    def _undo_toast(self, title, undo):
        toast = Adw.Toast(title=title, button_label=_("_Undo"))
        toast.connect("button-clicked", lambda _toast: undo())
        self.toast(toast)

    def toast(self, toast):
        """Show a message right away, in place of the previous one."""
        if self._toast:
            self._toast.dismiss()
        self._toast = toast
        toast.connect("dismissed", self._on_toast_dismissed)
        self._toasts.add_toast(toast)

    def _on_toast_dismissed(self, toast):
        if self._toast is toast:
            self._toast = None

    # Export and import

    def _file_dialog(self, title):
        json_files = Gtk.FileFilter(name=_("Backup Files"))
        json_files.add_suffix("json")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(json_files)
        return Gtk.FileDialog(title=title, filters=filters)

    def _on_export(self, *_args):
        entries = self._store.all_entries()
        if not entries:
            self.toast(Adw.Toast(title=_("There is nothing to export yet")))
            return
        contents = GLib.Bytes.new(backup.dump(entries))

        def on_chosen(dialog, result):
            file = self._chosen_file(dialog.save_finish, result)
            if file:
                file.replace_contents_bytes_async(
                    contents, None, False, Gio.FileCreateFlags.PRIVATE, None,
                    on_written,
                )

        def on_written(file, result):
            try:
                file.replace_contents_finish(result)
            except GLib.Error as error:
                self._show_file_error(error)
                return
            title = ngettext(
                "%d entry exported", "%d entries exported", len(entries)
            ) % len(entries)
            self.toast(Adw.Toast(title=title))

        dialog = self._file_dialog(_("Export Entries"))
        dialog.set_initial_name(f"owed-{date.today().isoformat()}.json")
        dialog.save(self, None, on_chosen)

    def _on_import(self, *_args):
        def on_chosen(dialog, result):
            file = self._chosen_file(dialog.open_finish, result)
            if file:
                file.load_contents_async(None, on_loaded)

        def on_loaded(file, result):
            try:
                contents = file.load_contents_finish(result)[1]
                entries = backup.load(contents)
            except GLib.Error as error:
                self._show_file_error(error)
            except backup.BackupError as error:
                log.warning("Import: %s", error)
                self.toast(Adw.Toast(
                    title=_("This is not a valid Owed backup")
                ))
            else:
                self._confirm_import(entries)

        self._file_dialog(_("Import Entries")).open(self, None, on_chosen)

    def _chosen_file(self, finish, result):
        try:
            return finish(result)
        except GLib.Error as error:
            if not error.matches(
                Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED
            ):
                self._show_file_error(error)
            return None

    def _show_file_error(self, error):
        self.toast(Adw.Toast(title=error.message, use_markup=False))

    def _confirm_import(self, entries):
        current = self._store.all_entries()
        new = backup.without_duplicates(entries, current)
        if not current and entries:
            self._replace_all(entries, len(entries))
            return
        if not entries:
            self.toast(Adw.Toast(title=_("The backup is empty")))
            return

        alert = Adw.AlertDialog(
            heading=_("Import Entries?"),
            body=_(
                "The backup has %(total)d entries, %(new)d of them new. Add"
                " the new ones to your list, or replace everything you have"
                " with the backup?"
            ) % {"total": len(entries), "new": len(new)},
            default_response="cancel",
            close_response="cancel",
        )
        alert.add_response("cancel", _("_Cancel"))
        alert.add_response("replace", _("_Replace All"))
        alert.add_response("add", _("_Add New"))
        alert.set_response_appearance(
            "replace", Adw.ResponseAppearance.DESTRUCTIVE
        )
        alert.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        alert.set_response_enabled("add", bool(new))

        def on_response(_alert, response):
            # Read again: a notification may have settled an entry meanwhile
            if response == "add":
                now = self._store.all_entries()
                added = backup.without_duplicates(entries, now)
                self._replace_all(now + added, len(added))
            elif response == "replace":
                self._replace_all(entries, len(entries))

        alert.connect("response", on_response)
        alert.present(self)

    def _replace_all(self, entries, count):
        before = self._store.all_entries()
        self._store.replace_all(entries)
        self._undo_toast(
            ngettext("%d entry imported", "%d entries imported", count)
            % count,
            lambda: self._store.replace_all(before),
        )

    def _on_history(self, *_args):
        if self._navigation.get_visible_page().get_tag() == "history":
            return
        view = Adw.ToolbarView(content=self._history)
        view.add_top_bar(Adw.HeaderBar())
        page = Adw.NavigationPage(
            title=_("History"), tag="history", child=view
        )
        # Free the list again so that the page can be opened a second time
        page.connect("hidden", lambda _page: view.set_content(None))
        self._navigation.push(page)
