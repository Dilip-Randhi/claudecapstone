"""Simulation of one till business day (plan sections 8.3, 8.4).

All money is integer paise. Floats appear only transiently when sampling.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from generator.catalogue import sku_code
from generator.rng import poisson, rand_below, scoped_rng, weighted_index

MEAN_TXNS = 120.0
WEEKEND_FACTOR = 1.3
FESTIVAL_FACTOR = 1.8
LINES_CUM = (30, 55, 73, 85, 94, 100)  # 1..6 lines
QTY_CUM = (70, 90, 97, 99, 100)  # qty 1..5
TENDERS = ("UPI", "CARD", "CASH")
TENDER_CUM = (55, 85, 100)
OPEN_SEC = 9 * 3600
CLOSE_SEC = 22 * 3600 + 1800
DAY_SEC = 86400
TZ_SUFFIX = "+05:30"


@dataclass(frozen=True)
class Line:
    """One sale/return line."""

    line_no: int
    sku: str
    qty: int
    unit_price: int
    discount: int
    amount: int


@dataclass(frozen=True)
class Txn:
    """One transaction with its lines and tenders."""

    txn_no: int
    ts: str
    txn_type: str
    lines: tuple[Line, ...]
    tenders: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class TillDay:
    """All generated content of one till on one business date."""

    store_id: str
    till_id: str
    business_date: date
    generated_at: str
    txns: tuple[Txn, ...]


@dataclass(frozen=True)
class Totals:
    """Trailer / ground-truth totals of a till-day (plan section 8.1 Z record)."""

    record_count: int
    txn_count: int
    line_count: int
    sales: int
    returns: int
    discount: int
    net: int
    cash: int
    card: int
    upi: int


def _stamp(day: date, sec: int) -> str:
    """ISO-8601 timestamp (+05:30) for ``sec`` seconds after midnight of ``day`` (may exceed 24h)."""
    if sec >= DAY_SEC:
        day += timedelta(days=1)
        sec -= DAY_SEC
    return f"{day.isoformat()}T{sec // 3600:02d}:{sec // 60 % 60:02d}:{sec % 60:02d}{TZ_SUFFIX}"


def txn_rate(day: date, festival: bool) -> float:
    """Poisson mean for a till-day: 120, +30% weekends, +80% festival days."""
    lam = MEAN_TXNS
    if day.weekday() >= 5:
        lam *= WEEKEND_FACTOR
    if festival:
        lam *= FESTIVAL_FACTOR
    return lam


def simulate_till_day(
    seed: int, store_id: str, till_id: str, day: date, festival: bool, prices: list[int]
) -> TillDay:
    """Generate one till-day deterministically from ``seed``."""
    rng = scoped_rng(seed, f"till|{store_id}|{till_id}|{day.isoformat()}")
    n = poisson(rng, txn_rate(day, festival))
    secs: list[int] = []
    for _ in range(n):
        if rng.random() < 0.02:
            secs.append(DAY_SEC + rand_below(rng, 3600))
        else:
            secs.append(OPEN_SEC + rand_below(rng, CLOSE_SEC - OPEN_SEC))
    secs.sort()
    n_sku = len(prices)
    txns: list[Txn] = []
    for no, sec in enumerate(secs, start=1):
        is_return = rng.random() < 0.03
        sign = -1 if is_return else 1
        n_lines = weighted_index(rng, LINES_CUM) + 1
        lines: list[Line] = []
        total = 0
        for ln in range(1, n_lines + 1):
            sidx = rand_below(rng, n_sku)
            qty = weighted_index(rng, QTY_CUM) + 1
            price = prices[sidx]
            gross = qty * price
            discount = 0
            if rng.random() < 0.12:
                discount = gross * (5 + rand_below(rng, 26)) // 100
            amount = sign * (gross - discount)
            total += amount
            lines.append(Line(ln, sku_code(sidx), qty, price, discount, amount))
        if is_return:
            tenders: tuple[tuple[str, int], ...] = (("CASH", total),)
        else:
            first = weighted_index(rng, TENDER_CUM)
            if rng.random() < 0.05:
                others = [i for i in range(3) if i != first]
                second = others[rand_below(rng, 2)]
                part = total * (10 + rand_below(rng, 81)) // 100
                tenders = ((TENDERS[first], part), (TENDERS[second], total - part))
            else:
                tenders = ((TENDERS[first], total),)
        txns.append(
            Txn(no, _stamp(day, sec), "RETURN" if is_return else "SALE", tuple(lines), tenders)
        )
    sent = 23 * 3600 + 1800 + rand_below(rng, 2 * 3600 + 1800)
    return TillDay(store_id, till_id, day, _stamp(day, sent), tuple(txns))


def compute_totals(td: TillDay) -> Totals:
    """Totals from the in-memory structures (never from parsed files)."""
    lines = sales = returns = discount = tender_count = 0
    by_type = {"CASH": 0, "CARD": 0, "UPI": 0}
    for t in td.txns:
        lines += len(t.lines)
        tender_count += len(t.tenders)
        for ln in t.lines:
            discount += ln.discount
            if t.txn_type == "SALE":
                sales += ln.amount
            else:
                returns -= ln.amount
        for kind, amount in t.tenders:
            by_type[kind] += amount
    return Totals(
        2 + lines + tender_count,
        len(td.txns),
        lines,
        sales,
        returns,
        discount,
        sales - returns,
        by_type["CASH"],
        by_type["CARD"],
        by_type["UPI"],
    )
