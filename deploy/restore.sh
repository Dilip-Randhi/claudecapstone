#!/usr/bin/env bash
# Restore the SQLite database from a backup made by backup.sh. HUMAN ONLY (replaces the live database).
#
# usage: restore.sh [--dry-run] [--db PATH] BACKUP
#   BACKUP_MODE=local   BACKUP is a file path; DB_PATH (default data/posrecon.db) is replaced
#   BACKUP_MODE=compose BACKUP is a file name inside the volume's /data/backups; replaced in a one-off container
# Steps: verify backup (integrity_check) -> stop api, pipeline, dagster-ui -> keep the current file as
# <db>.pre-restore-<ts> -> replace and delete stale -wal/-shm -> run migrations (alembic upgrade head) ->
# restart -> smoke. After a restore run `posrecon backfill --mode REPUBLISH` for the affected range.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

MODE="${BACKUP_MODE:-local}"
DB_PATH="${DB_PATH:-data/posrecon.db}"
BACKUP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --db) DB_PATH="${2:?--db needs a path}"; shift ;;
    -h|--help) sed -n '2,11p' "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) die "unknown argument: $1" 2 ;;
    *) [ -z "$BACKUP" ] || die "only one BACKUP allowed" 2; BACKUP="$1" ;;
  esac
  shift
done
[ -n "$BACKUP" ] || die "usage: restore.sh [--dry-run] BACKUP" 2

case "$MODE" in
  local)
    log "restore (local): $BACKUP -> $DB_PATH"
    [ "$DRY_RUN" = "1" ] || [ -f "$BACKUP" ] || die "backup not found: $BACKUP"
    run "$PYTHON" "$HERE/sqlite_backup.py" verify "$BACKUP"
    if [ "${RESTORE_MANAGE_SERVICES:-0}" = "1" ]; then compose stop api pipeline dagster-ui; fi
    run "$PYTHON" "$HERE/sqlite_backup.py" restore --db "$DB_PATH" --from "$BACKUP"
    ;;
  compose)
    [[ "$BACKUP" =~ ^posrecon-[0-9TZ]+\.db$ ]] || die "BACKUP must be a backup file name like posrecon-20261217T020000Z.db" 2
    log "restore (compose): /data/backups/$BACKUP -> /data/posrecon.db"
    compose stop api dagster-ui pipeline
    if [ "$DRY_RUN" = "1" ]; then
      compose run --rm --no-deps -T --entrypoint python pipeline - restore --db /data/posrecon.db --from "/data/backups/$BACKUP"
    else
      compose run --rm --no-deps -T --entrypoint python pipeline - restore --db /data/posrecon.db --from "/data/backups/$BACKUP" < "$HERE/sqlite_backup.py"
    fi
    compose run --rm migrate
    compose up -d --remove-orphans
    run "$HERE/smoke.sh" --wait "${READY_TIMEOUT:-120}"
    ;;
  *) die "BACKUP_MODE must be local or compose" 2 ;;
esac
log "restore finished; run 'posrecon backfill --mode REPUBLISH' for the affected range"
