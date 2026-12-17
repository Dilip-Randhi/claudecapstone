# ADR-006: Dagster as a thin orchestrator over a plain Python core

Source: Final plan v1.0 §14 (ADR 006), §7.2, §7.3, §9.6.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** B

## Context

`orchestration/` is a thin wrapper: file sensor (30 s poll), ingest job, hourly finalise schedule, command sensor (release, backfill), backfill job, global-invariant asset checks, run history UI. `src/posrecon/` is pure Python plus SQL, callable from CLI, tests and Dagster, and must not depend on Dagster or FastAPI. Ingest concurrency is 1.

## Decision

Dagster is a thin orchestrator over a plain Python core.

Logic stays testable without the orchestrator and portable to Airflow or Databricks Workflows. Dagster gives sensors, partitions, backfill UI and asset checks.

## Alternatives considered (rejected)

- **Airflow** — heavier to run locally.
- **cron** — no run history or backfill UI.

## Consequences

- Dagster contains no business logic. The per-store-day gate lives in the core library because it must hold back one store-day while others publish; global invariants are blocking Dagster asset checks on the "daily report export" asset.

## Related

FR01, FR10; T14, T16; invariants I1–I6; ADR-005.

## Links

Plan §7.2, §9.1, §9.6, §12.4.
