# ADR-011: Restate exactly the affected store-days from each file's business dates; no fixed lookback window

Source: Final plan v1.0 §14 (ADR 011), §10.2, §11.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** C

## Context

A late file's rows carry their own business date, so only those store-days are re-evaluated. Any change to published figures writes a `publish.restatement` row; a change to a FINAL figure is HIGH severity and raises RESTATED_FINAL.

## Decision

Restate exactly the affected store-days from each file's business dates; no fixed lookback window.

Handles any lateness and avoids needless reprocessing.

## Alternatives considered (rejected)

- **"Always reprocess the last N days"** — misses later data, wastes work.

## Consequences

- Late data is welcomed, never dropped; other days and stores are untouched (FR07 AC4).
- Backfill-caused restatements carry reason BACKFILL so finance can distinguish a code fix from late data.

## Related

FR07, FR08 (AC2), FR10; scenarios S08, S09, S13; ADR-008.

## Links

Plan §9.2, §10.2, §11.
