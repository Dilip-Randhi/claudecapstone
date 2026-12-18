# ADR-014: OVERRIDE_PUBLISH semantics and history for payment / trailer conflicts

Source: Final plan v1.0 §10.3 (release), design.md 9.3; raised by T15.

- **Status:** Accepted 2026-12-18 (human decision; narrower than the original proposal, see Decision)
- **Date:** 2026-12-18
- **Owner role:** C

## Context

T15 implements `ACCEPT_INCOMING` and `KEEP_EXISTING` for LINE conflicts. Two things the spec does not settle block the rest:

1. **OVERRIDE_PUBLISH.** Design 9.3 says "published with `is_override = true`, failing check results remain on record" but not
   (a) which store-day status it takes (QUARANTINED -> PROVISIONAL is a legal edge, but the next evaluation re-runs the rules,
   they still fail, and the day is quarantined again), (b) whether the override survives a later evaluation or a new file,
   (c) what happens to the OPEN case (RELEASED with `OVERRIDE_PUBLISH`, then a new case on re-evaluation?), (d) which figures
   are published: `compute_figures` sums only reconciled tills, so a failing till contributes nothing unless the override says otherwise.
   `publish_store_day` currently publishes only PROVISIONAL / FINAL decisions and `insert_version` never sets `is_override`.
2. **ACCEPT_INCOMING of PAYMENT / TRAILER conflicts.** Only `core_txn_line_history` exists. Replacing a payment or trailer row
   would destroy the old row (ADR-003). S25's fixture changes a line but not the Z trailer, so accepting it correctly re-quarantines
   the day (R01); the plan's "v+1 with incoming values" needs a corrected trailer, i.e. a TRAILER conflict accepted too.
   Also: several different incoming versions of one key (intra-file conflict) make "accept incoming" ambiguous.

## Decision

Decided by the human owner on 2026-12-18:

1. **OVERRIDE_PUBLISH is refused until v2.** The API and pipeline keep rejecting it ("not implemented"); no `is_override` publication path is built for this capstone. It is a stated limitation, not a defect.
2. **No new history tables or migration.** `core_txn_payment_history` and `core_till_trailer_history` are NOT added. ACCEPT_INCOMING therefore stays supported for LINE conflicts only; accepting a PAYMENT or TRAILER conflict stays refused (ADR-003: never overwrite without history).
3. **R01 and all quarantine rules are unchanged.** Nothing is weakened.
4. ACCEPT_INCOMING stays rejected when a key has several incoming versions; the approver resolves by a resend.

**Consequence for S25 (found 2026-12-18, real run).** The plan's S25 asserts "v+1 with incoming values". An incoming file whose line change is matched by a corrected Z trailer and payment creates LINE + PAYMENT + TRAILER conflicts (3 conflicts observed); the release cannot accept the last two under decision 2, so S25 as written cannot pass. The fixture was therefore left unchanged and S25 stays PENDING (10 of 11 assertions proven). Closing it needs a further human decision: either accept payment/trailer history (reopening decision 2) or amend the plan's S25 expected outcome. Until then `--strict` fails on S25.

## Alternatives considered (rejected)

- **Pipeline role writes `audit_*`** - weakens the role boundary; the API writes the audit row at submission instead (implemented).
- **Overwrite payments / trailers without history** - violates ADR-003.

## Consequences

No migration and no new scenario. The scenario gate cannot run in `--strict` mode while S25 has a pending assertion. OVERRIDE_PUBLISH (FR12 part) is not delivered; the explainer and release form must not offer it.

## Related

FR12, ADR-003, ADR-007, ADR-008, ADR-013, I1, S11, S25, T15.

## Links

design.md 9.3, api-contract.md (`available_actions`).
