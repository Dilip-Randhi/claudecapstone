# One-Page Summary

> Targets from Final plan v1.0 §1, §3.2, §7.3. Measured results below are real run output; see the caveats.

## POS Feed Reconciliation Pipeline (C5i Capstone Brief 18)

**Problem.** Every night each till sends head office a file of the day's sales. Files arrive late, twice, or cut short. Finance finds the damage only when the sales report disagrees with the cash count and patches figures by hand, so next-morning trading decisions run on numbers that change by the afternoon and nobody knows which numbers are safe.

**Solution.** An incremental, idempotent ingestion and reconciliation pipeline that never publishes a figure it cannot prove, and labels every published figure PROVISIONAL or FINAL, versioned and traceable to source files and lines. Duplicates change nothing; late data restates only the affected store-days with a logged old/new value; each store-day must reconcile exactly to the till's own Z-report trailer or it is quarantined (other stores still publish). Fault injection and a chaos scorecard prove each behaviour and act as a CI gate.

**Architecture (5 bullets).**
- Synthetic store simulator drops till files into a landing folder; Dagster (orchestration only) calls the `posrecon` core library.
- `posrecon` (plain Python + SQL) parses, merges, reconciles, publishes; the pipeline is the only writer of business data.
- SQLite (WAL; originally PostgreSQL 16, ADR-005 amended) with table groups ref · landing · core · recon · publish · ops · audit is the source of truth.
- Flask serves read APIs and commands only; React + Leaflet map-first UI talks only to the API.
- A Claude explainer gives advisory, evidence-only, grounded explanations of quarantined days and never changes a number.

**Metric targets (§3.2).**
| Metric | Target |
|---|---|
| Quarantine recall / false quarantine | 100% / 0% |
| Duplicate-transaction rate after replay | 0 |
| Late-data restatement correctness | 100% |
| Backfill (30 days × 40 stores) | ≤ 2 min republish / ≤ 10 min re-ingest (initial) |
| Freshness | p95 ≤ 10 min; ≥ 99% by 06:00 IST |

**Stack.** Python 3.12, SQLite (WAL), Alembic, SQLAlchemy, Dagster, Flask + Pydantic v2, React + TypeScript + Vite, Docker Compose, GitHub Actions, Caddy; pytest, hypothesis, ruff, mypy (strict on core), bandit, pip-audit, gitleaks, trivy.

**Measured results** (2026-12-18; source: [evaluation-report.md](evaluation-report.md), `eval/results/`). Chaos is the standard profile (12 stores, 30 days, seed 42, 40 faults); the 40-fault standard-profile run is the accepted capstone baseline; the 200-fault / 30-day eval-profile run is deferred to non-prod CI (fixed ingest and replay cost).
| Metric | Target | Measured |
|---|---|---|
| Faults handled / quarantine recall / false quarantine | all / 100% / 0% | 40/40 / 100.0% / 0.0% |
| Wrong published store-days (pipeline vs naive loader) | 0 | 0 vs 27 |
| Duplicates after replay / restatement correctness | 0 / 100% | 0.0% / 100.0% |
| Backfill 30 days (standard profile): republish / re-ingest | ≤ 2 min / ≤ 10 min | 12.11 s / 107.58 s |
| Freshness, one simulated night (eval profile, batch upper bound) | p95 ≤ 10 min | 56.6 s for 154 files |
| API p95, map + store-day, 20 users, 30 s | ≤ 300 ms | 198.5 ms (5810 requests, 0 errors); an earlier identical run on the same code gave 375 ms, so expect large run-to-run variance |
| UI smoke (`cd frontend && npm run e2e`, real API) | 0 console errors | passes |
**Scope notes.** Freshness is a single-batch upper bound, not a per-store-day p95. Backfill and chaos were measured on 12 stores (standard profile); the plan targets 40 stores, so those figures are not yet comparable to the target. Load was one simulated night on a small database; API p95 varies about 2x between local runs (375 ms vs 198.5 ms on identical code).
Not yet demonstrated: the blocked-merge PR, override publish (refused until v2 per ADR-014), S25 v+1 assertion (pending), deploy/rollback (T27).

**Status.** Pipeline, API, explainer and report generator built; see [task-plan.md](task-plan.md) and [open-decisions.md](open-decisions.md).
