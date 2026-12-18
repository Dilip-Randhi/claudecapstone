# Handover Checklist

Status as of 2026-12-18. Nothing here is committed or pushed. Sources: [open-decisions.md](open-decisions.md), [task-plan.md](task-plan.md), [implementation-status.md](implementation-status.md), [evaluation-report.md](evaluation-report.md).

## 1. Open human decisions

Each line says what is needed, then the recommended default. The agent has not guessed any of them.

| Item | Decision needed | Recommended default |
|---|---|---|
| ADR-013 (also OD-9) | Approve the rule semantics (rules without a trailer, received tills, AWAITING to FINAL via PROVISIONAL, no downgrade of a clean FINAL day). T11 and T12 are built on it. | Approve as written. |
| ADR-014 | ACCEPTED 2026-12-18: `OVERRIDE_PUBLISH` refused until v2; no payment or trailer history tables. **Still open:** S25's "v+1 with incoming values" cannot pass, so `--strict` fails. | Amend the plan's S25 expected outcome to what the code proves (history row kept, RELEASE restatement, audit row). Add history tables only if v1 must accept payment or trailer corrections. |
| Windows `tzdata` | `tzdata` is a Windows-only dependency in `pyproject.toml` (needed for `Asia/Kolkata`); the stack rule asks for an ADR for additions. | Record a short ADR and keep the entry (marker `sys_platform == 'win32'`). |
| T18 contract deviations | `API_USERS` (seeded users from a setting instead of a user table), the backfill POST returning `backfill_id: null` plus `command_id`, and `expires_in` following the 15-minute setting. | Accept all three and amend `docs/api-contract.md`. Change them only with a migration and a role change. |
| OD-1 | Team size and names per role; named owners for reviews. | Fill in plan §21.1. |
| OD-2 | Cloud and secrets manager for the non-prod VM. | Whichever sandbox you already have: Azure VM + Key Vault or AWS EC2 + Secrets Manager. Blocks T27. |
| OD-3 | Alert channel. | A Teams or Slack incoming webhook in a team test channel. |
| OD-4 | Finalisation lag. | D+2 06:00 IST (configurable via `FINALISE_LAG`). |
| OD-5 | Claude API key owner and spend limit. | One teammate holds the key, with a project spend limit; key only in the secrets manager. Until then the explainer uses its fallback. |
| OD-6 | Resolved 2026-12-17 (agent may edit `.env` and `.env.example` only). | No action. |
| OD-7 | semgrep or not. | Bandit only for the PoC. |
| OD-8 | W01 (volume anomaly): source figure, minimum history, zero and closed days. | Implemented as a median over available weeks with at least 2; confirm, then add a scenario. |
| OD-9 | Same as ADR-013 above. | Approve. |
| OD-10 | Six items on closures, restatement labelling, hashing and overdue flags (see the table in `open-decisions.md`). | Approve the conservative behaviour already implemented. |

## 2. T29 wrap-up checklist

- [ ] Rehearse [demo-script.md](demo-script.md) three times, timed, 12 minutes or less. It is a draft and has never been rehearsed.
- [ ] Create `docs/deck.pdf` from the 6-slide outline at the bottom of the demo script. It does not exist yet.
- [x] ~~Record the fallback video~~ **Not planned** (human decision 2026-12-18): no `docs/demo-recording.mp4`; the plan's "recorded fallback" is a stated gap. The fallback is `docs/evaluation-report.md` plus the screenshots below.
- [ ] Run `make demo` live on a machine that has `make`. The underlying command (`python -m eval.demo --no-serve`) passed here, but this machine has no `make`, and the serve-and-UI path was not run.
- [ ] Before the demo, regenerate numbers: `python -m eval.report`, and run `cd frontend && npm run e2e`.

## 3. Deferred infrastructure and CI

- [ ] **T27:** non-prod VM deploy and a demonstrated rollback (needs OD-2 and a human). Then repeat the T25 API p95 load check there: latest local run 198.5 ms, an earlier identical run 375 ms, target 300 ms.
- [ ] **CI:** two checks on `main` are red (most likely the security workflow). Send the red job name and its last log lines. Editing workflows needs a human go-ahead. Also wire the chaos gate and the Playwright smoke into CI.
- [ ] **T24 blocked-merge demo:** needs a real pull request that a CI gate blocks. This conflicts with the single-branch, no-PR rule. Either a human opens one, or the limitation stays stated in the report. Save the link and screenshots in `docs/evaluation-report.md`.
- [x] **200-fault / 30-day chaos run: not planned** (human decision 2026-12-18); the baseline is the 40-fault demo run (seed 42, 40/40 handled, wrong published 0, naive loader wrong on 27 store-days). Both baselines ran on 12 stores; the plan's targets are for 40.
