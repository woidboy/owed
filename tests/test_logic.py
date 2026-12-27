import json
import locale
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

# Import the modules in src/ as the package "owed", as when installed
package = types.ModuleType("owed")
package.__path__ = [str(Path(__file__).parent.parent / "src")]
sys.modules["owed"] = package

from owed import backup, money, texts  # noqa: E402
from owed.reminders import effective_day, is_reminder_due  # noqa: E402
from owed.store import BORROWED, ITEM, LENT, MONEY, Entry, Store  # noqa: E402

DUE = date(2026, 12, 24)


def entry(**kwargs):
    values = dict(direction=LENT, kind=ITEM, person="Ada",
                  description="Drill", due_on=DUE, remind_days=0)
    return Entry(**{**values, **kwargs})


class Money(unittest.TestCase):
    def test_parse(self):
        for text, currency, expected in [
            ("25", "EUR", 2500), ("25,5", "EUR", 2550), ("0.05", "EUR", 5),
            (".50", "EUR", 50), ("1,000", "EUR", 100000),
            ("1,234.50", "USD", 123450), ("1.234,50", "EUR", 123450),
            ("1 234,50", "NOK", 123450), ("1'234.50", "CHF", 123450),
            ("1.234.567", "EUR", 123456700), ("1,500", "JPY", 1500),
            ("0", "EUR", None), ("", "EUR", None), ("-5", "EUR", None),
            ("1.5", "JPY", None), ("1.2.3", "EUR", None),
            ("12,34,56", "EUR", None), ("5.", "EUR", None),
            ("abc", "EUR", None), ("9" * 30, "EUR", None), ("٥", "EUR", None),
        ]:
            with self.subTest(text=text, currency=currency):
                self.assertEqual(money.parse_amount(text, currency), expected)

    def test_format_round_trip(self):
        for amount in (1, 99, 100, 123456789):
            for currency in ("EUR", "JPY"):
                text = money.format_plain(amount, currency)
                self.assertEqual(money.parse_amount(text, currency), amount)
        self.assertEqual(money.format_amount(5, "EUR"), "0.05\u00a0EUR")


class Reminders(unittest.TestCase):
    def days(self, item, repeat, start, count):
        """Simulate one check per day; return the days that notify."""
        result = []
        for offset in range(count):
            day = start + timedelta(days=offset)
            if is_reminder_due(item, day, repeat):
                result.append((day - DUE).days)
                item.notified_on, item.snoozed_until = day, None
        return result

    def test_on_the_day_then_weekly(self):
        start = DUE - timedelta(days=10)
        self.assertEqual(self.days(entry(), 7, start, 30), [0, 7, 14])

    def test_early_reminder_also_fires_on_the_day(self):
        start = DUE - timedelta(days=10)
        self.assertEqual(
            self.days(entry(remind_days=3), 0, start, 30), [-3, 0])

    def test_never(self):
        for item in (entry(remind_days=None), entry(due_on=None),
                     entry(settled_on=DUE)):
            self.assertEqual(self.days(item, 1, DUE, 5), [])

    def test_missed_while_off(self):
        late = DUE + timedelta(days=3)
        self.assertEqual(self.days(entry(), 0, late, 5), [3])

    def test_snooze(self):
        item = entry(notified_on=DUE, snoozed_until=DUE + timedelta(days=1))
        self.assertEqual(self.days(item, 0, DUE, 5), [1])

    def test_effective_day(self):
        self.assertEqual(effective_day(datetime(2026, 12, 24, 8, 59), 9),
                         date(2026, 12, 23))
        self.assertEqual(effective_day(datetime(2026, 12, 24, 9, 0), 9), DUE)


class Database(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def test_save_update_and_delete_undo(self):
        item = entry(kind=MONEY, amount=2500, currency="EUR")
        self.store.save(item)
        self.assertEqual(self.store.get(item.id), item)
        item.person = "Grace"
        self.store.save(item)
        self.assertEqual(self.store.open_entries(), [item])
        self.store.delete(item.id)
        self.assertEqual(self.store.open_entries(), [])
        self.store.save(item)
        self.assertEqual(self.store.open_entries(), [item])

    def test_settle_and_reopen(self):
        item = entry(direction=BORROWED)
        self.store.save(item)
        self.store.set_settled(item.id, DUE)
        self.assertEqual(self.store.open_entries(), [])
        self.assertEqual(self.store.settled_entries()[0].settled_on, DUE)
        self.store.set_settled(item.id, None)
        self.assertEqual(self.store.open_entries(), [item])

    def test_order(self):
        for days in (None, 5, 1):
            due = DUE + timedelta(days=days) if days else None
            self.store.save(entry(person=str(days), due_on=due))
        self.assertEqual([e.person for e in self.store.open_entries()],
                         ["1", "5", "None"])


class Backup(unittest.TestCase):
    ENTRIES = [
        entry(remind_days=3, notified_on=DUE, snoozed_until=DUE,
              created_on=DUE, person="Åse \"<b>\""),
        entry(remind_days=None, created_on=DUE, settled_on=DUE),
        entry(kind=MONEY, amount=123405, currency="NOK", created_on=DUE,
              description="", due_on=None, remind_days=None),
        entry(kind=MONEY, amount=1500, currency="JPY", created_on=DUE,
              direction=BORROWED),
    ]

    def test_round_trip(self):
        self.assertEqual(backup.load(backup.dump(self.ENTRIES)), self.ENTRIES)
        self.assertEqual(backup.load(backup.dump([])), [])

    def test_refuses_bad_files(self):
        good = json.loads(backup.dump(self.ENTRIES[2:3]))
        bad = [b"", b"\xff\xfe", b"[]", b"null", b"{}", b"[" * 100000,
               json.dumps({**good, "version": 2}),
               json.dumps({**good, "entries": 5}),
               json.dumps({**good, "entries": [None]})]
        for name, value in [
            ("amount", "-5"), ("amount", 5), ("amount", None),
            ("currency", "XXX"), ("currency", []), ("person", " "),
            ("person", 1), ("kind", "pet"), ("direction", None),
            ("created_on", "yesterday"), ("created_on", None),
            ("due_on", 20261224),
        ]:
            values = {**good["entries"][0], name: value}
            bad.append(json.dumps({**good, "entries": [values]}))
        dated = {**good["entries"][0], "due_on": "2026-12-24"}
        for days in (2, True, "1", 1.0):
            values = {**dated, "remind_days": days}
            bad.append(json.dumps({**good, "entries": [values]}))
        for contents in bad:
            with self.subTest(contents=contents[:200]):
                with self.assertRaises(backup.BackupError):
                    backup.load(contents)

    def test_import_into_store(self):
        store = Store(":memory:")
        store.replace_all(backup.load(backup.dump(self.ENTRIES)))
        stored = store.all_entries()
        self.assertEqual(len(stored), 4)
        again = backup.load(backup.dump(self.ENTRIES + self.ENTRIES[:1]))
        # One entry occurs twice in the file but only once in the store
        self.assertEqual(len(backup.without_duplicates(again, stored)), 1)
        with self.assertRaises(Exception):
            store.replace_all([entry(), entry(kind="pet")])
        self.assertEqual(store.all_entries(), stored)


class Form(unittest.TestCase):
    """Opening the form for every kind of entry (needs a display)."""

    def test_open_for_edit(self):
        try:
            import gi
            gi.require_version("Gtk", "4.0")
            gi.require_version("Adw", "1")
            from gi.repository import Gdk, Gtk
            if not Gtk.init_check() or Gdk.Display.get_default() is None:
                raise ImportError
        except (ImportError, ValueError):
            self.skipTest("no display")
        # Importing libadwaita starts it, which needs the display
        from gi.repository import Adw  # noqa: F401
        from owed.entry_dialog import EntryDialog
        for kind in (ITEM, MONEY):
            for direction in (LENT, BORROWED):
                for due in (None, DUE):
                    item = entry(kind=kind, direction=direction, due_on=due,
                                 remind_days=0 if due else None, id=1)
                    if kind == MONEY:
                        item.amount, item.currency = 500, "NOK"
                    with self.subTest(kind=kind, direction=direction, due=due):
                        EntryDialog(item, ["Ada"], direction, "EUR")


class Texts(unittest.TestCase):
    def test_due(self):
        for offset, expected in [
            (0, "Due today"), (-1, "Due tomorrow"), (1, "1 day overdue"),
            (3, "3 days overdue"), (-5, "Due in 5 days"),
            (-20, "Due 24 Dec 2026"),
        ]:
            today = DUE + timedelta(days=offset)
            self.assertEqual(texts.due_text(entry(), today), expected)


if __name__ == "__main__":
    locale.setlocale(locale.LC_ALL, "C")
    unittest.main()
