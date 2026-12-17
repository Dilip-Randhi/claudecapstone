# Open Decisions

Source: Final plan v1.0 §21.3 (OD-1 … OD-5) plus items raised during foundation setup (OD-6, OD-7). All items are **OPEN** and need human confirmation; the agent must not guess them.

## From the plan (§21.3)

| ID | Decision | Options | Recommendation | Blocking tasks | Owner | Status |
|---|---|---|---|---|---|---|
| OD-1 | Team size and names per role (A/B/C/D); also needed for named CODEOWNERS / branch-protection owners | 4 people (A–D) or 3 people (§21.2 variant) | Fill in §21.1 and submit the selection form | T04 (required checks / named owners), T02 (reviewers), team split | TBD | OPEN |
| OD-2 | Cloud for the non-prod VM and secrets manager | Azure VM + Key Vault; AWS EC2 + Secrets Manager; fallback Docker secrets from GitHub environment secrets | Wherever the team has a sandbox subscription: Azure VM + Key Vault, or AWS EC2 + Secrets Manager | T26, T27 (and runbook deploy/restore details) | TBD | OPEN |
| OD-3 | Alert channel | Teams or Slack incoming webhook | A Teams or Slack incoming webhook in a team test channel | T17 | TBD | OPEN |
| OD-4 | Finalisation lag | D+2 06:00 IST (configurable via `FINALISE_LAG`) | D+2 06:00 IST (configurable) | T11, T13 | TBD | OPEN |
| OD-5 | Claude API key owner and spend limit | One teammate holds the key; project spend limit | One teammate holds the key; set a project spend limit; key only in the secrets manager | T22, T26 | TBD | OPEN |

## Raised during foundation setup (not in the PDF)

| ID | Decision | Options | Recommendation | Blocking tasks | Owner | Status |
|---|---|---|---|---|---|---|
| OD-6 | `.env` / `.env.example` handling for the agent. | (a) keep literal denial; (b) allow exactly those two files | **RESOLVED 2026-12-17 by the human: option (b).** Agent may edit local `.env`/`.env.example`; printing them and all other env variants stay blocked (hooks + settings). | – | human | RESOLVED |
| OD-7 | semgrep. §16.1 mentions "bandit + semgrep rules", but the scanner lists in §7.3 and §16.5 do not include semgrep. | (a) bandit only; (b) add semgrep to CI | Bandit only for the PoC unless the team wants semgrep | T04, T26 | TBD | OPEN |

Related: [task-plan.md](task-plan.md) · [security.md](security.md) · [runbook.md](runbook.md).
