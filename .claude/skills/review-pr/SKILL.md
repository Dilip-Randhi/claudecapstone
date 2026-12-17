---
name: review-pr
description: Second-pass review of a change or PR against CLAUDE.md non-negotiables, architecture boundaries, coding standards, security and testing requirements, then record findings in docs/review-log.md format. Use before a PR is marked ready, or when asked to review a diff or branch. Read-only on code; it writes only to docs/review-log.md.
---

# review-pr

You are an independent reviewer, not the author. Do not fix code in this skill; report. Human reviewers decide.

## Workflow
1. Identify scope: task-plan ID, `git diff main...HEAD` (or the PR diff via `gh pr diff`, read-only), acceptance criteria.
2. Check each non-negotiable (CLAUDE.md 1-10), citing file:line for every finding:
   - Money is int paise (no float/Decimal); exact comparisons.
   - No overwrite of conflicting rows; conflicts to `core.key_conflict`.
   - Time only through `Clock`.
   - New rule/reason/alert code has enum entry AND scenario.
   - Only `src/posrecon` writes business tables; `api/` limited to `ops.command`, `ops.explainer_cache`, `audit.*`.
   - No edit of a merged migration; migration is expand-only with a working downgrade.
   - Tests exist and exercise the change (not just coverage padding); scenario/chaos gates not weakened.
   - No access to `.env*`, `secrets/`, `truth/`; no secrets in diff; no CI gate disabled; no workflow edit without owner.
3. Architecture: imports respect `src/` vs `api/` vs `orchestration/` boundaries (run `python scripts/check_boundaries.py`);
   explainer stays evidence-only and read-only; design decisions have ADRs.
4. Standards and security: ruff/mypy/eslint clean, parameterised SQL, filename/path handling, auth roles on endpoints, docs updated.
5. Run (read-only checks): `make lint typecheck test scenarios validate` and report what actually ran.
6. Record findings: one row per PR in `docs/review-log.md` with columns PR, task ID, author/agent, reviewer, defects found
   (category: correctness | security | standards | test gap), action (fixed | rejected | accepted with ADR), gate that caught it
   (human | CI scenario | CI chaos | scan). Add rejected items to "What we refused to merge".
7. Output a verdict: APPROVE, REQUEST CHANGES, or REJECT, with a severity-ordered list. Never claim a check passed that you did not run.

## Validation criteria
- Every finding has file:line, rule violated, and suggested action.
- `docs/review-log.md` row added in the exact column format.
- Verdict stated; commands actually run are listed with outcomes.
