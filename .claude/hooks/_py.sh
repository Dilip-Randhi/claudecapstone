# shellcheck shell=bash
# Sourced helper: finds a usable Python (project venv first). Sets PY. Works in Git Bash, WSL, Linux, macOS.
find_python() {
  local d="${CLAUDE_PROJECT_DIR:-$(pwd)}" c
  for c in "$d/.venv/Scripts/python.exe" "$d/.venv/bin/python" python3 python py; do
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then
      if "$c" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
        PY="$c"
        return 0
      fi
    fi
  done
  return 1
}
