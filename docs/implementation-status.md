# Implementation status (2026-12-17)

Legend: DONE = implemented and verified by executed tests; PARTIAL; MISSING; CHANGED = deliberately different from plan v1.0.

## Architecture changes (approved by the human 2026-12-17)
| Change | Status |
|---|---|
| SQLite (WAL) instead of PostgreSQL 16 (ADR-005 amended) | CHANGED, implemented in T03 |
| `backend/` (src/posrecon, api, orchestration, tests) and `frontend/` (React/Vite) split | CHANGED, done; `generator/`, `eval/`, `db/`, `docs/`, `deploy/` stay at root |
| Local `.env` / `.env.example` editable by the agent (OD-6) | CHANGED, hooks/settings/CLAUDE.md updated |

## Components
| Area | Status | Notes |
|---|---|---|
| Foundation (T01): CLAUDE.md, skills, hooks, settings, docs, ADRs | DONE | 77 hook tests |
| T02 docs from the plan | DONE, awaiting human review | |
| T03 database: engine, roles, queries, migration 0001, merge SQL | DONE | 36 integration tests; Appendix A parity checked against the PostgreSQL reference |
| T04 CI | PARTIAL | workflows written and actionlint-clean; never run on GitHub; no branch protection (needs OD-1 humans) |
| T05 generator | DONE | deterministic (identical output verified), 16 tests; eval-profile run not timed here |
| T06 parser + validation | DONE | `ingest/{crc,model,parser,validate}.py`; F01-F09, E01-E07; 37 unit + 4 Hypothesis tests |
| T07 file registry | DONE | `ingest/registry.py`, `ops/runs.py`, `ops/fingerprint.py`; sha256 archive, replay receipts, one transaction per file |
| T08 staging + merge (lines, payments, trailers) | DONE | `merge/{stage,conflicts}.py`, `merge.sql`; wired into `ingest_file`; no reconciliation yet (T10-T12); S02/S03/S04/S11/S12 asserted as integration tests and as scenario YAML (T09) |
| T09 scenario runner + 25 fixtures | PARTIAL | `eval/{runner,scenario,filebuild}.py`, `eval/scenarios/S01-S25`, format in `docs/reference/scenario-format.md`, 15 unit tests. Real ingest/merge driven per scenario on a fresh SQLite file. Last run: `scenarios: 15 pass, 10 pending, 0 fail` (see the row below). PENDING scenarios already prove their core-level parts (loaded rows = ground truth, conflicts, rejects F03-F07, E01) and list the blocking tasks T10-T17 for the rest. Gate fails on <25 valid files or any FAIL; `--strict` fails on PENDING |
| T10/T11 rules, state machine, quarantine | DONE | see task-plan; ADR-013 PROPOSED |
| T12 publication, lineage, restatement, as-of, invariants I1-I6 | DONE | `publish/*`, `ops/invariants.py`; one transaction with the evaluation; append-only (triggers); `figures_hash` makes recompute a no-op; 17 integration tests in `test_publish.py`, Hypothesis properties in `tests/property/test_publish_properties.py`, unit tests in `tests/unit/publish/`. Interpretations: OD-10 |
| T13 finalise job logic, overdue, till closure | PARTIAL (library + CLI done; S09/S10 PASS since T17) | `recon/finalise.py`, `recon/overdue.py`, `posrecon finalise|invariants`; the hourly Dagster schedule is T14, the TILL_OVERDUE / RESTATED_FINAL alerts are T17 |
| Scenario runner after T12/T13 | PARTIAL | now executes the actions `finalise`, `record_till_closure`, `remove_till_closure` and the checks `invariants` and `as_of`. PASS: S01, S02, S03, S04, S07, S08, S09, S10, S13, S17, S18, S19, S20, S21, S22 (full run after T14-T18 work: 27 pass, 1 pending (S25: plan outcome not reachable under ADR-014 decisions), 0 fail; 28 scenario files incl. S26-S28). `eval/chaos.py` is still a stub: the chaos gate is VACUOUS |
| T17 alerts, webhook, dedupe, W01-W03 | DONE | `ops/alerts.py`; hooked into evaluation (TILL_OVERDUE, RESTATED_FINAL, QUARANTINE_OPENED, VOLUME_ANOMALY), ingest (FILE_REJECTED), `runs.fail_run` (RUN_FAILED) and `posrecon invariants` (INVARIANT_BROKEN); FRESHNESS_BREACH is defined but not raised until the T14 schedule; webhook (`ALERT_WEBHOOK_URL`) tested against a local HTTP server only, no real Slack/Teams call (channel is OD-3); unit + integration tests in `test_alerts.py` / `test_alerts_db.py` |
| T15 release (ACCEPT_INCOMING lines, KEEP_EXISTING) | PARTIAL | `recon/release.py`; S25 provable parts PASS, 1 assertion PENDING; OVERRIDE_PUBLISH and PAYMENT/TRAILER accept REFUSED per ADR-014 (ACCEPTED: override deferred to v2; no payment/trailer history); the pipeline role cannot write `audit_*`, so the API role writes the audit row at submission (`submit_release`); the API endpoint itself is T18 |
| T16 backfill REPUBLISH / REINGEST, checkpoints, resume | DONE | `backfill/`; S23, S24 PASS; sequential (no N=4 parallelism); CLI `posrecon backfill`; REINGEST of an unchanged archive proven by a runner test, no parser-fix scenario |
| T14 Dagster | PARTIAL | `backend/orchestration/definitions.py` loads and its jobs, sensors and the 6 blocking checks execute in tests; FRESHNESS_BREACH wired (`ops/freshness.py`); daemon / UI never started, export asset is a placeholder |
| T18 Flask | PARTIAL | see task-plan; all contract endpoints incl. tills, sales/daily, as_of, freshness metrics, quarantine filters (`/chaos/latest` returns 404); users come from `API_USERS` (no user table, no migration); NOT run under uvicorn / Docker |
| Scenarios S05, S06, S11, S12, S14-S16, S26-S28 | DONE | recon assertions wired; S26-S28 are extra scenarios for R03, R04, R06 (`EXTRA_SCENARIO_IDS`, optional for the 25-file gate). Full run: 27 pass, 1 pending (S25), 0 fail |
| T22 explainer endpoint + cache (T22b) | DONE | `backend/api/explainer_store.py`, `explain` endpoint, budget, fallback; API + explainer unit tests pass | rejected-response spend not counted; live Claude API not exercised |
| T19-T21 web UI (map, store/till/lineage, quarantine/case/release, head office, runs, login) | DONE against the mock layer only | `frontend/`: 32 vitest tests, lint, typecheck, build and npm audit pass with `VITE_USE_MOCKS=true`. Integration with the real API is PENDING T18: the contract is `docs/api-contract.md`. No Playwright smoke yet; no browser run of the map was done (Leaflet is stubbed in tests) |
| T23 chaos + naive baseline | DONE (accepted baseline) | standard profile, 40 faults, seed 42: 40/40 handled, wrong_published 0, naive wrong 27; accepted as the capstone baseline by human decision 2026-12-18; 200-fault / 30-day run DEFERRED to non-prod CI (fixed ingest/replay cost) | CI chaos gate not wired |
| T21 Playwright smoke | DONE (smoke only) | `frontend/e2e/`, real API, 0 console errors, 1 passed | not in CI; release/case flow not covered |
| T24 report generator | PARTIAL | `docs/evaluation-report.md` generated from real output | blocked-merge demo not done |
| T25 load/freshness | DONE (measured) | freshness 42.2 s batch; API p95 1426 ms before pooled read-only GETs; 375 ms then 198.5 ms on identical code (2x run variance), 0 errors | repeat on non-prod VM |
| T26-T30 | MISSING | |
| Incorrect / stale | fixed | Postgres compose service, psycopg dependency still in `pyproject.toml` (unused, to remove), `web/` paths |

## T22 Claude explainer (DB-independent part)
| Item | Status | Notes |
|---|---|---|
| `explainer/schemas.py`, `evidence.py`, `grounding.py`, `fallback.py`, `client.py`, `prompts/v1.md` | DONE | strict mypy and ruff clean; 31 unit tests in `backend/tests/unit/explainer/`; package coverage 99% (fake transport only, no API call ever made) |
| SQL cache store (`ops.explainer_cache`), persistent daily budget ledger, API endpoint, evidence query from the DB | MISSING (T22b) | `CacheStore` protocol and `Budget` are ready to be backed by SQL |
| Live call against the real Anthropic API | NOT VERIFIED | no key available; `AnthropicTransport` is `pragma: no cover`; temperature is sent via `extra_body` because the installed SDK's `create()` has no `temperature` parameter, and newer models may reject it; check on first live run |
| Placeholder token prices | ASSUMPTION | default 1/5 USD per million tokens, configurable per model through `ExplainerClient(prices=...)`; not verified against current price list |

## T26 / T27 / T28 infrastructure (2026-12-17)
| Item | Status | Evidence / notes |
|---|---|---|
| T26 security triage and secrets | PARTIAL | bandit, pip-audit, npm audit, gitleaks, trivy fs actually run and triaged in `docs/security.md`; one HIGH (frontend image ran without `USER`) fixed. NOT RUN: trivy image scan, semgrep (OD-7). Secrets-manager wiring BLOCKED on OD-2 (Docker secret file fallback implemented) |
| T27 IaC (Dockerfiles, compose, Caddy, scripts, deploy.yml) | BLOCKED (IaC ready) | No VM, no deploy, no rollback demonstration (needs a human and OD-2); T14/T18 modules must exist for the health gate to pass |
| Docker images | BUILT and run locally | api 333 MB, pipeline 510 MB, web 74.9 MB. `alembic upgrade head` ran inside the pipeline image on a read-only root filesystem with a fresh volume (WAL, 67 schema objects). Web image serves `/healthz`, healthy, uid 101. The api image starts but exits: `backend.api.main` does not exist yet (T18). Dagster image has `dagster 1.13.34`, but no orchestration module exists (T14) |
| `docker compose -f deploy/docker-compose.yml config -q` | PASS | services not started |
| `compose.nonprod.yml` validation | NOT RUN | project hook forbids any command that names it; syntax unverified by compose |
| shellcheck (koalaman/shellcheck:stable, `-x`) on all scripts | PASS | |
| actionlint (rhysd/actionlint) on `deploy.yml` | PASS | |
| `deploy/tests/test_scripts.py` | 28 passed | dry-run, tag validation, rollback/deploy logic with a fake docker and a local health server, real SQLite backup/retention/restore. Not in `pyproject` `testpaths` yet |
| Backup / restore on a real VM, off-host copy | NOT DONE | scratch SQLite files only |
| S01 smoke hook | PARTIAL | `SMOKE_SCENARIO_CMD` can use `python -m eval.runner --only S01`; S01 is PENDING until T10-T12 (the core-level checks pass) |
| Finding | `python:3.12-slim-bookworm` (SQLite 3.40.1) cannot run migration 0001 (`unsafe use of json_valid()`); images use trixie (3.46.1); ADR-005 minimum version (3.35) needs correcting |
| T28 runbook | PARTIAL | runbook section 9 and `docs/deployment.md` updated; README and one-page summary not part of this change |

## Application layer (Finance and Data Engineering areas), 2026-12
| Item | Status | Evidence |
|---|---|---|
| Dataset manager and single startup command (`python run.py`, `python -m eval.dataset`; cached datasets with late, duplicate, truncated, cash-mismatch faults) | DONE | `test_dataset.py`; first 90-day build is slow, then cached |
| Read-only quality API (`/dates`, `/quality/*`, `/pipeline/health`, `/finance/overview`, `grain` on `/sales/daily`) | DONE | `test_quality_api.py`; p95 under 110 ms |
| Flask API (ADR-016): `/finance/dashboard`, `/finance/restatements`, `/finance/as-of`, `/ingestion/*`, `/quality/summary`, `/quality/rules/matrix`, richer `/stores` | DONE | integration tests for finance, ingestion, quality and API pass |
| Finance area (Overview, Stores with map and table, Restatements) and Data Engineering area (Health, Ingestion, Sources, Datasets, Profiling, Quality scores, Rules, Trends, Anomalies, Pipeline, Resilience); Operations (Quarantine, Runs); animated sign-in; session-expiry handling | DONE | vitest 71 passed; Playwright 2 passed against the real API |
| ADR-015 score definitions | PROPOSED | awaiting human approval of the formulas |
| `OVERRIDE_PUBLISH` no longer offered | DONE | ADR-014; S25 stays PENDING |
See [verification-matrix.md](verification-matrix.md). Existing `/stores`, `/lineage`, `/quarantine`, `/runs` routes were kept.
