# Data, ingestion and traceability: how it actually works

Synthetic data only. This page describes the implemented behaviour (code references in brackets) and separates what is
synthetic, what is injected, and what the application genuinely computes.

## 1. Where the data comes from

| Question | Answer |
|---|---|
| How are till files generated? | `generator/` builds a store master (40 stores, 160 tills in the `eval` profile; 12 stores in `standard`) and simulates each till's trading day (`generator/simulate.py`): about 120 transactions per till-day, more at weekends and festivals, 1-6 lines each, about 3% returns, 2% after midnight, 5% split tender. Deterministic for a given seed. |
| File format | Pipe-delimited text, one record per line, LF endings: `POS_<store>_<till>_<YYYYMMDD>_01.psv` (`generator/format.py`). Records: `H` header (version, store, till, date, sequence, generated-at, POS version), `L` sale/return line, `P` payment (tender CASH/CARD/UPI), `Z` trailer (record, transaction and line counts, sales, returns, discount, net, cash, card, UPI). Every record ends with a CRC32 of its text. |
| What the dataset contains | Per till-day: one file of lines, payments and the till's own Z trailer. Money is integer paise. Reference data (store, till, closures) comes from the generator's master. |
| Where files are stored | The build runs the real pipeline in a temporary work folder; the result is a SQLite database kept in `data/datasets/<key>/dataset.db` with `manifest.json`. Every ingested till file is kept byte-for-byte in `data/datasets/<key>/files/<sha256>.psv` (the sha256 is the file's identity in `landing_source_file`). The pipeline's production landing folder is `data/incoming` (watched by the Dagster sensor); the dataset builder does not use it. |

## 2. How files reach the pipeline and are identified

- `eval.dataset` (via the chaos harness) places files into a work `incoming` folder in a planned delivery order and calls `ingest_incoming` (`eval/chaos.py`). In production the Dagster `incoming_file_sensor` polls `data/incoming` every 30 s (`backend/orchestration/definitions.py`).
- File identity is the sha256 of the bytes (`ingest/registry.py`). The same bytes under any name produce a replay receipt (`landing_file_receipt`) and change nothing. A file leaves `incoming` only after its transaction commits.
- Partial uploads (`.tmp`, `.part`, `.crdownload`) are skipped.

## 3. Faults: simulated versus detected

Faults are injected by harness transforms (`eval/filebuild.py`, `eval/chaos.py`), not by the generator: the generator's `inject` command is not implemented.

| Fault | How it is simulated | How the pipeline reacts |
|---|---|---|
| Duplicate file | Same bytes re-delivered under another name, or a re-export with sequence 02 and a new header | Same bytes: replay receipt only. Re-export: lines have identical content hashes, so the merge is a no-op. |
| Duplicate transaction | Same line key twice (scenario S12) | Identical content: no-op. Different content: both recorded in `core_key_conflict`, neither loaded, store-day quarantined. |
| Late file | Delivered 16 delivery slots later | Loaded when it arrives; the affected store-days are re-evaluated and restated. |
| Truncated file | Cut mid-row or with the Z dropped, followed by a complete resend two slots later | Valid rows load (ADR-009); no valid Z or count mismatch means `PARSED_INCOMPLETE` and rule R01/R03 fails, so the store-day is quarantined until the resend arrives. |
| Missing file | Never delivered | Store-day stays PROVISIONAL and the till is flagged overdue. |
| Conflicting resend | Same keys, one value changed | `core_key_conflict`, rule R08, quarantine. Core rows are never overwritten (ADR-003). |
| Tampered trailer / cash mismatch | Z or a payment altered with a valid CRC | Rules R02-R07 fail, quarantine. |
| Bad header, wrong name, bad version | Corrupted H record | File reject F01-F09; nothing loaded; alert raised. |

Row errors E01-E07 (bad CRC, bad field, amount arithmetic, timestamp outside the business day, record after Z, second H/Z) go to `landing_rejected_row`.

## 4. Identity, reconciliation and states

- **Transaction identity:** `(store_id, till_id, business_date, txn_no, line_no)`; payments use `tender_seq`; a trailer is keyed on `(store, till, date)`. A content hash over the business fields (not file name, sequence or generated-at) decides "same" versus "conflict" (`merge/merge.sql`).
- **Reconciliation:** exact integer equality in paise between what loaded and the till's own Z trailer (`recon/rules.py`): R01 trailer present, R02 trailer self-consistent, R03 counts, R04 sales/returns/net, R05 cash/card/UPI, R06 tenders, R07 per-transaction line versus payment sum, R08 no open conflicts.
- **States:** AWAITING (nothing received), PROVISIONAL (all rules pass but not final), FINAL (all expected tills reconciled and the clock is past D+2 06:00 IST; a FINAL day stays FINAL), QUARANTINED (any rule fails; the last published version stays visible and is flagged under review) (`recon/state.py`).
- **Release:** an approver may accept the incoming or keep the existing line for a line conflict, with a note of at least 20 characters; the action is audited (`recon/release.py`). Override publication is not implemented (ADR-014).

## 5. Publication, restatement, lineage

- Published figures are summed from core rows of reconciled tills, never from the trailer. They are versioned and append-only (`publish_store_day_sales`); `figures_hash` makes a recompute with the same figures a no-op.
- A changed figure supersedes the previous version, writes a `publish_restatement` row with old and new value and the trigger file, reason (LATE_FILE, RESEND_COMPLETION, RELEASE, BACKFILL) and severity (HIGH when a FINAL day changes).
- **Backfill** (`backfill/run.py`): REPUBLISH or REINGEST for a date range (at most 366 days), one transaction per date with checkpoints; an interrupted run resumes at the first date that is not DONE. Sequential, not parallel.
- **Trace a figure to its source:** `publish_store_day_sales` row, then `publish_figure_lineage` (version, file, till, rows, net), then `landing_source_file` (name, sha256) and `core_txn_line.source_file_id` plus `source_line_no` for the exact line. In the UI: store-day page, then Lineage.

## 6. Persistence

SQLite (WAL). Tables by prefix: `landing_*` (source files, receipts, rejected rows), `core_*` (lines, payments, trailers, conflicts, history), `recon_*` (check results, store-day state, transitions, quarantine cases), `publish_*` (figures, restatements, lineage), `ops_*` (runs, commands, backfills, alerts, explainer cache), `audit_*` (human actions), `ref_*` (store, till). The served database is `data/datasets/<key>/working.db`, a persistent copy of the pristine `dataset.db`.

## 7. What a stakeholder sees: what is real and what is not

| Aspect | Status |
|---|---|
| Synthetic | Stores, tills, transactions, tender mix, till files and their Z trailers; reference data. |
| Simulated by injected faults | Late, duplicate, truncated, missing, conflicting and tampered files; cash mismatches. Injection is done by harness code. |
| Genuinely processed | Parsing, CRC and field validation, file registry, merge, conflict detection, rules, state machine, quarantine, publication, restatement, backfill, release, alerts, API, explainer fallback. The same library the production pipeline uses. |
| Calculated by the reconciliation engine | Every published figure, every rule result, every state and restatement. |
| Persisted and independently checkable | The whole result in SQLite; anyone can recompute net sales from `core_txn_line` and compare to `publish_store_day_sales`. |
| Assumptions or not yet real | The expected truth used to score chaos runs exists only inside `eval/` and is never read by the pipeline. Files are delivered by the harness, not by a live sensor, in the generated datasets; the Dagster daemon has never been run live. The Claude explainer has not been called against the live API in this repository's evidence. Override publication, payment and trailer release and parallel backfill are not implemented. ADR-013 and ADR-015 are still proposed. |

## 8. Business capability against the implementation

| Capability | Status |
|---|---|
| Idempotent incremental ingestion and deduplication | Implemented and tested (scenarios S01-S04, S11, S12). |
| Late-arriving data and affected-day restatement | Implemented (S05, S06, restatement log). |
| Store-day reconciliation invariants | Implemented (R01-R08, I1-I6). |
| Quarantine of failing store-days | Implemented with cases and release. |
| PROVISIONAL and FINAL figures | Implemented (S09, S10); finalisation lag D+2 06:00 IST is a configurable default (OD-4 open). |
| Backfill without full reload | Implemented, sequential, resumable (S23, S24). |
| Fault injection for duplicate, late and truncated files | Implemented in the evaluation harness; not in the generator CLI. |
| Lineage from figure to file and line | Implemented. |
| Chaos scorecard and CI gate | Scorecard implemented; the CI gate was never run on a hosted repository. |
