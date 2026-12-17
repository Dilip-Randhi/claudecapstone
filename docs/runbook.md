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

Contact the store. If the till did not trade, an admin records a till closure; the day finalises at the next finalise run (hourly; Pending T13).

## 4. RESTATED_FINAL (HIGH)

Notify finance with the restatement row (delta, trigger file). Check whether any closed report used the old figure. (Pending T12/T17.)

## 5. FILE_REJECTED (WARN)

Read the reject code (F01–F09, see [design.md §4.1](design.md)). If the till is new, fix master data and drop the file again; otherwise ask the store to re-export.

## 6. RUN_FAILED / INVARIANT_BROKEN (HIGH)

Do not publish exports. Check logs by `run_id`, fix, then re-run (idempotent). Escalate to the owner on the rota. (Pending T14 for asset checks; rota: OPEN, depends on OD-1.)

## 7. FRESHNESS_BREACH (WARN)

Check the sensor and VM resources; run `posrecon ingest --now`; inform trading which stores are late. (Pending T14.)

## 8. Backfill

`posrecon backfill --from <date> --to <date> [--stores S012,S047] --mode REPUBLISH|REINGEST`; monitor checkpoints (`ops.backfill_checkpoint`); confirm the expected number of new versions. A restart resumes from the first non-DONE date. Restatements carry reason BACKFILL. (Pending T16.)

## 9. Deploy / rollback / restore

- **Deploy:** merge to main → images tagged with git SHA → `deploy.yml` SSH → `make db-init` / `alembic upgrade head` (expand-only, SQLite) → `docker compose up -d`; previous tag recorded in `/opt/posrecon/last_good`; health gate `/readyz` within 120 s then smoke scenario S01 (Pending T27). VM/cloud details: **OPEN (OD-2)**.
- **Rollback:** automatic on health-gate failure (redeploy `last_good` + alert); manual `make rollback TAG=<sha>` (< 5 min). Safe because migrations are expand/contract.
- **Backup (SQLite):** online consistent copy with `sqlite3 data/posrecon.db ".backup <file>"` (or the Python `Connection.backup`), never a raw copy of the `.db` while the pipeline runs (WAL). Keep one off-host copy. Pending T27/T28.
- **Restore:** stop pipeline and API; replace `data/posrecon.db` with the backup and delete stale `-wal`/`-shm`; run `make db-init` (applies any newer migrations); then `posrecon backfill --mode REPUBLISH` for the affected range. Restore to be tested once (Pending T27).

## 10. Rotate Claude API key

Create the new key, update it in the secrets manager, restart the api, revoke the old key. The explainer falls back to templates meanwhile. The key is scoped to the project's workspace with a spend limit (owner: OD-5). Secrets manager choice: **OPEN (OD-2)**.

## 11. SQLite database operations

- **Create / migrate:** `make db-init`. **Local reset (dev data only):** `make db-reset`.
- **Migration safety:** back up first; migrations run in one transaction (transactional DDL), so a failure leaves the previous schema intact. Rollback = restore the backup or `alembic downgrade -1` on a copy; expand-only keeps the previous release compatible.
- **Locked database:** writers queue up to `SQLITE_BUSY_TIMEOUT_MS`; `DatabaseBusyError` means another long write holds the lock; check for stuck runs.
