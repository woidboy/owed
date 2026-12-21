"""The database: one SQLite table in the user's data directory."""

import sqlite3
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from typing import Optional

from gi.repository import GObject

LENT = "lent"  # they owe me
BORROWED = "borrowed"  # I owe them
ITEM = "item"
MONEY = "money"

# Choices for the reminder, in days before the due date; None = never
REMIND_DAYS = [0, 1, 3, 7, None]

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    direction     TEXT NOT NULL CHECK (direction IN ('lent', 'borrowed')),
    kind          TEXT NOT NULL CHECK (kind IN ('item', 'money')),
    person        TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    amount        INTEGER,
    currency      TEXT,
    created_on    TEXT NOT NULL,
    due_on        TEXT,
    remind_days   INTEGER,
    settled_on    TEXT,
    notified_on   TEXT,
    snoozed_until TEXT
);
"""
DATE_FIELDS = {"created_on", "due_on", "settled_on", "notified_on",
               "snoozed_until"}


@dataclass
class Entry:
    direction: str
    kind: str
    person: str
    description: str = ""
    amount: Optional[int] = None  # in minor units, see money.py
    currency: Optional[str] = None
    created_on: Optional[date] = None
    due_on: Optional[date] = None
    remind_days: Optional[int] = None  # days before due_on; None = never
    settled_on: Optional[date] = None
    notified_on: Optional[date] = None
    snoozed_until: Optional[date] = None
    id: Optional[int] = None


COLUMNS = [field.name for field in fields(Entry)]


class Store(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, path):
        super().__init__()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError("The database was made by a newer version")
        if version == 0:
            self._db.executescript(
                f"BEGIN; {SCHEMA} PRAGMA user_version = {SCHEMA_VERSION};"
                " COMMIT;"
            )

    def get(self, entry_id):
        row = self._db.execute(
            "SELECT * FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        return self._to_entry(row) if row else None

    def open_entries(self):
        return self._select(
            "settled_on IS NULL ORDER BY due_on IS NULL, due_on, id DESC"
        )

    def settled_entries(self):
        return self._select(
            "settled_on IS NOT NULL ORDER BY settled_on DESC, id DESC"
        )

    def all_entries(self):
        return self._select("TRUE ORDER BY id")

    def people(self):
        rows = self._db.execute(
            "SELECT person FROM entries GROUP BY person ORDER BY max(id) DESC"
        )
        return [row[0] for row in rows]

    def save(self, entry):
        """Insert the entry, or update it if it has an id in the database.
        Saving an entry that was just deleted brings it back."""
        self._insert(entry)
        self.emit("changed")

    def replace_all(self, entries):
        """Swap the whole content in one step; on an error nothing changes."""
        self._db.execute("BEGIN")
        try:
            self._db.execute("DELETE FROM entries")
            for entry in entries:
                self._insert(entry)
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")
        self.emit("changed")

    def _insert(self, entry):
        if entry.created_on is None:
            entry.created_on = date.today()
        values = [self._to_db(getattr(entry, name)) for name in COLUMNS]
        cursor = self._db.execute(
            f"INSERT OR REPLACE INTO entries ({', '.join(COLUMNS)})"
            f" VALUES ({', '.join('?' * len(COLUMNS))})",
            values,
        )
        entry.id = cursor.lastrowid

    def delete(self, entry_id):
        self._db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        self.emit("changed")

    def set_settled(self, entry_id, day):
        """day: when it was given back, or None to reopen the entry."""
        self._db.execute(
            "UPDATE entries SET settled_on = ?, snoozed_until = NULL"
            " WHERE id = ?",
            (self._to_db(day), entry_id),
        )
        self.emit("changed")

    def snooze(self, entry_id, until):
        self._db.execute(
            "UPDATE entries SET snoozed_until = ? WHERE id = ?",
            (self._to_db(until), entry_id),
        )

    def mark_notified(self, entry_id, day):
        self._db.execute(
            "UPDATE entries SET notified_on = ?, snoozed_until = NULL"
            " WHERE id = ?",
            (self._to_db(day), entry_id),
        )

    def _select(self, clause):
        rows = self._db.execute(f"SELECT * FROM entries WHERE {clause}")
        return [self._to_entry(row) for row in rows]

    @staticmethod
    def _to_db(value):
        return value.isoformat() if isinstance(value, date) else value

    @staticmethod
    def _to_entry(row):
        values = dict(row)
        for name in DATE_FIELDS:
            if values[name]:
                values[name] = date.fromisoformat(values[name])
        return Entry(**values)
