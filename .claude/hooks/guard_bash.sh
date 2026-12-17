#!/usr/bin/env bash
# PreToolUse (Bash): git/infra/CI boundary. Fails CLOSED.
exec bash "$(dirname "$0")/run_py.sh" guard_bash.py closed
