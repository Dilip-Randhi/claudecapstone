#!/usr/bin/env bash
# Shared helpers for the deploy scripts. Source it; do not execute it.
# Every script supports --dry-run: DRY_RUN=1 makes run() print the action instead of performing it.
# shellcheck shell=bash

STATE_DIR="${STATE_DIR:-/opt/posrecon}"
# Non-secret VM settings (POSRECON_HOST, POSRECON_TLS, GHCR_OWNER, ...) written once by a human; credentials never go here.
if [ -f "$STATE_DIR/nonprod.env" ]; then
  set -a
  # shellcheck source=/dev/null
  . "$STATE_DIR/nonprod.env"
  set +a
fi
DEPLOY_DIR="${DEPLOY_DIR:-$STATE_DIR/deploy}"
LAST_GOOD_FILE="${LAST_GOOD_FILE:-$STATE_DIR/last_good}"
COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.yml compose.nonprod.yml}"
DRY_RUN="${DRY_RUN:-0}"
PYTHON="${PYTHON:-python3}"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
die() { log "ERROR: $*" >&2; exit "${2:-1}"; }

# run CMD...: execute, or print only in dry-run mode.
run() {
  if [ "$DRY_RUN" = "1" ]; then
    printf 'DRY-RUN: %s\n' "$*"
  else
    "$@"
  fi
}

# compose ARGS...: docker compose against the configured files (dry-run aware).
compose() {
  local args=() f
  for f in $COMPOSE_FILES; do args+=(-f "$DEPLOY_DIR/$f"); done
  run docker compose --project-directory "$DEPLOY_DIR" "${args[@]}" "$@"
}

# A git SHA (or other safe image tag): letters, digits, dot, dash, underscore only.
valid_tag() { [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; }

# Write the last known good tag atomically.
record_last_good() {
  local tag="$1"
  if [ "$DRY_RUN" = "1" ]; then
    printf 'DRY-RUN: record last_good=%s in %s\n' "$tag" "$LAST_GOOD_FILE"
    return 0
  fi
  printf '%s\n' "$tag" > "$LAST_GOOD_FILE.tmp"
  mv "$LAST_GOOD_FILE.tmp" "$LAST_GOOD_FILE"
}

read_last_good() {
  [ -s "$LAST_GOOD_FILE" ] || return 1
  head -n1 "$LAST_GOOD_FILE" | tr -d '[:space:]'
}

