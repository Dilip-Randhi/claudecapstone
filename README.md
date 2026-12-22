# POS Feed Reconciliation Pipeline

C5i Capstone Brief 18 (Retail, Data Engineering). An incremental, idempotent ingestion and reconciliation pipeline for
nightly point-of-sale till files: it never publishes a figure it cannot prove, labels every published figure
PROVISIONAL or FINAL, versions it, and traces it to the exact source file and line. Synthetic data only.

**Status:** foundation, database (T03) and synthetic generator (T05) are implemented; parser, ingestion, reconciliation, API and UI are not yet (see [implementation status](docs/implementation-status.md)).
**Approved change:** SQLite (WAL) replaces PostgreSQL 16 ([ADR-005](docs/adr/005-sqlite-database.md)); code is split into `backend/` and `frontend/`.
Spec: `POS Feed Reconciliation Pipeline - Plan.pdf` (Final plan v1.0), mirrored in [docs/](docs/): [BRD](docs/brd.md),
[design](docs/design.md), [ADRs](docs/adr/), [task plan](docs/task-plan.md), [open decisions](docs/open-decisions.md).

## Architecture
```mermaid
flowchart LR
  GEN[generator / fault injector] -->|till files| IN[/data/incoming/]
  IN --> DAG[Dagster: sensor + jobs]
  DAG --> CORE[src/posrecon core library]
  CORE -->|sole writer| PG[(SQLite WAL)]
  PG --> API[FastAPI api/]
  API -->|commands| PG
  API -->|evidence only| CL[Claude API explainer]
  WEB[React web/] --> API
```
The pipeline is the only writer of business data; the API reads and writes commands only; Claude never touches numbers.
Full design: [docs/design.md](docs/design.md).

## Quick start
Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/), Node 20+, GNU make
(on Windows use Git Bash or WSL for `make`).
```bash
make setup      # uv sync, .env from .env.example, npm ci, pre-commit install
make db-init    # create/migrate data/posrecon.db (SQLite, no server needed)
make verify     # lint, typecheck, tests, scenarios, validate
make down
```
Evaluation and checks (real output only, see [docs/evaluation-report.md](docs/evaluation-report.md) and the table in [docs/one-page-summary.md](docs/one-page-summary.md)):
```bash
python -m eval.chaos --seed 42 --faults 40 --profile demo --days 30 --out eval/results   # ~10 min
python -m eval.load                       # freshness batch + 20-user API test, ~3 min
python -m eval.report                     # regenerates docs/evaluation-report.md, ~1 min
cd frontend && npm run e2e                # Playwright smoke against the real API, ~1.5 min
```
Other targets: `make help`. `make demo`, `make chaos`, `make eval-report`, `make rollback` are pending their tasks (see Makefile).

## Working with Claude Code
Read [CLAUDE.md](CLAUDE.md) first. Project permissions, hooks and skills live in `.claude/`
(`guard_secrets`, `guard_migrations`, `guard_bash`, `post_edit_lint`, Stop test hook; skills `add-scenario`, `new-adr`,
`db-migration`, `review-pr`). Start each task with `/start-task T##` in plan mode. Never commit `.env`; never push to `main`.

## Layout
`backend/` (`src/posrecon/` core, `api/` FastAPI, `orchestration/` Dagster, `tests/`) · `frontend/` React · `generator/` simulator · `eval/` scenarios and chaos ·
`db/migrations/` Alembic · `deploy/` · `scripts/` · `docs/` · `.github/workflows/`.

## Demo with two dashboards
`python -m eval.demo` builds (or reuses) a cached 90-day seed and serves the API and UI. Users: `demo` (viewer) and `approver`;
passwords come from `--password` / `--approver-password` or `DEMO_PASSWORD` / `DEMO_APPROVER_PASSWORD` and are never printed.
Financial Dashboard = clean published figures; Data Quality Dashboard = raw counts and rule results. See `docs/verification-matrix.md`.
