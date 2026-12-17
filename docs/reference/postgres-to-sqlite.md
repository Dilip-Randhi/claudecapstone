# PostgreSQL (plan Appendix A/B) to SQLite translation

Approved architecture change (ADR-005, amended 2026-12-17). `docs/reference/schema.sql` and `merge.sql` stay as the original reference; the executable schema is `db/migrations/sql/0001_initial_schema.sql`, verified against the reference by `backend/tests/integration/test_db_migrations.py` (all 26 tables, 2 views and every column).

| PostgreSQL | SQLite | Business rule preserved |
|---|---|---|
| 7 schemas (`ref`, `landing`, `core`, `recon`, `publish`, `ops`, `audit`) | table prefixes `ref_`, `landing_`, ... | same ownership boundaries; roles keyed on prefix |
| `bigint`, `int`, `smallint` | `INTEGER` (64-bit) | money is integer paise; a test asserts no REAL money columns |
| `numeric(10,6)` `cost_usd` | `cost_micro_usd INTEGER` | no floating point for money |
| `numeric(9,6)` latitude/longitude | `REAL` | not money; display only |
| `timestamptz`, `DEFAULT now()` | `TEXT` UTC ISO-8601 `...Z`, no default | all time from `Clock` (non-negotiable 3) |
| `date`, `boolean` | `TEXT` `YYYY-MM-DD` with `date()` check; `INTEGER` 0/1 with check | same domain |
| `jsonb`, `text[]` | `TEXT` + `json_valid` (and array-type check) | same domain |
| `char(64)` | `TEXT` + `length = 64` check | hash shape |
| enum types / regex checks | `CHECK (... IN ...)` / `GLOB` | same domain |
| `GENERATED ALWAYS AS IDENTITY` | `INTEGER PRIMARY KEY AUTOINCREMENT` | ids never reused |
| partitioned `core.txn_line/payment` + default partition | `WITHOUT ROWID` composite PK + `business_date` index | backfill/re-ingest scoped by date (no physical partitions) |
| `LIKE core.txn_line` (history) | explicit columns | history keeps every line column + supersede columns |
| `delta_paise ... STORED` | `GENERATED ALWAYS ... STORED` (SQLite >= 3.31) | restatement delta |
| `ref.expected_tills()`, `publish.store_day_as_of()` | `posrecon.db.queries` (views take no parameters) | identical predicates; tested |
| view `publish.v_store_day_current` / `ops.v_store_day_freshness` | views (`p.*` expanded) | same |
| `GRANT` / roles | SQLite authorizer per connection (`posrecon.db.roles`) | least privilege tested |
| `pg_advisory_xact_lock` | `BEGIN IMMEDIATE` (database-wide write serialisation) | one writer per unit of work |
| `WITH ... INSERT ... RETURNING` (Appendix B) | three sequential `INSERT ... RETURNING` in one transaction; `DISTINCT ON` -> `GROUP BY` + `min(source_line_no)` | NEW / SAME / CONFLICT semantics, tested |
| (not in PostgreSQL) | append-only triggers on publish/audit/transition tables | strengthens "never updated in place except superseded_at" |
