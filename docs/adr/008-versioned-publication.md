# ADR-008: Versioned, append-only publication; new version only if figures_hash changes

Source: Final plan v1.0 §14 (ADR 008), §9.3, §9.5, §12.1.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** C

## Context

Publication is one transaction per store-day. `publish.store_day_sales` has a partial unique index guaranteeing one current version per store-day, and CHECKs net = sales − returns and tenders = net. Published versions are never updated in place except for setting `superseded_at`. `figures_hash` is a hash of figures + status.

## Decision

Versioned, append-only publication, one transaction per store-day; a new version is written only if `figures_hash` changes.

Gives as-of queries, restatement audit and lineage per version. Replays and backfills over unchanged data cause zero changes.

## Alternatives considered (rejected)

- **Update in place** — history lost.

## Consequences

- Third idempotency layer (publication). Every net change between consecutive versions has a `publish.restatement` row (I5).
- Lineage per version via `publish.figure_lineage`; Σ contribution = published net (I3).

## Related

FR02 (AC2, AC3), FR07, FR11, FR17; invariants I2, I3, I5; scenarios S04, S08, S22, S23; ADR-007, ADR-011.

## Links

Plan §9.3, §9.5, §12.1, §12.4.
