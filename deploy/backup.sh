#!/usr/bin/env bash
# Online, consistent SQLite backup (ADR-005): sqlite3 Connection.backup (never a raw copy of a WAL database),
# timestamped file, PRAGMA integrity_check on the copy, retention of the newest N.
#
# usage: backup.sh [--dry-run] [--db PATH] [--dest DIR] [--keep N]
#   BACKUP_MODE=local   (default) DB_PATH on this host, backups in DEST (default <db dir>/backups)
#   BACKUP_MODE=compose run inside the running `pipeline` container: /data/posrecon.db -> /data/backups
#                       (the deploy workflow uses this; the database lives on a Docker volume)
# An off-host copy is a separate, human-owned step (docs/deployment.md).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

MODE="${BACKUP_MODE:-local}"
DB_PATH="${DB_PATH:-data/posrecon.db}"
DEST="${BACKUP_DIR:-}"
KEEP="${BACKUP_KEEP:-14}"

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --db) DB_PATH="${2:?--db needs a path}"; shift ;;
    --dest) DEST="${2:?--dest needs a directory}"; shift ;;
    --keep) KEEP="${2:?--keep needs a number}"; shift ;;
    -h|--help) sed -n '2,11p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "unknown argument: $1" 2 ;;
  esac
  shift
done
[[ "$KEEP" =~ ^[0-9]+$ ]] && [ "$KEEP" -ge 1 ] || die "--keep must be an integer >= 1" 2

STAMP="${BACKUP_STAMP:-$(date -u +%Y%m%dT%H%M%SZ)}"
export BACKUP_STAMP="$STAMP"

case "$MODE" in
  local)
    [ -n "$DEST" ] || DEST="$(dirname "$DB_PATH")/backups"
    log "backup (local): $DB_PATH -> $DEST keep=$KEEP"
    if [ "$DRY_RUN" != "1" ] && [ ! -f "$DB_PATH" ]; then die "database not found: $DB_PATH"; fi
    run "$PYTHON" "$HERE/sqlite_backup.py" backup --db "$DB_PATH" --dest "$DEST" --keep "$KEEP"
    ;;
  compose)
    log "backup (compose exec pipeline): /data/posrecon.db -> /data/backups keep=$KEEP"
    # The script is piped to the container's python, so the image needs no extra files.
    if [ "$DRY_RUN" = "1" ]; then
      compose exec -T -e BACKUP_STAMP="$STAMP" pipeline python - backup --db /data/posrecon.db --dest /data/backups --keep "$KEEP"
    else
      compose exec -T -e BACKUP_STAMP="$STAMP" pipeline python - backup --db /data/posrecon.db --dest /data/backups --keep "$KEEP" < "$HERE/sqlite_backup.py"
    fi
    ;;
  *) die "BACKUP_MODE must be local or compose" 2 ;;
esac
log "backup finished"
