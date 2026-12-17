## Task
Task-plan ID: T__   ·   Agent-generated: yes / no

## Acceptance criteria (copied from docs/task-plan.md "Done when")
-

## What changed and why

## Verification (paste real output; say what was NOT run)
- [ ] `make lint typecheck`
- [ ] `make test scenarios` (scenarios affected: S__)
- [ ] `make validate`
- [ ] Integration / migration checks, if schema touched (`make test-int`, `make migrate-check`)

## Non-negotiables (CLAUDE.md)
- [ ] Money is int paise; no float/Decimal in core
- [ ] No overwrite of conflicting rows; Clock used for all time
- [ ] New rule/reason/alert code has enum entry AND scenario
- [ ] Only src/posrecon writes business tables; no merged migration edited
- [ ] No `.env*`, `secrets/`, `truth/` access; no secrets in the diff; no CI gate weakened
- [ ] ADR added/updated if a design decision was made; docs updated
- [ ] `docs/review-log.md` row added (reviewer is not the author)
