"""Parsing and formatting money. Amounts are stored as integers in the
currency's smallest unit (cents, øre, yen) so that sums are always exact."""

import locale
import re

# Currencies offered in the form. Everything not in NO_DECIMALS has two.
CURRENCIES = [
    "AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "HKD",
    "HUF", "IDR", "ILS", "INR", "ISK", "JPY", "KRW", "MXN", "MYR", "NOK",
    "NZD", "PHP", "PLN", "RON", "SEK", "SGD", "THB", "TRY", "TWD", "UAH",
    "USD", "VND", "ZAR",
]
NO_DECIMALS = {"ISK", "JPY", "KRW", "VND"}
MAX_AMOUNT = 10**15  # far below SQLite's 64-bit limit, even when summed


def decimals(currency):
    return 0 if currency in NO_DECIMALS else 2


def parse_amount(text, currency):
    """Return the amount in minor units, or None if it is not a valid,
    positive amount. Accepts both "1,234.50" and "1.234,50"."""
    text = re.sub(r"[\s'’]", "", text)
    if not re.fullmatch(r"[0-9.,]+", text):
        return None

    places = decimals(currency)
    whole, fraction = text, ""
    # A separator followed by one or two final digits is the decimal one;
    # three digits ("1,000") mean it separates thousands.
    match = re.fullmatch(r"(.*)[.,](\d{1,2})", text)
    if match:
        if places == 0:
            return None
        whole, fraction = match.groups()
        if text[match.end(1)] in whole:
            return None

    if not re.fullmatch(r"\d+|\d{1,3}([.,])\d{3}(\1\d{3})*", whole or "0"):
        return None
    digits = re.sub(r"\D", "", whole) or "0"
    amount = int(digits) * 10**places + int(fraction.ljust(places, "0") or 0)
    return amount if 0 < amount <= MAX_AMOUNT else None


def format_plain(amount, currency, point=None):
    """Format for editing: no currency and no thousands separators."""
    places = decimals(currency)
    whole, fraction = divmod(amount, 10**places)
    if not places:
        return str(whole)
    point = point or locale.localeconv()["decimal_point"] or "."
    return f"{whole}{point}{fraction:0{places}d}"


def format_amount(amount, currency):
    """Format for display, following the user's locale."""
    places = decimals(currency)
    whole, fraction = divmod(amount, 10**places)
    text = locale.format_string("%d", whole, grouping=True)
    if places:
        point = locale.localeconv()["decimal_point"] or "."
        text += f"{point}{fraction:0{places}d}"
    return f"{text}\u00a0{currency}"


def locale_currency():
    code = locale.localeconv()["int_curr_symbol"].strip()
    return code if code in CURRENCIES else "EUR"
