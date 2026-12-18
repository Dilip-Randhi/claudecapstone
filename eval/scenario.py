"""Scenario file loading and validation (T09). Format: docs/reference/scenario-format.md."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCENARIO_IDS = tuple(
    f"S{n:02d}" for n in range(1, 26)
)  # plan 15.2: required, the gate fails without one
EXTRA_SCENARIO_IDS = (
    "S26",
    "S27",
    "S28",
)  # rule coverage beyond the plan (R03, R04, R06); optional
ALLOWED_IDS = SCENARIO_IDS + EXTRA_SCENARIO_IDS
_FILE_RE = re.compile(r"(S[0-9]{2})_[a-z0-9_]+\.yaml")
_TASK_RE = re.compile(r"T[0-9]{2}")
_EXPECT_KEYS = {
    "results",
    "counts",
    "core_matches_truth",
    "fingerprint",
    "sql",
    "invariants",
    "as_of",
    "order_independent",
}
# Action kinds the runner can execute (T13). Others (backfill, release: T15/T16) must declare pending items.
EXECUTABLE_ACTIONS = frozenset(
    {
        "finalise",
        "record_till_closure",
        "remove_till_closure",
        "release",
        "backfill",
        "backfill_resume",
    }
)
_STEP_KEYS = {"id", "at", "drop", "replay_archive", "action", "expect"}
_TOP_KEYS = {
    "id", "title", "plan_ref", "seed", "clock", "master", "files", "steps", "expect", "pending",
}  # fmt: skip


class ScenarioError(ValueError):
    """A scenario file does not follow the format."""


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    path: Path
    seed: int
    clock_start: str
    master: list[dict[str, Any]]
    files: dict[str, dict[str, Any]]
    steps: list[dict[str, Any]]
    expect: dict[str, Any] = field(default_factory=dict)
    pending: list[dict[str, Any]] = field(default_factory=list)

    @property
    def requires(self) -> list[str]:
        return sorted({t for p in self.pending for t in p["requires"]})


def _check_expect(expect: object, where: str) -> dict[str, Any]:
    if expect is None:
        return {}
    if not isinstance(expect, dict):
        raise ScenarioError(f"{where}: expect must be a mapping")
    unknown = set(expect) - _EXPECT_KEYS
    if unknown:
        raise ScenarioError(f"{where}: unknown expect keys {sorted(unknown)}")
    return expect


def _drop_ids(step: dict[str, Any]) -> list[str]:
    return [d["file"] if isinstance(d, dict) else str(d) for d in step.get("drop") or []]


def parse_scenario(path: Path) -> Scenario:
    m = _FILE_RE.fullmatch(path.name)
    if not m:
        raise ScenarioError(f"{path.name}: file name must be Sxx_<slug>.yaml")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ScenarioError(f"{path.name}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ScenarioError(f"{path.name}: top level must be a mapping")
    unknown = set(raw) - _TOP_KEYS
    if unknown:
        raise ScenarioError(f"{path.name}: unknown keys {sorted(unknown)}")
    for key in ("id", "title", "plan_ref", "seed", "clock", "master", "files", "steps"):
        if key not in raw:
            raise ScenarioError(f"{path.name}: missing key {key!r}")
    if raw["id"] != m.group(1) or raw["id"] not in ALLOWED_IDS:
        raise ScenarioError(f"{path.name}: id {raw['id']!r} must equal the file prefix S01..S28")
    if not isinstance(raw["seed"], int) or isinstance(raw["seed"], bool):
        raise ScenarioError(f"{path.name}: seed must be an integer")
    if not isinstance(raw["clock"], dict) or "start" not in raw["clock"]:
        raise ScenarioError(f"{path.name}: clock.start is required")
    files = raw["files"]
    if not isinstance(files, dict) or not files:
        raise ScenarioError(f"{path.name}: files must be a non-empty mapping")
    for fid, spec in files.items():
        if not isinstance(spec, dict) or ("gen" in spec) == ("empty" in spec):
            raise ScenarioError(f"{path.name}: file {fid!r} needs exactly one of gen / empty")
    steps = raw["steps"]
    if not isinstance(steps, list) or not steps:
        raise ScenarioError(f"{path.name}: steps must be a non-empty list")
    seen: set[str] = set()
    for i, step in enumerate(steps):
        if not isinstance(step, dict) or set(step) - _STEP_KEYS:
            raise ScenarioError(f"{path.name}: step {i} is not a valid step")
        sid = str(step.get("id", f"step{i + 1}"))
        step["id"] = sid
        if sid in seen:
            raise ScenarioError(f"{path.name}: duplicate step id {sid!r}")
        seen.add(sid)
        for fid in _drop_ids(step):
            if fid not in files:
                raise ScenarioError(f"{path.name}: step {sid} drops unknown file {fid!r}")
        if "action" in step and (step.get("drop") or step.get("replay_archive")):
            raise ScenarioError(f"{path.name}: step {sid}: action steps cannot drop files")
        step["expect"] = _check_expect(step.get("expect"), f"{path.name} step {sid}")
    expect = _check_expect(raw.get("expect"), path.name)
    pending = raw.get("pending") or []
    for p in pending:
        if (
            not isinstance(p, dict)
            or not p.get("assertion")
            or not p.get("requires")
            or not all(isinstance(t, str) and _TASK_RE.fullmatch(t) for t in p["requires"])
        ):
            raise ScenarioError(f"{path.name}: pending items need assertion and requires [Txx]")
    unexecutable = [
        s["action"]
        for s in steps
        if "action" in s and s["action"].get("kind") not in EXECUTABLE_ACTIONS
    ]
    if unexecutable and not pending:
        raise ScenarioError(f"{path.name}: action steps cannot run yet: declare pending items")
    has_checks = bool(expect) or any(s["expect"] for s in steps)
    if not has_checks and not pending:
        raise ScenarioError(f"{path.name}: no expectations: add expect and/or pending")
    return Scenario(
        id=raw["id"],
        title=str(raw["title"]),
        path=path,
        seed=raw["seed"],
        clock_start=str(raw["clock"]["start"]),
        master=list(raw["master"]),
        files=files,
        steps=steps,
        expect=expect,
        pending=list(pending),
    )


def load_scenarios(directory: Path) -> tuple[list[Scenario], list[str]]:
    """Return (valid scenarios sorted by id, problems). Duplicate ids are a problem."""
    scenarios: list[Scenario] = []
    problems: list[str] = []
    ids: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        try:
            sc = parse_scenario(path)
        except ScenarioError as exc:
            problems.append(str(exc))
            continue
        if sc.id in ids:
            problems.append(f"{path.name}: duplicate scenario id {sc.id}")
            continue
        ids.add(sc.id)
        scenarios.append(sc)
    return sorted(scenarios, key=lambda s: s.id), problems
