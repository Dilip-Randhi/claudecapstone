# ADR-003: Same key with different content is a conflict: recorded, store-day quarantined, never overwritten

Source: Final plan v1.0 §14 (ADR 003), §9.2, §9.5, §10.3.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** B (merge) / C (release)

## Context

A store may re-send a file in which the same transaction key carries different values. Staged rows whose key exists in core with a different content_hash (or the same key twice in one file with different hashes) are CONFLICT: inserted into `core.key_conflict` (itself idempotent via a unique key); core is not modified; the store-day fails rule R08.

## Decision

Same key with different content is a conflict: recorded, store-day quarantined, never overwritten.

Last-writer-wins lets a corrupted resend silently replace good data.

## Alternatives considered (rejected)

- **Last-writer-wins** — a corrupted resend would silently replace good data.

## Consequences

- Trade-off: legitimate corrections need a human `ACCEPT_INCOMING`, and we measure that volume.
- Release options: ACCEPT_INCOMING (old rows copied to `txn_line_history`), KEEP_EXISTING, OVERRIDE_PUBLISH (only when rules other than R08 fail) — see §10.3.
- Conflict is recorded once even if replayed.

## Related

FR06, FR12; rule R08; scenarios S11, S12, S25; ADR-002, ADR-007.

## Links

Plan §9.2, §9.5, §10.3, §22.3, §23.3.
