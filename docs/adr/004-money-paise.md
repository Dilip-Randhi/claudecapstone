# ADR-004: Money as BIGINT paise, exact comparison

Source: Final plan v1.0 §14 (ADR 004), §2.5, §8.5, §19.2.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** B

## Context

Paise is 1/100 of a rupee. All money is stored as whole paise in integer columns; rupees are only ever a display format. Reconciliation comparisons have zero tolerance (FR05 AC3). API responses carry integer paise plus a pre-formatted rupee string, so clients never do float arithmetic.

## Decision

Money is BIGINT paise with exact comparison.

Float sums drift and cause false quarantines.

## Alternatives considered (rejected)

- **NUMERIC(12,2)** — works, but integers are simpler and faster, and leave no ambiguity in Python.
- **Float** — sums drift and cause false quarantines.

## Consequences

- CLAUDE.md non-negotiable: never float, never Decimal in core; use `posrecon.money` helpers.
- Reference DDL comment: "Never float, never numeric(x,2)". (`ref.store` latitude/longitude are coordinates, not money.)

## Related

FR05 (AC3), NFR Correctness; rules R02, R05, R06; ADR-001.

## Links

Plan §8.5, §13.1, §19.2.
