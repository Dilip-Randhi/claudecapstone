#!/usr/bin/env bash
# PostToolUse hook: ruff format + ruff check (+ mypy for src/posrecon) on the edited Python file;
# eslint for web/ files. Fails OPEN when tooling is missing (prints a warning). Logic: post_edit_lint.py.
exec bash "$(dirname "$0")/run_py.sh" post_edit_lint.py open
