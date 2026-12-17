# ADR-013: Reconciliation evaluation semantics (rules without a trailer, received tills, idempotent evaluation)

Source: Final plan v1.0 §9.4, §9.5, §10 (T10, T11). Gaps the plan does not settle.

- **Status:** Proposed (needs human approval)
- **Date:** 2026-12-17
- **Owner role:** C

## Context

Plan 9.4/9.5 define R01-R08 and the evaluate step but are silent on: (1) what R02-R06 do when a till has no trailer,
(2) which tills count as "received", (3) how R01 treats a trailer loaded from an incomplete file, (4) how repeated
evaluation stays idempotent while `recon.check_result` is keyed by run, (5) the AWAITING to FINAL edge, which Figure 6
does not draw, (6) whether a clean FINAL day may fall back.

## Decision

1. **No trailer:** R01 fails; R02-R06 are not evaluated (no result row). R07 and R08 always run.
2. **Received till:** any till with a core row (line, payment, trailer, conflict) or a PARSED / PARSED_INCOMPLETE source file for the store-day.
3. **R01** passes when a trailer exists in core AND at least one PARSED (complete: CRC ok, record_count matches) file exists for the till-day, so a complete resend whose trailer is SAME as the incomplete file's still resolves the case.
4. **Idempotency:** results of a store-day are written only when they differ from the latest stored run; state row, transition and case are written only on change. Unchanged re-evaluation writes nothing (fingerprint identical).
5. **AWAITING (or new row) to FINAL** steps through PROVISIONAL: two audited transitions in one evaluation.
6. **A FINAL day that stays clean is never downgraded** (FINAL to PROVISIONAL is not an edge).
7. `expected` is the till's declared (trailer) value, `actual` the computed one; multi-component rules (R02, R05, R06) show the first failing component and list all in `detail`.
8. W01-W03 are not part of T10/T11 (W02 overdue: T13; W01 volume anomaly and alerts: T17; W03 late data after FINAL: T12/T17), see OD-8.

## Alternatives considered (rejected)

- **Record R02-R06 as failed when no trailer exists:** floods reason codes with consequences of one cause.
- **Allow AWAITING to FINAL directly:** changes the agreed diagram; the chain keeps it and the as-of history.
- **Write a check_result set per evaluation run:** breaks "re-evaluation over unchanged data changes nothing".

## Consequences

- Reason codes of a case are the distinct failing rules; the evidence JSON lists per-till facts, files and rejected-row codes.
- Rules R03, R04 and R06 have no dedicated scenario in S01-S25; scenarios are needed (non-negotiable 4).

## Related

R01-R08; S05, S06, S07, S11, S12, S14, S15, S16; ADR-003, ADR-007, ADR-009; OD-4, OD-8.

## Links

Plan §9.4, §9.5, §10; design.md 8.4, 8.5, 9.
