# CLAUDE.md: POS Feed Reconciliation Pipeline (C5i Capstone Brief 18)

Authoritative spec: `POS Feed Reconciliation Pipeline - Plan.pdf` (Final plan v1.0, 11 Dec 2026), mirrored in
`docs/` (brd, design, 12 ADRs, task-plan). If code and spec disagree, the spec wins; if the spec is silent or
wrong, STOP and ask (see Workflow). Never silently change an agreed decision. Unresolved items: `docs/open-decisions.md`.

## Purpose
Nightly till files (H/L/P/Z records) from 40 synthetic stores / 160 tills arrive late, twice, or cut short. The pipeline
ingests incrementally and idempotently, reconciles every store-day to the till's own Z trailer, publishes only what it can
prove (PROVISIONAL or FINAL, versioned, traceable to file and line), quarantines what it cannot, and proves all of it with
fault injection, a chaos scorecard and a CI gate. Synthetic data only: no real customer, C5i or client data, ever.

Store-day states: `AWAITING` · `PROVISIONAL` · `FINAL` · `QUARANTINED`. Terminology is fixed: store-day, till file, trailer (the Z-report),
restatement, quarantine case, paise, lineage. Use these words in code, docs and PRs.

## Non-negotiables (plan 19.2; a PR that breaks one is rejected)
1. **Money is integer paise** (`BIGINT` / Python `int`). Never `float`, never `Decimal` in core. Use `posrecon.money`. (ADR-004)
2. **Never overwrite a core row with different content.** Conflicts go to `core.key_conflict`; the store-day is quarantined. (ADR-003)
3. **All time comes from `posrecon.clock.Clock`.** Never call `datetime.now()`/`utcnow()`/`date.today()`/`time.time()` in `src/`.
4. **Every new rule, reason or alert code is added to its enum AND gets a scenario** in `eval/scenarios/`.
5. **Only the core pipeline writes business data** (`landing_*`, `core_*`, `recon_*`, `publish_*`). `backend/api/` may write only
   `ops_command`, `ops_explainer_cache`, `audit_*`. Dagster and the explainer write nothing.
6. **Never edit an Alembic migration that is on main.** Add a new revision (expand/contract; expand-only until a later release).
7. **Every change ships with tests.** Run `make test scenarios` (and `make lint typecheck`) before declaring done.
8. **Never read or write `secrets/` or `truth/`, or any env file other than the local `.env` / `.env.example`.** Those two MAY be edited with the file tools for configuration (human authorisation 2026-12-17) but their values are never printed, logged or put in docs/summaries. Never invent credentials; leave them empty. The Claude API key never enters an agent session.
9. **Never force-push or merge a PR.** Single-branch workflow (human decision 2026-12-17): commit and push directly to `main`; no PRs, no extra branches.
10. **Start every task in plan mode**; restate acceptance criteria and the task-plan ID before writing code.

## Architecture and boundaries (docs/design.md, ADR-005/006/010)
```
generator/ (posrecon-sim) -> data/incoming -> Dagster (sensor, jobs) -> backend/src/posrecon (core) -> SQLite (WAL)
                       Flask backend/api/ <- reads / writes commands only <- React frontend/ ; api -> Claude API (evidence only)
```
| Component | Responsibility | Must never |
|---|---|---|
| `backend/src/posrecon/` | ALL business logic: parse, merge, conflicts, rules R01-R08, state machine, publish, lineage, backfill, release, explainer logic | import Flask/Dagster/generator; read the clock; touch `truth/` |
| `backend/orchestration/` | Dagster sensor, jobs, schedule, asset checks only | contain business logic or business SQL |
| `backend/api/` | Read API (`/api/v1`), commands (release, backfill), auth/roles, explainer, health | write landing/core/recon/publish |
| `frontend/` | Display what the API returns | compute figures |
| `generator/` | Store master, till files, ground truth, fault injector | write to the DB; be imported by `src/` |
| `eval/` | Scenario runner, chaos, baseline, report. The ONLY reader of `truth/` | run in pipeline containers |
| SQLite | Single source of truth; one transaction per unit of work, serialised writes (`BEGIN IMMEDIATE`) | hold the Claude API key |
| Claude explainer | Advisory text from evidence JSON only; grounded, cached, deterministic fallback | have tools, DB access, or influence any number/state |

Published figures are append-only versions (`figures_hash`), auditable and traceable. Synthetic ground truth is never
reachable from the pipeline (not mounted in pipeline containers; CI fails if `src/` references it).
Enforced by ruff `TID251`, `scripts/check_boundaries.py`, pre-commit and CI.

## Technology stack
Python 3.12 (`uv`, lockfile with hashes), SQL; **SQLite >= 3.35 in WAL mode** (approved change to ADR-005); Alembic; SQLAlchemy Core + SQL files
(no ORM on the hot path); Dagster; Flask + Pydantic v2 + waitress (ADR-016); React + TypeScript + Vite, react-leaflet, Recharts, TanStack
Query; Anthropic Messages API (`claude-haiku-5-5` quick, `claude-sonnet-5-5` deep, configurable); pytest, Hypothesis, real SQLite files
for integration, Playwright UI smoke; ruff, strict mypy on `src/posrecon`, eslint, bandit, pip-audit, npm audit, gitleaks, trivy;
Docker, Compose, GitHub Actions, GHCR, Caddy. Do not add frameworks or tools beyond this list without an ADR.

## Repository layout (plan 19.1)
`backend/` (`src/posrecon/` core: clock, config, money, db/, ingest/, merge/, recon/, publish/, backfill/, ops/, explainer/, cli.py; `api/`; `orchestration/`; `tests/` unit, integration, property, hooks) ·
`run.py` (single startup command: dataset, Flask API, Vite; ADR-017) · `frontend/` (React/Vite/TS) · `generator/` (+ `tests/`) · `eval/` (scenarios/*.yaml, runner, chaos, baseline_naive, report, dataset manager) ·
`db/migrations/` (Alembic, SQL in `db/migrations/sql/`) · `deploy/` · `scripts/` · `docs/` (+ `docs/adr/`, `docs/reference/`) ·
`.claude/` (settings.json, hooks/, skills/, commands/) · `.github/workflows/` (ci, security, deploy).

## Coding conventions
- Python: ruff format + ruff check clean, `mypy --strict` clean for `backend/src/posrecon`, full type hints, `from __future__ import annotations`,
  line length 100. No `print` in library code (use structured JSON logging with run_id, file_id, store_id, business_date).
- Naming: modules/functions `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`; money fields end `_paise`; rule codes `R01`-`R08`,
  warnings `W01`-`W03`, file rejects `F01`-`F09`, row errors `E01`-`E07`, scenarios `Sxx_<slug>.yaml`, ADRs `NNN-<slug>.md`.
- SQL: set-based, parameterised only (never string-built), kept in `.sql` files for merge/reconcile. Identity of a line is
  `(store_id, till_id, business_date, txn_no, line_no)` (ADR-002).
- Comparisons of money are exact integer equality (zero tolerance). A parser never uses `eval`; filenames are never used as paths.
- TypeScript: strict, no `any`, eslint clean. Money arrives as integer paise plus a formatted string; the UI never does float math.
- API: `/api/v1`, RFC 9457 `problem+json`, cursor pagination, OpenAPI generated and committed (drift check in CI).

## Database and migration standards
- Schema = plan Appendix A translated to SQLite (`db/migrations/sql/0001_initial_schema.sql`; translation table in `docs/reference/postgres-to-sqlite.md`; the PostgreSQL original stays in `docs/reference/schema.sql`). Never copy PostgreSQL DDL blindly; never weaken an invariant.
- Seven table prefixes: `ref_ landing_ core_ recon_ publish_ ops_ audit_`. Four application roles (`posrecon.db.roles`): pipeline (sole business writer), api, readonly, admin (migrations). Timestamps are UTC TEXT from `Clock`; money is INTEGER paise; use `posrecon.db.transaction()` for every unit of work. No PostgreSQL dependencies or services.
- Migrations are **expand-only** (add tables/columns/indexes) so the previous image runs on the new schema; removals ship in a later
  release with a `# contract-release:` marker. Every revision has a tested `downgrade`. Use the `db-migration` skill.
- Published versions are never updated in place except `superseded_at`. `core.till_trailer` deliberately has no CHECKs.

## Testing and acceptance
- Every FR/AC maps to a scenario (S01-S25) or invariant (I1-I6). Scenario gate (S01-S25), chaos gate (`make chaos SEED=42`) and
  coverage >= 85% on the core library are required CI checks. Same seed => byte-identical data and identical scorecard.
- Layout: `backend/tests/unit`, `backend/tests/property` (Hypothesis for parser and merge), `backend/tests/integration` (real SQLite files), `backend/tests/hooks`, `generator/tests`.
- A task is done only when its task-plan "Done when" criteria pass, `make verify` is green, and docs are updated.
- Never weaken, skip or delete a test/gate to get green. Report failures with the real output.

## Security
- No secrets in code, images, logs or git. `.env` is untracked; `.env.example` holds placeholders only. Gitleaks pre-commit + CI.
- Env policy (OD-6, resolved 2026-12-17): the agent may Read/Edit/Write the local `.env` and `.env.example` only; the `guard_secrets` hook blocks printing them (cat/type/Get-Content) and blocks every other env variant (`.env.production`, `.env.staging`, ...). Never read `secrets/` or `truth/`. The agent must not touch any non-prod/prod infrastructure (no ssh, cloud CLIs,
  `make deploy|rollback`, `compose.nonprod.yml`) and must not edit `.github/workflows/**` or `.claude/settings.json|hooks` without a human
  prompt. Never bypass hooks (`--no-verify`, `SKIP=`). Never disable a CI security or quality gate.
- Explainer input is structured fields built by our code, never free text from files (prompt-injection surface).
- Roles: viewer, approver (release needs note >= 20 chars), admin; every human action audited. Scan findings are fixed or
  risk-accepted in `docs/security.md`.

## Git and pull requests
- Single branch `main` (human decision 2026-12-17): no feature branches, no PRs. Conventional-style commit messages with task ID,
  acceptance criteria met, tests run and scenarios affected in the description. Never force-push, never merge a PR.
  Human review happens on the pushed commits (cross-review pairs in `docs/task-plan.md`).
- Record each agent-generated PR outcome in `docs/review-log.md` (skill `review-pr`).

## Documentation
Keep `docs/` in step with code in the same PR: `design.md` for behaviour, an ADR for every design decision (skill `new-adr`),
`runbook.md` for operations, `security.md` for scans/risk, `task-plan.md` status. Mark unknowns OPEN in
`docs/open-decisions.md`; never guess. Evaluation numbers come only from `make eval-report` output, never typed by hand.

## Agent execution workflow
1. **Gather context** (this file, the task row in `docs/task-plan.md`, relevant ADRs, the one package involved). Do not load unrelated code.
2. **Plan** in plan mode: restate task ID and acceptance criteria, list files, tests and scenarios. If a design decision is needed,
   STOP and draft an ADR (skill `new-adr`) for human approval. Ask only for genuinely open decisions.
3. **Execute** in small steps; hooks lint on every edit. Prefer dedicated tools over shell.
4. **Observe**: read real tool output; do not assume success.
5. **Validate**: `make lint typecheck test scenarios` (or `make verify`); the Stop hook re-runs unit tests. State exactly what ran and what did not.
6. One task per session; delegate independent work (UI components, scenario fixtures) to separate branches/sessions.
   Slash commands: `/start-task`, `/verify`, `/open-decisions`. Skills: `add-scenario`, `new-adr`, `db-migration`, `review-pr`.

## Common commands
`make setup` · `make db-init` / `make db-reset` · `make fmt lint typecheck` · `make test` (unit+property) / `make test-int` · `make scenarios` ·
`make chaos SEED=42` · `make eval-report` · `make validate` · `make verify` · `make start` (= `python run.py`, ADR-017) · `make dataset-generate|dataset-regenerate|dataset-list` · `make rollback TAG=<sha>` (human only).
Status: foundation, database, generator, core pipeline, Flask API, React UI and dataset manager are implemented; see `docs/task-plan.md` and `docs/implementation-status.md`. Virtual environment prompt is `(venv)` (`.venv`, created by `make setup`).
