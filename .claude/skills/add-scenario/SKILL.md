---
name: add-scenario
description: Create an evaluation scenario (eval/scenarios/Sxx_<slug>.yaml) with fixture generation and an expected-outcome block, then run it. Use when adding or changing a reconciliation rule, reason code, alert code, state transition or fault behaviour, or when a task-plan item lists scenario IDs (S01-S25) that must pass.
---

# add-scenario

Scenarios are small, deterministic fixtures run against a REAL PostgreSQL 16 by the scenario runner (the CI gate,
plan 15.2). They assert outcomes against the generator's ground truth, which only `eval/` may read.

## When to use
- A new/changed rule (R##), warning (W##), reject code (F##/E##), alert code, state transition or resolution action (CLAUDE.md rule 4).
- A task-plan "Done when" lists scenario IDs. A bug is found: add a regression scenario first.

## Workflow
1. Read the scenario definition in `docs/brd.md` / `docs/design.md` (plan 15.2 table) and the FR/AC it proves. Do NOT invent
   expected outcomes; if the plan does not define them, stop and ask or draft an ADR.
2. Pick the next free ID (`ls eval/scenarios`). File name `Sxx_<slug>.yaml`; one behaviour per scenario.
3. Copy `template.yaml` (this skill folder) to `eval/scenarios/Sxx_<slug>.yaml` and fill: `id`, `title`, `covers` (FR/AC/rule codes),
   `seed`, `fixture` (stores/tills/date, generator call or fault from plan 15.1), `steps` (files to drop, clock steps), `expect`
   (status, published version, figures vs truth, quarantine reason codes, restatement, alerts, DB-fingerprint expectation).
4. Money values are integer paise. Time only via simulated clock steps; never wall-clock.
5. Run: `make scenarios` (or the runner with the scenario ID once T09 exists). Confirm it FAILS without the feature (red) and PASSES with it.
6. Update `docs/evaluation-report.md` scenario table only through `make eval-report`; update `docs/task-plan.md` status if a task completes.

## Validation criteria (all must hold)
- File matches `Sxx_*.yaml`, ID unique, `covers` lists at least one FR/AC or rule code.
- Deterministic: two runs with the same seed give identical results.
- Expected outcomes come from the plan, not from observed output.
- `make scenarios` exit code 0 and the new scenario is listed as executed (not skipped).
- No file under `truth/` was read by the agent; the runner reads it.

NOTE: the final YAML schema is defined by task T09 (scenario runner). `template.yaml` is provisional; align it with T09 when that lands.
