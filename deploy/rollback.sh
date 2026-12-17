#!/usr/bin/env bash
# SKELETON (T27): redeploy a previous image tag on the non-prod VM (plan 17.2). HUMAN ONLY.
# Will: read /opt/posrecon/last_good, docker compose up -d with the given TAG, wait for /readyz (120 s), alert on failure.
set -euo pipefail
echo "deploy/rollback.sh is not implemented yet (pending T27; depends on OD-2). Requested TAG=${1:-<none>}" >&2
exit 1
