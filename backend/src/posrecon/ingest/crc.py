"""CRC32 of record text before the final pipe: 8 lowercase hex characters (ADR-001, plan 8.1)."""

from __future__ import annotations

import re
import zlib

_CRC_FIELD = re.compile(r"[0-9a-f]{8}")


def crc32_hex(record_text: str) -> str:
    """CRC32 (zlib) of the UTF-8 record text, as 8 lowercase hex characters."""
    return f"{zlib.crc32(record_text.encode('utf-8')) & 0xFFFFFFFF:08x}"


def seal(fields: list[str]) -> str:
    """Join ``fields`` with pipes and append the CRC32 field (used by tests and tooling)."""
    body = "|".join(fields)
    return f"{body}|{crc32_hex(body)}"


def crc_ok(record: str) -> bool:
    """True if the last pipe-delimited field is a well-formed CRC matching the text before it."""
    body, sep, crc = record.rpartition("|")
    return bool(sep) and _CRC_FIELD.fullmatch(crc) is not None and crc32_hex(body) == crc
