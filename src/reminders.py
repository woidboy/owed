"""Decides when a reminder is due. Plain date logic without any GTK, so it
can be tested on its own."""

from datetime import timedelta


def effective_day(now, hour):
    """The latest day whose reminder time has already passed. Before that
    time it is still "yesterday", which also catches up on reminders missed
    while the phone was off."""
    today = now.date()
    return today if now.hour >= hour else today - timedelta(days=1)


def is_reminder_due(entry, day, repeat_days):
    """day: the result of effective_day().
    repeat_days: how often to repeat once overdue, 0 for never."""
    if entry.settled_on or not entry.due_on or entry.remind_days is None:
        return False
    if entry.snoozed_until:
        return day >= entry.snoozed_until

    if day < entry.due_on - timedelta(days=entry.remind_days):
        return False
    last = entry.notified_on
    if last is None:
        return True
    if last < entry.due_on <= day:
        return True  # an early reminder was sent; now it is the day itself
    return (
        repeat_days > 0
        and day > entry.due_on
        and (day - last).days >= repeat_days
    )
