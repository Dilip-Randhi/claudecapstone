#!/usr/bin/env bash
# Deploy one image tag to the non-prod VM; called by the deploy workflow over SSH (plan 17). HUMAN / CI ONLY.
#
# usage: deploy.sh [--dry-run] TAG        (TAG = git SHA already pushed to GHCR; GHCR_OWNER must be set)
# Order: backup -> pull -> migrate (alembic upgrade head, expand-only) -> up -d -> health gate (/readyz within
# 120 s, then smoke) -> record last_good.  On any failure after the backup: rollback.sh to the previous last_good
# and exit 1 (the workflow raises the alert).  The previous image works with the new schema (expand-only), so the
# database is NOT restored by a rollback; restore.sh is a separate, deliberate step.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

TAG_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) die "unknown argument: $1" 2 ;;
    *) [ -z "$TAG_ARG" ] || die "only one TAG allowed" 2; TAG_ARG="$1" ;;
  esac
  shift
done
[ -n "$TAG_ARG" ] || die "usage: deploy.sh [--dry-run] TAG" 2
valid_tag "$TAG_ARG" || die "invalid TAG: $TAG_ARG" 2
export TAG="$TAG_ARG"
export BACKUP_MODE="${BACKUP_MODE:-compose}"

PREV="$(read_last_good || true)"
log "deploy: TAG=$TAG previous last_good=${PREV:-<none>}"

fail() {
  log "ALERT: DEPLOY_FAILED tag=$TAG step=$1 host=${POSRECON_HOST:-unknown}" >&2
  if [ -n "$PREV" ] && [ "$PREV" != "$TAG" ]; then
    log "rolling back to $PREV"
    if [ "$DRY_RUN" = "1" ]; then
      printf 'DRY-RUN: %s/rollback.sh %s\n' "$HERE" "$PREV"
    else
      "$HERE/rollback.sh" "$PREV" || log "ALERT: ROLLBACK_FAILED tag=$PREV" >&2
    fi
  else
    log "no previous last_good to roll back to; leaving the stack as is" >&2
  fi
  exit 1
}

# 1. Backup (only when a database already exists: the first deploy has nothing to protect).
if [ "$DRY_RUN" = "1" ] || [ -n "$PREV" ]; then
  if [ "$DRY_RUN" = "1" ]; then "$HERE/backup.sh" --dry-run; else "$HERE/backup.sh" || fail backup; fi
else
  log "first deploy: no previous release, skipping backup"
fi

# 2. Images, 3. migrations (expand-only, one transaction), 4. start.
compose pull || fail pull
compose run --rm migrate || fail migrate
compose up -d --remove-orphans || fail up

# 5. Health gate then smoke.
run "$HERE/smoke.sh" --wait "${READY_TIMEOUT:-120}" || fail health

record_last_good "$TAG"
log "deploy OK: TAG=$TAG"
