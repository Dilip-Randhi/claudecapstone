# One-Page Summary — DRAFT

> **DRAFT.** Status: foundation phase; results pending. No measured results are included. Source: Final plan v1.0 §1, §3.2, §7.3.

## POS Feed Reconciliation Pipeline (C5i Capstone Brief 18)

**Problem.** Every night each till sends head office a file of the day's sales. Files arrive late, twice, or cut short. Finance finds the damage only when the sales report disagrees with the cash count and patches figures by hand, so next-morning trading decisions run on numbers that change by the afternoon and nobody knows which numbers are safe.

**Solution.** An incremental, idempotent ingestion and reconciliation pipeline that never publishes a figure it cannot prove, and labels every published figure PROVISIONAL or FINAL, versioned and traceable to source files and lines. Duplicates change nothing; late data restates only the affected store-days with a logged old/new value; each store-day must reconcile exactly to the till's own Z-report trailer or it is quarantined (other stores still publish). Fault injection and a chaos scorecard prove each behaviour and act as a CI gate.

**Architecture (5 bullets).**
- Synthetic store simulator drops till files into a landing folder; Dagster (orchestration only) calls the `posrecon` core library.
- `posrecon` (plain Python + SQL) parses, merges, reconciles, publishes; the pipeline is the only writer of business data.
- SQLite (WAL; originally PostgreSQL 16, ADR-005 amended) with table groups ref · landing · core · recon · publish · ops · audit is the source of truth.
- FastAPI serves read APIs and commands only; React + Leaflet map-first UI talks only to the API.
- A Claude explainer gives advisory, evidence-only, grounded explanations of quarantined days and never changes a number.

**Metric targets (§3.2).**
| Metric | Target |
|---|---|
| Quarantine recall / false quarantine | 100% / 0% |
| Duplicate-transaction rate after replay | 0 |
| Late-data restatement correctness | 100% |
| Backfill (30 days × 40 stores) | ≤ 2 min republish / ≤ 10 min re-ingest (initial) |
| Freshness | p95 ≤ 10 min; ≥ 99% by 06:00 IST |

**Stack.** Python 3.12, SQLite (WAL), Alembic, SQLAlchemy, Dagster, FastAPI + Pydantic v2, React + TypeScript + Vite, Docker Compose, GitHub Actions, Caddy; pytest, hypothesis, ruff, mypy (strict on core), bandit, pip-audit, gitleaks, trivy.

**Status.** Foundation phase; results pending. See [task-plan.md](task-plan.md) and [open-decisions.md](open-decisions.md).
