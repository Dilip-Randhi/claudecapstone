"""Parse one till file: H/L/P/Z records, CRC per record, row errors E01-E07, file rejects F01-F09.

``parse_file`` never raises on file content: whatever the bytes are, it returns a ``ParseResult``.
No ``eval``, no database, no file names used as paths (the name is only compared with the header).
A truncated or damaged file yields ``PARSED_INCOMPLETE`` with its valid rows (ADR-009); a bad header
yields ``REJECTED`` with an F-code and no rows (ADR-001).
"""

from __future__ import annotations

from datetime import datetime

from posrecon.ingest.crc import crc_ok
from posrecon.ingest.model import FileStatus, Header, ParseResult, RejectedRow
from posrecon.ingest.validate import (
    FIELD_COUNTS,
    MAX_FILE_BYTES,
    FileReject,
    TillLookup,
    build_line,
    build_payment,
    build_trailer,
    check_readable,
    validate_header,
)

EXCERPT_CHARS = 200


def _rejected(code: str, detail: str, header: Header | None = None) -> ParseResult:
    return ParseResult(FileStatus.REJECTED, header=header, reject_code=code, reject_detail=detail)


def _split_lines(text: str) -> list[tuple[int, str]]:
    """(1-based source line number, record text) for every non-blank line; ``\\r\\n`` tolerated."""
    out: list[tuple[int, str]] = []
    for no, raw in enumerate(text.split("\n"), start=1):
        rec = raw[:-1] if raw.endswith("\r") else raw
        if rec.strip():
            out.append((no, rec))
    return out


def parse_file(
    data: bytes,
    *,
    file_name: str,
    now: datetime,
    lookup: TillLookup,
    size_bytes: int | None = None,
) -> ParseResult:
    """Parse and validate ``data``. ``size_bytes`` overrides ``len(data)`` for oversized files (F08)."""
    if (len(data) if size_bytes is None else size_bytes) > MAX_FILE_BYTES:
        return _rejected("F08", f"file larger than {MAX_FILE_BYTES} bytes")
    try:
        text = check_readable(data)
        records = _split_lines(text)
        first_no, first = records[0]
        if not first.startswith("H|"):
            raise FileReject("F02", f"first record (line {first_no}) is not a header")
        if not crc_ok(first):
            raise FileReject("F03", "header CRC mismatch")
        header = validate_header(first.split("|"), file_name, now, lookup)
    except FileReject as rej:
        return _rejected(rej.code, rej.detail)
    return _parse_body(header, first_no, records)


def _parse_body(header: Header, first_no: int, records: list[tuple[int, str]]) -> ParseResult:
    res = ParseResult(FileStatus.PARSED, header=header, record_rows=len(records))
    trailer_seen = False
    for no, rec in records:
        if no == first_no:
            continue
        rtype = rec.split("|", 1)[0]
        code: str | None = None
        if rtype == "H" or (rtype == "Z" and trailer_seen):
            code = "E07"
        elif trailer_seen:
            code = "E06"
        elif not crc_ok(rec):
            code = "E01"
        else:
            fields = rec.split("|")
            if rtype not in ("L", "P", "Z") or len(fields) != FIELD_COUNTS[rtype]:
                code = "E02"
            elif rtype == "L":
                row = build_line(fields, header, no)
                if isinstance(row, str):
                    code = row
                else:
                    res.lines.append(row)
            elif rtype == "P":
                prow = build_payment(fields, header, no)
                if isinstance(prow, str):
                    code = prow
                else:
                    res.payments.append(prow)
            else:
                trow = build_trailer(fields, header, no)
                if isinstance(trow, str):
                    code = trow
                else:
                    res.trailer, trailer_seen = trow, True
        if code is not None:
            res.rejected_rows.append(RejectedRow(no, code, rec[:EXCERPT_CHARS]))
    res.malformed_rows = len(res.rejected_rows)
    res.has_valid_trailer = res.trailer is not None
    complete = res.trailer is not None and res.trailer.record_count == len(records)
    res.status = FileStatus.PARSED if complete else FileStatus.PARSED_INCOMPLETE
    return res
