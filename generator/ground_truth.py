"""Ground-truth writers (plan section 8.3). Rows come from in-memory structures only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import BinaryIO

from generator.simulate import TillDay, Totals

LINES_HDR = (
    "store_id,till_id,business_date,txn_no,line_no,txn_ts,txn_type,sku,qty,"
    "unit_price_paise,discount_paise,line_amount_paise"
)
PAYMENTS_HDR = "store_id,till_id,business_date,txn_no,tender_seq,tender_type,amount_paise"
TOTALS_COLS = (
    "txn_count,line_count,sales_paise,returns_paise,discount_paise,net_sales_paise,"
    "cash_paise,card_paise,upi_paise"
)
TILL_TOTALS_HDR = "store_id,till_id,business_date,record_count," + TOTALS_COLS
STORE_DAY_HDR = "store_id,business_date,tills_expected,tills_with_files," + TOTALS_COLS
CSV_NAMES = (
    "lines.csv",
    "payments.csv",
    "till_totals.csv",
    "store_day_totals.csv",
    "injection_log.json",
)


class _Sink:
    """Binary file writer that hashes what it writes."""

    def __init__(self, path: Path) -> None:
        self._fh: BinaryIO = open(path, "wb")  # noqa: SIM115 - closed in close()
        self._hash = hashlib.sha256()

    def write(self, text: str) -> None:
        data = text.encode("utf-8")
        self._hash.update(data)
        self._fh.write(data)

    def close(self) -> str:
        self._fh.close()
        return self._hash.hexdigest()


class GroundTruthWriter:
    """Streams ground-truth CSVs per till-day; store-day aggregates are kept in a small dict."""

    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self._dir = directory
        self._lines = _Sink(directory / "lines.csv")
        self._payments = _Sink(directory / "payments.csv")
        self._till = _Sink(directory / "till_totals.csv")
        self._lines.write(LINES_HDR + "\n")
        self._payments.write(PAYMENTS_HDR + "\n")
        self._till.write(TILL_TOTALS_HDR + "\n")
        self._store_days: dict[tuple[str, str], list[int]] = {}

    def add_till_day(self, td: TillDay, tot: Totals) -> None:
        """Append rows for one till-day (called in sorted store, till, date order)."""
        prefix = f"{td.store_id},{td.till_id},{td.business_date.isoformat()}"
        for t in td.txns:
            for ln in t.lines:
                self._lines.write(
                    f"{prefix},{t.txn_no},{ln.line_no},{t.ts},{t.txn_type},{ln.sku},{ln.qty},"
                    f"{ln.unit_price},{ln.discount},{ln.amount}\n"
                )
            for seq, (kind, amount) in enumerate(t.tenders, start=1):
                self._payments.write(f"{prefix},{t.txn_no},{seq},{kind},{amount}\n")
        vals = [
            tot.txn_count,
            tot.line_count,
            tot.sales,
            tot.returns,
            tot.discount,
            tot.net,
            tot.cash,
            tot.card,
            tot.upi,
        ]
        self._till.write(f"{prefix},{tot.record_count}," + ",".join(map(str, vals)) + "\n")
        agg = self._store_days.setdefault(
            (td.store_id, td.business_date.isoformat()), [0, 0] + [0] * 9
        )
        agg[0] += 1  # expected == with files: no fault injection in this task
        agg[1] += 1
        for i, v in enumerate(vals):
            agg[2 + i] += v

    def finish(self, manifest: dict[str, object]) -> str:
        """Write store-day totals, injection log and manifest.json; return the combined sha256."""
        sd = _Sink(self._dir / "store_day_totals.csv")
        sd.write(STORE_DAY_HDR + "\n")
        for (store, day), agg in sorted(self._store_days.items()):
            sd.write(f"{store},{day}," + ",".join(map(str, agg)) + "\n")
        hashes = {
            "lines.csv": self._lines.close(),
            "payments.csv": self._payments.close(),
            "till_totals.csv": self._till.close(),
            "store_day_totals.csv": sd.close(),
        }
        log = self._dir / "injection_log.json"
        log.write_bytes(b"[]\n")
        hashes["injection_log.json"] = hashlib.sha256(b"[]\n").hexdigest()
        combined = hashlib.sha256(
            "".join(f"{n} {hashes[n]}\n" for n in sorted(hashes)).encode("utf-8")
        ).hexdigest()
        body = dict(manifest)
        body["sha256"] = combined
        (self._dir / "manifest.json").write_bytes(
            (json.dumps(body, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
        return combined
