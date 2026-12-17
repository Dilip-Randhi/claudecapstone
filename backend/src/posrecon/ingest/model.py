"""Result objects of parsing one till file (no I/O, no database)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum


class FileStatus(StrEnum):
    """Outcome of parsing; the same words as ``landing_source_file.status``."""

    PARSED = "PARSED"
    PARSED_INCOMPLETE = "PARSED_INCOMPLETE"
    REJECTED = "REJECTED"


class Eligibility(StrEnum):
    """Answer of the reference-data lookup for (store, till, business date)."""

    OK = "OK"
    UNKNOWN = "UNKNOWN"  # store or till not in the master data (F04)
    INACTIVE = "INACTIVE"  # till inactive or store closed on that date (F05)


@dataclass(frozen=True, slots=True)
class Header:
    format_version: str
    store_id: str
    till_id: str
    business_date: date
    file_seq: int
    generated_at: datetime
    pos_version: str


@dataclass(frozen=True, slots=True)
class LineRow:
    store_id: str
    till_id: str
    business_date: str
    txn_no: int
    line_no: int
    txn_ts: str  # UTC ISO, see posrecon.db.timeutil.to_db_ts
    txn_type: str
    sku: str
    qty: int
    unit_price_paise: int
    discount_paise: int
    line_amount_paise: int
    content_hash: str
    source_line_no: int


@dataclass(frozen=True, slots=True)
class PaymentRow:
    store_id: str
    till_id: str
    business_date: str
    txn_no: int
    tender_seq: int
    tender_type: str
    amount_paise: int
    content_hash: str
    source_line_no: int


@dataclass(frozen=True, slots=True)
class TrailerRow:
    store_id: str
    till_id: str
    business_date: str
    record_count: int
    txn_count: int
    line_count: int
    sales_paise: int
    returns_paise: int
    discount_paise: int
    net_sales_paise: int
    cash_paise: int
    card_paise: int
    upi_paise: int
    content_hash: str
    source_line_no: int


@dataclass(frozen=True, slots=True)
class RejectedRow:
    source_line_no: int
    code: str  # E01..E07
    excerpt: str  # first 200 characters of the raw record


@dataclass(slots=True)
class ParseResult:
    """Everything the registry/merge needs; ``status`` REJECTED means no row may be loaded."""

    status: FileStatus
    header: Header | None = None
    reject_code: str | None = None  # F01..F09 when REJECTED
    reject_detail: str | None = None
    lines: list[LineRow] = field(default_factory=list)
    payments: list[PaymentRow] = field(default_factory=list)
    trailer: TrailerRow | None = None
    rejected_rows: list[RejectedRow] = field(default_factory=list)
    has_valid_trailer: bool = False  # a Z record passed CRC, field count and value checks
    record_rows: int | None = None  # physical (non-blank) records, including H and Z
    malformed_rows: int | None = None  # rows in ``rejected_rows``
