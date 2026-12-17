"""File-level rejects F01-F09 and row-level validation E03-E05 (plan 8.2, docs/design.md section 4.1).

Pure functions: no I/O and no database. Reference data arrives as a ``TillLookup`` callable, time as an
aware ``datetime`` taken from ``posrecon.clock.Clock`` by the caller.

Content hash (ADR-002/003): sha256 hex over ``"|".join(parts)`` where ``parts`` is, in this fixed order,
  L: "L", store, till, business_date, txn_no, line_no, txn_ts(UTC ISO), txn_type, sku, qty,
     unit_price_paise, discount_paise, line_amount_paise
  P: "P", store, till, business_date, txn_no, tender_seq, tender_type, amount_paise
  Z: "Z", store, till, business_date, record_count, txn_count, line_count, sales, returns, discount,
     net_sales, cash, card, upi
Integers are decimal strings, timestamps are UTC. File name, file_seq, generated_at, pos_version and the
source line number are NOT part of the hash, so a re-export of the same records hashes identically.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta

from posrecon.clock import IST
from posrecon.db.timeutil import to_db_ts
from posrecon.ingest.model import (
    Eligibility,
    Header,
    LineRow,
    PaymentRow,
    TrailerRow,
)

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_AGE_DAYS = 400
SUPPORTED_FORMAT_VERSION = "1.0"
MAX_INT_DIGITS = 18  # keeps every value inside a signed 64-bit integer

TillLookup = Callable[[str, str, date], Eligibility]

FIELD_COUNTS = {"H": 9, "L": 11, "P": 6, "Z": 12}  # including the trailing CRC field

_INT = re.compile(rf"-?[0-9]{{1,{MAX_INT_DIGITS}}}")
_STORE = re.compile(r"S[0-9]{3}")
_TILL = re.compile(r"T[0-9]{2}")
_SEQ = re.compile(r"[0-9]{2,6}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SKU = re.compile(r"[A-Za-z0-9_-]{1,32}")
_POS_VERSION = re.compile(r"[A-Za-z0-9._-]{1,32}")
_NAME = re.compile(r"POS_(S[0-9]{3})_(T[0-9]{2})_([0-9]{8})_([0-9]{2,6})\.psv")
_TENDERS = frozenset({"CASH", "CARD", "UPI"})
_TXN_TYPES = frozenset({"SALE", "RETURN"})
_MAX_SMALL = 32767


class FileReject(Exception):
    """Raised internally while validating a header; carries the F-code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def parse_int(text: str) -> int | None:
    """Strict decimal integer (ASCII digits, optional leading minus) or None. Never float."""
    return int(text) if _INT.fullmatch(text) else None


def parse_ts(text: str) -> datetime | None:
    """ISO-8601 timestamp that carries an explicit UTC offset, else None."""
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo is not None and value.utcoffset() is not None else None


def parse_date(text: str) -> date | None:
    if not _DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def content_hash(parts: list[str]) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def check_readable(raw: bytes) -> str:
    """Decode a file; raise F01 if it is empty, not UTF-8 or looks binary."""
    if not raw.strip():
        raise FileReject("F01", "empty file")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FileReject("F01", f"not valid UTF-8 (byte offset {exc.start})") from None
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
        raise FileReject("F01", "binary content (control characters)")
    return text


def validate_header(fields: list[str], file_name: str, now: datetime, lookup: TillLookup) -> Header:
    """Validate the (CRC-checked) header record fields; raise ``FileReject`` F03..F09 in order."""
    if len(fields) != FIELD_COUNTS["H"]:
        raise FileReject("F03", f"header has {len(fields)} fields, expected {FIELD_COUNTS['H']}")
    _, version, store, till, day_text, seq, generated, pos_version, _crc = fields
    day = parse_date(day_text)
    stamp = parse_ts(generated)
    if (
        day is None
        or stamp is None
        or not _STORE.fullmatch(store)
        or not _TILL.fullmatch(till)
        or not _SEQ.fullmatch(seq)
        or not _POS_VERSION.fullmatch(pos_version)
        or not version
        or len(version) > 16
    ):
        raise FileReject("F03", "header field has an invalid value")
    if version != SUPPORTED_FORMAT_VERSION:
        raise FileReject("F07", f"unsupported format_version {version!r}")
    eligibility = lookup(store, till, day)
    if eligibility is Eligibility.UNKNOWN:
        raise FileReject("F04", f"unknown store or till {store}/{till}")
    if eligibility is Eligibility.INACTIVE:
        raise FileReject("F05", f"till {store}/{till} inactive or store closed on {day}")
    match = _NAME.fullmatch(file_name)
    if match is None or match.groups() != (store, till, day.strftime("%Y%m%d"), seq):
        raise FileReject("F06", "file name does not match header")
    today = now.astimezone(IST).date()
    if day > today:
        raise FileReject("F09", f"business date {day} is in the future")
    if (today - day).days > MAX_AGE_DAYS:
        raise FileReject("F09", f"business date {day} is older than {MAX_AGE_DAYS} days")
    return Header(version, store, till, day, int(seq), stamp, pos_version)


def _ints(fields: list[str], idx: range | tuple[int, ...]) -> dict[int, int] | None:
    out: dict[int, int] = {}
    for i in idx:
        value = parse_int(fields[i])
        if value is None:
            return None
        out[i] = value
    return out


def _window(day: date) -> tuple[datetime, datetime]:
    """[D 00:00, D+1 06:00) store local time (IST)."""
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    return start, start + timedelta(days=1, hours=6)


def build_line(fields: list[str], hdr: Header, line_no_src: int) -> LineRow | str:
    """Validate an L record (CRC and field count already checked); return the row or an E-code."""
    n = _ints(fields, (1, 2, 6, 7, 8, 9))
    stamp = parse_ts(fields[3])
    txn_type, sku = fields[4], fields[5]
    if (
        n is None
        or stamp is None
        or txn_type not in _TXN_TYPES
        or not _SKU.fullmatch(sku)
        or n[1] <= 0
        or not 0 < n[2] <= _MAX_SMALL
        or n[6] <= 0
        or n[7] < 0
        or n[8] < 0
    ):
        return "E03"
    sign = -1 if txn_type == "RETURN" else 1
    if n[9] != sign * (n[6] * n[7] - n[8]):
        return "E04"
    start, end = _window(hdr.business_date)
    if not start <= stamp < end:
        return "E05"
    day, ts = hdr.business_date.isoformat(), to_db_ts(stamp)
    parts = ["L", hdr.store_id, hdr.till_id, day, *map(str, (n[1], n[2])), ts, txn_type, sku]
    parts += [str(n[6]), str(n[7]), str(n[8]), str(n[9])]
    return LineRow(
        hdr.store_id, hdr.till_id, day, n[1], n[2], ts, txn_type, sku,
        n[6], n[7], n[8], n[9], content_hash(parts), line_no_src,
    )  # fmt: skip


def build_payment(fields: list[str], hdr: Header, line_no_src: int) -> PaymentRow | str:
    n = _ints(fields, (1, 2, 4))
    if n is None or fields[3] not in _TENDERS or n[1] <= 0 or not 0 < n[2] <= _MAX_SMALL:
        return "E03"
    day = hdr.business_date.isoformat()
    parts = ["P", hdr.store_id, hdr.till_id, day, str(n[1]), str(n[2]), fields[3], str(n[4])]
    return PaymentRow(
        hdr.store_id,
        hdr.till_id,
        day,
        n[1],
        n[2],
        fields[3],
        n[4],
        content_hash(parts),
        line_no_src,
    )


def build_trailer(fields: list[str], hdr: Header, line_no_src: int) -> TrailerRow | str:
    """Z record: integers only. Internal consistency is deliberately NOT checked (rule R02)."""
    n = _ints(fields, range(1, 11))
    if n is None or n[1] < 0 or n[2] < 0 or n[3] < 0:
        return "E03"
    day = hdr.business_date.isoformat()
    parts = ["Z", hdr.store_id, hdr.till_id, day, *(str(n[i]) for i in range(1, 11))]
    return TrailerRow(
        hdr.store_id, hdr.till_id, day, n[1], n[2], n[3], n[4], n[5], n[6], n[7], n[8], n[9], n[10],
        content_hash(parts), line_no_src,
    )  # fmt: skip


__all__ = [
    "MAX_FILE_BYTES",
    "FileReject",
    "TillLookup",
    "build_line",
    "build_payment",
    "build_trailer",
    "check_readable",
    "validate_header",
]
