# ADR-007: Explicit store-day state machine

Source: Final plan v1.0 §14 (ADR 007), §9.5, §10, §10.1.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** C

## Context

Every figure must say how trustworthy it is. States: AWAITING (no file yet), PROVISIONAL (published, may change), FINAL (published, complete), QUARANTINED (not published). Every transition is written to `recon.state_transition` with actor and reason. `finalise_after = business_date + 2 days at 0600 IST`, configurable as `FINALISE_LAG` (open decision 4 confirms the default — see [open-decisions](../open-decisions.md), OD-4).

## Decision

Explicit store-day state machine. FINAL = all expected tills reconciled AND past `finalise_after` (D+2 0600). A quarantined day keeps its last published version visible but flagged `under_review`.

Makes "how trustworthy is this number" a stored fact, not a guess.

## Alternatives considered (rejected)

- **Hiding the old figure entirely** — consumers would see a gap that looks like zero sales.

## Consequences

- A store-day is never FINAL while an expected till is missing; it stays PROVISIONAL, is marked `overdue`, and raises TILL_OVERDUE. An approver may record a till closure.
- Becoming FINAL writes a new version with the same figures, so as-of queries show when it became final.

## Related

FR06, FR08, FR09; scenarios S09, S10; ADR-003, ADR-008; OD-4.

## Links

Plan §9.5, §10, §10.1, §22.3.
