# Stakeholder walkthrough (12 minutes + questions)

Not yet rehearsed with a timer. Numbers come from `docs/evaluation-report.md` and `eval/results/` (regenerate with `python -m eval.report`); the on-screen figures come from the generated dataset, never typed by hand. What is synthetic, injected and genuinely computed is stated in [data-pipeline.md](data-pipeline.md) section 7: say it at the start.

## Before you start (off stage)
1. `python run.py` (first start builds the dataset, which takes many minutes; later starts reuse it). The browser opens on the UI. Sign in as `admin` (password: [README](../README.md#sign-in)).
2. Optional pre-check: `python -m eval.report`, and `cd frontend && npm run e2e`.
3. Fallback if anything fails: show `docs/evaluation-report.md`.

## Script
| Min | Say / show | Proof on screen |
|---|---|---|
| 0:00 | **Problem.** Till files arrive late, twice or cut short; finance finds out when sales disagree with cash. | `docs/one-page-summary.md` |
| 1:30 | **Promise.** Publish only what can be proved, label it PROVISIONAL or FINAL, version it, trace it to file and line, quarantine the rest. | Finance tab: Overview (net sales, collected, data trust, held-back value) |
| 3:00 | **Map.** Store-days coloured by state; open one store, then till, file, lines and lineage. | Finance tab: Stores (map hover shows collected amount; side panel, table), store-day, Lineage; breadcrumbs return to the same Stores view |
| 5:00 | **Fault proof.** Injected faults all handled; wrong published store-days 0; the naive loader on the same deliveries publishes wrong ones. | Data Engineering tab: Resilience; `eval/results/chaos_seed42.json` |
| 6:30 | **Data engineering view.** Rule results R01-R08, anomalies, pipeline health, data sources. | Data Engineering tab: Health (score, severity split, rule pass rate, freshness, last run), Ingestion (duplicates ignored, truncated and rejected files, row errors, file inspector), Rules (R01-R08 heatmap), Anomalies, Pipeline, Resilience (fault-injection scorecard vs a naive loader) |
| 7:30 | **Quarantine and release.** Open a case; advisory explainer (evidence only, deterministic fallback); a release needs a note of 20+ characters and is audited. Line-conflict accept and keep-existing work; override publish and trailer accept are refused until v2 (ADR-014). | Operations: Quarantine, case page |
| 9:00 | **Late data and backfill.** A restatement shows old value, new value and the file that caused it; backfill a date range without reloading everything (admin). | Finance tab: Restatements (list, severity filter, "what did the report say then" comparison); Operations: Runs & backfills |
| 10:00 | **Scenarios and speed.** Scenario gate results and measured timings from the report. | Evaluation report |
| 11:00 | **Honest limits.** See below. | |

## Limits to state
- Chaos baseline: 12 stores (`standard` profile), 30 days, 40 faults, not 200 faults / 90 days.
- Faults are injected by evaluation code, files are delivered by the dataset builder, and the Dagster daemon has not run live.
- Freshness is a single-batch upper bound; API latency varied about 2x between runs on one machine.
- Not demonstrated: blocked-merge pull request, non-prod deploy and rollback, live Claude API calls, Playwright in CI.

## Generating other data for the walkthrough
`python run.py --days 30 --faults 20` creates and serves a second dataset (the first stays). `python -m eval.dataset list` shows them; `python -m eval.dataset use <key>` selects one; `python run.py --rebuild` regenerates the selected one.
