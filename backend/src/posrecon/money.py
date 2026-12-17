"""Money helpers. Money is INTEGER PAISE (BIGINT in the DB); never float, never Decimal (ADR-004).

Rupees exist only as a display format. Parsing and formatting here use string/integer arithmetic
only, so no floating-point value ever represents money.
"""

from __future__ import annotations

PAISE_PER_RUPEE = 100


def require_paise(value: int) -> int:
    """Return ``value`` if it is a genuine int (not bool/float); raise TypeError otherwise."""
    if type(value) is not int:
        raise TypeError(f"money must be int paise, got {type(value).__name__}")
    return value


def parse_rupees_to_paise(text: str) -> int:
    """Parse a decimal rupee string such as ``"4523.50"`` to paise, exactly (no float)."""
    s = text.strip()
    sign = -1 if s.startswith("-") else 1
    s = s.lstrip("+-")
    whole, _, frac = s.partition(".")
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > 2:
        raise ValueError(f"not a valid rupee amount: {text!r}")
    return sign * (int(whole) * PAISE_PER_RUPEE + int((frac + "00")[:2]))


def _indian_group(digits: str) -> str:
    """Group digits Indian style: last three, then pairs (4,52,300)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs: list[str] = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    if head:
        pairs.insert(0, head)
    return ",".join([*pairs, tail])


def format_rupees(paise: int) -> str:
    """Pre-formatted display string for API responses, e.g. ``"₹4,52,300.00"``."""
    require_paise(paise)
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(paise), PAISE_PER_RUPEE)
    return f"{sign}₹{_indian_group(str(whole))}.{frac:02d}"
