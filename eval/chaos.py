"""Chaos run + scorecard (T23, plan 15.1 / 15.3): `make chaos SEED=42`.

Builds a data set with the generator's Python API (in memory, like the scenario runner), injects N faults on DISTINCT
store-days, delivers everything on a simulated clock (one slot per night at 00:05 IST) into a real SQLite pipeline,
checks the fault-specific outcome at the right moment, then does a full archive replay and a 30-day REPUBLISH and
REINGEST backfill. Finally every published store-day is compared with ground truth (this module is the only reader
of truth, in memory) and the SAME delivery sequence is fed to the naive baseline loader.

Same seed => same faults, same files, same scorecard (``generated_at`` and the wall-clock timings are the only
non-deterministic fields and are reported separately).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import random
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import text

from eval.baseline_naive import naive_publish
from eval.filebuild import apply_transforms
from generator.catalogue import build_prices
from generator.format import file_name, render_file
from generator.master import Master, build_master, store_trades, till_active
from generator.profiles import PROFILES, Profile
from generator.simulate import Totals, compute_totals, simulate_till_day
from posrecon.backfill import create_backfill, run_backfill
from posrecon.clock import IST, ManualClock
from posrecon.db.engine import create_db_engine, transaction
from posrecon.db.init import init_database
from posrecon.db.roles import DbRole
from posrecon.ingest.registry import ingest_incoming
from posrecon.ops.fingerprint import db_fingerprint
from posrecon.ops.invariants import check_all
from posrecon.recon.finalise import run_finalise

CODE_VERSION = "chaos"
SCORECARD_DIR = Path("eval/results")

# Fixed weights (the plan left them OPEN; recorded in the scorecard so a run is reproducible).
WEIGHTS: dict[str, int] = {
    "DUPLICATE_EXACT": 20, "DUPLICATE_REEXPORT": 10, "LATE": 15, "TRUNCATED_MIDROW": 8,
    "TRUNCATED_CLEAN": 8, "MISSING": 10, "CONFLICT": 8, "TRAILER_TAMPER": 8, "BAD_HEADER": 8,
    "OUT_OF_ORDER": 5,
}  # fmt: skip
EXPECTED = {
    "DUPLICATE_EXACT": "Replay ignored", "DUPLICATE_REEXPORT": "All rows SAME, no change",
    "LATE": "Provisional without it, then restated correctly",
    "TRUNCATED_MIDROW": "R01 fails, quarantined; auto-resolves on resend",
    "TRUNCATED_CLEAN": "R01 fails, quarantined; auto-resolves on resend",
    "MISSING": "Provisional n-1; overdue at cutoff; never FINAL",
    "CONFLICT": "R08, quarantined, original kept", "TRAILER_TAMPER": "Quarantined (R02 or R05/R06)",
    "BAD_HEADER": "File rejected F0x, no rows", "OUT_OF_ORDER": "Both days correct, no restatement",
    "CASH_MISMATCH": "Quarantined (R06/R07): payments differ from the trailer (generated datasets only)",
}  # fmt: skip
LATE_SLOTS = 16  # a LATE file arrives 15 days after its normal slot


def pct(num: int, den: int) -> str:
    """Integer-only percentage string with one decimal ('100.0'); 100.0 when den is 0."""
    if den == 0:
        return "100.0"
    tenths = (num * 1000) // den
    return f"{tenths // 10}.{tenths % 10}"


@dataclass
class TillDayData:
    store: str
    till: str
    day: date
    name: str
    data: bytes
    totals: Totals


@dataclass
class Fault:
    kind: str
    store: str
    day: date
    till: str | None = None
    notes: dict[str, Any] = field(default_factory=dict)
    ok: bool | None = None
    actual: str = ""
    interim_ok: bool | None = None


class Chaos:
    def __init__(
        self,
        profile: Profile,
        seed: int,
        n_faults: int,
        workdir: Path,
        weights: dict[str, int] | None = None,
        required: list[str] | None = None,
    ) -> None:
        self.profile, self.seed, self.n_faults = profile, seed, n_faults
        self.weights = weights or WEIGHTS  # default keeps the accepted seed-42 baseline identical
        self.required = required or []  # fault kinds forced to the front (generated datasets only)
        self.rng = random.Random(seed)  # noqa: S311  (seeded simulation, not security)
        self.master: Master = build_master(seed, profile)
        self.truth: dict[tuple[str, str, date], TillDayData] = {}
        self.faults: list[Fault] = []
        self.deliveries: dict[int, list[tuple[str, bytes]]] = {}  # slot -> files, in delivery order
        self.delivered_log: list[tuple[str, bytes]] = []
        self.checks: dict[int, list[Callable[[], None]]] = {}
        self.workdir = workdir
        db = workdir / "posrecon.db"
        init_database(db)
        self.admin = create_db_engine(db, DbRole.ADMIN)
        self.pipeline = create_db_engine(db, DbRole.PIPELINE)
        self.readonly = create_db_engine(db, DbRole.READONLY)
        self.incoming, self.archive = workdir / "incoming", workdir / "archive"
        self.incoming.mkdir()
        start = datetime.combine(profile.start_date, datetime.min.time(), tzinfo=IST)
        self.t0 = start
        self.clock = ManualClock(start + timedelta(days=1, minutes=5))
        self.slots = profile.days + LATE_SLOTS + 3

    # ---------------------------------------------------------------- setup
    def seed_master(self) -> None:
        with transaction(self.admin) as c:
            for s in self.master.stores:
                c.execute(
                    text(
                        "INSERT INTO ref_store (store_id, store_name, city, region, latitude, longitude, "
                        "opened_on, closed_on) VALUES (:i, :n, :c, :r, :la, :lo, :o, :cl)"
                    ),
                    {"i": s.store_id, "n": s.store_name, "c": s.city, "r": s.region, "la": float(s.latitude),
                     "lo": float(s.longitude), "o": s.opened_on.isoformat(),
                     "cl": s.closed_on.isoformat() if s.closed_on else None},
                )  # fmt: skip
            for t in self.master.tills:
                c.execute(
                    text("INSERT INTO ref_till (store_id, till_id, active_from, active_to) VALUES (:s, :t, :f, :to)"),
                    {"s": t.store_id, "t": t.till_id, "f": t.active_from.isoformat(),
                     "to": t.active_to.isoformat() if t.active_to else None},
                )  # fmt: skip
            for sc in self.master.store_closures:
                c.execute(
                    text(
                        "INSERT INTO ref_store_closure (store_id, business_date, reason) VALUES (:s, :d, :r)"
                    ),
                    {"s": sc.store_id, "d": sc.business_date.isoformat(), "r": sc.reason},
                )
            for st, tl, d, reason in self.master.till_closures:
                c.execute(
                    text(
                        "INSERT INTO ref_till_closure (store_id, till_id, business_date, reason) VALUES (:s, :t, :d, :r)"
                    ),
                    {"s": st, "t": tl, "d": d.isoformat(), "r": reason},
                )

    def generate(self) -> None:
        prices = build_prices(self.seed)
        for store in self.master.stores:
            closures = self.master.closure_dates(store.store_id)
            for till in self.master.tills_of(store.store_id):
                for off in range(self.profile.days):
                    day = self.profile.start_date + timedelta(days=off)
                    if not store_trades(store, closures, day) or not till_active(till, day):
                        continue
                    td = simulate_till_day(
                        self.seed, store.store_id, till.till_id, day, False, prices
                    )
                    totals = compute_totals(td)
                    self.truth[(store.store_id, till.till_id, day)] = TillDayData(
                        store.store_id,
                        till.till_id,
                        day,
                        file_name(td),
                        render_file(td, totals),
                        totals,
                    )

    def slot_of(self, day: date) -> int:
        return (day - self.profile.start_date).days

    def put(self, slot: int, name: str, data: bytes) -> None:
        self.deliveries.setdefault(slot, []).append((name, data))

    # ---------------------------------------------------------------- fault planning
    def plan(self) -> None:
        by_sd: dict[tuple[str, date], list[TillDayData]] = {}
        for (s, _t, d), td in sorted(self.truth.items()):
            by_sd.setdefault((s, d), []).append(td)
        candidates = [k for k, v in sorted(by_sd.items()) if len(v) >= 3]
        self.rng.shuffle(candidates)
        kinds = self.rng.choices(
            list(self.weights), weights=list(self.weights.values()), k=self.n_faults
        )
        kinds[: len(self.required)] = self.required[: self.n_faults]
        used: set[tuple[str, date]] = set()
        skipped: set[tuple[str, int]] = (
            set()
        )  # (store, slot) already planned, base delivery handled by the fault
        pool = iter(candidates)
        for kind in kinds:
            while True:
                try:
                    store, day = next(pool)
                except StopIteration:
                    raise SystemExit(
                        f"not enough distinct store-days for {self.n_faults} faults on profile {self.profile.name}"
                    ) from None
                if (store, day) in used:
                    continue
                if kind == "OUT_OF_ORDER" and (
                    (store, day + timedelta(days=1)) in used
                    or (store, day + timedelta(days=1)) not in by_sd
                ):
                    continue
                break
            used.add((store, day))
            tills = by_sd[(store, day)]
            till = tills[self.rng.randrange(len(tills))]
            fault = Fault(kind, store, day, till.till)
            if kind == "TRUNCATED_CLEAN" and len(self.faults) < len(self.required):
                fault.notes["leave_open"] = True  # dataset build: keep one truncated day open
            if kind == "OUT_OF_ORDER":
                used.add((store, day + timedelta(days=1)))
            self.faults.append(fault)
            self._apply(fault, till, by_sd, skipped)
        self.skip_base = skipped
        self.used = used

    def _apply(
        self,
        f: Fault,
        till: TillDayData,
        by_sd: dict[tuple[str, date], list[TillDayData]],
        skipped: set[tuple[str, int]],
    ) -> None:
        slot = self.slot_of(f.day)
        key = (till.store, till.till, till.day)
        skip = self.base_skip
        if f.kind == "DUPLICATE_EXACT":
            self.put(slot + 1, "dup_" + till.name, till.data)
        elif f.kind == "DUPLICATE_REEXPORT":
            data = apply_transforms(
                till.data,
                [
                    {
                        "op": "header",
                        "set": {
                            "5": "02",
                            "6": f"{(f.day + timedelta(days=2)).isoformat()}T01:00:00+05:30",
                            "7": "POSX-9.9",
                        },
                    }
                ],
            )
            self.put(slot + 1, till.name.replace("_01.psv", "_02.psv"), data)
        elif f.kind == "LATE":
            skip.add(key)
            self.put(slot + LATE_SLOTS, till.name, till.data)
        elif f.kind in ("TRUNCATED_MIDROW", "TRUNCATED_CLEAN"):
            skip.add(key)
            ops = (
                [{"op": "drop_record", "record": "Z"}]
                if f.kind == "TRUNCATED_CLEAN"
                else [
                    {
                        "op": "truncate_midrow",
                        "line": 3 + self.rng.randrange(max(1, till.totals.line_count // 2)),
                    }
                ]
            )
            self.put(slot, till.name, apply_transforms(till.data, ops))
            if not f.notes.get("leave_open"):
                self.put(slot + 2, till.name, till.data)  # the complete resend
        elif (
            f.kind == "CASH_MISMATCH"
        ):  # generated datasets only: a payment differs from the till's own totals
            skip.add(key)
            self.put(
                slot,
                till.name,
                apply_transforms(
                    till.data, [{"op": "amend", "record": "P", "nth": 1, "add": {"4": 100}}]
                ),
            )
        elif f.kind == "MISSING":
            skip.add(key)
        elif f.kind == "CONFLICT":
            data = apply_transforms(
                till.data,
                [
                    {"op": "header", "set": {"5": "02"}},
                    {
                        "op": "amend",
                        "record": "L",
                        "nth": 1,
                        "where": {"4": "SALE", "6": "1", "8": "0"},
                        "add": {"7": 100, "9": 100},
                    },
                ],
            )
            self.put(slot + 1, till.name.replace("_01.psv", "_02.psv"), data)
        elif f.kind == "TRAILER_TAMPER":
            skip.add(key)
            self.put(
                slot,
                till.name,
                apply_transforms(
                    till.data,
                    [{"op": "amend", "record": "Z", "add": {"4": 1000, "7": 1000, "8": 1000}}],
                ),
            )
        elif f.kind == "BAD_HEADER":
            variant = self.rng.choice(["version", "name", "fields"])
            ops = {"version": [{"op": "header", "set": {"1": "2.0"}}], "name": [{"op": "header", "set": {"3": "T99"}}],
                   "fields": [{"op": "header", "drop_last": True}]}[variant]  # fmt: skip
            bad = apply_transforms(till.data, ops)
            f.notes = {"sha": hashlib.sha256(bad).hexdigest(), "variant": variant}
            self.put(slot, "bad_" + till.name, bad)
        elif f.kind == "OUT_OF_ORDER":
            nxt = f.day + timedelta(days=1)
            for td in by_sd[(f.store, f.day)]:
                skip.add((td.store, td.till, td.day))
                self.put(slot + 1, td.name, td.data)
            for td in by_sd[(f.store, nxt)]:
                skip.add((td.store, td.till, td.day))
                self.put(slot, td.name, td.data)
        self.add_checks(f, till)

    # ---------------------------------------------------------------- checks
    def q(self, sql: str, **p: object) -> list[tuple[Any, ...]]:
        with self.readonly.connect() as c:
            return [tuple(r) for r in c.execute(text(sql), p)]

    def state(self, store: str, day: date) -> tuple[Any, ...] | None:
        rows = self.q(
            "SELECT status, overdue, under_review FROM recon_store_day_state WHERE store_id = :s AND business_date = :d",
            s=store,
            d=day.isoformat(),
        )
        return rows[0] if rows else None

    def reasons(self, store: str, day: date) -> list[str]:
        rows = self.q(
            "SELECT reason_codes FROM recon_quarantine_case WHERE store_id = :s AND business_date = :d AND status = 'OPEN'",
            s=store,
            d=day.isoformat(),
        )
        return json.loads(rows[0][0]) if rows else []

    def add_checks(self, f: Fault, till: TillDayData) -> None:
        slot = self.slot_of(f.day)
        if f.kind in ("TRUNCATED_MIDROW", "TRUNCATED_CLEAN"):

            def interim() -> None:
                f.interim_ok = (self.state(f.store, f.day) or ("",))[
                    0
                ] == "QUARANTINED" and "R01" in self.reasons(f.store, f.day)

            self.checks.setdefault(slot, []).append(interim)
        elif f.kind == "CONFLICT":

            def interim() -> None:
                core = self.q(
                    "SELECT COALESCE(sum(line_amount_paise), 0) FROM core_txn_line WHERE store_id = :s AND till_id = :t AND business_date = :d",
                    s=f.store,
                    t=till.till,
                    d=f.day.isoformat(),
                )[0][0]
                f.interim_ok = (
                    (self.state(f.store, f.day) or ("",))[0] == "QUARANTINED"
                    and "R08" in self.reasons(f.store, f.day)
                    and core == till.totals.net
                )

            self.checks.setdefault(slot + 1, []).append(interim)
        elif f.kind == "TRAILER_TAMPER":

            def interim() -> None:
                f.interim_ok = (self.state(f.store, f.day) or ("",))[0] == "QUARANTINED" and bool(
                    set(self.reasons(f.store, f.day)) & {"R02", "R05", "R06"}
                )

            self.checks.setdefault(slot, []).append(interim)
        elif f.kind == "MISSING":

            def interim() -> None:
                st = self.state(f.store, f.day)
                f.interim_ok = st is not None and st[0] == "PROVISIONAL" and st[1] == 1

            self.checks.setdefault(slot + 3, []).append(
                interim
            )  # cutoff D+2 06:00 passed at slot D+3
        elif f.kind == "LATE":

            def interim() -> None:
                st = self.state(f.store, f.day)
                f.interim_ok = st is not None and st[0] == "PROVISIONAL"

            self.checks.setdefault(slot + 1, []).append(interim)

    def final_verdict(self, f: Fault) -> None:
        s, d = f.store, f.day
        st = self.state(s, d)
        status = st[0] if st else None
        restated = self.q(
            "SELECT reason_code FROM publish_restatement WHERE store_id = :s AND business_date = :d",
            s=s,
            d=d.isoformat(),
        )
        day_truth = sum(
            td.totals.net for (ss, _t, dd), td in self.truth.items() if ss == s and dd == d
        )
        net_rows = self.q(
            "SELECT net_sales_paise FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d AND superseded_at IS NULL",
            s=s,
            d=d.isoformat(),
        )
        net = net_rows[0][0] if net_rows else None
        k = f.kind
        if k == "DUPLICATE_EXACT":
            replays = self.q(
                "SELECT count(*) FROM landing_file_receipt WHERE is_replay = 1 AND received_name = :n",
                n="dup_" + self.truth[(s, f.till, d)].name,
            )[0][0]  # type: ignore[index]
            f.ok, f.actual = (
                replays == 1 and not restated and net == day_truth,
                f"replays={replays} restatements={len(restated)}",
            )
        elif k == "DUPLICATE_REEXPORT":
            conflicts = self.q(
                "SELECT count(*) FROM core_key_conflict WHERE store_id = :s AND business_date = :d",
                s=s,
                d=d.isoformat(),
            )[0][0]
            f.ok, f.actual = (
                conflicts == 0 and not restated and net == day_truth,
                f"conflicts={conflicts} restatements={len(restated)}",
            )
        elif k == "LATE":
            f.ok = (
                bool(f.interim_ok)
                and net == day_truth
                and any(r[0] == "LATE_FILE" for r in restated)
            )
            f.actual = f"interim={f.interim_ok} final_net_ok={net == day_truth} restatements={[r[0] for r in restated]}"
        elif k in ("TRUNCATED_MIDROW", "TRUNCATED_CLEAN"):
            f.ok = bool(f.interim_ok) and status in ("PROVISIONAL", "FINAL") and net == day_truth
            f.actual = f"interim_quarantined={f.interim_ok} final_status={status} final_net_ok={net == day_truth}"
        elif k == "MISSING":
            f.ok = bool(f.interim_ok) and status != "FINAL"
            f.actual = f"overdue_provisional_at_cutoff={f.interim_ok} final_status={status}"
        elif k == "CONFLICT" or k == "TRAILER_TAMPER":
            f.ok, f.actual = (
                bool(f.interim_ok) and status == "QUARANTINED",
                f"interim={f.interim_ok} final_status={status}",
            )
        elif k == "BAD_HEADER":
            rows = self.q(
                "SELECT status, reject_code FROM landing_source_file WHERE sha256 = :h",
                h=f.notes["sha"],
            )
            f.ok = bool(rows) and rows[0][0] == "REJECTED" and str(rows[0][1]).startswith("F")
            f.actual = f"{rows[0] if rows else 'file not registered'} ({f.notes['variant']})"
        elif k == "OUT_OF_ORDER":
            nxt = d + timedelta(days=1)
            nxt_truth = sum(
                td.totals.net for (ss, _t, dd), td in self.truth.items() if ss == s and dd == nxt
            )
            r2 = self.q(
                "SELECT count(*) FROM publish_restatement WHERE store_id = :s AND business_date IN (:a, :b)",
                s=s,
                a=d.isoformat(),
                b=nxt.isoformat(),
            )[0][0]
            n2 = self.q(
                "SELECT net_sales_paise FROM publish_store_day_sales WHERE store_id = :s AND business_date = :d AND superseded_at IS NULL",
                s=s,
                d=nxt.isoformat(),
            )
            f.ok = net == day_truth and bool(n2) and n2[0][0] == nxt_truth and r2 == 0
            f.actual = f"both_days_correct={net == day_truth and bool(n2) and n2[0][0] == nxt_truth} restatements={r2}"

    # ---------------------------------------------------------------- run
    def deliver(self, slot: int) -> None:
        self.clock.set(self.t0 + timedelta(days=1 + slot, minutes=5))
        names: list[tuple[str, bytes]] = []
        for name, data in self.deliveries.get(slot, []):
            (self.incoming / name).write_bytes(data)
            names.append((name, data))
        if names:
            ingest_incoming(
                self.pipeline, self.incoming, self.archive, self.clock, code_version=CODE_VERSION
            )
            self.delivered_log.extend(names)
        run_finalise(self.pipeline, self.clock, code_version=CODE_VERSION)
        for check in self.checks.get(slot, []):
            check()

    def deliver_all(self, last_slot: int) -> None:
        """Deliver slots 0..last_slot (no replay, backfill or verdicts): the dataset build."""
        for slot in range(last_slot + 1):
            self.deliver(slot)

    def schedule_base(self) -> None:
        for (s, t, d), td in sorted(self.truth.items()):
            if (s, t, d) not in self.base_skip:
                self.put(self.slot_of(d), td.name, td.data)

    def run(self) -> dict[str, Any]:
        t_start = time.perf_counter()
        self.base_skip: set[tuple[str, str, date]] = set()
        self.seed_master()
        self.generate()
        self.plan()
        self.schedule_base()
        for slot in range(self.slots):
            self.deliver(slot)
        timings: dict[str, float] = {"ingest_total_s": round(time.perf_counter() - t_start, 1)}
        # full archive replay: every delivered file again, under new names; nothing may change
        before = db_fingerprint(self.pipeline)
        for i, (name, data) in enumerate(self.delivered_log):
            (self.incoming / f"replay{i:06d}_{name}").write_bytes(data)
        self.clock.advance(timedelta(days=1))
        ingest_incoming(
            self.pipeline,
            self.incoming,
            self.archive,
            self.clock,
            code_version=CODE_VERSION,
            mode="REPLAY",
        )
        run_finalise(self.pipeline, self.clock, code_version=CODE_VERSION)
        replay_unchanged = db_fingerprint(self.pipeline) == before
        # 30-day backfills over the last 30 business dates
        last = self.profile.start_date + timedelta(days=self.profile.days - 1)
        first = max(self.profile.start_date, last - timedelta(days=29))
        for mode in ("REPUBLISH", "REINGEST"):
            fp = db_fingerprint(self.pipeline)
            t0 = time.perf_counter()
            bid = create_backfill(
                self.pipeline,
                self.clock,
                from_date=first,
                to_date=last,
                mode=mode,
                requested_by="chaos",
            )
            run_backfill(self.pipeline, self.clock, bid, code_version=CODE_VERSION)
            timings[f"backfill_{mode.lower()}_30d_s"] = round(time.perf_counter() - t0, 2)
            timings[f"backfill_{mode.lower()}_unchanged"] = float(
                db_fingerprint(self.pipeline) == fp
            )
        for f in self.faults:
            self.final_verdict(f)
        return self.scorecard(replay_unchanged, timings)

    # ---------------------------------------------------------------- scorecard
    def scorecard(self, replay_unchanged: bool, timings: dict[str, float]) -> dict[str, Any]:
        truth_by_sd: dict[tuple[str, str], int] = Counter()
        txn_by_sd: dict[tuple[str, str], int] = Counter()
        missing = {(f.store, f.till, f.day) for f in self.faults if f.kind == "MISSING"}
        for (s, t, d), td in self.truth.items():
            if (s, t, d) in missing:
                continue
            truth_by_sd[(s, d.isoformat())] += td.totals.net
            txn_by_sd[(s, d.isoformat())] += td.totals.txn_count
        pubs = self.q(
            "SELECT p.store_id, p.business_date, p.version, p.net_sales_paise, p.txn_count, p.is_override "
            "FROM publish_store_day_sales p WHERE p.superseded_at IS NULL"
        )
        wrong = pub_txn = truth_txn = 0
        for s, d, v, net, txn, ov in pubs:
            tills = [
                r[0]
                for r in self.q(
                    "SELECT DISTINCT till_id FROM publish_figure_lineage WHERE store_id = :s AND business_date = :d AND version = :v",
                    s=s,
                    d=d,
                    v=v,
                )
            ]
            want = sum(self.truth[(s, t, date.fromisoformat(d))].totals.net for t in tills)
            want_txn = sum(
                self.truth[(s, t, date.fromisoformat(d))].totals.txn_count for t in tills
            )
            pub_txn += txn
            truth_txn += want_txn
            if not ov and net != want:
                wrong += 1
        evaluated = self.q("SELECT count(*) FROM recon_store_day_state")[0][0]
        passing = self.q(
            "SELECT count(*) FROM recon_store_day_state WHERE status IN ('PROVISIONAL', 'FINAL')"
        )[0][0]
        faulty = {(f.store, f.day.isoformat()) for f in self.faults} | {
            (f.store, (f.day + timedelta(days=1)).isoformat())
            for f in self.faults
            if f.kind == "OUT_OF_ORDER"
        }
        clean_q = [
            r
            for r in self.q(
                "SELECT store_id, business_date FROM recon_store_day_state WHERE status = 'QUARANTINED'"
            )
            if (r[0], r[1]) not in faulty
        ]
        clean_total = sum(
            1
            for (s, _t, d) in {(k[0], k[1], k[2]) for k in self.truth}
            if (s, d.isoformat()) not in faulty
        )
        clean_total = len({(s, d) for (s, _t, d) in self.truth if (s, d.isoformat()) not in faulty})
        breaking = [
            f
            for f in self.faults
            if f.kind
            in ("TRUNCATED_MIDROW", "TRUNCATED_CLEAN", "CONFLICT", "TRAILER_TAMPER", "BAD_HEADER")
        ]
        caught = sum(1 for f in breaking if (f.ok if f.kind == "BAD_HEADER" else f.interim_ok))
        restated = self.q(
            "SELECT store_id, business_date, to_version, new_net_paise FROM publish_restatement"
        )
        restated_ok = 0
        for s, d, v, new in restated:
            tills = [
                r[0]
                for r in self.q(
                    "SELECT DISTINCT till_id FROM publish_figure_lineage WHERE store_id = :s AND business_date = :d AND version = :v",
                    s=s,
                    d=d,
                    v=v,
                )
            ]
            restated_ok += new == sum(
                self.truth[(s, t, date.fromisoformat(d))].totals.net for t in tills
            )
        versions = self.q(
            "SELECT store_id, business_date, version, net_sales_paise FROM publish_store_day_sales"
        )
        lineage_ok = sum(
            1
            for s, d, v, net in versions
            if self.q(
                "SELECT COALESCE(sum(net_paise), 0) FROM publish_figure_lineage WHERE store_id = :s AND business_date = :d AND version = :v",
                s=s,
                d=d,
                v=v,
            )[0][0]
            == net
        )
        with self.readonly.connect() as c:
            violations = check_all(c)
        broken = {v.invariant for v in violations}
        naive = naive_publish(self.delivered_log[: len(self.delivered_log) - 0])
        naive_wrong = sum(
            1 for k, (net, _t) in naive.items() if k in truth_by_sd and net != truth_by_sd[k]
        )
        naive_txn = sum(t for _k, (_n, t) in naive.items())
        by_fault = []
        for kind in WEIGHTS:
            mine = [f for f in self.faults if f.kind == kind]
            if not mine:
                continue
            bad = [f for f in mine if not f.ok]
            by_fault.append({"fault": kind, "injected": len(mine), "handled": len(mine) - len(bad), "expected": EXPECTED[kind],
                             "actual": EXPECTED[kind] if not bad else f"{len(bad)} mismatched, e.g. {bad[0].store} {bad[0].day}: {bad[0].actual}"})  # fmt: skip
        handled = sum(1 for f in self.faults if f.ok)
        n_den = len(pubs)
        return {
            "seed": self.seed,
            "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "profile": self.profile.name,
            "days": self.profile.days,
            "weights": WEIGHTS,
            "faults_injected": len(self.faults),
            "faults_handled_correctly": handled,
            "handling_rate_pct": pct(handled, len(self.faults)),
            "invariants_passed": 6 - len(broken),
            "invariants_total": 6,
            "invariant_violations": [str(v) for v in violations][:20],
            "by_fault": by_fault,
            "baseline_naive": {
                "wrong_published_store_days": naive_wrong,
                "published_store_days": len(naive),
                "published_txn_count": naive_txn,
                "truth_txn_count": sum(txn_by_sd.values()),
            },
            "metrics": {
                "wrong_published_store_days": wrong,
                "published_store_days": n_den,
                "duplicate_transaction_rate_pct_after_replay": pct(
                    max(0, pub_txn - truth_txn), truth_txn
                ),
                "replay_changed_nothing": replay_unchanged,
                "reconciliation_pass_rate_pct": pct(passing, evaluated),
                "quarantine_recall_pct": pct(caught, len(breaking)),
                "false_quarantine_rate_pct": pct(len(clean_q), clean_total),
                "false_quarantines": len(clean_q),
                "clean_store_days": clean_total,
                "restatement_correctness_pct": pct(restated_ok, len(restated)),
                "restatements": len(restated),
                "lineage_completeness_pct": pct(lineage_ok, len(versions)),
            },
            "timings": timings,
        }

    def close(self) -> None:
        for e in (self.admin, self.pipeline, self.readonly):
            e.dispose()


def gate(card: dict[str, Any]) -> list[str]:
    """Plan 15.3 gates; returns the failed ones (empty = pass)."""
    m, failed = card["metrics"], []
    if m["wrong_published_store_days"] != 0:
        failed.append(f"wrong-published store-days = {m['wrong_published_store_days']} (gate 0)")
    if m["duplicate_transaction_rate_pct_after_replay"] != "0.0" or not m["replay_changed_nothing"]:
        failed.append("replay changed data or duplicate rate != 0")
    if m["quarantine_recall_pct"] != "100.0":
        failed.append(f"quarantine recall {m['quarantine_recall_pct']}% (gate 100)")
    if m["false_quarantines"] != 0:
        failed.append(f"false quarantines = {m['false_quarantines']} (gate 0)")
    if m["restatement_correctness_pct"] != "100.0":
        failed.append(f"restatement correctness {m['restatement_correctness_pct']}% (gate 100)")
    if m["lineage_completeness_pct"] != "100.0":
        failed.append(f"lineage completeness {m['lineage_completeness_pct']}% (gate 100)")
    if card["invariants_passed"] != card["invariants_total"]:
        failed.append(f"invariants {card['invariants_passed']}/{card['invariants_total']}")
    if card["faults_handled_correctly"] != card["faults_injected"]:
        failed.append(
            f"faults handled {card['faults_handled_correctly']}/{card['faults_injected']}"
        )
    return failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="chaos")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--faults", type=int, default=200)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="eval")
    ap.add_argument(
        "--days", type=int, default=None, help="shorten the profile window (smoke runs)"
    )
    ap.add_argument("--out", type=Path, default=SCORECARD_DIR)
    args = ap.parse_args(argv)
    profile = PROFILES[args.profile]
    if args.days:
        profile = dataclasses.replace(profile, days=args.days)
    with tempfile.TemporaryDirectory(prefix="chaos-") as tmp:
        run = Chaos(profile, args.seed, args.faults, Path(tmp))
        try:
            card = run.run()
        finally:
            run.close()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"chaos_seed{args.seed}.json"
    path.write_text(json.dumps(card, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    failed = gate(card)
    print(f"[chaos] seed={args.seed} profile={profile.name} faults={card['faults_injected']} handled={card['faults_handled_correctly']} "
          f"wrong_published={card['metrics']['wrong_published_store_days']} naive_wrong={card['baseline_naive']['wrong_published_store_days']} -> {path}")  # fmt: skip
    for f in failed:
        print(f"[chaos] GATE FAIL: {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
