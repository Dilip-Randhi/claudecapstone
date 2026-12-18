"""Scenario runner (T09): drives the REAL ingest + merge code for each scenario and checks expectations.

Every scenario gets a fresh SQLite database (migrated by ``posrecon.db.init``), an incoming and an
archive directory, and a ``ManualClock``. Only assertions the current code can prove are evaluated; items
that need reconciliation, state, publication, backfill or release (T10-T16) are declared ``pending`` in
the YAML and reported PENDING, never PASS. Format: docs/reference/scenario-format.md.

Exit code: 0 if 25 valid scenario files exist and none FAILS (``--strict``: and none is PENDING).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import text

from eval.filebuild import BuiltFile, build_file
from eval.scenario import EXECUTABLE_ACTIONS, SCENARIO_IDS, Scenario, load_scenarios
from posrecon.backfill import BackfillInterrupted, create_backfill, run_backfill
from posrecon.clock import IST, ManualClock
from posrecon.db.engine import create_db_engine, transaction
from posrecon.db.init import init_database
from posrecon.db.roles import DbRole
from posrecon.ingest.registry import IngestResult, ingest_incoming
from posrecon.ops.fingerprint import db_fingerprint
from posrecon.ops.invariants import check_all
from posrecon.publish.publish import figures_as_of
from posrecon.recon.finalise import record_till_closure, remove_till_closure, run_finalise
from posrecon.recon.release import run_release_command, submit_release

SCENARIO_DIR = Path(__file__).parent / "scenarios"
CODE_VERSION = "scenario-runner"

_TEMPLATE = re.compile(r"\$\{(\w+)\.(\w+)(?:([+-])(\d+))?\}")  # ${file.truth_field[+-N]}

PASS, FAIL, PENDING = "PASS", "FAIL", "PENDING"

# Business content of core (no file ids, run ids or load timestamps): used to compare two runs that
# delivered the same files in a different order.
_CONTENT_SQL = (
    "SELECT 'L', store_id, till_id, business_date, txn_no, line_no, txn_ts, txn_type, sku, qty, "
    "unit_price_paise, discount_paise, line_amount_paise, content_hash FROM core_txn_line",
    "SELECT 'P', store_id, till_id, business_date, txn_no, tender_seq, tender_type, amount_paise, "
    "content_hash FROM core_txn_payment",
    "SELECT 'Z', store_id, till_id, business_date, record_count, txn_count, line_count, "
    "sales_paise, returns_paise, discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, "
    "content_hash FROM core_till_trailer",
    "SELECT 'C', entity, store_id, till_id, business_date, natural_key, incoming_hash, resolution "
    "FROM core_key_conflict",
)


@dataclass(frozen=True)
class Check:
    description: str
    ok: bool
    detail: str = ""


@dataclass
class ScenarioResult:
    id: str
    title: str
    status: str
    checks: list[Check] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    fingerprint: str = ""
    error: str = ""

    @property
    def passed_checks(self) -> int:
        return sum(c.ok for c in self.checks)

    def summary(self) -> dict[str, object]:
        """Deterministic, comparable view (used by the determinism test)."""
        return {
            "id": self.id,
            "status": self.status,
            "checks": [(c.description, c.ok, c.detail) for c in self.checks],
            "fingerprint": self.fingerprint,
            "error": self.error,
        }


class _Run:
    """One execution of one scenario against a fresh database."""

    def __init__(self, sc: Scenario, workdir: Path, template: Path, reverse: bool = False) -> None:
        self.sc = sc
        self.reverse = reverse
        self.incoming = workdir / "incoming"
        self.archive = workdir / "archive"
        self.incoming.mkdir(parents=True)
        db_path = workdir / "posrecon.db"
        shutil.copyfile(template, db_path)
        self.admin = create_db_engine(db_path, DbRole.ADMIN)
        self.pipeline = create_db_engine(db_path, DbRole.PIPELINE)
        self.readonly = create_db_engine(db_path, DbRole.READONLY)
        self.api = create_db_engine(db_path, DbRole.API)
        self.backfill_id = 0
        self.clock = ManualClock(datetime.fromisoformat(sc.clock_start))
        self.built: dict[str, BuiltFile] = {
            fid: build_file(sc.seed, spec) for fid, spec in sc.files.items()
        }
        self.delivered: dict[str, bytes] = {}  # name -> original bytes, for replay_archive
        self.step_results: dict[str, dict[str, IngestResult]] = {}
        self.step_fp: dict[str, str] = {}
        self.checks: list[Check] = []
        self._seed_master()

    def close(self) -> None:
        for e in (self.admin, self.pipeline, self.readonly, self.api):
            e.dispose()

    def _seed_master(self) -> None:
        with transaction(self.admin) as conn:
            for store in self.sc.master:
                conn.execute(
                    text(
                        "INSERT INTO ref_store (store_id, store_name, city, region, latitude, "
                        "longitude, opened_on) VALUES (:s, :n, 'Mumbai', 'West', 19.076, 72.8777, "
                        ":o)"
                    ),
                    {"s": store["id"], "n": f"Scenario {store['id']}", "o": store["opened_on"]},
                )
                for till in store["tills"]:
                    spec = till if isinstance(till, dict) else {"id": till}
                    conn.execute(
                        text(
                            "INSERT INTO ref_till (store_id, till_id, active_from, active_to) "
                            "VALUES (:s, :t, :f, :to)"
                        ),
                        {
                            "s": store["id"],
                            "t": spec["id"],
                            "f": str(spec.get("active_from", store["opened_on"])),
                            "to": str(spec["active_to"]) if spec.get("active_to") else None,
                        },
                    )

    # ------------------------------------------------------------------ execution
    def execute(self) -> None:
        steps = list(self.sc.steps)
        if self.reverse:
            steps.reverse()
        for step in steps:
            if "action" in step:
                if step["action"].get("kind") not in EXECUTABLE_ACTIONS:
                    continue  # not executable yet (backfill, release): the scenario declares it pending
                if "at" in step:
                    self.clock.set(datetime.fromisoformat(str(step["at"])))
                self._run_action(step)
                continue
            if "at" in step:
                self.clock.set(datetime.fromisoformat(str(step["at"])))
            self._run_step(step)

    def _run_action(self, step: dict[str, Any]) -> None:
        """Execute a T13 action: finalise run, till closure recorded / removed (master data = admin role)."""
        act = step["action"]
        kind = act["kind"]
        self.clock.advance(timedelta(seconds=1))
        if kind == "finalise":
            run_finalise(self.pipeline, self.clock, code_version=CODE_VERSION)
        elif (
            kind == "release"
        ):  # T15: the single OPEN case of the scenario, executed as the approver
            (case_id,) = self.query(
                "SELECT case_id FROM recon_quarantine_case WHERE status = 'OPEN'"
            )[0]
            command_id = submit_release(  # API role: ops_command + audit row
                self.api, self.clock, case_id=int(case_id), action=str(act["decision"]),
                actor=str(act.get("actor", "approver.scenario")), note=str(act["note"]),
            )  # fmt: skip
            run_release_command(self.pipeline, self.clock, command_id, code_version=CODE_VERSION)
        elif kind in ("backfill", "backfill_resume"):  # T16
            if kind == "backfill":
                today = self.clock.now().astimezone(IST).date()
                self.backfill_id = create_backfill(
                    self.pipeline, self.clock, mode=str(act["mode"]), requested_by="scenario",
                    from_date=today - timedelta(days=int(act["days"]) - 1), to_date=today,
                )  # fmt: skip
            with contextlib.suppress(
                BackfillInterrupted
            ):  # killed on purpose; the next action resumes
                run_backfill(
                    self.pipeline, self.clock, self.backfill_id, code_version=CODE_VERSION,
                    kill_after=act.get("kill_after_checkpoints"),
                )  # fmt: skip
        elif kind == "record_till_closure":
            record_till_closure(
                self.admin,
                str(act["store"]),
                str(act["till"]),
                str(act["date"]),
                str(act.get("reason", "scenario: till did not trade")),
            )
        else:  # remove_till_closure
            remove_till_closure(self.admin, str(act["store"]), str(act["till"]), str(act["date"]))
        self.step_results[step["id"]] = {}
        self.step_fp[step["id"]] = db_fingerprint(self.pipeline)
        self.evaluate(step["expect"], step["id"], {})

    def _run_step(self, step: dict[str, Any]) -> None:
        names: dict[str, str] = {}  # file id -> delivered name (for result assertions)
        if step.get("replay_archive"):
            for name, data in sorted(self.delivered.items()):
                (self.incoming / name).write_bytes(data)
        for drop in step.get("drop") or []:
            fid, name = (drop["file"], drop.get("as")) if isinstance(drop, dict) else (drop, None)
            built = self.built[fid]
            name = str(name or built.name)
            names[fid] = name
            (self.incoming / name).write_bytes(built.data)
            self.delivered[name] = built.data
        self.clock.advance(timedelta(seconds=1))
        batch = ingest_incoming(
            self.pipeline, self.incoming, self.archive, self.clock, code_version=CODE_VERSION
        )
        self.step_results[step["id"]] = {r.original_name: r for r in batch.results}
        self.step_fp[step["id"]] = db_fingerprint(self.pipeline)
        self.evaluate(step["expect"], step["id"], names)

    # ------------------------------------------------------------------ assertions
    def add(self, description: str, ok: bool, detail: str = "") -> None:
        self.checks.append(Check(description, ok, "" if ok else detail))

    def query(self, sql: str, **params: object) -> list[list[Any]]:
        with self.readonly.connect() as conn:
            return [list(r) for r in conn.execute(text(sql), params)]

    def evaluate(self, expect: dict[str, Any], where: str, names: dict[str, str] | None) -> None:
        handlers: dict[str, Callable[[Any, str, dict[str, str]], None]] = {
            "results": self._results,
            "counts": self._counts,
            "core_matches_truth": self._truth,
            "fingerprint": self._fingerprint,
            "sql": self._sql,
            "invariants": self._invariants,
            "as_of": self._as_of,
        }
        for key, value in expect.items():
            if key == "order_independent":
                continue  # evaluated by run_scenario (needs a second run)
            handlers[key](value, where, names or {})

    def _results(self, expected: list[dict[str, Any]], where: str, names: dict[str, str]) -> None:
        got = self.step_results[where]
        for exp in expected:
            name = names[exp["file"]]
            res = got.get(name)
            tag = f"{where}: result of {name}"
            if res is None:
                self.add(tag, False, "file was not ingested")
                continue
            actual = {
                "status": res.status,
                "reject_code": res.reject_code,
                "is_replay": res.is_replay,
                "affected_count": len(res.affected),
            }
            for key in ("status", "reject_code", "is_replay", "affected_count"):
                if key in exp:
                    self.add(
                        f"{tag} {key}={exp[key]}", actual[key] == exp[key], f"got {actual[key]}"
                    )

    def _counts(self, expected: dict[str, int], where: str, names: dict[str, str]) -> None:
        for table, n in expected.items():
            if not table.replace("_", "").isalnum():
                raise ValueError(f"bad table name {table!r}")
            got = self.query(f"SELECT count(*) FROM {table}")[0][0]  # nosec B608
            self.add(f"{where}: {table} has {n} rows", got == n, f"got {got}")

    def _fingerprint(self, expected: dict[str, str], where: str, names: dict[str, str]) -> None:
        for kind, step_id in expected.items():
            same = self.step_fp[where] == self.step_fp[step_id]
            if kind == "unchanged_since":
                self.add(f"{where}: db fingerprint unchanged since {step_id}", same, "it changed")
            elif kind == "changed_since":
                self.add(f"{where}: db fingerprint changed since {step_id}", not same, "same")
            else:
                raise ValueError(f"unknown fingerprint check {kind!r}")

    def _invariants(self, expected: object, where: str, names: dict[str, str]) -> None:
        """I1-I6 (``posrecon.ops.invariants``) all hold."""
        with self.pipeline.connect() as conn:
            violations = [str(v) for v in check_all(conn)]
        self.add(f"{where}: invariants I1-I6 hold", not violations, "; ".join(violations))

    def _as_of(self, expected: list[dict[str, Any]], where: str, names: dict[str, str]) -> None:
        """``figures_as_of`` at an instant returns exactly the listed versions (``[]`` = nothing published)."""
        for item in expected:
            at = datetime.fromisoformat(str(item["at"]))
            with self.pipeline.connect() as conn:
                got = figures_as_of(conn, at)
            tags = [(r["store_id"], r["business_date"], r["version"], r["status"]) for r in got]
            want = [tuple(w) for w in item["versions"]]
            self.add(f"{where}: as-of {item['at']} returns {want}", tags == want, f"got {tags}")

    def _subst(self, text_: str) -> str:
        """Replace ``${fileid.field+N}`` with ground-truth integers (docs/reference/scenario-format.md)."""

        def one(m: re.Match[str]) -> str:
            value = int(getattr(self.built[m[1]].truth, m[2]))
            if m[3]:
                value += int(m[4]) if m[3] == "+" else -int(m[4])
            return str(value)

        return _TEMPLATE.sub(one, text_)

    def _sql(self, expected: list[dict[str, Any]], where: str, names: dict[str, str]) -> None:
        for item in expected:
            query = self._subst(item["query"])
            got = self.query(query)
            want = [
                [
                    int(self._subst(v)) if isinstance(v, str) and _TEMPLATE.fullmatch(v) else v
                    for v in r
                ]
                for r in item["rows"]
            ]
            self.add(f"{where}: {item.get('why', item['query'])}", got == want, f"got {got}")

    def _truth(self, fids: list[str], where: str, names: dict[str, str]) -> None:
        for fid in fids:
            b = self.built[fid]
            t = b.truth
            p = {"s": b.store, "t": b.till, "d": b.business_date}
            line = self.query(
                "SELECT count(*), count(DISTINCT txn_no), coalesce(sum(line_amount_paise), 0), "
                "coalesce(sum(CASE WHEN line_amount_paise > 0 THEN line_amount_paise END), 0), "
                "coalesce(sum(discount_paise), 0) FROM core_txn_line WHERE store_id = :s AND till_id = :t AND business_date = :d",
                **p,
            )[0]
            pay = dict(
                self.query(
                    "SELECT tender_type, sum(amount_paise) FROM core_txn_payment WHERE store_id = :s AND till_id = :t AND business_date = :d "
                    "GROUP BY tender_type",
                    **p,
                )
            )
            trailer = self.query(
                "SELECT record_count, txn_count, line_count, sales_paise, returns_paise, "
                "discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise "
                "FROM core_till_trailer WHERE store_id = :s AND till_id = :t AND business_date = :d",
                **p,
            )
            tag = f"{where}: core of {b.store}/{b.till}/{b.business_date} equals ground truth"
            want_line = [t.line_count, t.txn_count, t.net]
            ok_lines = [line[0], line[1], line[2]] == want_line
            ok_pay = [pay.get("CASH", 0), pay.get("CARD", 0), pay.get("UPI", 0)] == [
                t.cash, t.card, t.upi,
            ]  # fmt: skip
            want_z = [t.record_count, t.txn_count, t.line_count, t.sales, t.returns, t.discount,
                      t.net, t.cash, t.card, t.upi]  # fmt: skip
            ok_z = trailer == [want_z]
            self.add(
                tag,
                ok_lines and ok_pay and ok_z,
                f"lines/txns/net {line[:3]} vs {want_line}; tenders {pay}; trailer {trailer} "
                f"vs {want_z}",
            )

    def content_digest(self) -> str:
        digest = hashlib.sha256()
        for sql in _CONTENT_SQL:
            rows = sorted(json.dumps(r) for r in self.query(sql))
            digest.update(("\n".join(rows) + "\n#").encode())
        return digest.hexdigest()


def _template_db(directory: Path) -> Path:
    path = directory / "template.db"
    init_database(path)
    return path


def run_scenario(sc: Scenario, template: Path, work_root: Path) -> ScenarioResult:
    """Execute one scenario (and its order-reversed twin when it asks for order independence)."""
    result = ScenarioResult(sc.id, sc.title, FAIL, pending=sc.pending, requires=sc.requires)
    workdir = work_root / sc.id
    run = _Run(sc, workdir, template)
    try:
        run.execute()
        run.evaluate(sc.expect, "end", None)
        result.fingerprint = db_fingerprint(run.pipeline)
        if sc.expect.get("order_independent"):
            twin = _Run(sc, work_root / f"{sc.id}_reversed", template, reverse=True)
            try:
                twin.execute()
                same = twin.content_digest() == run.content_digest()
                run.add("end: core content identical when files arrive in reverse order", same)
            finally:
                twin.close()
        result.checks = run.checks
    except Exception as exc:  # a crash is a FAIL, never a silent pass
        result.checks = run.checks
        result.error = f"{type(exc).__name__}: {exc}"
    finally:
        run.close()
    if result.error or any(not c.ok for c in result.checks):
        result.status = FAIL
    elif sc.pending:
        result.status = PENDING
    else:
        result.status = PASS
    return result


def run_all(
    directory: Path, only: set[str] | None = None
) -> tuple[list[ScenarioResult], list[str], int]:
    """Run scenarios; returns (results, problems, number of valid scenario files)."""
    scenarios, problems = load_scenarios(directory)
    selected = [s for s in scenarios if only is None or s.id in only]
    results: list[ScenarioResult] = []
    with tempfile.TemporaryDirectory(prefix="posrecon-scenarios-") as tmp:
        root = Path(tmp)
        template = _template_db(root)
        for sc in selected:
            results.append(run_scenario(sc, template, root / "runs"))
    # Windows keeps SQLite files briefly locked; TemporaryDirectory cleans after engines are disposed.
    return results, problems, sum(sc.id in SCENARIO_IDS for sc in scenarios)


def exit_code(results: list[ScenarioResult], problems: list[str], valid: int, strict: bool) -> int:
    if problems or valid < len(SCENARIO_IDS):
        return 1
    if any(r.status == FAIL for r in results):
        return 1
    if strict and any(r.status == PENDING for r in results):
        return 1
    return 0


def render(results: list[ScenarioResult], problems: list[str], valid: int) -> str:
    lines = [f"{'ID':<4} {'STATUS':<8} {'PROVEN':<7} {'REQUIRES':<18} TITLE"]
    for r in results:
        proven = f"{r.passed_checks}/{len(r.checks)}"
        lines.append(
            f"{r.id:<4} {r.status:<8} {proven:<7} {','.join(r.requires) or '-':<18} {r.title}"
        )
        for c in r.checks:
            if not c.ok:
                lines.append(f"       FAILED: {c.description} ({c.detail})")
        if r.error:
            lines.append(f"       ERROR: {r.error}")
        for p in r.pending:
            lines.append(f"       pending [{','.join(p['requires'])}]: {p['assertion']}")
    for problem in problems:
        lines.append(f"INVALID: {problem}")
    n = {s: sum(r.status == s for r in results) for s in (PASS, PENDING, FAIL)}
    lines.append(
        f"scenarios: {n[PASS]} pass, {n[PENDING]} pending, {n[FAIL]} fail "
        f"({valid}/{len(SCENARIO_IDS)} valid scenario files, {len(problems)} invalid)"
    )
    if valid < len(SCENARIO_IDS):
        lines.append(f"GATE FAILS: fewer than {len(SCENARIO_IDS)} valid scenario files")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval.runner", description="Run scenarios S01-S25")
    ap.add_argument("--only", action="append", metavar="Sxx", help="run only this scenario")
    ap.add_argument("--strict", action="store_true", help="PENDING also fails the gate")
    ap.add_argument("--dir", type=Path, default=SCENARIO_DIR, help="scenario directory")
    args = ap.parse_args(argv)
    only = set(args.only) if args.only else None
    results, problems, valid = run_all(args.dir, only)
    print(render(results, problems, valid))
    if only and not results:
        return 1
    return exit_code(results, problems, valid, args.strict)


if __name__ == "__main__":
    sys.exit(main())
