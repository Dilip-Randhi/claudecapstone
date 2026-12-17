#!/usr/bin/env bash
# Health gate / smoke check: /healthz (liveness) and /readyz (DB reachable, migrations at head, last run fresh).
#
# usage: smoke.sh [--dry-run] [--wait SECONDS] [--base-url URL]
#   --wait N       poll every 5 s until both probes pass or N seconds elapse (default 0 = single attempt)
#   --base-url U   probe U/healthz and U/readyz (default: https://$POSRECON_HOST through Caddy on 127.0.0.1;
#                  curl -k is used when POSRECON_TLS is "internal" or unset)
# Exit 0 = healthy, 1 = failed. The S01 end-to-end scenario hook is added by T27 (final): set
# SMOKE_SCENARIO_CMD to a command to run after the probes pass; until then it is reported as NOT CONFIGURED.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

WAIT=0
BASE_URL="${SMOKE_BASE_URL:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --wait) WAIT="${2:?--wait needs seconds}"; shift ;;
    --base-url) BASE_URL="${2:?--base-url needs a URL}"; shift ;;
    -h|--help) sed -n '2,10p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "unknown argument: $1" 2 ;;
  esac
  shift
done
[[ "$WAIT" =~ ^[0-9]+$ ]] || die "--wait must be an integer" 2

HOST="${POSRECON_HOST:-localhost}"
CURL_OPTS=(--silent --show-error --max-time 5 --output /dev/null --write-out '%{http_code}')
if [ -z "$BASE_URL" ]; then
  BASE_URL="https://$HOST"
  CURL_OPTS+=(--resolve "$HOST:443:127.0.0.1")
  [ "${POSRECON_TLS:-internal}" = "internal" ] && CURL_OPTS+=(--insecure)
fi

if [ "$DRY_RUN" = "1" ]; then
  printf 'DRY-RUN: probe %s/healthz and %s/readyz (wait up to %ss)\n' "$BASE_URL" "$BASE_URL" "$WAIT"
  printf 'DRY-RUN: scenario hook %s\n' "${SMOKE_SCENARIO_CMD:-NOT CONFIGURED (T27 final)}"
  exit 0
fi

probe() { curl "${CURL_OPTS[@]}" "$BASE_URL$1" 2>/dev/null || true; }

deadline=$((SECONDS + WAIT))
while :; do
  h="$(probe /healthz)"; r="$(probe /readyz)"
  if [ "$h" = "200" ] && [ "$r" = "200" ]; then
    log "SMOKE healthz=$h readyz=$r PASS"
    break
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    log "SMOKE healthz=${h:-000} readyz=${r:-000} FAIL" >&2
    exit 1
  fi
  sleep 5
done

if [ -n "${SMOKE_SCENARIO_CMD:-}" ]; then
  log "SMOKE scenario hook: $SMOKE_SCENARIO_CMD"
  bash -c "$SMOKE_SCENARIO_CMD" || { log "SMOKE scenario FAIL" >&2; exit 1; }
else
  log "SMOKE scenario S01: NOT CONFIGURED (hook added by T27 final)"
fi
