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
| T08 staging + merge (lines, payments, trailers) | DONE | `merge/{stage,conflicts}.py`, `merge.sql`; wired into `ingest_file`; no reconciliation yet (T10-T12); S02/S03/S04/S11/S12 asserted as integration tests, not yet as scenario YAML (T09) |
| T09 scenario runner, T10-T13 rules/state/publish/finalise | MISSING | `eval/runner.py` and `eval/chaos.py` are stubs: scenario and chaos gates are VACUOUS |
| T14 Dagster, T15 release, T16 backfill, T17 alerts, T18 API, T22 explainer | MISSING | backend/api and orchestration are empty packages |
| T19-T21 web UI (map, store/till/lineage, quarantine/case/release, head office, runs, login) | DONE against the mock layer only | `frontend/`: 32 vitest tests, lint, typecheck, build and npm audit pass with `VITE_USE_MOCKS=true`. Integration with the real API is PENDING T18: the contract is `docs/api-contract.md`. No Playwright smoke yet; no browser run of the map was done (Leaflet is stubbed in tests) |
| T23-T30 | MISSING | |
| Incorrect / stale | fixed | Postgres compose service, psycopg dependency still in `pyproject.toml` (unused, to remove), `web/` paths |

## T22 Claude explainer (DB-independent part)
| Item | Status | Notes |
|---|---|---|
| `explainer/schemas.py`, `evidence.py`, `grounding.py`, `fallback.py`, `client.py`, `prompts/v1.md` | DONE | strict mypy and ruff clean; 31 unit tests in `backend/tests/unit/explainer/`; package coverage 99% (fake transport only, no API call ever made) |
| SQL cache store (`ops.explainer_cache`), persistent daily budget ledger, API endpoint, evidence query from the DB | MISSING (T22b) | `CacheStore` protocol and `Budget` are ready to be backed by SQL |
| Live call against the real Anthropic API | NOT VERIFIED | no key available; `AnthropicTransport` is `pragma: no cover`; temperature is sent via `extra_body` because the installed SDK's `create()` has no `temperature` parameter, and newer models may reject it; check on first live run |
| Placeholder token prices | ASSUMPTION | default 1/5 USD per million tokens, configurable per model through `ExplainerClient(prices=...)`; not verified against current price list |
