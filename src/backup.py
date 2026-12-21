"""Reading and writing backup files (JSON)."""

import json
from collections import Counter
from dataclasses import replace
from datetime import date

from . import money
from .store import BORROWED, DATE_FIELDS, ITEM, LENT, MONEY, REMIND_DAYS, Entry

FORMAT = "owed-backup"
VERSION = 1


class BackupError(Exception):
    """The file is not a backup that this version can read."""


def dump(entries):
    data = {
        "format": FORMAT,
        "version": VERSION,
        "exported_on": date.today().isoformat(),
        "entries": [_to_json(entry) for entry in entries],
    }
    return json.dumps(data, ensure_ascii=False, indent=2).encode() + b"\n"


def load(contents):
    """Return the entries in the file. Every entry is checked first, so a
    damaged file is refused as a whole instead of being half imported."""
    try:
        data = json.loads(contents)
        if data["format"] != FORMAT or data["version"] != VERSION:
            raise BackupError("unknown format or version")
        return [_from_json(values) for values in data["entries"]]
    except (ValueError, KeyError, TypeError, AttributeError,
            RecursionError) as error:
        raise BackupError(str(error)) from error


def without_duplicates(entries, existing):
    """Leave out entries that already exist."""
    known = Counter(_identity(entry) for entry in existing)
    result = []
    for entry in entries:
        key = _identity(entry)
        if known[key]:
            known[key] -= 1
        else:
            result.append(entry)
    return result


def _identity(entry):
    """What the user entered, without bookkeeping that changes by itself."""
    same = replace(entry, id=None, notified_on=None, snoozed_until=None)
    return tuple(vars(same).values())


def _to_json(entry):
    values = {}
    for name, value in vars(entry).items():
        if name == "id" or value is None:
            continue
        if name in DATE_FIELDS:
            value = value.isoformat()
        elif name == "amount":
            value = money.format_plain(value, entry.currency, point=".")
        values[name] = value
    return values


def _from_json(values):
    def text(name, required=True):
        value = values.get(name, "")
        if not isinstance(value, str) or (required and not value.strip()):
            raise ValueError(f"invalid {name}")
        return value.strip()

    def choice(name, allowed):
        value = values.get(name)
        if value not in allowed or isinstance(value, (bool, float)):
            raise ValueError(f"invalid {name}")
        return value

    dates = {
        name: date.fromisoformat(values[name])
        for name in DATE_FIELDS if values.get(name) is not None
    }
    if "created_on" not in dates:
        raise ValueError("created_on is missing")

    kind = choice("kind", (ITEM, MONEY))
    entry = Entry(
        direction=choice("direction", (LENT, BORROWED)),
        kind=kind,
        person=text("person"),
        description=text("description", required=kind == ITEM),
        **dates,
    )
    if kind == MONEY:
        entry.currency = choice("currency", money.CURRENCIES)
        entry.amount = money.parse_amount(text("amount"), entry.currency)
        if entry.amount is None:
            raise ValueError("invalid amount")
    if entry.due_on:
        entry.remind_days = choice("remind_days", REMIND_DAYS)
    return entry
