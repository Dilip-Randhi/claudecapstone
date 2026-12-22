# Security

Source: Final plan v1.0 §16 (security) and §6 (security NFR). Synthetic data only; no real customer, C5i or client data anywhere in the system.

## 1. Threat surface and controls (§16.1)

| Threat | Control |
|---|---|
| Malicious or malformed file | Strict parser with no `eval`; size cap F08; filenames validated against a regex and never used as paths; archive written by sha256 name only; rows bound as SQL parameters. |
| SQL injection via API | Parameterised queries only (psycopg); bandit (plan also mentions semgrep – OPEN, OD-7); API DB role cannot write business tables. |
| Unauthorised release or override | Role-based access (viewer, approver, admin); release requires approver plus a note; all actions audited; overrides badged everywhere. |
| Secret leakage | No secrets in code, images or logs; gitleaks in CI and a pre-commit hook; secrets injected at runtime. |
| Prompt injection via data | The explainer receives only structured fields our code produced, never free text from files; output is advisory and grounded. |
| Vulnerable dependencies / images | pip-audit, npm audit and trivy in CI; pinned versions with hashes (`uv lock`); Dependabot weekly. |
| CSV / formula injection in exports | Export escapes cells starting with `=`, `+`, `−`, `@`. |

## 2. Secrets (§16.2)

Inventory: `DATABASE_URL` (per role), `ANTHROPIC_API_KEY`, `JWT_SIGNING_KEY`, `ALERT_WEBHOOK_URL`, deploy SSH key.

- **Local:** `.env` created from `.env.example`, git-ignored, and denied to the coding agent. The Claude API key is never pasted into a Claude Code session.
- **CI:** GitHub Actions encrypted secrets; the CI test run uses a stub explainer and never calls the real API.
- **Non-prod:** a secrets manager. Recommended: the cloud's native one (Azure Key Vault or AWS Secrets Manager). Fallback: Docker secrets sourced from GitHub environment secrets at deploy. **OPEN (OD-2).** Implemented fallback (T26 PARTIAL): `deploy/compose.nonprod.yml` mounts files from `/opt/posrecon/secrets` (root, 0400) as Docker secrets and `deploy/entrypoint.sh` maps them to environment variables; images and the workflow contain no credential. The secrets-manager wiring is pending OD-2; see [deployment.md](deployment.md) section 5. Caddy runs as root with all capabilities dropped except `NET_BIND_SERVICE` (needed for port 443); every other service is non-root.
- Key rotation: see [runbook.md](runbook.md). The API key is scoped to the project's workspace with a spend limit (OD-5).

## 3. Least privilege (§16.3, §8.5)

- DB roles: `posrecon_pipeline` (sole business writer), `posrecon_api` (read + commands, cache and audit inserts), `posrecon_readonly` (BI).
- Containers run as non-root with read-only root filesystems where possible. Only Caddy exposes port 443. SQLite is a local file (no network listener); restrict OS permissions on `data/` and never put it on a network share.

## 4. Authentication and authorisation (§16.4)

Local-development grade but real: seeded users with bcrypt-hashed passwords, JWT (15-minute access token by default; `python run.py` sets 8 hours and keeps its signing key in `data/runtime/jwt.key` so a restart does not end sessions; the UI returns to sign-in on an expired token), roles viewer / approver / admin enforced per endpoint and tested. The local launcher creates one `admin` account (password from `APP_PASSWORD`) (a viewer calling release gets 403). SSO is future scope.

## 5. Scanning and triage (§16.5)

bandit, pip-audit, npm audit, gitleaks and trivy run on every PR and **block on HIGH or CRITICAL** findings. Each finding is fixed or risk-accepted in the register below. Scan output is kept as pre-pitch evidence (CI artefacts).

### Findings triage register

Scans run locally on 2026-12-17 (Windows, working tree incl. uncommitted files). Owner is **TBD: OD-1** (no named owners yet). Expiry applies to risk acceptances; re-run all scans at the T26 gate and before the pitch.

| Scanner (what ran) | Result |
|---|---|
| bandit `-r backend/src backend/api backend/orchestration generator eval -c pyproject.toml` | 0 High, 1 Medium, 67 Low (details below) |
| pip-audit | No known vulnerabilities found. The project itself (`posrecon 0.1.0`) is skipped because it is not on PyPI. |
| `npm audit` (frontend) | found 0 vulnerabilities |
| gitleaks `dir` (default rules; `.venv`, `node_modules` and the local env file excluded) | no leaks found (2.87 MB scanned) |
| trivy `fs` (vuln + misconfig; `.venv`, `node_modules`, `.git`, `.claude`, `generator/output`, `data` and the local env file excluded; HIGH and CRITICAL) | `uv.lock`: 0 vulnerabilities; `frontend/package-lock.json`: 0; Dockerfiles: 1 misconfiguration (below, fixed). The first attempt with the secret scanner enabled timed out on the Windows bind mount; secret scanning is covered by gitleaks. |
| trivy `image` (OS packages of the three built images) | **NOT RUN** (needs the Docker socket from the Trivy container; CI `security.yml` should scan the pushed images) |

| Finding | Severity | Decision (fixed / risk-accepted) | Owner | Expiry |
|---|---|---|---|---|
| trivy DS-0002: `deploy/Dockerfile.frontend` final stage had no `USER` (nginx image default not visible to the scanner) | HIGH | **fixed**: `USER 101` (nginx-unprivileged); rebuilt, `id -u` = 101, trivy config scan of `deploy/` now 0 findings | TBD: OD-1 | n/a |
| bandit B608 `backend/src/posrecon/ops/runs.py:68`: string-built SQL (`finish_run`) | Medium (confidence Low) | **risk-accepted (false positive)**: the only interpolated fragment comes from `_counter_sets`, which rejects any counter name not in `COUNTERS`; values are bound parameters. The `# nosec B608` marker sits on the last line of the expression, so bandit still reports it; the module owner should move it to the flagged line | TBD: OD-1 | 2027-03-17 or when `runs.py` changes |
| bandit B311 `generator/rng.py:19`: `random.Random` | Low | **risk-accepted**: deterministic seeded generator for synthetic data, not security-relevant (reproducibility is the purpose) | TBD: OD-1 | none (design) |
| bandit B101 (66x) in `generator/tests/test_generator.py` | Low | **risk-accepted (noise)**: test asserts. `[tool.bandit] exclude_dirs` lists `generator/tests` but on Windows the exclusion did not match, so they were reported; the Linux CI run is expected to exclude them (not verified) | TBD: OD-1 | 2027-03-17 |
| Possible gap: ADR-005 minimum SQLite 3.35 vs migration 0001 needing a newer build (fails on 3.40.1, works on 3.46.1) | functional, not a CVE | **mitigated** in images (Debian trixie base); backend/ADR to be settled; see `docs/review-log.md` | TBD: OD-1 | n/a |

Not covered by any scanner yet: OS-package CVEs of the built images (see above), `semgrep` (OD-7, OPEN), and the `compose.nonprod.yml` / workflow files (workflow linted with actionlint only).

## 6. Agent permission boundary (§16.6)

| The coding agent CAN | The coding agent CANNOT |
|---|---|
| Read and edit the repo except denied paths; edit the local `.env` and `.env.example` through the file tools (OD-6) but never print their values; run tests, linters, scanners, `docker build` and the base `docker compose` file locally; open PRs | Print or read any other env variant (`.env.production*`, `.env.staging*`, `.env.nonprod*`, `.env.local*`), `secrets/**` or `truth/**`; `git push --force`, push to `main`, `--no-verify`; merge PRs or run `gh workflow`; use `compose.nonprod.yml`, `make deploy`/`rollback`, ssh/scp, terraform/cloud CLIs/kubectl/helm (anything touching the non-prod VM); edit merged Alembic migrations; disable CI gates (workflow edits need a human-reviewed PR from a named owner) |

Enforcement: permissions in `.claude/settings.json` plus hooks in `.claude/hooks/`:

| Hook | Purpose |
|---|---|
| `guard_secrets` | PreToolUse: blocks reads of `.env*`, `secrets/`, `truth/` |
| `guard_migrations` | PreToolUse: blocks writes to merged Alembic migrations |
| `guard_bash` | PreToolUse (Bash): blocks forbidden shell commands (push to main, force-push, infra, merge, secret/truth access) |
| `post_edit_lint` | PostToolUse: ruff format + check (and mypy on `src/`) on edited Python files |
| `stop_tests` | Stop: runs unit tests for touched packages before the agent says "done" |

Pre-commit also checks gitleaks, ruff, eslint, and that `src/` never imports from `generator/` or reads `truth/`. `.env` / `.env.example` handling was resolved in OD-6 (see the last section).

## 7. Known limitations relevant to security (§22.2)

- Local JWT auth; one non-prod VM; no HA; SSO is future scope.
- The explainer can be wrong; it is advisory and grounded but not authoritative.
- The till's own totals are trusted as the reference; a till that lies consistently is not detected (needs card settlement or cash count – stretch/future).
- Synthetic data only; real POS exports need a per-vendor adapter.

Related: [design.md](design.md) · [open-decisions.md](open-decisions.md)

## Environment files and agent access (OD-6, resolved 2026-12-17)

- The agent may read/edit only the local `.env` and `.env.example`; values are never printed or documented, credentials stay empty unless a human supplies them. `.env` is git-ignored.
- `guard_secrets` blocks printing those files (cat/type/Get-Content), every other env variant, `secrets/` and `truth/`.
- **SQLite roles** are application-level (authorizer); OS file permissions are the outer boundary. Limitation documented in ADR-005.
