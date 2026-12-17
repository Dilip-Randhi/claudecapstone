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

## Raised during T10/T11

| ID | Decision | Options | Recommendation | Blocking tasks | Owner | Status |
|---|---|---|---|---|---|---|
| OD-8 | Warning W01 (volume anomaly) is under-specified: median of the same weekday over the previous 4 weeks, but not the source figure (published net vs trailer sums), the minimum history (fewer than 4 weeks), nor how zero or closed days count. W02/W03 need T13/T12. No scenario in S01-S25 covers W01. | (a) median over available weeks, min 2; (b) require all 4 prior weeks | Decide before T17; add a scenario | T17 | TBD | OPEN |
| OD-9 | ADR-013 (rules without trailer, received tills, AWAITING to FINAL via PROVISIONAL, no downgrade of a clean FINAL day) | approve / amend | Approve | T11, T12 | TBD | PROPOSED |

## Status notes (2026-12-17, T26/T27 infrastructure)

- **OD-2 still OPEN.** Written without guessing it: Dockerfiles, compose files, Caddyfile, backup/restore/rollback/deploy/smoke scripts and a `deploy.yml` whose deploy job is skipped unless `vars.NONPROD_ENABLED == 'true'`. Secrets use the plan 16.2 fallback (Docker secret files); the secrets-manager wiring and the off-host backup location wait for OD-2. T27 is BLOCKED (IaC ready), T26 is PARTIAL. Human steps: [deployment.md](deployment.md) section 6.
- **OD-1 still OPEN.** Scan findings and GitHub environment reviewers have owner "TBD: OD-1".
- **OD-3 still OPEN.** The workflow posts a failure alert to an optional `ALERT_WEBHOOK_URL` secret only if set.
- **OD-5 still OPEN.** The key is only ever a Docker secret file; no key exists.
- **OD-7 still OPEN.** No semgrep; bandit ran (security.md section 5).

Related: [task-plan.md](task-plan.md) · [security.md](security.md) · [runbook.md](runbook.md).
