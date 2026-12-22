# ADR-005: Database engine: SQLite (amended from PostgreSQL 16)

Source: Final plan v1.0 §14 (ADR 005), §7.3, §8.5, §9.6, Appendix A and B. **Amended 2026-12-17 by an approved architecture change.**

- **Status:** Accepted. Original decision (PostgreSQL 16 instead of DuckDB, plan v1.0, 11 Dec 2026) **superseded in part** by the amendment below.
- **Date:** 2026-12-11 (original), 2026-12-17 (amendment)
- **Owner role:** B

## Context

Original requirement (plan v1.0): the pipeline (writer) and API/UI (readers) are separate processes; the plan's schema uses 7 schemas, monthly partitions, advisory locks per store-day, partial unique indexes and three database roles. DuckDB was rejected because one writer process would lock the database during live demos.

Approved change: the team decided to use **SQLite** for this capstone implementation (single file, zero infrastructure, runs from a clean clone, no database server to deploy). The business requirements, the other 11 ADRs and all reconciliation invariants are unchanged.

## Decision

Use **SQLite (>= 3.35) in WAL mode**, accessed through **SQLAlchemy** (Core, plain SQL files) and migrated with **Alembic**.

- WAL journal: readers (API, UI) are never blocked by the writer, which preserves the property that motivated rejecting DuckDB.
- `PRAGMA foreign_keys=ON`, `busy_timeout` (default 5000 ms, `SQLITE_BUSY_TIMEOUT_MS`) and `synchronous=NORMAL` on every connection.
- **Explicit transactions**: driver autocommit, `BEGIN IMMEDIATE` for writer roles, so concurrent writers queue instead of failing on lock upgrade. One unit of work (one file merge, one store-day publication) is one transaction (plan 9.3).
- **Serialised writes** replace per store-day advisory locks: SQLite has one writer at a time database-wide. This is stricter than the original, so the "second evaluation is a no-op" idempotency argument of plan 9.6 still holds.
- **Roles are application-level**: `posrecon.db.roles` installs a SQLite authorizer per connection (pipeline = sole business writer; api = INSERT only on `ops_command`, `ops_explainer_cache`, `audit_user_action`; readonly = `mode=ro` + `query_only`; admin = migrations). Tested in `backend/tests/integration/test_db_transactions.py`.
- **Schema translation** (revision 0001, `db/migrations/sql/0001_initial_schema.sql`): hand-translated from Appendix A, preserving every table and column, CHECK, foreign key, partial unique index and view. Differences, none weakening an invariant, are listed in `docs/reference/postgres-to-sqlite.md`: schemas become table prefixes; money stays INTEGER paise; timestamps are UTC ISO-8601 TEXT supplied by `Clock` (no `now()` defaults); JSON via `json_valid` checks; partitions replaced by `WITHOUT ROWID` composite keys plus `business_date` indexes; PostgreSQL functions become parameterised queries (`posrecon.db.queries`); Appendix B's CTE-with-INSERT becomes three sequential statements in one transaction.
- **Added guards (strengthening):** append-only triggers on `publish_*`, `audit_user_action` and `recon_state_transition`; a RELEASED case must carry an approver and a note of >= 20 characters even when NULL would pass in PostgreSQL.

## Alternatives considered (rejected)

- **PostgreSQL 16** (original decision): best fit for concurrency and role-based grants, but needs a database server for every developer, CI run and live presentation. Rejected for this implementation by the team decision of 2026-12-17.
- **DuckDB** (rejected in the original ADR): one writer process blocks the API during live presentations.
- Delta Lake / Iceberg time travel remains out of scope; versioned publication already provides history (§4.3).

## Consequences

- Zero-infrastructure setup: `make setup && make db-init`; the database is one file plus `-wal`/`-shm`.
- Backup, restore and migration procedures are file-based (see `docs/runbook.md`).
- Patterns still map 1:1 to Delta/Snowflake MERGE and partition overwrite (§23.3).

## Known limitations (stated before the panel asks)

- **One writer at a time.** Throughput targets (plan §6: 160 files / 50k lines in <= 5 min; 30-day backfill <= 2 min) must be measured on SQLite (task T25); per-store-day parallel writers are not possible, and backfill "parallel dates" degrade to sequential writes (parallel parsing is still possible).
- **No server-side privileges.** Role separation is enforced by application code and the authorizer, not by the database. Anyone with the file and the SQLite library can bypass it; the file must have OS-level permissions.
- **ALTER limits.** Changing a column's type or constraints needs a table rebuild, which is contract work (later release, ADR required). Expand-only migrations (`ADD COLUMN`, new tables/indexes) remain safe for rollback.
- **Never place the database file on a network share**: WAL needs shared memory and is unsafe over network filesystems.
- Single-host deployment; no replication or HA.

## Future production considerations

Managed PostgreSQL or a warehouse (Snowflake/Databricks) with the same patterns (plan §22.4). The SQL is isolated in `.sql` files and the data-access layer is SQLAlchemy, to keep that move bounded; partitions, advisory locks and database roles would be restored there.

## Related

NFR Throughput, API latency, Auditability; invariants I1-I6; ADR-006, ADR-008; tasks T03, T08, T12, T16, T25, T27.

## Links

Plan §7.3, §8.5, §9.5, §9.6, Appendix A and B; `docs/reference/postgres-to-sqlite.md`.
