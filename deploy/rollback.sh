#!/usr/bin/env bash
# Redeploy a previous image tag on the non-prod VM (plan 17.2). HUMAN ONLY (also called by deploy.sh on a
# failed health gate). Safe for the database because migrations are expand-only: the previous image runs
# against the newer schema.
#
# usage: rollback.sh [--dry-run] [TAG]
#   TAG omitted -> the tag in $STATE_DIR/last_good (default /opt/posrecon/last_good)
# Steps: docker compose up -d with TAG -> wait up to 120 s for /readyz (smoke.sh) -> on success record the tag in
# last_good; on failure print the alert text and exit 1 (the deploy workflow then raises the alert).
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

if [ -n "$TAG_ARG" ]; then
  TAG="$TAG_ARG"
elif TAG="$(read_last_good)"; then
  :
else
  die "no TAG given and $LAST_GOOD_FILE is missing or empty" 2
fi
valid_tag "$TAG" || die "invalid TAG: $TAG" 2
export TAG

log "rollback: redeploying TAG=$TAG"
compose up -d --remove-orphans

if run "$HERE/smoke.sh" --wait "${READY_TIMEOUT:-120}"; then
  record_last_good "$TAG"
  log "rollback OK: TAG=$TAG is healthy and recorded as last_good"
else
  log "ALERT: ROLLBACK_FAILED tag=$TAG host=${POSRECON_HOST:-unknown} readyz did not pass within ${READY_TIMEOUT:-120}s; manual intervention required (docs/runbook.md section 9)" >&2
  exit 1
fi
