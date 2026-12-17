#!/usr/bin/env bash
# PreToolUse hook: blocks any access to .env*, secrets/ and truth/ (plan 16.6, 19.3).
# Fails CLOSED if no Python is available. Logic lives in guard_secrets.py.
exec bash "$(dirname "$0")/run_py.sh" guard_secrets.py closed
