"""Build and hash the evidence JSON. No database access: facts are queried elsewhere (T11/T22b)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Mapping
from typing import Any

from posrecon.explainer.schemas import Evidence


def _canonical(value: Any) -> str:
    """Canonical JSON: sorted keys, compact, ASCII, floats rejected (allow_nan off)."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def _reject_floats(value: Any) -> None:
    if isinstance(value, float):
        raise ValueError("floats are not allowed in evidence; money is integer paise")
    if isinstance(value, Mapping):
        for item in value.values():
            _reject_floats(item)
    elif isinstance(value, list | tuple):
        for item in value:
            _reject_floats(item)


def _plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(v) for v in value]
    return value


def _normalise(data: dict[str, Any]) -> dict[str, Any]:
    """Sort and de-duplicate every list so the hash is order-independent."""
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, list):
            unique = {_canonical(item): item for item in value}
            out[key] = [unique[k] for k in sorted(unique)]
        else:
            out[key] = value
    return out


def build_evidence(
    *,
    case_id: int,
    store_id: str,
    business_date: str,
    reason_codes: Any,
    failing_rules: Any = (),
    per_till_summary: Any = (),
    files: Any = (),
    rejected_row_codes: Any = (),
    conflict_diffs: Any = (),
) -> Evidence:
    """Validate already-queried facts into Evidence. Unknown fields, floats and free text raise."""
    raw = _plain(
        {
            "case_id": case_id,
            "store_id": store_id,
            "business_date": business_date,
            "reason_codes": reason_codes,
            "failing_rules": failing_rules,
            "per_till_summary": per_till_summary,
            "files": files,
            "rejected_row_codes": rejected_row_codes,
            "conflict_diffs": conflict_diffs,
        }
    )
    _reject_floats(raw)
    return Evidence.model_validate(_normalise(raw))


def evidence_dict(evidence: Evidence) -> dict[str, Any]:
    return evidence.model_dump(mode="json")


def evidence_hash(evidence: Evidence) -> str:
    """sha256 (hex, 64 chars) of the canonical JSON of the evidence."""
    normalised = _normalise(evidence_dict(evidence))
    return hashlib.sha256(_canonical(normalised).encode("ascii")).hexdigest()


def prompt_payload(evidence: Evidence) -> str:
    """The JSON that is sent to the model.

    Only constrained ids, codes and integers. ``name_pattern`` is dropped: a file name is
    attacker-influenced text and the model does not need it.
    """
    data = _normalise(evidence_dict(evidence))
    for file_fact in data["files"]:
        file_fact.pop("name_pattern", None)
    return _canonical(data)
