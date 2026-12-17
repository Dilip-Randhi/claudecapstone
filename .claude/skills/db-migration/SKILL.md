---
name: db-migration
description: Create a safe, expand-only Alembic revision (new tables/columns/indexes), then validate upgrade/downgrade on a scratch PostgreSQL 16 and the expand-only lint. Use for any schema change, for Alembic revision 0001 (plan Appendix A), partition helpers, role grants, or when a migration file is needed. Never edit a merged migration.
---

# db-migration

Rules: money columns are `BIGINT` paise; migrations never edit a revision already on main (a hook blocks it); rollback safety
depends on EXPAND-ONLY (previous image must still run on the new schema; plan 17.2). Reference schema: `docs/reference/schema.sql`.

## Workflow
1. Confirm scope (task-plan ID, e.g. T03). A design change needs an ADR first (skill `new-adr`).
2. Ensure local Postgres is up: `make up`; `export DATABASE_URL=...` from `.env.example` values (never read `.env`).
3. `uv run alembic revision -m "<slug>"` creates `db/migrations/versions/<rev>_<slug>.py`. Revision 0001 must reproduce
   `docs/reference/schema.sql` exactly (schemas, tables, CHECKs, partial unique indexes, functions, views, roles, grants).
4. Write `upgrade()` with ADD operations only. Forbidden in `upgrade()`: drop, rename, alter column type, `SET NOT NULL` on existing
   data, truncate, delete. Contract (removal) steps go in a LATER release and need `# contract-release: <reason/ADR>`.
5. Write a working `downgrade()`.
6. Validate (all must pass):
   - `uv run python scripts/check_migration_expand_only.py`
   - `make migrate-check`: upgrade head -> downgrade base -> upgrade head on a scratch DB, then diff against the reference schema.
   - `make test-int` (integration tests) and `make test`.
7. Refresh schema docs: `make schema-docs` (writes `docs/reference/schema-current.sql`); update `docs/design.md` section 8 if tables changed.
8. Add or adjust tests; if a new code/enum value appears, add scenarios (skill `add-scenario`).

## Validation criteria
- New file only; no edits to any migration present on main.
- Expand-only lint clean; up/down/up succeeds; integration tests green.
- Grants preserve least privilege: only `posrecon_pipeline` writes business tables; `posrecon_api` inserts only
  `ops.command`, `ops.explainer_cache`, `audit.user_action`.
