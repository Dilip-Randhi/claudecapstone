"""Build till-file bytes (and in-memory ground truth) for scenario fixtures (T09).

Files come from the generator's Python API in memory (``simulate_till_day`` + ``compute_totals``), so a
scenario can compare the database with ground truth without reading any ground-truth directory on disk.
Fault transforms operate on rendered records and re-seal the CRC, so every mutated record stays
CRC-valid unless a transform deliberately cuts the file.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from generator.catalogue import build_prices
from generator.crc import seal
from generator.format import file_name, render_file
from generator.simulate import Totals, compute_totals, simulate_till_day

EMPTY_GENERATED_AT = "2026-12-02T00:10:00+05:30"


@dataclass(frozen=True)
class BuiltFile:
    """A file spec turned into bytes, with the ground truth of the till-day it was generated from."""

    name: str
    data: bytes
    store: str
    till: str
    business_date: str
    truth: Totals


def _fields(record: str) -> list[str]:
    return record.rsplit("|", 1)[0].split("|")


def _matches(fields: list[str], rtype: str, where: dict[str, str]) -> bool:
    return fields[0] == rtype and all(fields[int(i)] == v for i, v in where.items())


def _apply_set(fields: list[str], spec: dict[str, Any]) -> None:
    for idx, value in (spec.get("set") or {}).items():
        fields[int(idx)] = str(value)
    for idx, delta in (spec.get("add") or {}).items():
        fields[int(idx)] = str(int(fields[int(idx)]) + int(delta))


def _find(records: list[str], spec: dict[str, Any]) -> int:
    rtype = str(spec["record"])
    where = {str(k): str(v) for k, v in (spec.get("where") or {}).items()}
    nth = int(spec.get("nth", 1))
    seen = 0
    for i, rec in enumerate(records):
        if _matches(_fields(rec), rtype, where):
            seen += 1
            if seen == nth:
                return i
    raise ValueError(f"transform target not found: {spec}")


def _recount_z(records: list[str]) -> None:
    for i in range(len(records) - 1, -1, -1):
        f = _fields(records[i])
        if f[0] == "Z":
            f[1] = str(len(records))
            records[i] = seal(f)
            return
    raise ValueError("no Z record to recount")


def apply_transforms(data: bytes, transforms: list[dict[str, Any]]) -> bytes:
    """Apply the scenario-format transforms (docs/reference/scenario-format.md) in order."""
    records = data.decode("utf-8").splitlines()
    tail: str | None = None  # partial last record left by truncate_midrow (no newline)
    for spec in transforms:
        op = spec["op"]
        if op == "header":
            f = _fields(records[0])
            if spec.get("drop_last"):
                f = f[:-1]
            _apply_set(f, spec)
            records[0] = seal(f)
        elif op == "amend":
            i = _find(records, spec)
            f = _fields(records[i])
            _apply_set(f, spec)
            records[i] = seal(f)
        elif op == "drop_record":
            del records[_find(records, spec)]
        elif op == "duplicate_record":
            i = _find(records, spec)
            f = _fields(records[i])
            _apply_set(f, spec)
            records.insert(i + 1, seal(f))
            _recount_z(records)
        elif op == "recount_z":
            _recount_z(records)
        elif op == "truncate_midrow":
            keep = int(spec["line"])  # 1-based line number that is cut in half
            cut = records[keep - 1]
            records = records[: keep - 1]
            tail = cut[: max(1, len(cut) // 2)]
        else:
            raise ValueError(f"unknown transform op {op!r}")
    out = "\n".join(records) + ("\n" if records else "")
    if tail is not None:
        out += tail
    return out.encode("utf-8")


def empty_day(store: str, till: str, day: date) -> tuple[bytes, Totals]:
    """A valid till-day with zero transactions: header plus an all-zero trailer."""
    head = seal(["H", "1.0", store, till, day.isoformat(), "01", EMPTY_GENERATED_AT, "POSX-4.2"])
    z = seal(["Z", "2", *["0"] * 9])
    return f"{head}\n{z}\n".encode(), Totals(2, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def build_file(seed: int, spec: dict[str, Any]) -> BuiltFile:
    """Build one fixture file from its spec (``gen`` or ``empty``, optional ``name``/``transforms``)."""
    kind = spec["gen"] if "gen" in spec else spec["empty"]
    store, till = str(kind["store"]), str(kind["till"])
    day = date.fromisoformat(str(kind["date"]))
    if "gen" in spec:
        td = simulate_till_day(seed, store, till, day, False, build_prices(seed))
        totals = compute_totals(td)
        data = render_file(td, totals)
        name = file_name(td)
    else:
        data, totals = empty_day(store, till, day)
        name = f"POS_{store}_{till}_{day.strftime('%Y%m%d')}_01.psv"
    data = apply_transforms(data, list(spec.get("transforms") or []))
    return BuiltFile(str(spec.get("name", name)), data, store, till, day.isoformat(), totals)
