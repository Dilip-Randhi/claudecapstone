#!/usr/bin/env bash
# Stop hook: validates tests for touched packages before the agent declares done. Fails OPEN on missing tooling.
exec bash "$(dirname "$0")/run_py.sh" stop_tests.py open
