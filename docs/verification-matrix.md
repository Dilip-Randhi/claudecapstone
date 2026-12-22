# Verification matrix: Brief 18 problem statement to proof

Each row maps a statement in the brief to the test that proves it and where it shows in the app. Test names are real;
run results are in the last section. Figures come from the generated dataset (`python run.py`, `python -m eval.dataset`), not typed by hand.

| # | Statement | Proof | Visible in the app |
|---|---|---|---|
| A | Files arrive late | S08, S09, S13, S21; late fault in the seed | Data Quality: Pipeline Health, Profiling (late files) |
| B | Files arrive twice | S02, S03, S04, S12, S22 | Profiling (replayed files), Anomalies |
| C | Files cut short | S05, S06, S07 | Profiling (truncated), Anomalies |
| D | Sales disagree with the till count | S14-S16, S26-S28; `test_cash_mismatch_day_is_quarantined_and_not_published` | DQ Rules (R06/R07), Anomalies |
| E | Idempotent incremental load | S22; chaos "replay changed nothing" | Pipeline Health |
| F | Provisional or final, versioned | state machine tests; `test_quarantined_day_with_a_version_is_flagged_under_review` (ADR-007) | Store-day page |
| G | Backfill a range | S23, S24 | Runs |
| H | Fault injection and handling report | chaos, standard profile, 40 faults, seed 42 | Data Engineering > Resilience scorecard |
| I | Lineage figure to file and line | lineage tests | Store-day lineage |
| J | Trade on trustworthy numbers | `test_finance_totals_equal_clean_published_only`, `test_excluded_days_are_exactly_the_quarantined_set`, `test_every_grain_ties_out_to_the_clean_total` | Financial Dashboard and its excluded-days banner |

## Number validation (`backend/tests/integration/test_quality_api.py`)
Each endpoint is recomputed with separate SQL in the test: dates, bucketing (SQL and Python agree on every day),
rule pass rates, profile counts, open anomalies against open cases, pipeline health against the run table, scores
bounded, store filter adds up, raw landing data untouched by reads, `OVERRIDE_PUBLISH` never offered.

## Results (this build)
| Check | Result |
|---|---|
| Unit, property, hooks, generator tests | 254 passed |
| Quality API, generated dataset and API integration | 38 passed |
| Chaos seed 42, standard profile, 40 faults | 40/40 handled, wrong_published 0, naive wrong 27 (baseline unchanged) |
| Scenario runner | 27 pass, 1 pending (S25), 0 fail |
| Frontend: tsc, eslint, vitest | clean, 43 passed |
| Playwright e2e (real API) | 2 passed, 0 console errors |
| ruff, `mypy --strict backend/src/posrecon` | clean |
| p95 per quality endpoint, 90-day seed | all under 110 ms |

## Not verified or open
- S25 stays PENDING by decision (ADR-014); `--strict` exits 1.
- ADR-015 score formulas are Proposed, awaiting approval.
- Routes: existing `/stores`, `/lineage`, `/quarantine`, `/runs` kept instead of moving under `/finance`.
- Dagster live, Docker and the real Claude API were not run. The 200-fault chaos run is not planned.
