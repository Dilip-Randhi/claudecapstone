---
description: Begin a task-plan item in plan mode (usage: /start-task T08)
argument-hint: T## (task-plan ID)
---
Start task $ARGUMENTS following CLAUDE.md "Agent execution workflow":
1. Enter plan mode. Read CLAUDE.md, the `$ARGUMENTS` row in docs/task-plan.md (owner, dependencies, "Done when"), the ADRs it cites and only the package involved.
2. Confirm every dependency task is DONE; if not, stop and say so.
3. Restate the acceptance criteria and which scenarios (S##) and invariants (I#) must pass.
4. List files to create/change, tests to add, and any OPEN decision (docs/open-decisions.md) that blocks you. If a design decision is needed, draft an ADR (skill new-adr) instead of guessing.
5. Present the plan and wait for approval before editing code. Work on a branch named `task/$ARGUMENTS-<slug>`; never on main.
