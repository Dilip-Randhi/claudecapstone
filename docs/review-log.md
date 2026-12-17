# Review Log

Source: Final plan v1.0 §19.4 (review log), §19.3 (session discipline).

One row per **merged or rejected agent-generated PR**. A human reviews every diff before merge, and at least one reviewer is not the author. Cross-review pairs: A→C, C→B, B→D, D→A ([task-plan.md](task-plan.md)).

## Log

| PR | Task ID | Author / agent | Reviewer | Defects found (category: correctness \| security \| standards \| test gap) | Action (fixed \| rejected \| accepted with ADR) | Gate that caught it (human \| CI scenario \| CI chaos \| scan) |
|---|---|---|---|---|---|---|
| _no entries yet_ | | | | | | |

## What we refused to merge (required section of the pitch)

No real entries yet. The plan expects to record the following kinds of defect. They are **expected examples (not yet occurred)** and must not be presented as real records until an actual PR is logged above.

| # | Expected example (not yet occurred) |
|---|---|
| 1 | Deduplication on `txn_no` only |
| 2 | Float money |
| 3 | `datetime.now()` in core |
| 4 | An `UPDATE` that overwrote a conflicting row |
| 5 | The explainer being allowed to write state |

## How entries are produced

The `review-pr` skill performs a second-pass review against the CLAUDE.md non-negotiables and writes findings into the row format above. Record the PR link, the defect category, the action and the gate that caught it. The blocked-merge demonstration PR ([evaluation-report.md §4](evaluation-report.md)) is also recorded here.

## Entries (real, recorded during implementation 2026-12-17)

| PR | Task | Author/agent | Reviewer | Defects found (category) | Action | Gate that caught it |
|---|---|---|---|---|---|---|
| (not yet a PR) | T01 | agent | pending human | standards: Stop hook called bare `npm`, fails on Windows | fixed | Stop hook itself (human-visible failure) |
| (not yet a PR) | T01 | agent | pending human | correctness: `guard_bash` blocked read-only commands that only mentioned `.github/workflows` | fixed (writes-only matching + test) | agent run of actionlint |
| (not yet a PR) | T01 | agent | pending human | standards: `post_edit_lint` passed absolute lowercase-drive paths so ruff per-file-ignores never matched | fixed (relative target) | post_edit_lint output |
| (not yet a PR) | T03 | agent | pending human | correctness: `reason_codes`/`store_ids` CHECK used `json_type` on possibly invalid JSON (SQLite does not short-circuit AND) | fixed (CASE guard) | review before first run |
| (not yet a PR) | T03 | agent | pending human | test gap: assumed migration statement count (>60); real count 56 | fixed (count derived from SQL file) | integration test |
| (not yet a PR) | T03 | agent | pending human | correctness: leftover dead loop in `merge/stage.py` | fixed | post_edit_lint (ruff B007) |
| (not yet a PR) | T06-T08 | agent | pending human | test defect: integration test left a pooled connection open, so the next `BEGIN IMMEDIATE` failed with `database is locked` (only in the full run) | fixed (context-managed connection) | full pytest run |
| (not yet a PR) | T08 | agent | pending human | standards: `merge_file` passed `**kw` of mixed type to typed functions; unused `noqa` directives | fixed | mypy --strict, ruff RUF100 |
| (not yet a PR) | T26/T27 | agent | pending human | correctness: migration 0001 fails with `unsafe use of json_valid()` on SQLite 3.40.1 (Debian bookworm `python:3.12-slim`); passes on 3.46.1 (trixie). ADR-005 says SQLite >= 3.35, which is too low | partly fixed (images use `python:3.12-slim-trixie`); OPEN for backend/ADR-005: raise the documented minimum or avoid `json_valid()` in CHECKs | real `alembic upgrade head` inside the built pipeline image |
| (not yet a PR) | T26 | agent | pending human | standards: `# nosec B608` in `ops/runs.py` sits on the last line of a multi-line expression, so bandit still reports B608 (Medium) at line 68; the SQL fragment is validated against `COUNTERS`, so it is a false positive | OPEN (owner of `ops/runs.py`: move the marker to the flagged line) | bandit run |
| (not yet a PR) | T27 | agent | pending human | standards: first pipeline image had no `posrecon` / `posrecon-sim` commands (project built with `--no-install-project`) | fixed (launcher scripts in the image) | running the built image |

Process note: the hooks and tests caught these in-session; none reached a merged PR. No PR has been merged yet.
