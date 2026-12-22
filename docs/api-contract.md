# API contract v1 (`/api/v1`) for T18 (backend) and T19-T21 (frontend)

Status: DRAFT written by the frontend engineer; the backend (T18) implements exactly this document. The frontend types
in `frontend/src/types/api.ts` and the mock layer in `frontend/src/api/mock/` mirror it. Raise contract questions in the
PR; do not diverge silently. Source of truth for behaviour: `docs/design.md` section 12 and ADR-008/010/012.

## 1. Conventions

- Base path `/api/v1`. JSON only (`application/json`), UTF-8. Field names `snake_case`.
- Served by Flask under waitress (`python -m backend.api`, `API_HOST`/`API_PORT`; ADR-016). The OpenAPI document is generated from the route registry, served at `GET /openapi.json` and committed as `docs/openapi.json` (`python scripts/gen_openapi.py`).
- **Dates** `YYYY-MM-DD` (business date, Asia/Kolkata). **Timestamps** ISO-8601 UTC with `Z` (`2026-12-02T01:30:00Z`).
- **Money** is never a float. Every amount is an integer-paise field ending `_paise` plus a sibling pre-formatted rupee
  string with the same name minus `_paise` (Indian grouping): `"net_sales_paise": 45230000, "net_sales": "₹4,52,300.00"`.
  Negative: `"-₹1,200.00"`. The UI never calculates figures.
- **Statuses**: store-day `AWAITING | PROVISIONAL | FINAL | QUARANTINED`. Flags: `under_review`, `overdue` (bool),
  `is_override` (bool, on published versions).
- **Rule codes** `R01`-`R08`. **Case reason codes** (`reason_codes`) are rule codes (`R01`..`R08`) as stored in
  `recon.quarantine_case.reason_codes`.
- **Pagination** is cursor based: `?cursor=<opaque>&limit=<1..200, default 50>`; responses
  `{"items": [...], "next_cursor": "opaque" | null}`.
- **Auth**: `Authorization: Bearer <JWT>` on everything except `/healthz`, `/readyz`, `/auth/login`. Roles are
  `viewer < approver < admin`; a higher role may do everything a lower one can. 401 without/invalid token, 403 for
  insufficient role.
- **Errors**: RFC 9457, `Content-Type: application/problem+json`:
  `{"type": "https://posrecon.example/problems/validation", "title": "Validation failed", "status": 422,
  "detail": "note must be at least 20 characters", "instance": "/api/v1/quarantine/7/release",
  "errors": [{"field": "note", "message": "min length 20"}]}` (`errors` optional). Problem `type` slugs used:
  `unauthorized`, `forbidden`, `not-found`, `validation`, `conflict`, `unavailable`.
- All GETs are read-only. Only POST endpoints write, and only `ops.command`, `ops.explainer_cache`, `audit.*`.

## 2. Public and auth

### GET /healthz  -> 200
`{"status": "ok"}`

### GET /readyz  -> 200 or 503 (problem+json `unavailable`)
```json
{"status": "ready", "db": true, "migrations_at_head": true, "last_run_status": "SUCCEEDED",
 "last_run_age_minutes": 42}
```

### POST /auth/login
Request `{"username": "approver1", "password": "..."}` -> 200
```json
{"access_token": "<jwt>", "token_type": "bearer", "expires_in": 3600,
 "user": {"username": "approver1", "role": "approver"}}
```
Bad credentials -> 401 problem. JWT claims: `sub`, `role`, `exp`. `GET /auth/me` (viewer) -> `{"username","role"}` is
also provided so the UI can restore a session.

## 3. Map and store-day

### GET /stores?date=D
`items` is the full list (no pagination; <= ~100 stores). `date` defaults to the latest business date with data.
```json
{"date": "2026-12-01", "items": [
 {"store_id": "S001", "store_name": "Koramangala", "city": "Bengaluru", "region": "South",
  "latitude": 12.9352, "longitude": 77.6245,
  "status": "PROVISIONAL", "reasons": [], "overdue": false, "under_review": false, "is_override": false,
  "net_sales_paise": 45230000, "net_sales": "₹4,52,300.00",
  "collected_paise": 45230000, "collected": "₹4,52,300.00",
  "cash_paise": 9000000, "cash": "₹90,000.00", "card_paise": 20000000, "card": "₹2,00,000.00",
  "upi_paise": 16230000, "upi": "₹1,62,300.00", "txn_count": 212, "published_version": 2,
  "tills_expected": 4, "tills_reported": 3, "current_version": 2,
  "restated_after_final": false, "open_case_id": null}]}
```
`reasons` are the open-case reason codes for QUARANTINED store-days (`["R04"]`), else `[]`. `net_sales_*` is `null` when no
published version exists (AWAITING, or QUARANTINED with nothing ever published). `restated_after_final` is true when a
HIGH restatement exists for the store-day. `collected_*` = cash + card + UPI of the current published version (equal to
net sales, enforced by a table CHECK); `cash/card/upi/collected/txn_count` are `null` (formatted siblings `null`) when nothing is published.

### GET /store-days/{store}/{date}
```json
{"store_id": "S001", "store_name": "Koramangala", "business_date": "2026-12-01",
 "status": "QUARANTINED", "overdue": false, "under_review": true,
 "tills_expected": 4, "tills_received": 4, "tills_reconciled": 3, "finalise_after": "2026-12-03T00:30:00Z",
 "current": { /* PublishedVersion or null */ },
 "tills": [ {"till_id": "T01", "received": true, "reconciled": true, "files": 1, "rules_failed": [],
             "trailer_net_sales_paise": 11300000, "trailer_net_sales": "₹1,13,000.00",
             "loaded_net_sales_paise": 11300000, "loaded_net_sales": "₹1,13,000.00"} ],
 "versions": [ /* PublishedVersion[], newest first */ ],
 "restatements": [ /* Restatement[] for this store-day */ ],
 "open_case": { /* CaseSummary or null */ },
 "transitions": [{"from_status": "PROVISIONAL", "to_status": "QUARANTINED", "actor": "pipeline",
                  "reason": "R04 failed", "at": "2026-12-02T01:30:00Z"}],
 "last_published_notice": "Last published version 2 (PROVISIONAL) is under review" }
```
`last_published_notice` non-null only when `under_review`.

**PublishedVersion**
```json
{"version": 2, "status": "PROVISIONAL", "is_override": false, "override_case_id": null,
 "sales_paise": 46000000, "sales": "₹4,60,000.00", "returns_paise": 770000, "returns": "₹7,700.00",
 "discount_paise": 120000, "discount": "₹1,200.00", "net_sales_paise": 45230000, "net_sales": "₹4,52,300.00",
 "cash_paise": 10000000, "cash": "...", "card_paise": 20000000, "card": "...", "upi_paise": 15230000, "upi": "...",
 "txn_count": 812, "line_count": 2301, "tills_expected": 4, "tills_reported": 3,
 "figures_hash": "<64 hex>", "published_at": "2026-12-02T01:30:00Z", "superseded_at": null, "published_run_id": 17}
```
(Names mirror `publish.store_day_sales`; each `*_paise` has its formatted sibling.)

**Restatement** (mirrors `publish.restatement`)
```json
{"restatement_id": 5, "store_id": "S001", "business_date": "2026-12-01", "from_version": 1, "to_version": 2,
 "old_net_paise": 40000000, "old_net": "₹4,00,000.00", "new_net_paise": 45230000, "new_net": "₹4,52,300.00",
 "delta_paise": 5230000, "delta": "₹52,300.00", "old_status": "PROVISIONAL", "new_status": "PROVISIONAL",
 "was_final": false, "severity": "INFO", "reason_code": "LATE_FILE",
 "trigger_file_id": 91, "run_id": 17, "at": "2026-12-02T01:30:00Z"}
```
`severity` INFO|HIGH; `reason_code` LATE_FILE|RESEND_COMPLETION|RELEASE|BACKFILL.

**CaseSummary**: `{"case_id": 7, "store_id": "S001", "store_name": "Koramangala", "business_date": "2026-12-01",
"status": "OPEN", "reason_codes": ["R04"], "opened_at": "...", "age_hours": 31}` (`age_hours` integer, server computed
from the pipeline clock).

### GET /store-days/{store}/{date}/tills/{till}
```json
{"store_id": "S001", "till_id": "T02", "business_date": "2026-12-01",
 "files": [ {"file_id": 88, "original_name": "S001_T02_20261201_001.till", "status": "PARSED_INCOMPLETE",
             "first_received_at": "...", "received_at": "...", "is_replay": false, "file_seq": 1,
             "record_rows": 540, "malformed_rows": 0, "has_valid_trailer": false,
             "reject_code": null, "reject_detail": null} ],
 "trailer": { /* Trailer or null */ },
 "loaded": {"txn_count": 100, "line_count": 540, "sales_paise": 0, "sales": "", "returns_paise": 0, "returns": "",
            "net_sales_paise": 0, "net_sales": "", "cash_paise": 0, "cash": "", "card_paise": 0, "card": "",
            "upi_paise": 0, "upi": ""},
 "rules": [ {"rule_code": "R04", "name": "Line count", "passed": false,
             "expected_value": 560, "actual_value": 540, "is_money": false, "detail": {}} ],
 "rows_file_id": 88 }
```
`Trailer` has the `core.till_trailer` fields (`record_count, txn_count, line_count, sales_paise, returns_paise,
discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, source_file_id, source_line_no`) with formatted
siblings. `loaded` = aggregates recomputed by the pipeline from core lines (the UI only displays them). `rules` lists
R01-R08 from the latest `recon.check_result`; `is_money` tells the UI whether expected/actual are paise (format as rupees)
or counts. `files[].is_replay` comes from `landing.file_receipt`; a replayed identical file appears once per receipt.
`rows_file_id` is the file whose rows to page for this till.

## 4. Files and lineage

### GET /files/{file_id}
```json
{"file_id": 88, "sha256": "<64 hex>", "original_name": "...", "size_bytes": 20432, "store_id": "S001",
 "till_id": "T02", "business_date": "2026-12-01", "file_seq": 1, "format_version": "1", "status": "PARSED_INCOMPLETE",
 "has_valid_trailer": false, "record_rows": 540, "malformed_rows": 2, "reject_code": null, "reject_detail": null,
 "first_received_at": "...", "parsed_at": "...",
 "receipts": [{"received_name": "...", "received_at": "...", "is_replay": false}],
 "rejected_rows": [{"source_line_no": 17, "error_code": "E03", "raw_excerpt": "L|..."}]}
```

### GET /files/{file_id}/rows?cursor=&limit=
Paged, ordered by `source_line_no`. Row = a core line (or payment/trailer) that this file sourced.
```json
{"items": [{"source_line_no": 5, "record_type": "L", "txn_no": 1, "line_no": 1, "txn_ts": "2026-12-01T09:12:00Z",
            "txn_type": "SALE", "sku": "SKU-0042", "qty": 2, "unit_price_paise": 49900, "unit_price": "₹499.00",
            "discount_paise": 0, "discount": "₹0.00", "line_amount_paise": 99800, "line_amount": "₹998.00",
            "raw": "L|1|1|...|"}],
 "next_cursor": "..."}
```
`record_type` `L` (line) or `P` (payment: then `tender` CASH|CARD|UPI and `amount_paise`/`amount` instead of line fields;
fields not applicable are `null`) or `Z`. `raw` is the original record text (<= 400 chars) for display only.

### GET /lineage/{store}/{date}?version=
`version` defaults to the current version.
```json
{"store_id": "S001", "business_date": "2026-12-01", "version": 2, "status": "PROVISIONAL",
 "net_sales_paise": 45230000, "net_sales": "₹4,52,300.00", "figures_hash": "<64 hex>",
 "versions_available": [2, 1],
 "files": [{"file_id": 88, "till_id": "T02", "original_name": "...", "line_rows": 540, "payment_rows": 130,
            "net_paise": 11000000, "net": "₹1,10,000.00"}],
 "files_total_net_paise": 45230000}
```
Invariant I3: `sum(files[].net_paise) == net_sales_paise`. Line-level drill uses `/files/{id}/rows`.

## 5. Sales, restatements, KPIs

### GET /sales?date=D&as_of=T&region=
`as_of` is a timestamp; the figures current at that moment are returned (FR17). `region` optional filter.
```json
{"date": "2026-12-01", "as_of": null, "region": null,
 "totals": {"provisional_paise": 1, "provisional": "₹...", "final_paise": 1, "final": "₹...",
            "net_published_paise": 1, "net_published": "₹...", "held_back_store_days": 2,
            "stores_final": 8, "stores_provisional": 2, "stores_quarantined": 1, "stores_awaiting": 1},
 "regions": [{"region": "South", "provisional_paise": 1, "provisional": "...", "final_paise": 1, "final": "...",
              "held_back_store_days": 1}]}
```
`net_published = provisional + final`. Held back = QUARANTINED + AWAITING store-days.
Also `GET /sales/daily?from=D1&to=D2` (viewer) for the 14-day chart:
`{"items": [{"date": "2026-12-01", "final_paise": 1, "final": "...", "provisional_paise": 1, "provisional": "..."}]}`.

### GET /restatements?since=&severity=&cursor=
`since` timestamp, `severity` INFO|HIGH. Paged `{items: Restatement[], next_cursor}` newest first.

### Quality and finance views (read-only, viewer; ADR-015)
Common query: `from`, `to` (default: first and last date with data), `store` (optional). Rates are integer tenths (`*_pct10`, 1000 = 100.0%); money is integer paise plus a formatted sibling.
- `GET /dates`: `{min, max, dates:[{date, store_days, published, quarantined, awaiting}]}` (only dates with data).
- `GET /quality/overview`: health score, six dimensions, store-day counts by state, raw files and records, open and critical anomalies, rule coverage, freshness, run success, excluded store-days.
- `GET /quality/profile`: file and receipt counts, truncated, late and replay shares, rejected rows by code, field stats, raw vs published counts.
- `GET /quality/scores`: the six dimensions and health per store, plus overall.
- `GET /quality/rules`: R01-R08 title, severity, evaluated, passed, violations, pass rate, last run.
- `GET /quality/trends?grain=day|week|month|quarter|year`: per bucket store-days, published, quarantined, files, late files, rule pass rate, clean net sales.
- `GET /quality/anomalies?status=&kind=&limit=&offset=`: quarantine cases, rejected files and overdue alerts as labelled issues.
- `GET /pipeline/health`: source block, run counts and success rate, on-time vs late arrivals, recent runs.
- `GET /quality/summary`: single-screen data health. `health`, `rule_pass`, `freshness`, `open_anomalies` (with `by_severity`) and the six `dimensions`, each as `{value, previous, delta, delta_pct10}` against the previous period of the same length (`previous`, `delta` are null when it holds no data); `rules` R01-R08 (violations, pass rate), `rule_pass_daily`, `last_run`, `last_file_received_at`.
- `GET /quality/rules/matrix?by=day|store`: failed checks per rule for each day (last 60) or store: `{rules, items:[{key, label, cells:{R01:{evaluated, violations}}}]}`.
- `GET /ingestion/summary`: files received, accepted, replays ignored, rejected, truncated (no valid trailer), late and row errors, each with previous-period delta; `clean_pct10`, `on_time_pct10`, `daily` series, `rejects_by_reason` (F01-F09) and `row_errors_by_code` (E01-E07) with titles.
- `GET /ingestion/files?status=&reason=&flag=late|replayed|no_trailer&limit=&offset=`: received files (status, reject code and title, receipts, replays, late, row errors), newest first, with `total` and `next_offset`. A file's rows and detail are `GET /files/{id}` and `/files/{id}/rows`.
- `GET /ingestion/rejects?code=&limit=&offset=`: refused rows (E01-E07) with file, line, excerpt and title.
- `GET /finance/overview?grain=`: clean totals (sales, returns, net, cash/card/UPI), trend by grain, store ranking, excluded (quarantined) store-days, restatements.
- `GET /finance/dashboard?from=&to=&store=&region=&grain=day|week`: the Finance Overview in one call (`backend/api/finance.py`). `range`; `previous` (the preceding period of equal length, `has_data`); `kpis`: `net_sales`, `gross_sales`, `returns` (+ `rate`), `transactions`, `avg_basket` (net / transactions, rounded half up, null without transactions), each with `value`, `prev`, `delta`, `delta_pct10`, `delta_label` ("+12.3%"), `direction`, `good` (null when there is no earlier period; for returns and restatements "down" is good) and a `spark` series `{bucket, value, text}`; `collected` (cash/card/UPI amounts and `*_share` `{pct10, label}`); `trust` (FINAL / PROVISIONAL / QUARANTINED (held back) / AWAITING store-day counts and shares, `held_back_paise` = last published value of quarantined days, never in totals); `restatements` (count, net impact, FINAL days changed, high count). Also `trend` (per grain), `daily`, `ranking` (stores with share, average basket and change), `regions` (ignores the `region` cross-filter so the comparison stays whole) and `heatmap` (`dates` x stores with state and net per cell, last 62 days). All ratios use exact integer arithmetic.
- `GET /finance/restatements?from=&to=&store=&region=&severity=INFO|HIGH`: `summary` (count, `net_impact_paise`, decreases, increases, `high_count`, `final_days_changed`) over the scope plus up to 200 `items` (restatement rows with `store_name`), newest first; `severity` narrows the list.
- `GET /finance/as-of?as_of=ISO&from=&to=&store=&region=`: the figures current at `as_of` against now for the same store-days: `then`, `now`, `difference` (net published, FINAL / PROVISIONAL / held-back counts) and up to 50 `changed` store-days (state and net then vs now).
- `GET /sales/daily?from=&to=&grain=`: `grain` added (default `day`); weeks start on Monday, quarters are calendar quarters.
- `available_actions` on a quarantine case no longer lists `OVERRIDE_PUBLISH` (refused until v2, ADR-014).

### GET /metrics/summary?date=D
```json
{"date": "2026-12-01", "chain_net_published_paise": 1, "chain_net_published": "...",
 "store_days_final": 8, "store_days_provisional": 2, "store_days_quarantined": 1, "store_days_awaiting": 1,
 "held_back": 2, "open_cases": 1, "restatements_24h": 3, "restatements_final_24h": 1,
 "freshness": {"deadline_local": "06:00", "store_days_with_files_by_0200": 12, "published_by_0600": 11,
               "breaches": 1, "last_run_finished_at": "2026-12-02T00:40:00Z"}}
```

## 6. Quarantine

### GET /quarantine?status=OPEN&reason=&store=&min_age_hours=&cursor=
`status` OPEN (default) | AUTO_RESOLVED | RELEASED. Paged `{items: CaseSummary[], next_cursor, open_count}`.
`open_count` is the number of OPEN cases overall (used in the nav badge).

### GET /quarantine/{case_id}
```json
{"case_id": 7, "store_id": "S001", "store_name": "Koramangala", "business_date": "2026-12-01", "status": "OPEN",
 "reason_codes": ["R04"], "opened_at": "...", "age_hours": 31,
 "resolution_action": null, "resolved_by": null, "resolved_at": null, "resolution_note": null,
 "evidence": {
   "failing_rules": [{"till_id": "T02", "rule_code": "R04", "name": "Line count", "expected_value": 560,
                      "actual_value": 540, "is_money": false}],
   "tills": [{"till_id": "T02", "files": 1, "status": "PARSED_INCOMPLETE"}],
   "files": [{"file_id": 88, "till_id": "T02", "status": "PARSED_INCOMPLETE", "received_at": "...",
              "reject_code": null}],
   "rejected_rows": [{"file_id": 88, "source_line_no": 17, "error_code": "E03"}],
   "conflicts": [{"key": "T02/1/3", "field": "line_amount_paise", "old_value": "99800", "new_value": "89800",
                  "existing_file_id": 88, "incoming_file_id": 91}]},
 "last_published": { /* PublishedVersion or null */ },
 "available_actions": ["ACCEPT_INCOMING", "KEEP_EXISTING", "OVERRIDE_PUBLISH"],
 "explanation": { /* Explanation or null: latest cached */ }}
```
`available_actions` depends on the case: OVERRIDE_PUBLISH is offered only when R08 is not among the failing rules; the
ACCEPT/KEEP actions only when conflicts exist (design 9.3). Empty for non-OPEN cases.

### POST /quarantine/{case_id}/explain  (viewer)
Request `{"depth": "quick" | "deep"}` -> 200 Explanation (cached by evidence hash, never errors on LLM failure: returns
`source: "FALLBACK"` instead).
```json
{"case_id": 7, "summary": "Till T02 file ended before its trailer; 540 of 560 lines loaded.",
 "likely_cause": "TRUNCATED_UPLOAD",
 "evidence_points": ["R04 expected 560 lines, got 540", "File 88 has no valid trailer"],
 "recommended_action": "Ask the store to re-send the T02 file.",
 "auto_resolves_if": "A complete T02 file arrives",
 "confidence": "high", "source": "QUICK", "model": "claude-haiku-5-5", "cached": true,
 "generated_at": "...", "advisory": "AI explanation · advisory"}
```
`summary` <= 60 words; `likely_cause` enum TRUNCATED_UPLOAD | MISSING_ROWS | CONFLICTING_RESEND | TRAILER_INCONSISTENT |
VALUE_CORRUPTION | UNBALANCED_TXN | OTHER; `confidence` low|medium|high; `source` QUICK|DEEP|FALLBACK (FALLBACK =
deterministic template, `model` null). The advisory text is always present; the UI also hard-codes the label.

### POST /quarantine/{case_id}/release  (approver)
Request `{"action": "ACCEPT_INCOMING" | "KEEP_EXISTING" | "OVERRIDE_PUBLISH", "note": "<min 20 chars>"}`
-> 202 `{"command_id": 12, "case_id": 7, "action": "...", "status": "PENDING"}`. 422 if note < 20 characters or action
not in `available_actions`; 403 for viewer; 409 if the case is not OPEN. Writes `ops.command` RELEASE + `audit.user_action`.
The pipeline applies the release asynchronously; the UI refetches the case.

## 7. Backfills, runs, alerts, chaos

### POST /backfills  (admin)
Request `{"from_date": "2026-11-20", "to_date": "2026-11-25", "store_ids": ["S001"] | null,
"mode": "REPUBLISH" | "REINGEST"}` -> 202 Backfill. 422 if `to_date < from_date`.

### GET /backfills?cursor=  and  GET /backfills/{id}  (admin for POST; viewer for GET)
```json
{"backfill_id": 3, "from_date": "2026-11-20", "to_date": "2026-11-25", "store_ids": null, "mode": "REPUBLISH",
 "requested_by": "admin", "created_at": "...", "status": "RUNNING",
 "checkpoints": [{"business_date": "2026-11-20", "status": "DONE", "run_id": 20, "started_at": "...",
                  "finished_at": "..."}],
 "progress": {"done": 2, "failed": 0, "total": 6}}
```
List returns `{items: Backfill[] (checkpoints omitted), next_cursor}`.

### GET /runs?cursor=
```json
{"items": [{"run_id": 17, "mode": "INCREMENTAL", "status": "SUCCEEDED", "code_version": "abc1234",
            "started_at": "...", "finished_at": "...", "duration_seconds": 38, "files_seen": 160, "files_new": 150,
            "files_replayed": 8, "files_rejected": 2, "store_days_evaluated": 40, "store_days_published": 37,
            "store_days_quarantined": 3, "error": null}], "next_cursor": null}
```

### GET /alerts?severity=&cursor=
```json
{"items": [{"alert_id": 4, "severity": "HIGH", "code": "RESTATED_FINAL", "store_id": "S001",
            "business_date": "2026-12-01", "message": "FINAL figure changed", "created_at": "...",
            "acknowledged_by": null, "acknowledged_at": null}], "next_cursor": null}
```
Codes: FILE_REJECTED, QUARANTINE_OPENED, RESTATED_FINAL, TILL_OVERDUE, FRESHNESS_BREACH, VOLUME_ANOMALY, RUN_FAILED,
INVARIANT_BROKEN. Severity INFO|WARN|HIGH.

### GET /chaos/latest
The scorecard JSON produced by `make chaos` (404 problem if none yet).
```json
{"seed": 42, "generated_at": "...", "faults_injected": 120, "faults_handled_correctly": 120,
 "handling_rate_pct": "100.0", "invariants_passed": 6, "invariants_total": 6,
 "by_fault": [{"fault": "DUPLICATE_FILE", "injected": 20, "handled": 20, "expected": "Replay ignored",
               "actual": "Replay ignored"}],
 "baseline_naive": {"wrong_published_store_days": 14}}
```
Percentages are strings produced by `make eval-report` (not computed in the UI). Only fields present are displayed.
