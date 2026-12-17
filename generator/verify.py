"""Independent till-file verifier (plan sections 8.1, 8.3). Shares nothing with the app parser."""

from __future__ import annotations

import re
from pathlib import Path

from generator.crc import crc32_hex

_INT = re.compile(r"-?\d+\Z")
_CRC = re.compile(r"[0-9a-f]{8}\Z")
_NAME = re.compile(r"POS_(S\d{3})_(T\d{2})_(\d{8})_(\d{2})\.psv\Z")
_FIELD_COUNTS = {"H": 9, "L": 11, "P": 6, "Z": 12}
_NUMERIC = {"L": (1, 2, 6, 7, 8, 9), "P": (1, 2, 4), "Z": tuple(range(1, 11))}


def _parse_records(lines: list[str], errors: list[str]) -> list[list[str]]:
    """CRC, field-count and integer checks per record; returns the field lists of valid ones."""
    recs: list[list[str]] = []
    for i, line in enumerate(lines, start=1):
        body, sep, crc = line.rpartition("|")
        if not sep or not _CRC.match(crc):
            errors.append(f"line {i}: missing or malformed CRC field")
            continue
        if crc32_hex(body) != crc:
            errors.append(f"line {i}: CRC mismatch (expected {crc32_hex(body)}, found {crc})")
            continue
        f = line.split("|")
        want = _FIELD_COUNTS.get(f[0])
        if want is None:
            errors.append(f"line {i}: unknown record type {f[0]!r}")
        elif len(f) != want:
            errors.append(f"line {i}: {f[0]} record has {len(f)} fields, expected {want}")
        elif [n for n in _NUMERIC.get(f[0], ()) if not _INT.match(f[n])]:
            errors.append(f"line {i}: non-integer numeric field in {f[0]} record")
        else:
            recs.append(f)
    return recs


def verify_text(text: str, filename: str = "") -> list[str]:
    """Return a list of error messages (empty if the file is valid)."""
    errors: list[str] = []
    if "\r" in text:
        errors.append("carriage return found; expected \\n line endings")
    if not text.endswith("\n"):
        errors.append("file does not end with newline")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        return [*errors, "empty file"]
    recs = _parse_records(lines, errors)
    if errors:
        return errors
    if recs[0][0] != "H" or sum(1 for r in recs if r[0] == "H") != 1:
        errors.append("exactly one H record is required, as the first record")
    if recs[-1][0] != "Z" or sum(1 for r in recs if r[0] == "Z") != 1:
        errors.append("exactly one Z record is required, as the last record")
    if errors:
        return errors
    hdr, z = recs[0], recs[-1]
    m = _NAME.match(filename) if filename else None
    if m and m.groups() != (hdr[2], hdr[3], hdr[4].replace("-", ""), hdr[5]):
        errors.append("file name does not match header fields")
    if int(z[1]) != len(recs):
        errors.append(f"Z record_count {z[1]} != physical records {len(recs)}")
    txn_amount: dict[int, int] = {}
    txn_tender: dict[int, int] = {}
    n_lines = sales = returns = discount = 0
    by_type = {"CASH": 0, "CARD": 0, "UPI": 0}
    for r in recs[1:-1]:
        txn = int(r[1])
        if r[0] == "L":
            qty, price, disc, amt = int(r[6]), int(r[7]), int(r[8]), int(r[9])
            if r[4] not in ("SALE", "RETURN"):
                errors.append(f"txn {txn}: bad txn_type {r[4]!r}")
                continue
            sign = 1 if r[4] == "SALE" else -1
            if qty <= 0 or disc < 0 or disc > qty * price:
                errors.append(f"txn {txn} line {r[2]}: invalid qty/discount")
            if amt != sign * (qty * price - disc):
                errors.append(
                    f"txn {txn} line {r[2]}: line_amount {amt} != {sign * (qty * price - disc)}"
                )
            n_lines += 1
            discount += disc
            txn_amount[txn] = txn_amount.get(txn, 0) + amt
            if sign == 1:
                sales += amt
            else:
                returns -= amt
        elif r[0] == "P":
            if r[3] not in by_type:
                errors.append(f"txn {txn}: bad tender_type {r[3]!r}")
                continue
            txn_tender[txn] = txn_tender.get(txn, 0) + int(r[4])
            by_type[r[3]] += int(r[4])
        else:
            errors.append(f"unexpected {r[0]} record inside body")
    for txn in sorted(set(txn_amount) | set(txn_tender)):
        if txn_amount.get(txn, 0) != txn_tender.get(txn, 0):
            errors.append(
                f"txn {txn}: tenders {txn_tender.get(txn, 0)} != lines {txn_amount.get(txn, 0)}"
            )
    expected = [
        len(set(txn_amount) | set(txn_tender)), n_lines, sales, returns, discount,
        sales - returns, by_type["CASH"], by_type["CARD"], by_type["UPI"],
    ]  # fmt: skip
    names = [
        "txn_count",
        "line_count",
        "sales",
        "returns",
        "discount",
        "net",
        "cash",
        "card",
        "upi",
    ]
    for name, want, got in zip(names, expected, (int(x) for x in z[2:11]), strict=True):
        if want != got:
            errors.append(f"Z {name} {got} != recomputed {want}")
    if sum(by_type.values()) != sales - returns:
        errors.append("tender sums do not equal net sales")
    return errors


def verify_file(path: Path) -> list[str]:
    """Verify one file on disk."""
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"cannot read: {exc}"]
    return verify_text(text, path.name)
