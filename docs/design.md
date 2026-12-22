# Solution Design – POS Feed Reconciliation Pipeline

Source: Final plan v1.0 §7–§13, §16.6, §17 (C5i Capstone Brief 18). Symbols lost in PDF text extraction were restored from context; items marked **OPEN: verify against PDF p.N** must be checked by a human.

> **Approved architecture change (2026-12-17):** the database is **SQLite (WAL)**, not PostgreSQL 16, and the code is split into `backend/` and `frontend/`. See [ADR-005](adr/005-sqlite-database.md) and [reference/postgres-to-sqlite.md](reference/postgres-to-sqlite.md). Where this document still says PostgreSQL, that is the **original plan v1.0 requirement** kept for traceability; the SQLite mapping applies. Original requirements, approved changes, limitations and future production options are labelled separately below.


Related: [brd.md](brd.md) · [task-plan.md](task-plan.md) · [open-decisions.md](open-decisions.md) · [runbook.md](runbook.md) · [security.md](security.md) · [reference/schema.sql](reference/schema.sql)

---

## 1. Overview (§7.1)

The system has one rule at its centre: **the pipeline is the only writer of business data.** Files arrive in a folder. A Dagster sensor notices them and calls the `posrecon` core library, which parses, merges, reconciles and publishes into PostgreSQL. The API reads from Postgres and can only request changes (release, backfill) by writing a command that the pipeline executes. The web app talks only to the API. Claude is called by the API with structured evidence and has no access to the database.

Store-day states: `AWAITING` · `PROVISIONAL` · `FINAL` · `QUARANTINED`.

### 1.1 Context (Figure 1)

```mermaid
flowchart LR
  subgraph Stores["Stores (synthetic): 40 stores, 160 tills"]
    S012["Store S012 · tills T01..T04"]
    S047["Store S047 · tills T01..T05"]
    More["... 40 stores"]
  end
  Landing["Head-office landing folder<br/>files arrive overnight, late, twice or cut short"]
  Pipe["Reconciliation pipeline<br/>dedupe · restate · reconcile · quarantine · publish"]
  Pub["Published store-day sales<br/>provisional / final, versioned"]
  Q["Quarantine queue<br/>held back with reason"]
  Trade["Trading & merchandising<br/>next-morning decisions"]
  Fin["Finance<br/>cash vs sales, release cases"]
  Claude["Claude API<br/>explains a case, never changes a number"]
  Stores -- till files --> Landing --> Pipe
  Pipe --> Pub --> Trade
  Pipe --> Q
  Pub --> Fin
  Q -- review / release --> Fin
  Fin -- explain --> Claude
```

### 1.2 Component architecture (Figure 2)

```mermaid
flowchart TB
  subgraph VM["docker compose · non-prod VM"]
    Sim["Synthetic store simulator<br/>generator + fault injector"]
    Inc[("/data/incoming<br/>shared volume")]
    subgraph Dag["Dagster (orchestration only)"]
      Sensor["File sensor (polls every 30 s)"]
      Jobs["Jobs: ingest · finalise · backfill · release"]
    end
    Core["posrecon core library<br/>parse · merge · reconcile · state machine · publish · lineage"]
    Arch[("/data/archive<br/>immutable copy by sha256")]
    PG[("SQLite WAL<br/>(was PostgreSQL 16)<br/>ref · landing · core · recon · publish · ops · audit")]
    API["Flask service<br/>read API · commands · explainer · health"]
    Web["React web app<br/>map · store drill-down · head-office dashboard"]
  end
  Hook["Alert webhook (Slack / Teams / email)"]
  Claude["Anthropic Claude API<br/>Haiku quick / Sonnet deep · evidence only"]
  Sec["Secrets manager<br/>DB creds · API key"]
  Sim -- drops files --> Inc --> Sensor --> Jobs --> Core
  Core --> Arch
  Core -- "sole writer" --> PG
  API -- "read + commands" --> PG
  Web -- "HTTPS JSON" --> API
  API --> Claude
  Core -- alerts --> Hook
  Sec -. secret injection .-> API
  Sec -. secret injection .-> Core
```

### 1.3 Data layers (Figure 3)

```mermaid
flowchart LR
  F["Till file<br/>H · L · P · Z records"] -- "register, hash" --> L["Landing (bronze)<br/>source_file · file_receipt · rejected_row · archive"]
  L -- "validate, merge" --> C["Core (silver)<br/>txn_line · txn_payment · till_trailer · key_conflict"]
  C -- "rules R01–R08" --> R["Recon<br/>check_result · store_day_state · quarantine_case"]
  R -- "atomic publish" --> P["Publish (gold)<br/>store_day_sales (versions) · restatement · figure_lineage"]
```

## 2. Components and responsibilities (§7.2)

| Component | Responsibility | Never does |
|---|---|---|
| Store simulator (`generator/`) | Generates store master, realistic till files and ground truth. Injects faults on a schedule or on demand. Drops files into `/data/incoming`. | Write to the database. The `truth` folder is not mounted in pipeline containers. |
| `posrecon` core library (`src/posrecon/`) | All business logic: file registration, parsing, validation, merge, conflict detection, rules, state machine, publication, lineage, backfill, finalisation, release handling. Pure Python plus SQL, callable from CLI, tests and Dagster. | Depend on Dagster or Flask. Read the clock directly (it uses an injectable `Clock`). |
| Dagster (`orchestration/`) | Thin wrapper: file sensor, ingest job, hourly finalise schedule, command sensor (release, backfill), backfill job, global invariant asset checks, run history UI. | Contain business logic. |
| SQLite (WAL) | Single source of truth: 7 table prefixes (§8.5 below). Transactions give atomic per-store-day publication. Serialised writes (`BEGIN IMMEDIATE`) replace advisory locks (original: PostgreSQL 16). | Hold the Claude API key. |
| Flask service (`api/`) | Read API for UI and consumers, commands (release, backfill), quarantine explainer, health endpoints, auth and roles. | Write to `landing`, `core`, `recon` or `publish`. |
| React web app (`web/`) | Map view, store and till drill-down, lineage view, quarantine queue, head-office dashboard, runs and backfill page. | Calculate figures. It only displays what the API returns. |
| Claude API (external) | Turns quarantine evidence JSON into a structured plain-English explanation. | See the database, call tools, or change any number. |

## 3. Technology stack (§7.3)

| Layer | Choice | Reason / alternative rejected |
|---|---|---|
| Language | Python 3.12, SQL | Team skills, data ecosystem. Type-checked with mypy (strict on `src/posrecon`). |
| Database | **SQLite >= 3.35, WAL (approved change; original: PostgreSQL 16)** | Concurrent readers and writers, real transactions, partitioning, advisory locks, partial unique indexes. **DuckDB rejected**: one writer process blocks the API during live demos (ADR-005). |
| Migrations | Alembic | Versioned, reviewable schema changes; expand/contract pattern for safe rollback. |
| DB access | psycopg 3 + SQL files; SQLAlchemy Core only where useful | Merge and reconcile logic is set-based SQL, easy to review. No ORM magic on the hot path. |
| Orchestration | Dagster | Sensors, schedules, backfill UI, run history, asset checks; light enough for a clean clone. **Airflow rejected** as heavier to run locally (ADR-006). |
| API | Flask + Pydantic v2 + waitress | Pydantic-validated contracts; OpenAPI generated from the route registry (`scripts/gen_openapi.py`) and committed (ADR-016). | |
| Web | React + TypeScript + Vite; react-leaflet; Recharts; TanStack Query | Leaflet map with a bundled India GeoJSON basemap so the application works offline (ADR-012). |
| AI | Anthropic Messages API (Python SDK) | Program-provided credits. Quick model `claude-haiku-5-5`, deep model `claude-sonnet-5-5`; both configurable. |
| Testing | pytest, hypothesis, real SQLite files in CI, Playwright UI smoke | Property tests for parser and merge; real SQLite for integration. |
| Quality & security | ruff, mypy, eslint, bandit, pip-audit, npm audit, gitleaks, trivy | All run in CI. Findings triaged in [security.md](security.md). |
| Packaging / deploy | Docker, Docker Compose, GitHub Actions, GHCR, Caddy | One command locally, same images in non-prod, rollback by image tag. |

## 4. Till file format (§8.1, ADR-001)

One file per till per business day. Name: `POS_<store>_<till>_<YYYYMMDD>_<seq>.psv`, e.g. `POS_S012_T03_20261201_01.psv`. UTF-8, pipe-delimited, one record per line. The first field is the record type. The **last field of every record is a CRC32** (8 lowercase hex characters) of the record text before the final pipe, so a row cut off mid-value is rejected instead of loading a wrong number.

| Type | Meaning | Fields (in order, before the CRC) |
|---|---|---|
| `H` | Header, exactly one, first | `H` \| format_version (1.0) \| store_id \| till_id \| business_date (YYYY-MM-DD) \| file_seq (01..) \| generated_at (ISO-8601 with offset) \| pos_version |
| `L` | Item line (sale or return) | `L` \| txn_no \| line_no \| txn_ts \| txn_type (SALE\|RETURN) \| sku \| qty (>0) \| unit_price_paise \| discount_paise \| line_amount_paise. Rule: line_amount = ±(qty × unit_price − discount), negative for RETURN. |
| `P` | Payment (tender) | `P` \| txn_no \| tender_seq \| tender_type (CASH\|CARD\|UPI) \| amount_paise (negative for refunds). A transaction may have several tenders (split payment). |
| `Z` | Trailer: till-declared totals, exactly one, last | `Z` \| record_count (all records incl. H and Z) \| txn_count \| line_count \| sales_paise \| returns_paise \| discount_paise \| net_sales_paise \| cash_paise \| card_paise \| upi_paise |

A real, valid example (CRCs are correct and can be used as a parser test fixture):

```
H|1.0|S012|T03|2026-12-01|01|2026-12-02T00:12:09+05:30|POSX-4.2|e2c81c58
L|1|1|2026-12-01T10:03:11+05:30|SALE|SKU00456|2|199900|0|399800|e581cc0b
L|1|2|2026-12-01T10:03:11+05:30|SALE|SKU00102|1|55000|5000|50000|93d970ec
P|1|1|UPI|449800|af931bd9
L|2|1|2026-12-01T18:47:02+05:30|RETURN|SKU00221|1|100000|0|-100000|61b97d4d
P|2|1|CASH|-100000|5000a27a
Z|7|2|3|449800|100000|5000|349800|-100000|0|449800|0f2ac22b
```

Check (from the plan): net 3,49,800 paise = sales 4,49,800 − returns 1,00,000; tenders 1,00,000(cash, refund −1,00,000) + 0 + 4,49,800 = 3,49,800; lines 3,99,800 + 50,000 − 1,00,000 = 3,49,800; 7 records, 2 transactions, 3 lines.

### 4.1 Validation codes (§8.2)

**File-level rejects (no rows load)**

| Code | Meaning |
|---|---|
| F01 | Unreadable: not UTF-8, empty or binary |
| F02 | First record is not a header |
| F03 | Header invalid (fields or CRC) |
| F04 | Unknown store or till |
| F05 | Till inactive, or store closed, on that date |
| F06 | File name does not match header |
| F07 | Unsupported format_version |
| F08 | File larger than 50 MB |
| F09 | Business date in the future or older than 400 days |

**Row-level errors (row goes to `rejected_row`)**

| Code | Meaning |
|---|---|
| E01 | CRC mismatch (typical of a cut-off last row) |
| E02 | Wrong field count for record type |
| E03 | Bad value: type, enum or sign |
| E04 | Line arithmetic wrong |
| E05 | txn_ts outside D 00:00 – D+1 06:00 store local time (verified against PDF glyphs, p.13) |
| E06 | Record after the trailer |
| E07 | Second header or second trailer |

A file whose Z record is missing, fails CRC, or whose record_count differs from the physical record count is `PARSED_INCOMPLETE`. Its valid rows still load (ADR-009), but the till-day cannot pass rule R01 until a complete file arrives.

## 5. Synthetic data generator and ground truth (§8.3)

| Aspect | Specification |
|---|---|
| Stores | 40 stores in Indian cities (Mumbai, Delhi, Bengaluru, Pune, Chennai, Hyderabad, Kolkata, Ahmedabad, Jaipur, Kochi…), with city-level coordinates, regions and opening dates. One store closes mid-period, one opens mid-period, and two have planned closure days. |
| Tills | 3–6 per store (160 total) (verified, PDF p.14). One till added and one retired during the period. |
| Transactions | Poisson, mean 120 per till per day; weekends +30%; two festival spikes +80% (verified, PDF p.14). Basket 1–6 lines (verified). Catalogue of 500 SKUs priced ₹10–₹5,000. Line discounts on 12% of lines. Returns 3% of transactions. |
| Tenders | UPI 55%, card 30%, cash 15%; 5% split-tender transactions. Cash refunds for returns. |
| Timing | Trading 09:00–22:30; 2% of transactions after midnight (business date stays the previous day). Files "sent" 23:30–02:00. |
| Profiles | `standard`: 12 stores × 14 days by default (fast, used for datasets and the live UI). `eval`: 40 stores × 90 days ≈ 14,400 files, 1.7 M transactions, 4.5 M lines (used for metrics and backfill timing). |
| Determinism | Everything is driven by one `--seed`. Same seed gives byte-identical files. |
| Ground truth | `truth/` holds the true lines, true till totals and true store-day totals, plus an injection log describing every fault. **Only the evaluator reads it.** A CI check fails if `src/` references the truth path. |
| Fault injector | `posrecon-sim inject --fault <type> --store --till --date` or `--mix chaos --seed`. Fault types: see [evaluation-report.md](evaluation-report.md). |

## 6. Store and till master data (§8.4)

`ref.store`, `ref.till`, `ref.store_closure` and `ref.till_closure` decide which tills are expected for a store-day, via the SQL function `ref.expected_tills(store, date)`. Without this, a missing file is indistinguishable from a till that sold nothing. Master data is loaded from `generator/output/master/*.csv` by a migration-time seed command and is versioned with the data.

## 7. Database schemas (§8.5; SQLite, translation in ADR-005)

Full validated DDL: [reference/schema.sql](reference/schema.sql) (Appendix A). Alembic revision 0001 must reproduce it exactly (T03).

| Schema | Tables | Guarantee |
|---|---|---|
| `ref` | store, till, store_closure, till_closure; fn `expected_tills` | Defines what "complete" means. |
| `landing` | source_file, file_receipt, rejected_row | Every byte received is accounted for. sha256 is unique. |
| `core` | txn_line, txn_payment (both partitioned by month), till_trailer, key_conflict, txn_line_history | Each identity appears once. Conflicting content is recorded, never overwritten. |
| `recon` | store_day_state, check_result, state_transition, quarantine_case | Every decision is stored with its evidence. |
| `publish` | store_day_sales (versioned), restatement, figure_lineage; view `v_store_day_current`; fn `store_day_as_of` | Append-only versions, exactly one current version per store-day, CHECKs enforce net and tender arithmetic. |
| `ops` | pipeline_run, command, backfill, backfill_checkpoint, alert, explainer_cache; view `v_store_day_freshness` | Operational history and metrics. |
| `audit` | user_action | Every human action. |

### 7.1 Key design points

- All money is `bigint` paise (ADR-004). Rupees are only ever a display format.
- `core.txn_line` has a CHECK enforcing line arithmetic as a last line of defence. `core.till_trailer` deliberately has **no** CHECKs: an internally inconsistent trailer must load so that rule R02 can fail it visibly.
- `publish.store_day_sales` has a partial unique index guaranteeing one current version per store-day, and CHECKs that net = sales − returns and tenders = net.
- `recon.quarantine_case` allows only one open case per store-day (partial unique index). A RELEASED case must have an approver and a note of at least 20 characters (CHECK).
- `publish.restatement` enforces that any restatement of a FINAL figure has HIGH severity.
- Monthly partitions on `core.txn_line` and `core.txn_payment` keep backfill and re-ingest scoped. A migration helper creates partitions 3 months ahead, and a default partition catches anything else.

### 7.2 Database roles (least privilege)

| Role | Purpose |
|---|---|
| `posrecon_pipeline` | Sole business writer (landing/core/recon/publish). |
| `posrecon_api` | Read + commands; inserts only to `ops.command`, `ops.explainer_cache`, `audit.user_action`. |
| `posrecon_readonly` | BI / analysts. |

## 8. Processing logic (§9)

### 8.1 Discover and register files – incremental ingestion (§9.1)

- The Dagster sensor lists `/data/incoming` every 30 s and launches one `ingest` run for the batch (ingest concurrency 1, so files are processed in arrival order).
- For each file: compute sha256 while streaming it into `/data/archive/<sha256>.psv` (immutable), then remove it from incoming.
- If the sha256 already exists, insert a `file_receipt` with `is_replay = true` and stop. No business table changes.
- Otherwise insert `source_file` and `file_receipt`, then parse. Header failures mean REJECTED F01–F09 and a WARN alert. Otherwise rows are validated record by record (E01–E07). Valid rows go to session temp tables `stg_line` / `stg_payment` / `stg_trailer` with a computed `content_hash`.

```mermaid
flowchart TD
  A["New file in /data/incoming"] --> B["Compute sha256"]
  B --> C{"sha256 already in<br/>landing.source_file?"}
  C -- yes --> R["Replay: log file_receipt(is_replay)<br/>business data unchanged"]
  C -- no --> D{"Header valid? store/till known<br/>& active? name = header?"}
  D -- no --> X["File rejected: reject_code F01–F09, alert<br/>(file registered) no rows loaded"]
  D -- yes --> E["Parse records; check CRC + row rules per record"]
  E --> F["Bad rows → landing.rejected_row"]
  E --> G{"Z trailer present,<br/>CRC ok, record_count ok?"}
  G -- no --> H["status = PARSED_INCOMPLETE<br/>(valid rows still load)"]
  G -- yes --> I["status = PARSED"]
  H --> J["Merge each row by composite key<br/>NEW insert · SAME no-op · DIFFERENT key_conflict (no overwrite)"]
  I --> J
  J --> K["Affected store-days = days with NEW rows or conflicts"]
  K -- empty --> N["Nothing changed: no re-evaluation"]
  K -- "1 or more" --> O["Reconcile + publish only those store-days"]
```

### 8.2 Identity, deduplication and conflict detection (§9.2, ADR-002/003)

Identity: a line is `(store_id, till_id, business_date, txn_no, line_no)`; a payment is `(…, txn_no, tender_seq)`; a trailer is `(store_id, till_id, business_date)`. Content hash: sha256 over the normalised business fields only (timestamps converted to UTC ISO, integers as decimal strings). It **excludes** file name, file_seq, generated_at and source line number, so a re-export of the same records is recognised as identical.

| Class | Condition | Action |
|---|---|---|
| NEW | Key not in core, and only one distinct content for that key in this file | Insert with `source_file_id`, `source_line_no`, `run_id` |
| SAME | Key in core with the same `content_hash` | Nothing (this is what makes replays and overlaps harmless) |
| CONFLICT | Key in core with a different hash, or the same key twice in this file with different hashes | Insert into `core.key_conflict` (itself idempotent via a unique key). Core is not modified. The store-day will fail R08 (ADR-003). |

The merge SQL (Appendix B, [reference/merge.sql](reference/merge.sql)) runs in one transaction per file and returns the set of affected store-days: those that received a NEW row or a new conflict. An empty set means the file changed nothing and no re-evaluation happens.

### 8.3 Three layers of idempotency (§9.3)

| Layer | Mechanism | Handles |
|---|---|---|
| File | Unique sha256 in `landing.source_file` | Byte-identical replays, same file under another name |
| Row | Composite primary keys + `content_hash`; `INSERT … ON CONFLICT DO NOTHING` | Re-exports, overlapping partial + full resends, retries after a crash mid-run |
| Publication | `figures_hash`: a new version is written only if figures or status change | Re-evaluation and backfill over unchanged data create no versions and no restatements |

Crash safety: each file's merge and each store-day's publication is a single transaction. A run killed halfway leaves either the whole unit applied or nothing, and the next run continues safely because every step is idempotent.

### 8.4 Reconciliation rules – the publication gate (§9.4)

For every received till of an affected store-day, the rules run against core data and the till's trailer. All comparisons are exact integer comparisons. Results are written to `recon.check_result`.

| Rule | Name | Passes when | Typical cause of failure |
|---|---|---|---|
| R01 | Trailer present and valid | A Z record exists for the till-day from a complete file (CRC ok, record_count matches) | Truncated file |
| R02 | Trailer self-consistent | net = sales − returns AND cash + card + upi = net | Corrupt or tampered trailer |
| R03 | Transaction count | count(distinct txn_no) in core = trailer.txn_count | Missing or extra transactions |
| R04 | Line count | count(lines) in core = trailer.line_count | Rejected or lost rows |
| R05 | Net sales | Σ line_amount = trailer.net_sales; Σ sale lines = sales; −Σ return lines = returns | Value corruption |
| R06 | Tender totals | Σ payments by tender = trailer cash / card / upi | Lost payment rows |
| R07 | Transaction balance | For every txn_no: Σ lines = Σ payments | Partial transaction |
| R08 | No open conflicts | No OPEN `key_conflict` rows for the till-day | Conflicting resend |

Store-day result: PASS if every received till passes every rule. Completeness (tills received vs expected) does **not** fail the gate; it decides PROVISIONAL vs FINAL.

Warnings (shown, never block): **W01** volume anomaly (net or transaction count outside ±50% of the median of the same weekday over the previous 4 weeks, verified PDF p.18), **W02** overdue tills, **W03** late data after FINAL.

### 8.5 Publish or quarantine – one transaction per store-day (§9.5)

```
evaluate_store_day(store, date, run):
  BEGIN
  pg_advisory_xact_lock(hashtext(store || date))          -- one worker per store-day
  expected  = ref.expected_tills(store, date)
  results   = run rules R01..R08 for each received till   -- insert recon.check_result
  if any rule failed:
      status = QUARANTINED
      open or update quarantine_case(reason_codes, evidence, evidence_hash)
      if a published version exists: under_review = true
      alert QUARANTINE_OPENED (HIGH if previous status was FINAL)
      -- nothing is published
  else:
      status = FINAL if all expected tills reconciled and clock.now() >= finalise_after
               else PROVISIONAL if >= 1 till received else AWAITING
      if an OPEN case exists: close it as AUTO_RESOLVED / DATA_COMPLETED
      figures = aggregate core rows of reconciled tills (sales, returns, net, tenders, counts)
      if sha256(figures + status) != current.figures_hash:
          insert store_day_sales version n+1; set superseded_at on version n
          insert figure_lineage rows (per contributing file)
          if version n existed and net/tender figures changed:
              insert restatement(old, new, reason, trigger_file, severity = HIGH if n was FINAL)
  update store_day_state; insert state_transition if status changed
  COMMIT
```

#### 8.5.1 Implementation notes (T12/T13, 2026-12-17)

- **One transaction.** `evaluate_in_transaction` calls `publish.publish_store_day` after the decision; version, lineage, restatement and `recon_store_day_state.current_version` commit or roll back with the evaluation. `EvaluationOutcome` carries `publication` and `overdue` into the `after_decision` hook (T17 alerts, T15 release).
- **Figures** come from `core_*` rows of the reconciled tills only (`publish/publish.sql`, set-based, `returns_paise` positive). `figures_hash` = sha256 of the canonical JSON of the nine figures, the status and tills expected / reported (field order cannot matter). Same hash as the current version: nothing is written.
- **New version**: the current one gets `superseded_at` (the only column ever updated), version n+1 is inserted, its lineage (one row per contributing source file: lines, payments, net; trailer-only files count with 0) is inserted, the pointer is set. PROVISIONAL to FINAL with identical figures is a new version without a restatement.
- **Restatement** (only if a figure differs): HIGH and `was_final` if the replaced version was FINAL (T17 raises RESTATED_FINAL from `PublicationResult.restated_final`); reason BACKFILL / RELEASE by run mode, RESEND_COMPLETION if the day was QUARANTINED, else LATE_FILE; `trigger_file_id` = the latest file contributing to the new version but not the old (OD-10).
- **Quarantined day** keeps its last version; `under_review = 1` while QUARANTINED and a version exists. As-of: `publish.figures_as_of(conn, at, store_id=, business_date=)`; history: `version_history`.
- **Invariants** `ops/invariants.py`: `check_i1` ... `check_i6`, `check_all`; CLI `posrecon invariants` (exit 1 on a violation).
- **Finalisation** `recon/finalise.py`: `finalise_due` / `run_finalise` (FINALISE run) re-evaluate AWAITING / PROVISIONAL days whose `finalise_after` (ReconConfig, D+2 06:00 IST, OD-4) has passed; overdue (`recon/overdue.py`) is set when the cutoff passed and an expected till has sent nothing, and cleared when the till arrives, is closed or the day is FINAL. `record_till_closure` / `remove_till_closure` write `ref_till_closure` (admin engine); CLI `posrecon finalise`.

### 8.6 Concurrency (§9.6)

- Ingest runs one at a time (Dagster run-queue tag limit 1). Store-day evaluation can run in parallel because the advisory lock serialises work per store-day.
- Backfill runs up to N parallel dates (default 4). If it overlaps with an incremental run, both are safe: the lock serialises, and idempotency makes the second evaluation a no-op.
- The API reads committed data only, so the UI never sees a half-published store-day.

## 9. Store-day lifecycle (§10)

```mermaid
stateDiagram-v2
  [*] --> AWAITING: no file yet · grey
  AWAITING --> PROVISIONAL: files received, all rules pass · published · amber
  AWAITING --> QUARANTINED: any rule fails · not published · red
  PROVISIONAL --> PROVISIONAL: more tills / late file (new version)
  PROVISIONAL --> FINAL: all expected tills reconciled AND now >= finalise_after · green
  PROVISIONAL --> QUARANTINED: any rule fails
  QUARANTINED --> PROVISIONAL: auto-resolved by data, or released by approver
  FINAL --> FINAL: late data reconciles: new FINAL version, HIGH alert
  FINAL --> QUARANTINED: late data breaks a rule: HIGH alert, under_review
  QUARANTINED --> FINAL: auto-resolved by data (all expected tills reconciled, past finalise_after) or released
```

Every transition is written to `recon.state_transition` with actor and reason. (OPEN: transition edges redrawn from the Figure 6 description; verify against PDF p.19.)

### 9.1 Finalisation rule (§10.1, ADR-007)

`finalise_after` = business_date + 2 days at 06:00 IST (configurable as `FINALISE_LAG`; see OD-4 in [open-decisions.md](open-decisions.md)). An hourly finalise job re-evaluates PROVISIONAL store-days past that time. A store-day becomes FINAL only if all expected tills have reconciled. If tills are still missing at the cutoff, it stays PROVISIONAL, is marked `overdue`, and raises a `TILL_OVERDUE` alert. An approver can resolve that by recording a till closure (the till genuinely did not trade). Becoming FINAL writes a new version with the same figures, so as-of queries show exactly when the figure became final.

### 9.2 Late data and restatement (§10.2, ADR-011)

A late file is processed like any other file. Its rows carry their own business date, so only those store-days are re-evaluated. No fixed "look back N days" window. Any change to published figures writes a `publish.restatement` row. A change to a FINAL figure is HIGH severity and raises a `RESTATED_FINAL` alert.

Worked example (Figure 7): S012 Monday, T04 missing → Tue 00:05 v1 PROVISIONAL (tills 3/4) → Tue 14:20 late T04 file (header business_date = Monday) → only S012·Monday re-evaluated → v2 PROVISIONAL (tills 4/4), restatement reason LATE_FILE with trigger file → Wed 06:00 finalise_after reached → v3 FINAL (same figures). (Wireframe amounts in the plan are illustrative.)

### 9.3 Quarantine resolution (§10.3)

| Resolution | When | Effect |
|---|---|---|
| DATA_COMPLETED (automatic) | New data makes all rules pass, e.g. the complete resend of a truncated file | Case AUTO_RESOLVED; store-day published. A restatement is written only if a version existed before. |
| ACCEPT_INCOMING | Approver confirms the newer file's values are correct (a legitimate correction) | Old rows are copied to `txn_line_history`, incoming rows applied, conflicts marked ACCEPTED_INCOMING; re-evaluate. Restatement reason RELEASE. |
| KEEP_EXISTING | Approver confirms the original values are correct | Conflicts marked KEPT_EXISTING; re-evaluate. |
| OVERRIDE_PUBLISH | Rules other than R08 fail but finance has verified the lines externally | Published with `is_override = true` and a visible badge. The failing check results remain on record. |

Release is executed by the pipeline from an `ops.command` row written by the API (role `approver`, note of at least 20 characters). Every release is written to `audit.user_action`.

## 10. Targeted backfill (§11)

| Mode | What it does | Use when |
|---|---|---|
| REPUBLISH | Re-evaluates and republishes the store-days in range from core data | Rule or aggregation logic changed; master data corrected (e.g. a till closure added) |
| REINGEST | Re-parses archived files for those dates into staging and merges again. Normally all rows are SAME, but a parser fix may surface NEW rows or conflicts. | Parser or validation bug fixed |

Command: `posrecon backfill --from 2026-11-01 --to 2026-11-30 [--stores S012,S047] --mode REPUBLISH`, or the Dagster backfill UI over daily partitions, or `POST /api/v1/backfills` (admin).

A row in `ops.backfill` plus one `ops.backfill_checkpoint` per date. Dates are processed in parallel (N = 4), and each date is marked DONE in the same transaction as its last store-day. A restarted backfill skips DONE dates. Only the named partitions and store-days are read or written. Unchanged data gives zero new versions (`figures_hash`). Restatements caused by a backfill carry reason `BACKFILL`. The time per backfill is recorded and reported as the brief's backfill-time metric.

## 11. Lineage, observability and alerts (§12)

### 11.1 Lineage

- **Figure → files:** `publish.figure_lineage` stores, per published version, each contributing file with its till, line and payment counts and net contribution. Σ contribution = published net is checked as invariant I3.
- **Files → lines:** every core row carries `source_file_id` and `source_line_no`. Superseded rows keep theirs in `txn_line_history`.
- **File → bytes:** `stored_path` points to the immutable archive copy named by sha256.
- **Figure → decision:** check results, state transitions, restatements and the run (with git SHA of the code) that produced each version.

### 11.2 Metrics and logs

Each run writes counters to `ops.pipeline_run`: files seen, new, replayed and rejected; store-days evaluated, published and quarantined; duration; `code_version`. Freshness comes from `ops.v_store_day_freshness`. Logs are structured JSON with `run_id`, `file_id`, `store_id` and `business_date` on every line. The dashboard and `GET /api/v1/metrics/*` read from these tables; Prometheus/Grafana is future scope.

### 11.3 Alerts

| Code | Severity | Raised when |
|---|---|---|
| FILE_REJECTED | WARN | A file fails F01–F09 |
| QUARANTINE_OPENED | WARN | A store-day is quarantined (HIGH if it was FINAL) |
| RESTATED_FINAL | HIGH | A FINAL figure changed |
| TILL_OVERDUE | WARN | Cutoff passed with expected tills missing |
| FRESHNESS_BREACH | WARN | Store-days with files by 02:00 not published by 06:00 |
| VOLUME_ANOMALY | INFO | W01 triggered |
| RUN_FAILED | HIGH | A pipeline run ends FAILED |
| INVARIANT_BROKEN | HIGH | Any global invariant I1–I6 fails |

Alerts are written to `ops.alert` with a `dedupe_key` (e.g. `TILL_OVERDUE:S012:2026-12-01`) so one condition alerts once. If `ALERT_WEBHOOK_URL` is set they are posted to it (Slack or Teams incoming webhook; channel is OD-3).

### 11.4 Global invariants (checked after every run and in CI)

| ID | Invariant |
|---|---|
| I1 | Every current published version is backed by passing check results for all its tills in the run that published it, or is an override linked to a RELEASED case. |
| I2 | Exactly one current version per published store-day; versions are contiguous 1..n. |
| I3 | For every version: Σ figure_lineage.net_paise = net_sales_paise, and Σ line_rows = line_count. |
| I4 | Every QUARANTINED store-day has exactly one OPEN case, and no other store-day has one. |
| I5 | Every change of net between consecutive versions has a restatement row. |
| I6 | Every `landing.source_file` is PARSED, PARSED_INCOMPLETE or REJECTED after a successful run (nothing stuck in RECEIVED). |

In Dagster these are blocking asset checks on the "daily report export" asset: if one fails, the export does not run and an INVARIANT_BROKEN alert fires. The per-store-day gate (§8.4) lives in the core library, because it must hold back one store-day while letting the others publish.

## 12. Interfaces (§13)

### 12.1 REST API (Flask, versioned under `/api/v1`)

| Endpoint | Role | Returns / does |
|---|---|---|
| `GET /healthz` · `GET /readyz` | public | Liveness / readiness: DB reachable, migrations at head, last pipeline run not FAILED and less than 2 h old |
| `GET /stores?date=D` | viewer | All stores with coordinates, status for D, net, tills reported/expected, flags (map view) |
| `GET /store-days/{store}/{date}` | viewer | Current figures, status, tills with per-till rule results, version history, restatements, open case |
| `GET /store-days/{store}/{date}/tills/{till}` | viewer | Files received (incl. replays and rejects), trailer vs loaded comparison, rule results |
| `GET /files/{file_id}` · `/files/{file_id}/rows?page=` | viewer | File metadata, status, reject reasons, paged rows with line numbers |
| `GET /lineage/{store}/{date}?version=` | viewer | Figure → files → line counts and contributions |
| `GET /sales?date=D&as_of=T&region=` | viewer | Chain and region totals split by PROVISIONAL / FINAL / held back; as-of supported |
| `GET /restatements?since=&severity=` | viewer | Restatement feed with before/after values and trigger file |
| `GET /quarantine?status=OPEN` · `GET /quarantine/{case_id}` | viewer | Case queue and case detail with evidence |
| `POST /quarantine/{case_id}/explain {depth: quick\|deep}` | viewer | Explainer response (cached); see §12.3 |
| `POST /quarantine/{case_id}/release {action, note}` | approver | Writes `ops.command` RELEASE + audit; returns command id |
| `POST /backfills` · `GET /backfills/{id}` | admin | Request a backfill; progress by checkpoint |
| `GET /runs` · `GET /alerts` · `GET /metrics/summary` | viewer | Run history, alert feed, headline KPIs and freshness |
| `GET /chaos/latest` | viewer | Latest chaos scorecard JSON produced by `make chaos` |

All money in responses is integer paise plus a pre-formatted rupee string (₹4,52,300.00) so clients never do float arithmetic. Errors use RFC 9457 problem+json. Pagination is cursor-based. The OpenAPI spec is generated and committed, and a CI check fails if it drifts from the code.

### 12.2 User interface (ADR-012)

The map is the home screen and carries information, not decoration. Each store is a node coloured by its state for the selected business date; clicking opens the store; a button switches to the head-office dashboard. The basemap is a bundled India GeoJSON outline (no tile-server dependency); OpenStreetMap tiles are used when online.

Pages: **Map** (date picker, region filter, legend, "needs attention" panel); **Store drill-down** (tills as cards, last published version, case, AI explanation, release form, links to lineage/files); **Till view** (files timeline incl. replays and rejects, trailer vs loaded side by side per rule, paged lines); **Lineage view** (version picker → files with contribution → line list → raw record); **Quarantine queue** (filter by reason, age, store); **Head-office dashboard** (chain net, final/provisional counts, held back, freshness by 06:00, 14-day net chart, restatements, chaos scorecard, as-of selector); **Runs and backfills** (run history, progress by checkpoint, admin "start backfill"). Loading, empty and error states are real. Colours are paired with icons and text (✓ ✗ ◐) for accessibility. Numbers in the plan's wireframes are illustrative only.

### 12.3 Quarantine explainer (Claude API, ADR-010)

| Aspect | Design |
|---|---|
| Trigger | On demand from the case page (QUICK). "Explain in depth" (DEEP). Optional pre-warm of QUICK for new cases, within the daily budget. |
| Input | Only the case's evidence JSON, built by our code: reason codes, failing rules with expected/actual, per-till summary, files with arrival times and statuses, rejected-row codes, conflict diffs (key, field, old value, new value). **No free text from files** (SKU names etc.), which removes the prompt-injection surface. |
| Output | JSON validated with Pydantic: `summary` (≤ 60 words), `likely_cause` (enum: TRUNCATED_UPLOAD, MISSING_ROWS, CONFLICTING_RESEND, TRAILER_INCONSISTENT, VALUE_CORRUPTION, UNBALANCED_TXN, OTHER), `evidence_points[]`, `recommended_action`, `auto_resolves_if`, `confidence` (low/medium/high). |
| Grounding guard | Every number in the output must appear in the evidence (regex extraction and comparison). Otherwise the response is discarded and the deterministic fallback (a template per reason code) is shown. The same fallback is used if the API is down, slow (> 20 s), or over budget. |
| Models | `EXPLAINER_MODEL_QUICK=claude-haiku-5-5`, `EXPLAINER_MODEL_DEEP=claude-sonnet-5-5`; temperature 0; max_tokens 600; prompt in `src/posrecon/explainer/prompts/v1.md` with version in the cache key. |
| Cost control | Cache key = (case, evidence_hash, prompt_version, model). Daily budget `EXPLAINER_DAILY_BUDGET_USD` enforced from `ops.explainer_cache.cost_usd`. Token counts and latency stored per call. Cost per explanation reported in the evaluation. |
| Boundaries | Called only by the API service. No tools, no DB access. The DB role can insert into the cache only. The UI labels the output "AI explanation · advisory". It never affects state, figures or release. |
| Evaluation | On scenario cases: likely_cause matches the reason-code mapping; grounding pass rate; fallback rate; p95 latency; cost per explanation QUICK vs DEEP. |

## 13. CI/CD, deployment and rollback (§17)

```mermaid
flowchart LR
  PR["Pull request"] --> L["Lint + types<br/>ruff · mypy · eslint"]
  PR --> U["Unit tests + coverage ≥ 85% core"]
  PR --> I["Integration<br/>SQLite files"]
  PR --> S["Scenario gate<br/>S01–S25 must all pass"]
  PR --> Sec["Security<br/>bandit · pip-audit · gitleaks · trivy"]
  PR --> Ch["Chaos gate<br/>seed 42, thresholds"]
  L & U & I & S & Sec & Ch --> M["Merge to main<br/>1 human approval"]
  M --> B["Build images<br/>tag = git SHA, push to GHCR"]
  B --> D["Deploy non-prod<br/>migrate (expand) · up"]
  D --> H["Health gate<br/>/readyz + smoke scenario"]
  H -- fail --> RB["Auto-rollback<br/>previous SHA"]
```

Coverage figure "≥ 85% core": OPEN: verify symbol against PDF p.33.

**Deployment (§17.1).** One Linux VM (4 vCPU / 16 GB) in the team's cloud subscription (cloud choice: OD-2), Docker Compose behind Caddy (automatic TLS). Topology: Caddy → web (nginx static), api (waitress), postgres:16 (volume + nightly dump), dagster webserver + daemon + code, simulator (cron) → files. Images (api, pipeline, web) are tagged with the git SHA and pushed to GHCR. `deploy.yml` SSHes to the VM, runs `alembic upgrade head` (expand-only migrations), then `docker compose up -d` with the new tag, and records the previous tag in `/opt/posrecon/last_good`. Health gate: `/readyz` on api and pipeline must pass within 120 s, then a smoke scenario (S01 on a scratch store) runs end to end.

**Rollback (§17.2).** Automatic: if the health gate fails, `deploy.yml` redeploys `last_good` and raises an alert. Manual: `make rollback TAG=<sha>`, completing in under 5 minutes. Safe with a database because migrations follow expand/contract: a release only adds columns and tables, so the previous image still works against the new schema; removals ship in a later release. Demonstration: deploy a deliberately bad version (readiness fails because a required config key was renamed), show the automatic rollback, keep logs and screenshots. Data: nightly `pg_dump` to the VM disk plus a copy off the VM; restore procedure in [runbook.md](runbook.md), tested once.

## 14. Agent permission boundary (§16.6)

| The coding agent CAN | The coding agent CANNOT (enforced in `.claude/settings.json` + hooks) |
|---|---|
| Read and edit the repo except denied paths; run tests, linters, `docker compose` locally; open PRs | Read `.env*`, `secrets/**`, `truth/**`; run `git push --force`, `git push` to main, or anything touching the non-prod VM; edit merged Alembic migrations; disable CI gates (`.github/workflows/**` edits need a human-reviewed PR from a named owner); merge PRs |

See [security.md](security.md).

## 15. Architectural boundaries (non-negotiable)

1. `src/posrecon/` is pure business logic and must not import Flask or Dagster; it reads time only through the injectable `Clock`.
2. Dagster (`orchestration/`) is an orchestration layer only; no business logic.
3. Flask (`api/`) exposes read APIs and commands; it may write only `ops.command`, `ops.explainer_cache` and `audit.*`, never `landing`, `core`, `recon` or `publish`.
4. The database (SQLite, ADR-005) is the source of truth.
5. The pipeline (`posrecon`) is the sole writer of business data.
6. The Claude explainer is evidence-only and read-only; it never changes, approves or publishes anything.
7. Synthetic ground truth (`truth/`) is never accessible to the application pipeline; CI fails if `src/` references it or imports `generator/`.
8. All published figures are auditable and versioned (append-only; only `superseded_at` may be updated).

## 16. ADR index

| ADR | Decision | File |
|---|---|---|
| 001 | Till totals arrive as a Z trailer record in each till file, with a CRC on every record | [001-trailer-record](adr/001-trailer-record.md) |
| 002 | Line identity = store_id + till_id + business_date + txn_no + line_no | [002-line-identity](adr/002-line-identity.md) |
| 003 | Same key with different content is a conflict: recorded, store-day quarantined, never overwritten | [003-conflict-quarantine](adr/003-conflict-quarantine.md) |
| 004 | Money as BIGINT paise, exact comparison | [004-money-paise](adr/004-money-paise.md) |
| 005 | SQLite (amended from PostgreSQL 16 instead of DuckDB) | [005-sqlite-database](adr/005-sqlite-database.md) |
| 006 | Dagster as a thin orchestrator over a plain Python core | [006-dagster-thin-orchestrator](adr/006-dagster-thin-orchestrator.md) |
| 007 | Explicit store-day state machine; FINAL = all expected tills reconciled AND past finalise_after (D+2 06:00); quarantined day keeps last published version visible but flagged under_review | [007-store-day-state-machine](adr/007-store-day-state-machine.md) |
| 008 | Versioned, append-only publication, one transaction per store-day; new version only if figures_hash changes | [008-versioned-publication](adr/008-versioned-publication.md) |
| 009 | Load the valid rows of incomplete files; the day stays quarantined until a trailer reconciles | [009-load-valid-rows-of-incomplete-files](adr/009-load-valid-rows-of-incomplete-files.md) |
| 010 | Claude explainer is read-only, evidence-only, grounded, cached, with a deterministic fallback | [010-claude-explainer-boundaries](adr/010-claude-explainer-boundaries.md) |
| 011 | Restate exactly the affected store-days from each file's business dates; no fixed lookback window | [011-restate-affected-store-days](adr/011-restate-affected-store-days.md) |
| 012 | Map-first UI with a bundled offline basemap | [012-map-first-ui](adr/012-map-first-ui.md) |
| 013 | Reconciliation evaluation semantics: rules without a trailer, received tills, idempotent evaluation (PROPOSED) | [013-reconciliation-evaluation-semantics](adr/013-reconciliation-evaluation-semantics.md) |
| 014 | OVERRIDE_PUBLISH semantics and history for payment / trailer conflicts (ACCEPTED: override refused until v2, no new history tables) | [014-override-publish-and-trailer-history](adr/014-override-publish-and-trailer-history.md) |
| 015 | Data-quality score definitions and read-only quality views (PROPOSED: formulas await approval) | [015-quality-score-definitions](adr/015-quality-score-definitions.md) |

## 8.6 SQLite implementation notes (approved change)

- **Original requirement:** PostgreSQL 16, 7 schemas, monthly partitions, advisory locks, 3 DB roles, Appendix A/B SQL.
- **Approved change:** SQLite in WAL mode via SQLAlchemy Core; Alembic revision 0001 = hand translation of Appendix A (`db/migrations/sql/0001_initial_schema.sql`); roles enforced by a per-connection SQLite authorizer; `BEGIN IMMEDIATE` for writers; timestamps are UTC TEXT supplied by `Clock`; money is INTEGER paise.
- **Known limitations:** one writer at a time (throughput NFRs to be measured, T25), no server-side privileges, limited ALTER, file must be on a local disk.
- **Future production:** managed PostgreSQL or a warehouse (plan §22.4).
