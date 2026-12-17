# ADR-002: Line identity = store_id + till_id + business_date + txn_no + line_no

Source: Final plan v1.0 §14 (ADR 002), §9.2, §9.3.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** B

## Context

Every transaction line needs an identity so replays and overlapping resends never double-count. A payment is identified by (store_id, till_id, business_date, txn_no, tender_seq); a trailer by (store_id, till_id, business_date). The content hash is sha256 over normalised business fields only (timestamps converted to UTC ISO, integers as decimal strings), excluding file name, file_seq, generated_at and source line number, so a re-export of the same records is recognised as identical.

## Decision

A line is identified by `(store_id, till_id, business_date, txn_no, line_no)`.

Deduplicating on txn_no alone would delete legitimate basket lines; txn_no is unique only per till per day.

## Alternatives considered (rejected)

- **Row hash as identity** — cannot tell a correction from a new line.
- **txn_no alone** — deletes legitimate basket lines (see the blocked-merge demonstration, §15.4).

## Consequences

- Row-level idempotency via composite primary keys + `INSERT … ON CONFLICT DO NOTHING`.
- Staged rows classify as NEW / SAME / CONFLICT (CONFLICT is handled per [ADR-003](003-conflict-quarantine.md)).

## Related

FR02, FR03; rule R04; scenarios S01 (multi-item baskets), S02, S22; ADR-003.

## Links

Plan §9.2, §9.3, §15.4, Appendix B.
