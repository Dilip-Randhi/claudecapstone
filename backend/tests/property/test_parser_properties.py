"""Hypothesis properties of the parser (T06): round trip, truncation safety, mutation safety."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from posrecon.clock import IST
from posrecon.db.timeutil import to_db_ts
from posrecon.ingest.crc import crc_ok, seal
from posrecon.ingest.model import Eligibility, FileStatus
from posrecon.ingest.parser import parse_file

DAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 2, 0, 5, tzinfo=UTC)
NAME = "POS_S012_T03_20261201_01.psv"
SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _ok(store: str, till: str, day: date) -> Eligibility:
    return Eligibility.OK


@st.composite
def till_day(draw: st.DrawFn) -> tuple[str, dict[str, int]]:
    """A valid, balanced, internally consistent file text and its expected totals."""
    records = [
        seal(
            ["H", "1.0", "S012", "T03", "2026-12-01", "01", "2026-12-02T00:12:09+05:30", "POSX-4.2"]
        )
    ]
    totals = dict.fromkeys(
        ("lines", "txns", "sales", "returns", "discount", "cash", "card", "upi"), 0
    )
    for txn_no in range(1, draw(st.integers(0, 6)) + 1):
        is_return = draw(st.booleans())
        minutes = draw(st.integers(0, 29 * 60 + 59))  # 00:00 .. D+1 05:59 IST
        stamp = datetime(2026, 12, 1, tzinfo=IST) + timedelta(minutes=minutes)
        offset = draw(st.sampled_from([IST, UTC, timezone(timedelta(hours=-3))]))
        ts = stamp.astimezone(offset).isoformat()
        txn_sum = 0
        for line_no in range(1, draw(st.integers(1, 4)) + 1):
            qty = draw(st.integers(1, 20))
            price = draw(st.integers(0, 10_000_000))
            disc = draw(st.integers(0, qty * price))
            amount = (-1 if is_return else 1) * (qty * price - disc)
            kind = "RETURN" if is_return else "SALE"
            records.append(
                seal(
                    [
                        "L",
                        str(txn_no),
                        str(line_no),
                        ts,
                        kind,
                        "SKU1",
                        *map(str, (qty, price, disc, amount)),
                    ]
                )
            )
            txn_sum += amount
            totals["lines"] += 1
            totals["discount"] += disc
            totals["returns" if is_return else "sales"] += abs(amount)
        tender = draw(st.sampled_from(["CASH", "CARD", "UPI"]))
        records.append(seal(["P", str(txn_no), "1", tender, str(txn_sum)]))
        totals[tender.lower()] += txn_sum
        totals["txns"] += 1
    net = totals["sales"] - totals["returns"]
    z = ["Z", str(len(records) + 1), *map(str, (totals["txns"], totals["lines"], totals["sales"]))]
    z += [str(totals["returns"]), str(totals["discount"]), str(net)]
    z += [str(totals["cash"]), str(totals["card"]), str(totals["upi"])]
    records.append(seal(z))
    return "\n".join(records) + "\n", totals


def _parse(data: bytes):  # type: ignore[no-untyped-def]
    return parse_file(data, file_name=NAME, now=NOW, lookup=_ok)


@SETTINGS
@given(till_day())
def test_round_trip(sample: tuple[str, dict[str, int]]) -> None:
    text, totals = sample
    res = _parse(text.encode())
    assert res.status is FileStatus.PARSED and res.rejected_rows == []
    assert res.trailer is not None and res.has_valid_trailer
    assert len(res.lines) == totals["lines"] and len(res.payments) == totals["txns"]
    assert sum(r.line_amount_paise for r in res.lines) == totals["sales"] - totals["returns"]
    assert res.trailer.net_sales_paise == totals["sales"] - totals["returns"]
    assert res.trailer.record_count == res.record_rows == len(text.splitlines())
    # every normalised timestamp is UTC text that equals the instant in the file
    src = text.splitlines()
    for row in res.lines:
        original = datetime.fromisoformat(src[row.source_line_no - 1].split("|")[3])
        assert row.txn_ts == to_db_ts(original)


@SETTINGS
@given(till_day(), st.data())
def test_truncation_at_any_byte_never_raises_or_yields_corrupt_rows(
    sample: tuple[str, dict[str, int]], data: st.DataObject
) -> None:
    raw = sample[0].encode()
    cut = data.draw(st.integers(0, len(raw)))
    res = _parse(raw[:cut])
    rows = [*res.lines, *res.payments, *([res.trailer] if res.trailer else [])]
    src = raw[:cut].decode("utf-8", errors="replace").split("\n")
    for row in rows:
        assert crc_ok(
            src[row.source_line_no - 1]
        )  # a row is only ever returned if its own CRC holds
        assert all(type(getattr(row, f)) is not float for f in row.__slots__)
    if cut < len(raw) - 1:  # bytes of the Z record are missing: no trailer, never a complete file
        assert res.trailer is None and res.status is not FileStatus.PARSED


@SETTINGS
@given(till_day(), st.data())
def test_single_byte_corruption_never_raises_or_passes_crc(
    sample: tuple[str, dict[str, int]], data: st.DataObject
) -> None:
    raw = bytearray(sample[0].encode())
    pos = data.draw(st.integers(0, len(raw) - 1))
    raw[pos] = data.draw(st.integers(0, 255))
    res = _parse(bytes(raw))
    lines = bytes(raw).decode("utf-8", errors="replace").split("\n")
    for row in [*res.lines, *res.payments]:
        assert crc_ok(lines[row.source_line_no - 1])
    assert all(type(r.line_amount_paise) is int for r in res.lines)


@SETTINGS
@given(st.binary(max_size=400))
def test_arbitrary_bytes_never_raise(blob: bytes) -> None:
    res = _parse(blob)
    assert res.status in set(FileStatus)
    if res.status is FileStatus.REJECTED:
        assert res.reject_code is not None and res.reject_code.startswith("F") and not res.lines
