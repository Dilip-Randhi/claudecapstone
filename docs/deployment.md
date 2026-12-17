# Deployment (T26 / T27)

Source: plan §17 (CI/CD, deployment, rollback), §16.2 (secrets), ADR-005 (SQLite). Status: **IaC ready, nothing deployed.** T27 is **BLOCKED** until a human provisions a VM (OD-2) and runs the rollback demonstration. T26 is **PARTIAL**: the secrets-manager wiring is blocked on OD-2.

## 1. What exists

| File | Purpose |
|---|---|
| `deploy/Dockerfile.backend` | API image (FastAPI + uvicorn). `API_APP` (default `backend.api.main:app`, created in T18), `API_HOST`, `API_PORT` configurable. |
| `deploy/Dockerfile.pipeline` | Dagster webserver + daemon, `posrecon` / `posrecon-sim` commands, `alembic`. Override the command for the role (`dagster-daemon run -m ...`, `alembic ... upgrade head`). Dagster code lives in `backend/orchestration` (T14). |
| `deploy/Dockerfile.frontend`, `deploy/nginx.conf` | Vite build then unprivileged nginx on 8080. Build arg `VITE_API_URL` (default `/api/v1`, same origin behind Caddy). |
| `deploy/entrypoint.sh` | Maps Docker secret files (`/run/secrets/jwt_signing_key`, `anthropic_api_key`, `alert_webhook_url`) to environment variables, then execs the command. Values are never printed. |
| `deploy/docker-compose.yml` | Local stack: `migrate` (one-shot), `pipeline` (daemon), `dagster-ui`, `api`, `web`, optional `simulator` profile. **No database service.** Named volume `posrecon_data` holds `/data/posrecon.db`, `/data/incoming`, `/data/archive`. Ports bound to `127.0.0.1`. Config from the git-ignored local env file through `env_file` (optional), never baked into an image. |
| `deploy/compose.nonprod.yml` | Non-prod overlay: GHCR images tagged `${TAG}`, Caddy is the only service with a published port (443), read-only root filesystems, `tmpfs /tmp`, `cap_drop: ALL`, `no-new-privileges`, restart policies, log rotation, secrets as files. |
| `deploy/Caddyfile` | TLS reverse proxy: `/api/*`, `/healthz`, `/readyz` to the API, everything else to `web`. Host from `POSRECON_HOST`; `POSRECON_TLS=internal` (default, self-signed) or an ACME contact e-mail. |
| `deploy/deploy.sh TAG` | backup, pull, migrate, `up -d`, health gate (120 s), smoke, record `last_good`; automatic rollback on failure. |
| `deploy/rollback.sh [TAG]` | Redeploy `TAG` (default `/opt/posrecon/last_good`), wait for `/readyz` up to 120 s, alert text and non-zero exit on failure, record `last_good` only after a health pass. |
| `deploy/backup.sh`, `deploy/restore.sh`, `deploy/sqlite_backup.py` | Online SQLite backup, verification and restore (section 4). |
| `deploy/smoke.sh` | `/healthz` and `/readyz` probes. The S01 scenario hook (`SMOKE_SCENARIO_CMD`) is added by T27 (final); until then it prints NOT CONFIGURED. |
| `.github/workflows/deploy.yml` | Build and push on push to `main`; deploy job guarded by `vars.NONPROD_ENABLED == 'true'`. |
| `deploy/tests/test_scripts.py` | 28 tests: dry-run does nothing, tag validation, rollback and deploy logic with a fake `docker` and a local HTTP health server, real SQLite backup, retention and restore. Run `pytest deploy/tests -q`. `pyproject.toml` `testpaths` does not include it yet (lead to add). |

Every script supports `--dry-run` (prints `DRY-RUN: ...` and performs nothing) and starts with `set -euo pipefail`. Paths are overridable (`STATE_DIR`, `DEPLOY_DIR`, `COMPOSE_FILES`, `DB_PATH`, `BACKUP_MODE`, `PYTHON`) so everything is testable without a VM.

Images are tagged `ghcr.io/<owner>/posrecon-{api,pipeline,web}:<git-sha>`; the base files use `posrecon-{api,pipeline,web}:${TAG:-dev}` locally.

## 2. SQLite specifics

- The database is **one file on a local Docker volume** (`posrecon_data`), single writer (the `pipeline` container); api opens it for reads and its own command tables (application-level roles, ADR-005). Never put it on a network share. Compose has no database service and nothing listens for database connections.
- **SQLite >= 3.42 is required in practice.** Migration 0001 fails with `unsafe use of json_valid()` on SQLite 3.40.1 (Debian bookworm). The images use `python:3.12-slim-trixie` (SQLite 3.46.1, verified by running `alembic upgrade head` in the built pipeline image on a read-only root filesystem). ADR-005 still says 3.35; see `docs/review-log.md`.
- Migrations are expand-only and transactional, so a failed migration leaves the previous schema and the previous image keeps working. A rollback therefore does **not** touch the database; restoring a backup is a separate deliberate step.

## 3. Migrations

`deploy.sh` runs `docker compose run --rm migrate`, which executes `alembic -c /app/alembic.ini upgrade head` inside the pipeline image against `/data/posrecon.db`. A backup is taken first (skipped only on the very first deploy). Never edit a revision that is on `main`; add a new one (skill `db-migration`).

## 4. Backup and restore

| Action | Command (on the VM, from `/opt/posrecon`) |
|---|---|
| Backup now | `BACKUP_MODE=compose bash deploy/backup.sh` writes `/data/backups/posrecon-<UTC stamp>.db` inside the volume (online `sqlite3.Connection.backup`, then `PRAGMA integrity_check` on the copy, retention `BACKUP_KEEP`, default 14). |
| Rehearse | add `--dry-run` to any script. |
| Off-host copy | **human step (OD-2)**: copy the newest backup off the VM, for example `docker run --rm -v posrecon_posrecon_data:/data -v "$PWD":/out alpine cp /data/backups/<file> /out/` then `scp` it to storage chosen with OD-2. A copy on the same disk is not a disaster-recovery copy. |
| Restore | `BACKUP_MODE=compose bash deploy/restore.sh posrecon-<stamp>.db` verifies the backup, stops api, dagster-ui and pipeline, keeps the current file as `posrecon.db.pre-restore-<ts>`, replaces it, removes stale `-wal` / `-shm`, runs migrations, restarts, smoke-tests. Then `posrecon backfill --mode REPUBLISH` for the affected range. |
| Local (no Docker) | `bash deploy/backup.sh --db data/posrecon.db`, `bash deploy/restore.sh --db data/posrecon.db <file>` (`BACKUP_MODE` defaults to `local`). |

The restore has been exercised only on a scratch SQLite file by the automated tests (`test_restore_*`). **A restore on the real non-prod VM has not been done** and is part of the T27 evidence.

## 5. Secrets (plan §16.2, OD-2 OPEN)

Fallback chosen by the plan while OD-2 is open: Docker secrets as files in `/opt/posrecon/secrets` (owner root, mode 0400), mounted by `compose.nonprod.yml` at `/run/secrets/*` and mapped to environment variables by `entrypoint.sh`. Files: `jwt_signing_key`, `anthropic_api_key` (OD-5 owner), `alert_webhook_url` (OD-3). Non-secret VM settings (`POSRECON_HOST`, `POSRECON_TLS`, `GHCR_OWNER`) go in `/opt/posrecon/nonprod.env`.

**A cloud secrets manager (Azure Key Vault or AWS Secrets Manager) is pending OD-2.** When chosen, only the source of the three files changes (for example a boot-time fetch into `/opt/posrecon/secrets`); the compose contract stays. No secret is stored in the repository, in an image or in the workflow file. Deploy SSH key and webhook live in the GitHub environment `nonprod`.

## 6. Blocked items and exact human steps

Blocked on **OD-2** (cloud and secrets manager) and **OD-1** (named owners for the environment and branch protection). Also needs T14 (Dagster module) and T18 (`backend.api.main:app` with `/healthz` and `/readyz`) before the health gate can pass; the API image currently starts and exits with `Could not import module "backend.api.main"`.

1. **Decide OD-2** and record it in `docs/open-decisions.md`.
2. **Provision the VM** (4 vCPU / 16 GB, Linux): install Docker Engine with the compose plugin; create a non-root deploy user in the `docker` group; open inbound 22 (restrict to your IP or the runner strategy) and 443 only; DNS name for `POSRECON_HOST`.
3. **Prepare the VM directories**: `sudo mkdir -p /opt/posrecon/secrets && sudo chown deploy /opt/posrecon`; write the three secret files (mode 0400) and `/opt/posrecon/nonprod.env` with `POSRECON_HOST=...`, `POSRECON_TLS=<acme-email or internal>`, `GHCR_OWNER=<lower-case owner>`. No data directory is needed: the database lives on the Docker volume.
4. **Create the GitHub environment** `nonprod` (Settings, Environments) with required reviewers (a named owner, OD-1). Add environment secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (a dedicated key pair), `DEPLOY_KNOWN_HOSTS` (output of `ssh-keyscan -t ed25519 <host>`, verified out of band) and optionally `ALERT_WEBHOOK_URL` (OD-3).
5. **Make GHCR packages readable**: the workflow logs the VM in with the job token (`packages: read`). Link the three packages to the repository.
6. **Set the variable** `NONPROD_ENABLED=true` (repository or environment variable). Until then the deploy job is skipped and only images are built and pushed.
7. First deploy: run the workflow manually (`workflow_dispatch`) on `main`. The first deploy has no `last_good`, so a failure leaves the stack as is.
8. Add the S01 smoke hook (T27 final): set `SMOKE_SCENARIO_CMD` in `nonprod.env` to the scenario command once the runner exists (T09).

### Bad-release rollback demonstration (T27 evidence, human)

1. Confirm a healthy release is deployed and `cat /opt/posrecon/last_good` shows its SHA.
2. On a branch, rename a required configuration key so that `/readyz` fails (for example rename the setting read for `DATABASE_PATH` in the API), open a PR, have it reviewed and merged by a human.
3. Watch the `deploy` workflow: migrate runs, `up -d` starts the bad image, the 120 s health gate fails, `deploy.sh` runs `rollback.sh` to the previous SHA, the alert step fires, the job is red.
4. Capture: workflow log, `docker compose ps`, `cat /opt/posrecon/last_good` (unchanged), `bash deploy/smoke.sh` output (PASS), timing from first failure to healthy (target under 5 minutes), screenshots. File them for T29 and mark T27 DONE only then.
5. Manual rollback rehearsal: `make rollback TAG=<sha>` (human only) or `bash deploy/rollback.sh <sha>`.

## 7. Validation performed (agent, 2026-12-17)

See `docs/implementation-status.md` (section "T26 / T27 / T28 infrastructure") for what was built, linted and run, and what was not.
