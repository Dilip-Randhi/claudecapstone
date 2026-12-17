# Task Plan

Source: Final plan v1.0 §20 (delivery plan) and §21 (team, ownership, open decisions).

Each task is one or a few agent sessions, ends with a PR, and is "done" only when its acceptance criteria and scenarios pass in CI. One task-plan item per session (see CLAUDE.md). Open decisions: [open-decisions.md](open-decisions.md).

## 1. Phases (§20, Figure 13)

The build window runs from Day 3, alongside the sessions, to Day 10, then one dedicated prep week (P1–P7) before the panel. The exact panel date is fixed by the program; prep-week days shift with it. Day-by-day bar positions in Figure 13 are not reproduced here (OPEN: see PDF p.37 for the Gantt).

| Phase | Scope |
|---|---|
| Ph0 | Foundations: repo, CLAUDE.md, schema, CI, generator v1 |
| Ph1 | Ingestion: parser, registry, merge, scenario runner |
| Ph2 | Reconcile & publish: rules, states, versions, lineage |
| Ph3 | Interfaces: API, map, drill-down, dashboard, explainer |
| Ph4 | Backfill, chaos, baseline, evaluation report |
| Ph5 | Hardening: security, non-prod deploy, rollback, runbook |
| Ph6 | Pitch: deck, one-pager, rehearsals, recording |
| – | Pre-pitch submission → panel |

## 2. Sequenced task table (§20.1)

Owner roles: A Data & evaluation · B Ingestion & orchestration · C Reconciliation & publication · D Platform & experience · All.

| ID | Task | Owner | Depends | Done when | Status |
|---|---|---|---|---|---|
| T01 | Repo skeleton, Makefile, CLAUDE.md, .claude settings/hooks, pre-commit | D | – | Clean clone → `make setup && make db-init` gives a migrated SQLite database (approved change: SQLite) | DONE (foundation; restructured to backend/ + frontend/, 2026-12-17) |
| T02 | Commit this plan as brd.md, design.md, ADR 001–012, task-plan.md | All | – | Reviewed by all four; in main | IN PROGRESS – docs extracted, awaiting review by all four |
| T03 | Alembic revision 0001 = Appendix A schema; role grants; partition helper | B | T01 | Migrate up/down tested in CI | DONE 2026-12-17 (SQLite per ADR-005: migration 0001, db layer, 36 integration tests) |
| T04 | CI skeleton: lint, types, unit, integration (PG service), security job | D | T01 | Required checks on main enforced | IMPLEMENTED 2026-12-17; unverified on GitHub; branch protection needs a human (OD-1) |
| T05 | Generator: master data, till files with CRC, truth, demo/eval profiles, seed | A | T02 | Same seed → byte-identical output; sample file validates | DONE 2026-12-17 (generator, 16 tests, byte-identical seeds) |
| T06 | Parser + validation H/L/P/Z, CRC, E01–E07, F01–F09 with property tests | B | T03, T05 | Unit + hypothesis tests green | DONE 2026-12-17 (37 unit + 4 Hypothesis tests; parser/validate/crc 99-100% covered) |
| T07 | File registry, archive, replay detection, file_receipt | B | T06 | S02, S03 pass | DONE 2026-12-17 (S02/S03-style replay tests via `db_fingerprint`; formal scenario YAML is T09) |
| T08 | Staging + merge SQL NEW/SAME/CONFLICT, affected store-days | B | T07 | S04, S11, S12 core assertions pass | DONE 2026-12-17 (core assertions in integration tests; generator end-to-end equals ground-truth totals; scenario YAML/runner is T09) |
| T09 | Scenario runner (YAML format) + DB fingerprint; S01–S06, S17–S19 | A | T05, T08 | Runner in CI as required gate | PARTIAL 2026-12-17: runner (`eval/runner.py`, format in `docs/reference/scenario-format.md`) and all 25 fixtures done; the gate now fails if <25 valid files or any FAIL (`--strict` also fails PENDING). 4 PASS (S02, S03, S21, S22), 21 PENDING on T10-T17 (their core-level parts already pass), 0 FAIL. Full run ~32 s |
| T10 | Rules R01–R08 → check_result | C | T08 | S05, S06, S14, S15, S16 pass | DONE 2026-12-17 (rules, evidence, check_result; S05/S06/S14/S15/S16 logic asserted in integration tests; YAML scenarios still PENDING until the runner asserts recon, T09; W01-W03 not here, see OD-8) |
| T11 | State machine, quarantine cases, transitions, Clock | C | T10 | S07, S10 (pre-cutoff) pass; I4 holds | DONE 2026-12-17 (state machine, transitions, quarantine open/update/auto-resolve, wired after merge; S07/S10-pre-cutoff/I4 asserted in integration tests; ADR-013 PROPOSED; no publication, finalise job, overdue or alerts: T12/T13/T17) |
| T12 | Publication: versions, figures_hash, lineage, restatement | C | T11 | S01, S08, S13, S20, S21, S22 pass; I1–I3, I5 hold | DONE 2026-12-17 (`publish/{publish.py,publish.sql,lineage.py,restatement.py,sqlfile.py}`, `ops/invariants.py` I1-I6, hooked into `evaluate_in_transaction`; as-of and version-history functions; S01, S04, S07, S08, S13, S20, S21, S22 PASS in the runner; S09 provable parts PASS (T17 alert pending); I1-I6 asserted by integration + Hypothesis tests; interpretations in OD-10, ADR-013 stays PROPOSED; no alerts (T17), release (T15), backfill (T16)) |
| T13 | Finalise job + overdue + till closure | C | T12 | S09, S10 pass | PARTIAL 2026-12-17: logic done (`recon/finalise.py` finalise_due/run_finalise, `recon/overdue.py`, till closure record/remove, `posrecon finalise` / `posrecon invariants` CLI); S09 and S10 are PENDING only on the T17 alerts (RESTATED_FINAL, TILL_OVERDUE): everything else in them passes. No Dagster schedule (T14), no alerts (T17); store-days that never received any file get no state row and so are not flagged overdue (OD-10) |
| T14 | Dagster: sensor, ingest job, finalise schedule, command sensor, invariant checks | B | T12 | Files dropped live publish within 60 s | TODO |
| T15 | Release actions ACCEPT_INCOMING, KEEP_EXISTING, OVERRIDE_PUBLISH via ops.command | C | T12, T14 | S25 passes; audit rows written | TODO |
| T16 | Backfill REPUBLISH/REINGEST, checkpoints, parallel | B | T12, T14 | S23, S24 pass; timing recorded | TODO |
| T17 | Alerts + webhook + dedupe; volume anomaly W01 | C | T12 | Alerts appear once per condition in S09, S10 | TODO |
| T18 | API auth/roles, read endpoints, commands, health, OpenAPI drift check | D | T12 | Contract tests green; 403 for viewer release | TODO |
| T19 | Web: map view with offline basemap, legend, date picker | D | T18 | Map shows real states for demo data | DONE against the mock layer only 2026-12-17 (map, legend, date/region filters, attention panel; vitest smoke tests pass); real-API integration pending T18 |
| T20 | Web: store → till → file → lines drill-down; lineage view | D | T19 | Every number clickable to its source | DONE against the mock layer only 2026-12-17 (store, till, file rows, lineage pages; vitest smoke tests pass); real-API integration pending T18 |
| T21 | Web: quarantine queue + case page + release form; head-office dashboard | D | T19, T15 | Playwright smoke passes | PARTIAL: Playwright not added; DONE against the mock layer only 2026-12-17 (quarantine queue, case page, explainer panel, release form, head-office, runs; vitest smoke tests pass); real-API integration pending T18 |
| T22 | Explainer: evidence builder, client, grounding guard, fallback, cache, budget | C | T11, T18 | Explainer eval metrics produced; stub in CI | TODO |
| T23 | Chaos mix + scorecard + naive baseline; chaos gate in CI | A | T16 | `make chaos SEED=42` green; baseline numbers recorded | TODO |
| T24 | Evaluation report generator; blocked-merge PR demonstration | A | T23 | Report in docs; PR link and screenshots saved | TODO |
| T25 | Load and freshness test (eval profile, one simulated night; API at 20 users) | A | T14, T18 | NFR numbers recorded | TODO |
| T26 | Security triage; secrets manager wiring; agent boundary documented | D | T04 | security.md complete; scans clear or accepted | TODO |
| T27 | Non-prod VM, deploy.yml, health gate, auto-rollback | D | T18, T21 | Main merge deploys; bad release rolls back (recorded) | TODO |
| T28 | Runbook, README with architecture diagram, one-page summary | All | T27 | Fresh team member runs demo from README alone | TODO |
| T29 | Deck (5–6 slides), demo script, recorded fallback video | All | T24, T27 | Three timed rehearsals ≤ 15 min | TODO |
| T30 | Stretch: card settlement 3-way reconciliation; MCP lineage tool | A/C | T23 | Only if T01–T29 done by P3 | TODO |

Notes on transcription: "Deck (5–6 slides)" is shown as "56 slides" in the PDF text layer (en dash lost); "≤ 15 min" restored from context. OPEN: verify both against PDF p.38.

## 3. Scenarios and invariants each task must make pass

| Task | Scenarios / invariants (from Done-when and §15.2) |
|---|---|
| T01 | DONE (foundation; restructured to backend/ + frontend/, 2026-12-17) |
| T02 | none (review gate) |
| T03 | DONE 2026-12-17 (SQLite per ADR-005: migration 0001, db layer, 36 integration tests) |
| T04 | IMPLEMENTED 2026-12-17; unverified on GitHub; branch protection needs a human (OD-1) |
| T05 | DONE 2026-12-17 (generator, 16 tests, byte-identical seeds) |
| T06 | unit + hypothesis tests (parser, CRC, E01–E07, F01–F09) |
| T07 | S02, S03 |
| T08 | S04, S11, S12 (core assertions) |
| T09 | S01–S06, S17–S19 runnable; runner is a required CI gate |
| T10 | S05, S06, S14, S15, S16 |
| T11 | S07, S10 (pre-cutoff); invariant I4 |
| T12 | S01, S08, S13, S20, S21, S22; I1, I2, I3, I5 |
| T13 | S09, S10 |
| T14 | live files published within 60 s (FR01 AC1) |
| T15 | S25; audit rows |
| T16 | S23, S24; timing recorded |
| T17 | alerts once per condition in S09, S10 |
| T18 | contract tests; 403 for viewer release |
| T19–T21 | map shows real states; clickable lineage; Playwright smoke |
| T22 | explainer eval metrics; stub in CI (S05, S11, S14 per FR15) |
| T23 | chaos gate, `make chaos SEED=42` |
| T24 | evaluation report; blocked-merge PR evidence |
| T25 | NFR numbers (freshness, throughput, API p95) |
| T26–T30 | per Done-when column |

Full-suite requirement: all of S01–S25 and I1–I6 must pass before merge once T09/T12 land (§17 scenario gate).

## 4. Ownership (§21.1)

Scoring is per person, so everyone owns and defends an area.

| Role | Owns (builds and defends) | Presents |
|---|---|---|
| A · Data & evaluation | Till file format, generator, ground truth, fault injector, scenario runner, chaos scorecard, naive baseline, evaluation report, load/freshness test, blocked-merge demo | Evidence (3 min) and part of the live demo |
| B · Ingestion & orchestration | Schema and migrations, parser/validation, file registry, merge/dedup/conflicts, idempotency, Dagster, backfill | Solution design (2 min) and demo of replay/backfill |
| C · Reconciliation & publication | Rules, state machine, finalisation, publish/versioning, restatement, lineage, quarantine and release, invariants, alerts, Claude explainer | Demo of quarantine/restatement; limitations (1 min) |
| D · Platform & experience | API, auth, web UI, CI/CD, security, secrets, deployment, rollback, runbook | Agent usage and control (2 min); deploy and rollback evidence |

Cross-review pairs: **A reviews C, C reviews B, B reviews D, D reviews A.** Every member must be able to answer for the whole design (Q&A list: §23.3 of the plan). Team size and names: OD-1.

### Three-person variant (§21.2)

P1 Data, evaluation & explainer (A + T22, T17). P2 Pipeline core (B + C without explainer and alerts). P1 picks up rules R01–R08 tests once the generator is done. P3 Platform & experience (D). Stretch items (T30) are dropped. The volume anomaly warning moves to "future scope".

## 5. Foundation notes

- `eval/chaos.py` is a **stub** until T23, so the chaos gate is **vacuous** until then. The scenario gate is real since T09 but 21 of 25 scenarios are PENDING (T10-T17): a green run is not yet evidence of reconciliation correctness; use `--strict` to see the gap.
- T23 must make the chaos gate **fail** (T09 did so for the scenario runner) when fewer than S01–S25 scenarios exist (or when thresholds cannot be computed), so the gate cannot pass vacuously.
- Open decisions OD-1 … OD-7 are tracked in [open-decisions.md](open-decisions.md).

## 3. SQLite change to dependencies and acceptance (approved 2026-12-17)

- **T03** done-when becomes: "SQLite migration 0001 up/down/up tested on an empty database in CI; every Appendix A table/column present; transactions, rollback, replay, concurrency and role tests green".
- **T08/T12/T16** use `posrecon.db.transaction()` (`BEGIN IMMEDIATE`) instead of advisory locks; backfill "parallel dates" means parallel parsing with serialised writes.
- **T25** must measure NFR throughput/backfill on SQLite and record whether targets hold.
- **T27** deployment/rollback/restore use the SQLite file procedures in `docs/runbook.md` section 11.
- **T04** IMPLEMENTED but NOT verified on GitHub (workflows linted with actionlint only, never run in Actions): CI updated for the new layout (lint+types, unit, SQLite integration, scenarios, chaos stubs, frontend build, security). Branch protection and CODEOWNERS still need OD-1 (humans).
