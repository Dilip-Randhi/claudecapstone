# POS Feed Reconciliation Pipeline

C5i Capstone Brief 18 (Retail, Data Engineering). An incremental, idempotent ingestion and reconciliation pipeline for
nightly point-of-sale till files: it never publishes a figure it cannot prove, labels every published figure
PROVISIONAL or FINAL, versions it, and traces it to the exact source file and line. Synthetic data only.

**Status:** ingestion, reconciliation, publication, backfill, Flask API, React UI and dataset manager are implemented (see [implementation status](docs/implementation-status.md) for gaps).
**Approved changes:** SQLite (WAL) replaces PostgreSQL 16 ([ADR-005](docs/adr/005-sqlite-database.md)); Flask API ([ADR-016](docs/adr/016-flask-api-layer.md)); dataset manager and single startup command ([ADR-017](docs/adr/017-dataset-manager.md)).
Spec: `POS Feed Reconciliation Pipeline - Plan.pdf` (Final plan v1.0), mirrored in [docs/](docs/): [BRD](docs/brd.md),
[design](docs/design.md), [ADRs](docs/adr/), [task plan](docs/task-plan.md), [open decisions](docs/open-decisions.md).

## Architecture
```mermaid
flowchart LR
  RUN[run.py + eval/dataset.py: dataset manager] -->|generates / reuses| GEN[generator + fault injection]
  GEN -->|till files| IN[/data/incoming/]
  IN --> DAG[Dagster: sensor + jobs]
  DAG --> CORE[src/posrecon core library]
  CORE -->|sole writer| PG[(SQLite WAL)]
  PG --> API[Flask api/]
  API -->|commands| PG
  API -->|evidence only| CL[Claude API explainer]
  WEB[React frontend/] --> API
```
The pipeline is the only writer of business data; the API reads and writes commands only; Claude never touches numbers.
Full design: [docs/design.md](docs/design.md).

## Quick start
Prerequisites: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+. `make` (Git Bash or WSL on Windows) is optional.
```bash
uv venv --prompt venv        # creates .venv; the prompt shows (venv)  (make setup does this too)
.venv\Scripts\activate       # Windows cmd / PowerShell  |  Git Bash or Linux/macOS: source .venv/Scripts/activate (.venv/bin/activate)
uv sync --all-extras --group dev && (cd frontend && npm ci)
cp .env.example .env         # local configuration; never commit it
python run.py                # single command: dataset, Flask API, React UI, opens the browser
```
### Single startup command
`python run.py` (or `make start`) runs four separate components in order: environment (`.env`), dataset (`eval/dataset.py`), Flask API (`python -m backend.api`, port 8000) and the React frontend (Vite, port 5173, proxies `/api`). Ctrl+C stops what it started.
- First start with no data builds a dataset through the real pipeline (90 nights by default; this takes a long time, so try `--days 6 --faults 10` first). Later starts reuse it.
- `python run.py --days 30 --faults 20` creates and serves another dataset; existing ones are kept. `--seed`, `--profile` select others.
- `python run.py --rebuild` regenerates the selected dataset; `--reset-data` restores the pristine snapshot (UI releases and backfills are otherwise persisted); `--api-only`, `--no-browser`, `--no-serve` are available.
- Generate without serving: `python -m eval.dataset generate|regenerate|list|use` (`make dataset-generate`, `dataset-regenerate`, `dataset-list`).
- Datasets live in `data/datasets/<profile>-<days>d-<faults>f-seed<seed>-<last night>/` (`dataset.db`, `files/`, `manifest.json`, `working.db`). Details: [runbook](docs/runbook.md), [data pipeline](docs/data-pipeline.md).

### Sign in
One local account, `admin`, has full access (dashboards, quarantine release with a note of 20+ characters, backfills). Its default password is `admin123`; set `APP_PASSWORD` before starting to change it. Use only on a local machine.

### Configuration
Variables are read from the environment or `.env` (template: `.env.example`): `DATABASE_PATH`, `API_HOST`, `API_PORT`, `UI_PORT`, `JWT_SIGNING_KEY`, `API_USERS` (set by `run.py` per run), `ANTHROPIC_API_KEY` (optional, enables the live explainer; empty uses the deterministic fallback), `ALERT_WEBHOOK_URL`.

## Application areas
- **Finance:** Overview (executive KPIs with change vs the previous period, trends, tender mix, regions, store ranking, store-day state heatmap, data trust; click to cross-filter), Stores (map with collected amount on hover, sortable table, state chips, side panel; keeps its place when you open a store and return), Restatements (what changed after the fact, plus a "what did the report say then" comparison).
- **Data Engineering:** Health (single-screen data health with deltas and drill-down, plus Trace a figure), Ingestion (files over time, replays ignored, rejected files F01-F09, row errors E01-E07, truncated and late files, file inspector), Sources, Datasets, Profiling, Quality scores, Rules (R01-R08 table and violations heatmap), Trends, Anomalies, Pipeline (runs, alerts, backfills), Resilience (chaos scorecard: faults handled, wrong figures published vs a naive loader; create it with `make chaos`).
- **Operations:** Quarantine (cases, explainer, release) and Runs & backfills.
Stakeholder script: [docs/stakeholder-walkthrough.md](docs/stakeholder-walkthrough.md).

## Evaluation and checks
Real output only (see [docs/evaluation-report.md](docs/evaluation-report.md)):
```bash
make verify                               # lint, typecheck, tests, scenarios, validate
python -m eval.chaos --seed 42 --faults 40 --profile standard --days 30 --out eval/results   # ~10 min
python -m eval.load                       # freshness batch + 20-user API test, ~3 min
python -m eval.report                     # regenerates docs/evaluation-report.md, ~1 min
cd frontend && npm run e2e                # Playwright smoke against the real API
```
Other targets: `make help`.

## Working with Claude Code
Read [CLAUDE.md](CLAUDE.md) first. Project permissions, hooks and skills live in `.claude/`
(`guard_secrets`, `guard_migrations`, `guard_bash`, `post_edit_lint`, Stop test hook; skills `add-scenario`, `new-adr`,
`db-migration`, `review-pr`). Start each task with `/start-task T##` in plan mode. Never commit `.env`; never push to `main`.

## Layout
`run.py` single startup command · `backend/` (`src/posrecon/` core, `api/` Flask, `orchestration/` Dagster, `tests/`) · `frontend/` React · `generator/` simulator · `eval/` scenarios, chaos and `dataset.py` (dataset manager) ·
`db/migrations/` Alembic · `deploy/` · `scripts/` · `docs/` · `.github/workflows/`.
