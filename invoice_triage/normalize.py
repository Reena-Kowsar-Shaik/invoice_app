from __future__ import annotations

from datetime import date
import re

CORP_SUFFIXES = {
    "ltd",
    "limited",
    "plc",
    "llc",
    "llp",
    "inc",
    "co",
    "corp",
    "corporation",
    "services",
    "group",
}

CURRENCY_SYMBOLS = {
    "GBP": "£",
    "USD": "$",
    "EUR": "€",
}


def normalize_vendor(name: str) -> str:
    """Normalize supplier name for resilient duplicate matching across punctuation/suffixes."""
    cleaned = name.lower().replace("&", " and ")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    tokens = [t for t in cleaned.split() if t and t not in CORP_SUFFIXES]
    return " ".join(tokens)


def normalize_invoice_number(invoice_number: str) -> str:
    """Strip spaces, hyphens, and slashes so 'INV 2026/0418' matches 'INV-2026-0418'."""
    return re.sub(r"[^A-Z0-9]", "", invoice_number.upper().strip())


def round_money(value: float) -> float:
    """Round monetary figure to 2 decimal places."""
    return round(float(value) + 1e-9, 2)


def format_money(amount: float, currency: str = "GBP") -> str:
    """Format monetary value cleanly for UI messages and tables."""
    code = (currency or "GBP").upper()
    sym = CURRENCY_SYMBOLS.get(code, f"{code} ")
    if amount < 0:
        return f"-{sym}{abs(amount):,.2f}"
    return f"{sym}{amount:,.2f}"


def is_ambiguous_slash_date(raw: str) -> bool:
    """Return True when DD/MM/YYYY vs MM/DD/YYYY cannot be disambiguated from the string alone."""
    if not raw:
        return False
    m = re.match(r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s*$", raw)
    if not m:
        return False
    first, second = int(m.group(1)), int(m.group(2))
    return 1 <= first <= 12 and 1 <= second <= 12 and first != second


def days_between_iso(earlier_iso: str, later_iso: str) -> int | None:
    """Return whole-day difference (later - earlier), or None if either date isn't valid ISO."""
    try:
        d1 = date.fromisoformat(earlier_iso.strip()[:10])
        d2 = date.fromisoformat(later_iso.strip()[:10])
        return (d2 - d1).days
    except ValueError:
        return None
