# Demo Script (T29) — DRAFT

> **DRAFT, not rehearsed.** The plan's "three timed rehearsals ≤ 15 min" have not happened. Numbers below are from the
> 2026-12-18 runs (`docs/evaluation-report.md`, `docs/one-page-summary.md`, `eval/results/`). The chaos run is the **demo
> profile** (12 stores, 30 days, seed 42, 40 faults); the 200-fault / 90-day run is deferred. Target length: 12 min + Q&A.

## Before you start (2 min, off stage)
1. `python -m eval.report` (about 1 min) so the report matches the screen; `cd frontend && npm run e2e` (about 1.5 min) as a live pre-check.
2. Start the API on a seeded database (`python frontend/e2e/serve_api.py` from the repo root) and the UI (`npm run dev` in `frontend/` with `VITE_API_URL=/api/v1 E2E_PROXY=http://127.0.0.1:8000`).
3. Fallback if anything fails: show `docs/evaluation-report.md` and the recorded video (not yet recorded).

## Script
| Min | Say / show | Proof on screen |
|---|---|---|
| 0:00 | **Problem.** Till files arrive late, twice or cut short; finance finds out when sales disagree with cash. | `docs/one-page-summary.md` problem paragraph |
| 1:30 | **Promise.** Publish only what can be proved, label it PROVISIONAL or FINAL, version it, trace it to file and line; quarantine the rest. | Store-day states and the trailer (Z-report) reconciliation in the design |
| 3:00 | **Map.** Log in, open the map: coloured store-days, one store opened to till, file, lines and lineage. | UI map, store-day page (the same path `npm run e2e` checks: 0 console errors, passes) |
| 5:00 | **Fault proof.** 40 injected faults, 40 handled; quarantine recall 100%, false quarantines 0, duplicates after replay 0%, restatement correctness 100%, **wrong published store-days 0**. | Head-office page (`/chaos/latest`) and `eval/results/chaos_seed42.json` |
| 6:30 | **Baseline.** A naive loader on the same deliveries publishes **27 wrong store-days**; ours 0. | Evaluation report, baseline section |
| 7:30 | **Quarantine and release.** Open a quarantine case; the explainer gives advisory text from evidence only, with a deterministic fallback; a release needs a note of 20+ characters and is audited. Say plainly: line-conflict accept and keep-existing work; override publish and trailer accept are **refused until v2 (ADR-014 accepted)**. | Case page, explain panel |
| 9:00 | **Scenarios.** 27 pass, 1 pending (S25: one assertion cannot be met under the ADR-014 decisions), 0 fail. | Evaluation report scenario table |
| 10:00 | **Speed.** One simulated night, 154 files published in 56.6 s (batch upper bound; target p95 ≤ 10 min). API p95 for map + store-day at 20 users: **198.5 ms** in the latest run (target ≤ 300 ms); an earlier identical run gave 375 ms, so quote it as "about 200–400 ms, varies by run". Backfill 30 days on the demo profile: republish 12.1 s, re-ingest 107.6 s. | `eval/results/load.json`, report performance table |
| 11:00 | **Honest limits.** See below. | |
| 12:00 | Questions. | |

## Limits to state (do not skip)
- Chaos was run on the demo profile with 40 faults, not 200 faults / 90 days (fixed ingest and replay cost).
- Freshness is one batch, an upper bound for p95, not a distribution. API latency varies about 2x between runs on this machine.
- Not demonstrated: blocked-merge PR, non-prod deploy and rollback (T27), override publish (refused until v2), live Claude API calls, Playwright in CI. The UI smoke covers login, map, store-day and head office only, not the release form.

## T24 blocked-merge demo: DEFERRED
The plan wants a real pull request blocked by the CI gate. Project rule: single branch, **no PRs, no merges by the agent**, so
this cannot be shown without a human. Say "deferred" on stage; do not mock it. When a human opens a PR whose change breaks
a gate, save the PR link and screenshots to `docs/evaluation-report.md` and update the T24 row.

## Slide outline (6 slides)
1. **Problem and cost** — late, duplicate and truncated till files; numbers that change after trading decisions.
2. **Design in one picture** — generator → Dagster → `posrecon` core → SQLite (WAL) → FastAPI → React; states AWAITING / PROVISIONAL / FINAL / QUARANTINED; only the pipeline writes business data.
3. **Never publish unproved figures** — trailer reconciliation (R01–R08), append-only versions, restatement log, quarantine, lineage to file and line.
4. **Proof by fault injection** — 40/40 faults handled, wrong published 0 vs 27 for the naive loader, 27 scenarios pass / 1 pending / 0 fail, 6/6 invariants (demo profile; state the scope).
5. **Operability** — 56.6 s for a 154-file night; API p95 198.5 ms (latest run, ~2x variance); backfill 12.1 s / 107.6 s; alerts and runbook; advisory explainer with fallback.
6. **Honest status and next steps** — deferred: 200-fault run, blocked-merge demo, deploy and rollback; S25 and override publish decided/deferred (ADR-014); ADR-013 still open.

## Two dashboards (added)
Sign in, land on the Financial Dashboard (clean figures, banner shows quarantined days excluded). Switch to Data Quality:
Overview, DQ Rules (R06/R07 fail on the cash-mismatch day), Anomalies (open case, link to the store-day). Approver: release a conflict;
only KEEP_EXISTING clears it (ADR-014, S25 pending).
