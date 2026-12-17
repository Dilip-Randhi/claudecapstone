---
name: new-adr
description: Generate an architecture decision record from the agreed template (docs/adr/template.md) and link it from docs/design.md. Use whenever a design decision is needed that the plan or existing ADRs do not settle, or when a decision must change (supersede an ADR). Stop and use this instead of guessing.
---

# new-adr

CLAUDE.md: "If a design decision is needed, stop and draft an ADR for human approval." Never implement an undecided design.

## Workflow
1. Check `docs/adr/` and `docs/open-decisions.md` first: if an ADR or OD already covers it, follow it (do not duplicate).
2. Next number: highest `docs/adr/NNN-*.md` + 1 (001-012 exist). File: `docs/adr/NNN-<kebab-slug>.md`.
3. Copy `docs/adr/template.md`. Fill every section: Context (forces, requirement IDs), Decision (one clear statement),
   Alternatives considered (each with the reason rejected), Consequences (benefits and trade-offs), Related (FR/AC/ADR/scenario IDs).
4. Status is `Proposed`. Only a human sets `Accepted`. A change to an accepted ADR is a NEW ADR that supersedes it; set the old one to `Superseded by ADR-NNN`.
5. Add a row to the ADR index in `docs/design.md`. If the decision is not yet answerable, add an OPEN row to `docs/open-decisions.md` instead.
6. Do not write code that depends on a `Proposed` ADR. Tell the user the ADR needs approval.

## Validation criteria
- Number is contiguous and unique; filename matches `NNN-<slug>.md`.
- All template headings present, at least one rejected alternative with a reason, Related links resolve.
- Linked from `docs/design.md`; `make validate` passes.
- Status is `Proposed` (never self-approved).
