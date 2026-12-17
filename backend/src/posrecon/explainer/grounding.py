"""Grounding guard (FR15 AC2): every number in model text must appear in the evidence.

Rules
-----
* Numbers are digit runs, optionally with thousands separators (western ``3,128,400`` or Indian
  ``3,12,840``) and decimals (``3128.40``); a leading rupee sign is ignored.
* Normalisation: commas removed, leading zeros stripped, trailing fractional zeros removed.
* The allowed set is built from the evidence: every integer, every digit run inside every string
  (ids, dates, rule codes), and for every integer ``n`` its rupee reading ``n/100`` (so paise
  ``312840`` grounds ``₹3,128.40``).
* The ONLY exceptions are the numbers 0 and 1 (``"0 rows"``, ``"1 file"``). No other number is
  waived, including 2 or 100: a number the evidence cannot account for fails the response.
* Spelled-out numbers ("three") are not checked; the output schema asks for digits and the
  summary is length-limited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from posrecon.explainer.evidence import evidence_dict
from posrecon.explainer.schemas import Evidence, Explanation

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ALWAYS_ALLOWED = frozenset({"0", "1"})


def normalise_number(token: str) -> str:
    text = token.replace(",", "").rstrip(".")
    if "." in text:
        whole, frac = text.split(".", 1)
        frac = frac.rstrip("0")
        whole = whole.lstrip("0") or "0"
        return f"{whole}.{frac}" if frac else whole
    return text.lstrip("0") or "0"


def extract_numbers(text: str) -> list[str]:
    """Normalised numbers appearing in ``text`` (in order)."""
    return [normalise_number(m.group(0)) for m in _NUMBER_RE.finditer(text)]


def _walk(value: Any, ints: set[int], strings: list[str]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        ints.add(value)
    elif isinstance(value, str):
        strings.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            _walk(item, ints, strings)
    elif isinstance(value, list):
        for item in value:
            _walk(item, ints, strings)


def allowed_numbers(evidence: Evidence) -> frozenset[str]:
    ints: set[int] = set()
    strings: list[str] = []
    _walk(evidence_dict(evidence), ints, strings)
    allowed: set[str] = set(_ALWAYS_ALLOWED)
    for n in ints:
        magnitude = abs(n)
        allowed.add(str(magnitude))
        whole, frac = divmod(magnitude, 100)
        allowed.add(normalise_number(f"{whole}.{frac:02d}"))
    for text in strings:
        allowed.update(extract_numbers(text))
    return frozenset(allowed)


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    offending: tuple[str, ...]


def check_grounding(texts: list[str], evidence: Evidence) -> GroundingResult:
    allowed = allowed_numbers(evidence)
    bad: list[str] = []
    for text in texts:
        for number in extract_numbers(text):
            if number not in allowed and number not in bad:
                bad.append(number)
    return GroundingResult(ok=not bad, offending=tuple(bad))


def check_explanation(explanation: Explanation, evidence: Evidence) -> GroundingResult:
    return check_grounding(explanation.text_fields(), evidence)
