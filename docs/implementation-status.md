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
| Merge SQL (T08 groundwork) | PARTIAL | `txn_line` entity only (payment, trailer variants pending T08) |
| T06 parser, T07 registry, T08 staging/merge wiring | MISSING | next |
| T09 scenario runner, T10-T13 rules/state/publish/finalise | MISSING | `eval/runner.py` and `eval/chaos.py` are stubs: scenario and chaos gates are VACUOUS |
| T14 Dagster, T15 release, T16 backfill, T17 alerts, T18 API, T19-T21 UI, T22 explainer | MISSING | frontend is a scaffold; backend/api and orchestration are empty packages |
| T23-T30 | MISSING | |
| Incorrect / stale | fixed | Postgres compose service, psycopg dependency still in `pyproject.toml` (unused, to remove), `web/` paths |
