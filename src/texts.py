"""Wording shared by the lists and the notifications."""

from datetime import date
from gettext import gettext as _
from gettext import ngettext

from . import money
from .store import ITEM, LENT, MONEY


def format_date(day):
    # Translators: a date such as "19 Dec 2026", see the strftime manual
    return day.strftime(_("%-d %b %Y"))


def due_text(entry, today=None):
    days = (entry.due_on - (today or date.today())).days
    if days == 0:
        return _("Due today")
    if days == 1:
        return _("Due tomorrow")
    if days < 0:
        return ngettext(
            "%d day overdue", "%d days overdue", -days
        ) % -days
    if days <= 14:
        return ngettext("Due in %d day", "Due in %d days", days) % days
    return _("Due %s") % format_date(entry.due_on)


def what_text(entry):
    """The item, or the amount together with what it was for."""
    if entry.kind == ITEM:
        return entry.description
    amount = money.format_amount(entry.amount, entry.currency)
    if entry.description:
        return f"{amount} ({entry.description})"
    return amount


def reminder_title(entry):
    if entry.direction == LENT:
        # Translators: notification title, %s is a person
        return _("%s owes you") % entry.person
    return _("You owe %s") % entry.person


def reminder_body(entry, today=None):
    return f"{what_text(entry)}\n{due_text(entry, today)}"


def settle_label(entry):
    return _("Paid Back") if entry.kind == MONEY else _("Returned")
