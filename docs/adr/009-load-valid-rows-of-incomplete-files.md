# ADR-009: Load the valid rows of incomplete files; the day stays quarantined until a trailer reconciles

Source: Final plan v1.0 §14 (ADR 009), §8.2, §10.3.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** B / C

## Context

A file whose Z record is missing, fails CRC, or whose record_count differs from the physical record count is `PARSED_INCOMPLETE`. Its valid rows still load, but the till-day cannot pass rule R01 until a complete file arrives.

## Decision

Load the valid rows of incomplete files; the day stays quarantined until a trailer reconciles.

When the complete resend arrives, overlapping rows are SAME, and the day auto-resolves with no human.

## Alternatives considered (rejected)

- **Discarding partial files** — wastes valid data and forces full reload.

## Consequences

- Resolution `DATA_COMPLETED` is automatic: case AUTO_RESOLVED, store-day published; a restatement is written only if a version existed before.

## Related

FR04, FR05, FR06; rules R01, R03, R04; codes E01; scenarios S05, S06, S07; ADR-001, ADR-003.

## Links

Plan §8.2, §9.1, §10.3.
