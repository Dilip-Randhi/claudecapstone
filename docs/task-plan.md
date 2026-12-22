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
| T05 | Generator: master data, till files with CRC, truth, standard/eval profiles, seed | A | T02 | Same seed → byte-identical output; sample file validates | DONE 2026-12-17 (generator, 16 tests, byte-identical seeds) |
| T06 | Parser + validation H/L/P/Z, CRC, E01–E07, F01–F09 with property tests | B | T03, T05 | Unit + hypothesis tests green | DONE 2026-12-17 (37 unit + 4 Hypothesis tests; parser/validate/crc 99-100% covered) |
| T07 | File registry, archive, replay detection, file_receipt | B | T06 | S02, S03 pass | DONE 2026-12-17 (S02/S03-style replay tests via `db_fingerprint`; formal scenario YAML is T09) |
| T08 | Staging + merge SQL NEW/SAME/CONFLICT, affected store-days | B | T07 | S04, S11, S12 core assertions pass | DONE 2026-12-17 (core assertions in integration tests; generator end-to-end equals ground-truth totals; scenario YAML/runner is T09) |
| T09 | Scenario runner (YAML format) + DB fingerprint; S01–S06, S17–S19 | A | T05, T08 | Runner in CI as required gate | PARTIAL 2026-12-17: runner (`eval/runner.py`, format in `docs/reference/scenario-format.md`) and all 25 fixtures done; the gate now fails if <25 valid files or any FAIL (`--strict` also fails PENDING). 4 PASS (S02, S03, S21, S22), 21 PENDING on T10-T17 (their core-level parts already pass), 0 FAIL. Full run ~32 s |
| T10 | Rules R01–R08 → check_result | C | T08 | S05, S06, S14, S15, S16 pass | DONE 2026-12-17 (rules, evidence, check_result; S05/S06/S14/S15/S16 logic asserted in integration tests; YAML scenarios still PENDING until the runner asserts recon, T09; W01-W03 not here, see OD-8) |
| T11 | State machine, quarantine cases, transitions, Clock | C | T10 | S07, S10 (pre-cutoff) pass; I4 holds | DONE 2026-12-17 (state machine, transitions, quarantine open/update/auto-resolve, wired after merge; S07/S10-pre-cutoff/I4 asserted in integration tests; ADR-013 PROPOSED; no publication, finalise job, overdue or alerts: T12/T13/T17) |
| T12 | Publication: versions, figures_hash, lineage, restatement | C | T11 | S01, S08, S13, S20, S21, S22 pass; I1–I3, I5 hold | DONE 2026-12-17 (`publish/{publish.py,publish.sql,lineage.py,restatement.py,sqlfile.py}`, `ops/invariants.py` I1-I6, hooked into `evaluate_in_transaction`; as-of and version-history functions; S01, S04, S07, S08, S13, S20, S21, S22 PASS in the runner; S09 provable parts PASS (T17 alert pending); I1-I6 asserted by integration + Hypothesis tests; interpretations in OD-10, ADR-013 stays PROPOSED; no alerts (T17), release (T15), backfill (T16)) |
| T13 | Finalise job + overdue + till closure | C | T12 | S09, S10 pass | PARTIAL 2026-12-17: logic done (`recon/finalise.py` finalise_due/run_finalise, `recon/overdue.py`, till closure record/remove, `posrecon finalise` / `posrecon invariants` CLI); S09 and S10 are PENDING only on the T17 alerts (RESTATED_FINAL, TILL_OVERDUE): everything else in them passes. No Dagster schedule (T14), no alerts (T17); store-days that never received any file get no state row and so are not flagged overdue (OD-10) |
| T14 | Dagster: sensor, ingest job, finalise schedule, command sensor, invariant checks | B | T12 | Files dropped live publish within 60 s | PARTIAL 2026-12-18: `backend/orchestration/definitions.py` (file sensor, command sensor, ingest / finalise / command / freshness jobs, hourly finalise and 06:15 IST freshness schedules, 6 blocking invariant checks I1-I6 on `daily_report_export`), FRESHNESS_BREACH raised by `ops/freshness.py`; 6 integration tests execute the jobs and checks against SQLite. NOT done: `dagster dev` / daemon never started, no real export asset (T23+), blocking checks gate DOWNSTREAM assets only |
| T15 | Release actions ACCEPT_INCOMING, KEEP_EXISTING, OVERRIDE_PUBLISH via ops.command | C | T12, T14 | S25 passes; audit rows written | PARTIAL 2026-12-18: `recon/release.py` ACCEPT_INCOMING (LINE conflicts, old row kept in `core_txn_line_history`) and KEEP_EXISTING, `submit_release` (API role writes `ops_command` + audit row) and `run_release_command` (pipeline executes); S25 provable parts PASS, the "v+1 with incoming values" part stays PENDING; OVERRIDE_PUBLISH and ACCEPT_INCOMING of PAYMENT/TRAILER REFUSED per ADR-014 (ACCEPTED 2026-12-18: override deferred to v2, no payment/trailer history tables; S25 "v+1 with incoming values" therefore stays PENDING, a matching corrected trailer creates PAYMENT + TRAILER conflicts that cannot be accepted) |
| T16 | Backfill REPUBLISH/REINGEST, checkpoints, parallel | B | T12, T14 | S23, S24 pass; timing recorded | DONE 2026-12-18 (`backfill/run.py`: REPUBLISH + REINGEST, one transaction per date with its checkpoint, resume at first non-DONE date, `posrecon backfill`, command dispatch in `ops/commands.py`; S23 and S24 PASS; dates run sequentially, N=4 parallelism not implemented: SQLite serialises writers; no timing on the eval profile yet) |
| T17 | Alerts + webhook + dedupe; volume anomaly W01 | C | T12 | Alerts appear once per condition in S09, S10 | DONE 2026-12-18 (`ops/alerts.py`: FILE_REJECTED, QUARANTINE_OPENED, RESTATED_FINAL (W03), TILL_OVERDUE (W02), VOLUME_ANOMALY (W01), RUN_FAILED, INVARIANT_BROKEN; `dedupe_key` per condition, written in the evaluating / ingesting transaction; webhook posted after commit, failures logged only; S09, S10, S17, S18, S19 PASS; FRESHNESS_BREACH defined but not raised (needs the T14 schedule); runner now 15 pass, 10 pending, 0 fail) |
| T18 | API auth/roles, read endpoints, commands, health, OpenAPI drift check | D | T12 | Contract tests green; 403 for viewer release | DONE (API contract endpoints) 2026-12-18: `backend/api/` (seeded bcrypt users from `API_USERS`, JWT, roles, problem+json, cursor paging, stores, store-days, tills, files, rows, lineage, sales incl. `/sales/daily` and `as_of`, restatements, metrics with freshness block, quarantine list/detail/release/explain with `reason` and `min_age_hours` filters, backfills, runs, alerts, `/chaos/latest` serving the newest `eval/results/chaos_seed*.json` (404 until a scorecard exists), health) and the committed `docs/openapi.json` drift test; API tests pass; GETs use a pooled READONLY engine. Deviations: backfill POST returns `backfill_id: null` plus `command_id` (API role cannot insert `ops_backfill`); `expires_in` follows the 15-minute setting. Not run under Docker/CI. |
| T19 | Web: map view with offline basemap, legend, date picker | D | T18 | Map shows real states for demo data | DONE against the mock layer only 2026-12-17 (map, legend, date/region filters, attention panel; vitest smoke tests pass); real-API integration pending T18 |
| T20 | Web: store → till → file → lines drill-down; lineage view | D | T19 | Every number clickable to its source | DONE against the mock layer only 2026-12-17 (store, till, file rows, lineage pages; vitest smoke tests pass); real-API integration pending T18 |
| T21 | Web: quarantine queue + case page + release form; head-office dashboard | D | T19, T15 | Playwright smoke passes | PARTIAL 2026-12-18: Playwright smoke added (`frontend/e2e/smoke.spec.ts`, `npm run e2e`): real Flask on a pipeline-seeded SQLite via `frontend/e2e/serve_api.py` + Vite proxy; login, map, store-day, head-office/chaos-latest load, 0 console errors, 1 passed. Release form/case page NOT covered by the smoke; not in CI. DONE against the mock layer only 2026-12-17 (quarantine queue, case page, explainer panel, release form, head-office, runs; vitest smoke tests pass); real-API integration pending T18 |
| T22 | Explainer: evidence builder, client, grounding guard, fallback, cache, budget | C | T11, T18 | Explainer eval metrics produced; stub in CI | PARTIAL 2026-12-18: T22b done (`backend/api/explainer_store.py` SQLite cache, `explain` endpoint, daily spend budget, fallback intact; tests pass). Known gap: rejected-response spend is not counted. Explainer eval metrics not produced. |
| T23 | Chaos mix + scorecard + naive baseline; chaos gate in CI | A | T16 | `make chaos SEED=42` green; baseline numbers recorded | PARTIAL 2026-12-18: `eval/chaos.py` + `eval/baseline_naive.py` run on the DEMO profile (30 days, seed 42, 40 faults): 40/40 handled, wrong_published 0, naive baseline wrong on 27 store-days; scorecard `eval/results/chaos_seed42.json` (served by `/chaos/latest`). The 40-fault demo profile (seed 42, 40/40 handled, wrong_published 0) is the ACCEPTED baseline for this capstone (human decision 2026-12-18); the 200-fault / 30-day eval-profile run is DEFERRED to non-prod CI (fixed ingest/replay cost; a first attempt ran >15 min and was stopped), so the "200 faults / 90 days" target is NOT met. CI chaos gate not wired. |
| T24 | Evaluation report generator; blocked-merge PR demonstration | A | T23 | Report in docs; PR link and screenshots saved | PARTIAL 2026-12-18: `python -m eval.report` generates `docs/evaluation-report.md` from live scenario results + chaos + load output (27 pass, 1 pending, 0 fail). Blocked-merge PR demonstration NOT DONE (needs a human/real PR). |
| T25 | Load and freshness test (eval profile, one simulated night; API at 20 users) | A | T14, T18 | NFR numbers recorded | DONE (measured) 2026-12-18: `python -m eval.load`; results in `eval/results/load.json` and the report. Freshness: 154 files / 39 store-days in 42.2 s (3.65 files/s), single-batch upper bound. API p95 (map + store-day, 20 users) was 1426 ms; cause: every GET ran `BEGIN IMMEDIATE` on a fresh connection (write lock + ~5 ms connect). Fix: GETs use a pooled READONLY engine (`create_db_engine(pooled=True)`, no role change). After: 375 ms, 3254 vs 667 requests/30 s, 0 errors. Re-run on identical code: 198.5 ms (5810 requests, 0 errors), so run-to-run variance on this machine is ~2x (first run 375 ms). Target met in the latest run only; `/stores` and `/metrics/summary` SQL is <4 ms, no write lock, no N+1; not a confirmed pass, repeat on the non-prod VM. |
| T26 | Security triage; secrets manager wiring; agent boundary documented | D | T04 | security.md complete; scans clear or accepted | TODO |
| T27 | Non-prod VM, deploy.yml, health gate, auto-rollback | D | T18, T21 | Main merge deploys; bad release rolls back (recorded) | TODO |
| T28 | Runbook, README with architecture diagram, one-page summary | All | T27 | Fresh team member runs demo from README alone | PARTIAL 2026-12-18: README, runbook (8a) and one-page summary updated from real output (`eval/results/`, evaluation report, `npm run e2e`); deck/demo script not done. |
| T29 | Deck (5–6 slides), demo script, recorded fallback video | All | T24, T27 | Three timed rehearsals ≤ 15 min | PARTIAL 2026-12-18: `docs/demo-script.md` drafted (not rehearsed); `make demo` implemented (`eval/demo.py`); deck and recording NOT done. |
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
| T18 | contract tests; 403 for viewer release | UPDATE 2026-12-18: remaining endpoints added (`/tills/{till}`, `/sales/daily`, `/sales?as_of=`, `/metrics` freshness block, quarantine filters); `docs/openapi.json` regenerated; API tests pass. Backfill POST returns `backfill_id: null` plus `command_id` (API role cannot insert `ops_backfill`). Not run under waitress/Docker in CI; `/chaos/latest` still 404. |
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
