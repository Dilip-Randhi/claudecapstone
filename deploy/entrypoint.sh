#!/bin/sh
# Container entrypoint: expose Docker secret files as environment variables, then exec the command.
# /run/secrets/jwt_signing_key -> JWT_SIGNING_KEY, anthropic_api_key -> ANTHROPIC_API_KEY, ...
# Only an explicit allow-list is read, values are never printed, and an already-set variable wins.
# Pending OD-2: when a cloud secrets manager is chosen, it replaces the file source, not this contract.
set -eu

SECRETS_DIR="${SECRETS_DIR:-/run/secrets}"
for name in jwt_signing_key anthropic_api_key alert_webhook_url; do
  file="$SECRETS_DIR/$name"
  var=$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')
  if [ -f "$file" ] && [ -z "$(printenv "$var" || true)" ]; then
    value=$(cat "$file")
    export "$var=$value"
  fi
done

exec "$@"
