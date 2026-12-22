# Operations Runbook

Source: Final plan v1.0 §18 (outline), expanded using §10.3, §11, §12.3, §16.2, §17. Procedures that depend on unbuilt tasks are tagged **Pending T##**. Details that depend on the cloud choice are **OPEN (OD-2)** – see [open-decisions.md](open-decisions.md). Alert definitions: [design.md §11.3](design.md).

## 1. Start / stop / status

| Action | How |
|---|---|
| Start | `make up` (Pending T01 compose services; full stack Pending T14/T18) |
| Stop | `make down` |
| Health | `GET /readyz` (DB reachable, migrations at head, last pipeline run not FAILED and < 2 h old); `GET /healthz` for liveness (Pending T18) |
| Runs | Dagster UI for run history (Pending T14) |

## 2. QUARANTINE_OPENED (WARN; HIGH if the day was FINAL)

1. Open the case (UI quarantine queue, Pending T21; API `GET /quarantine/{case_id}`, Pending T18).
2. Read the evidence and the explanation (advisory only; Pending T22).
3. Truncation (R01 / E01): ask the store to resend the file. The day auto-resolves (DATA_COMPLETED) when the complete file arrives.
4. Conflict (R08): confirm with the store, then **ACCEPT_INCOMING** (newer values correct) or **KEEP_EXISTING** (original values correct).
5. **OVERRIDE_PUBLISH** only with external verification (rules other than R08 fail but finance verified the lines). It is badged and audited.
6. Release needs role `approver` and a note of ≥ 20 characters (Pending T15/T18).

## 3. TILL_OVERDUE (WARN)

Contact the store. If the till did not trade, an admin records a till closure; the day finalises at the next finalise run (`posrecon finalise`, hourly once T14 schedules it; `posrecon invariants` checks I1-I6).

## 4. RESTATED_FINAL (HIGH)

Notify finance with the restatement row (delta, trigger file). Check whether any closed report used the old figure. (Pending T12/T17.)

## 5. FILE_REJECTED (WARN)

Read the reject code (F01–F09, see [design.md §4.1](design.md)). If the till is new, fix master data and drop the file again; otherwise ask the store to re-export.

## 6. RUN_FAILED / INVARIANT_BROKEN (HIGH)

Do not publish exports. Check logs by `run_id`, fix, then re-run (idempotent). Escalate to the owner on the rota. (Pending T14 for asset checks; rota: OPEN, depends on OD-1.)

## 7. FRESHNESS_BREACH (WARN)

Check the sensor and VM resources; run `posrecon ingest --now`; inform trading which stores are late. (Pending T14.)

## 8. Backfill

`posrecon backfill --from <date> --to <date> [--stores S012,S047] --mode REPUBLISH|REINGEST`; monitor checkpoints (`ops.backfill_checkpoint`); confirm the expected number of new versions. A restart resumes from the first non-DONE date. Restatements carry reason BACKFILL. Sequential (one transaction per date plus its checkpoint). Measured on the demo profile: 30-day republish and re-ingest times are in [evaluation-report.md](evaluation-report.md).

## 8a. Slow API / SQLite lock errors

GET endpoints use a pooled READONLY engine (deferred `BEGIN`, never the write lock); only commands use the API role. If `/api/v1` p95 climbs, rerun `python -m eval.load` (20 users) and compare with `eval/results/load.json`; results vary 2x between runs on a busy machine, so judge by repeated runs. `database is locked` on a GET means a GET is using the API engine: that is a bug. `GET /api/v1/chaos/latest` serves the newest `eval/results/chaos_seed*.json` (override the folder with `CHAOS_RESULTS_DIR`).

## 9. Deploy / rollback / restore

Full procedures, file list and human setup steps: [deployment.md](deployment.md). Status: the scripts and workflow exist and are tested locally; **no non-prod VM exists yet** (T27 BLOCKED on OD-2). Every script takes `--dry-run`.

- **Deploy:** merge to main → `deploy.yml` builds `api`, `pipeline`, `web` tagged with the git SHA → GHCR → (only when `vars.NONPROD_ENABLED == 'true'`) SSH → `deploy/deploy.sh <sha>`: `backup.sh`, pull, `alembic upgrade head` (expand-only, SQLite), `docker compose up -d`, health gate `deploy/smoke.sh --wait 120` (`/healthz`, `/readyz`; the S01 scenario hook is added by T27 final), then the SHA is written to `/opt/posrecon/last_good`. VM/cloud details: **OPEN (OD-2)**.
- **Rollback:** automatic: a failed health gate makes `deploy.sh` call `rollback.sh <last_good>` and the workflow raises the alert. Manual (human only, target < 5 min): `make rollback TAG=<sha>` or `bash deploy/rollback.sh [--dry-run] [<sha>]`. It redeploys the tag, waits up to 120 s for `/readyz`, records `last_good` only after a pass, and on failure prints `ALERT: ROLLBACK_FAILED ...` and exits 1 (then check `docker compose ps` and `docker compose logs api pipeline`). A rollback does not restore the database; expand-only migrations keep the previous image compatible.
- **Backup (SQLite):** `BACKUP_MODE=compose bash deploy/backup.sh` (online consistent copy through the SQLite backup API, `integrity_check`, retention 14), never a raw copy of the `.db` while the pipeline runs (WAL). Schedule nightly with cron on the VM and keep one off-host copy (**OPEN, OD-2**: where).
- **Restore:** `BACKUP_MODE=compose bash deploy/restore.sh posrecon-<stamp>.db`: verifies the backup, stops services, keeps the current file as `.pre-restore-<ts>`, replaces it, removes stale `-wal`/`-shm`, runs migrations, restarts and smoke-tests; then `posrecon backfill --mode REPUBLISH` for the affected range. Tested on scratch files only; a restore on the VM is still to be rehearsed (T27 evidence). `make restore` still targets the old dump flow and is not used.
- **Smoke / health:** `bash deploy/smoke.sh [--wait 120]`.

## 10. Rotate Claude API key

Create the new key, write it to the `anthropic_api_key` Docker secret file on the VM (the secrets manager replaces that file source once OD-2 is decided; see [deployment.md](deployment.md) section 5), run `docker compose up -d --force-recreate api`, revoke the old key. The explainer falls back to templates meanwhile. The key is scoped to the project's workspace with a spend limit (owner: OD-5). Secrets manager choice: **OPEN (OD-2)**.

## 11. SQLite database operations

- **Create / migrate:** `make db-init`. **Local reset (dev data only):** `make db-reset`.
- **Migration safety:** back up first; migrations run in one transaction (transactional DDL), so a failure leaves the previous schema intact. Rollback = restore the backup or `alembic downgrade -1` on a copy; expand-only keeps the previous release compatible.
- **Locked database:** writers queue up to `SQLITE_BUSY_TIMEOUT_MS`; `DatabaseBusyError` means another long write holds the lock; check for stuck runs.

## Starting the application and managing datasets
Single command: `python run.py` (or `make start`). It loads `.env`, picks the dataset (explicit `--days/--faults`, else the active one, else 90 nights), builds it only if it does not exist, starts the Flask API (`python -m backend.api`, waitress) and the React frontend (Vite), and opens the browser. Ctrl+C stops both.
- Datasets: `data/datasets/<profile>-<days>d-<faults>f-seed<seed>-<last night>/` with `dataset.db` (pristine, never modified), `files/` (raw till files by sha256), `manifest.json`, and `working.db` (the database actually served).
- Restart reuses everything. Releases and backfills made in the UI persist in `working.db`; `python run.py --reset-data` restores the pristine snapshot.
- Independent generation: `python -m eval.dataset generate|regenerate|list|use`. `generate` never overwrites; `regenerate` (or `run.py --rebuild`) replaces the dataset and its working copy. Different `--days/--faults/--seed` create a new dataset and keep the others.
- The last night is fixed at 2026-12-05 (never later than today minus 17 days), so a cached dataset stays valid.
- Ports: `API_PORT` (default 8000) and `UI_PORT` (default 5173). The launcher also runs release and backfill commands every 2 s (stand-in for the Dagster command sensor). The single local account `admin` takes its password from `APP_PASSWORD`; never print credentials.
