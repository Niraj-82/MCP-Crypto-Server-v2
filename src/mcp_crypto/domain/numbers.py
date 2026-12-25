"""A09. Keep exact ratios until the final display boundary."""

import re
from fractions import Fraction


def quantity(raw: object) -> Fraction:
    if (
        not isinstance(raw, str)
        or len(raw) > 57
        or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,18})?", raw)
    ):
        raise ValueError("invalid_decimal")
    digits = raw.replace(".", "").lstrip("0")
    if len(digits) > 38:
        raise ValueError("precision")
    return Fraction(raw)


def price(raw: object) -> Fraction:
    result = quantity(raw)
    if result <= 0:
        raise ValueError("nonpositive_price")
    return result


def midpoint(bid: Fraction, ask: Fraction) -> Fraction:
    if bid <= 0 or bid > ask:
        raise ValueError("invalid_sides")
    return (bid + ask) / 2


def range_bps(low: Fraction, high: Fraction) -> Fraction:
    return 10000 * (high - low) / midpoint(low, high)


def display(value: Fraction) -> str:
    cents = round(value * 100)
    whole, part = divmod(abs(cents), 100)
    sign = "-" if cents < 0 else ""
    return f"{sign}{whole}.{part:02d}"
