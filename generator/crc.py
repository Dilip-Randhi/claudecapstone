"""Record CRC32 (plan section 8.1). Independent of the application parser."""

from __future__ import annotations

import zlib


def crc32_hex(record_text: str) -> str:
    """Return the 8-char lowercase hex CRC32 of the UTF-8 record text before the final pipe."""
    return "%08x" % (zlib.crc32(record_text.encode("utf-8")) & 0xFFFFFFFF)


def seal(fields: list[str]) -> str:
    """Join fields with pipes and append the CRC32 field (plan section 8.1)."""
    body = "|".join(fields)
    return f"{body}|{crc32_hex(body)}"
