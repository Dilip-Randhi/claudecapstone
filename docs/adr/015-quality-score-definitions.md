# ADR-015: Data-quality score definitions and read-only quality views

Source: problem statement (Brief 18) success metrics; the two-dashboard plan (Financial and Data Quality).

- **Status:** Proposed (needs human approval of the score formulas)
- **Date:** 2026-12-22
- **Owner role:** C

## Context

The evidence for the problem statement (duplicates after replay, late restatement, quarantine, freshness) lives in scenarios and the chaos scorecard, not on screen. The reference design shows a health score and quality dimensions. The spec defines none, and the quality views must not add tables, migrations or writes.

## Decision

1. **Read-only, derived at read time.** The quality and finance endpoints (`backend/api/quality.py`) are GET, viewer role, on the pooled READONLY engine. No new tables.
2. **Integer tenths of a percent** (`pct10`, 1000 = 100.0%); 1000 when there is nothing to measure. No floats.
3. **Six dimensions**, over the selected date range and store:
   - **Complete** = sum(tills_received) / sum(tills_expected) over store-days with data.
   - **Consistent** = pass rate of R02-R06.
   - **Valid** = 1 - rejected rows / record rows (`landing_rejected_row` over `landing_source_file.record_rows`).
   - **Timely** = 1 - overdue store-days / store-days with data.
   - **Unique** = 1 - store-days with an OPEN key conflict / store-days with data.
   - **Integrity** = pass rate of R01, R07, R08.
   - **Health** = integer mean of the six.
4. **Rule pass rate** uses the latest `run_id` per (store, till, date, rule), because results are written only on change (ADR-013).
5. **Late file** = first received after D+1 02:00 IST (D 20:30 UTC).
6. **Financial figures are clean only**: the current version of PROVISIONAL or FINAL days. A QUARANTINED day keeps its last version (ADR-007) but is excluded from Financial totals and listed as excluded.
7. **"Null %"** is shown as the rejected-row share by error code (core columns are NOT NULL).
8. **Anomaly kinds** are display labels over existing codes: R02/R05/R06/R07 = FINANCIAL_MISMATCH, R08 = DUPLICATE_CONFLICT, R01 = TRUNCATED, R03/R04 = COUNT_MISMATCH, plus REJECTED_FILE and OVERDUE (TILL_OVERDUE alert). No new rule, reason or alert code.
9. **`CASH_MISMATCH`** is a seed-only fault in `eval/chaos.py` (a payment amount edited, so R06 and R07 fail). It adds no code to the pipeline enums.

## Alternatives considered (rejected)

- **Stored score tables.** Need a migration and a writer; scores would drift from the data.
- **Weighted health score.** No basis for weights in the spec; the plain mean is easy to explain.
- **Float percentages.** Violates the integer-only rule for figures.

## Consequences

Scores are explainable and testable against separate SQL. They are measures of this synthetic data and the rules, not of a finance ledger. Changing a formula changes the displayed numbers, so it needs a new ADR.

## Related

Brief 18 success metrics; R01-R08; ADR-003, ADR-007, ADR-013, ADR-014; `backend/tests/integration/test_quality_api.py`.

## Links

`docs/api-contract.md`, `docs/design.md` ADR index.
