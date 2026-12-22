"""Regenerate docs/openapi.json from the Flask route registry (the drift test compares against it)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "src")]

import backend.api.main  # noqa: E402,F401  (registers every route)
from backend.api.openapi import build_openapi  # noqa: E402


def main() -> None:
    target = ROOT / "docs" / "openapi.json"
    target.write_text(
        json.dumps(build_openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {target}")


if __name__ == "__main__":
    main()
