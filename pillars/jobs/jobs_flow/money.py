"""Job budget currency helpers.

Budgets are always *shown* in the currency the client posted (₹750 stays ₹750).
For *judging* size (low rate, small budget, budget bands) we convert to an
approximate US dollar value, so ₹750/hour is not mistaken for $750/hour.

The rates below are rough and only decide "small / healthy / large". They are
not used for invoicing. Update them if a currency moves a lot.
"""

from __future__ import annotations

from typing import Any

# Approximate value of 1 unit of the currency in USD.
USD_PER_UNIT: dict[str, float] = {
    "USD": 1.0,
    "INR": 0.0115,
    "EUR": 1.08,
    "GBP": 1.27,
    "AUD": 0.66,
    "CAD": 0.73,
    "NZD": 0.60,
    "SGD": 0.75,
    "HKD": 0.128,
    "AED": 0.272,
    "JPY": 0.0067,
    "CHF": 1.12,
    "SEK": 0.095,
    "PKR": 0.0036,
    "PHP": 0.0175,
    "BDT": 0.0083,
    "NGN": 0.00065,
    "ZAR": 0.055,
    "BRL": 0.18,
    "MXN": 0.055,
}

SYMBOLS: dict[str, str] = {
    "USD": "$", "INR": "₹", "EUR": "€", "GBP": "£", "AUD": "A$", "CAD": "C$", "NZD": "NZ$",
    "SGD": "S$", "HKD": "HK$", "JPY": "¥",
}

_ALIASES: dict[str, str] = {
    "$": "USD", "US$": "USD", "RS": "INR", "RS.": "INR", "₹": "INR", "€": "EUR", "£": "GBP", "¥": "JPY",
}


def normalise_currency(code: Any) -> str:
    """Upper-case ISO code; blank or unknown-looking values default to USD."""
    text = str(code or "").strip()
    if not text:
        return "USD"
    return _ALIASES.get(text.upper(), _ALIASES.get(text, text.upper()))


def job_currency(job: dict[str, Any]) -> str:
    """Currency of a job dict (feeds use `currency`, email alerts use `budget_currency`)."""
    return normalise_currency(job.get("currency") or job.get("budget_currency"))


def is_known(currency: str) -> bool:
    return normalise_currency(currency) in USD_PER_UNIT


def to_usd(amount: Any, currency: str) -> float | None:
    """Approximate USD value, or None if the amount is missing or the currency unknown."""
    if amount is None or amount == "":
        return None
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    rate = USD_PER_UNIT.get(normalise_currency(currency))
    return None if rate is None else value * rate


def fmt_money(amount: Any, currency: str) -> str:
    """'₹750', '$1,500', '1,200 SGD' style text in the job's own currency."""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return ""
    cur = normalise_currency(currency)
    num = f"{value:,.0f}" if value >= 100 or value == int(value) else f"{value:,.2f}"
    if cur == "INR" and value >= 100:
        num = _indian_grouping(round(value))
    sym = SYMBOLS.get(cur)
    return f"{sym}{num}" if sym else f"{num} {cur}"


def fmt_with_usd(amount: Any, currency: str) -> str:
    """Own-currency text, plus 'about $X' when it is not already dollars."""
    own = fmt_money(amount, currency)
    cur = normalise_currency(currency)
    if cur == "USD":
        return own
    usd = to_usd(amount, cur)
    if usd is None:
        return f"{own} (not converted)"
    return f"{own} (about {fmt_money(round(usd), 'USD')})"


def _indian_grouping(value: int) -> str:
    """12345678 -> '1,23,45,678' (lakh / crore style)."""
    text = str(abs(value))
    head, tail = text[:-3], text[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    out = ",".join([*parts, tail]) if parts else tail
    return f"-{out}" if value < 0 else out
