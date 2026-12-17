"""PreToolUse: block access to secrets/, truth/ and non-authorized env variants (plan 16.6).

Policy update (human decision 2026-12-17, OD-6): the local .env and .env.example MAY be read/edited with the
file tools for configuration work; printing them to the terminal and every other env variant stay blocked.

Covers file tools (Read/Edit/Write/MultiEdit/NotebookEdit/Glob/Grep) and Bash command lines.
"""

from __future__ import annotations

from pathlib import Path

from _common import PRINT_VERBS, block, is_env_file, is_secret_path, load_event, split_commands

PATH_KEYS = ("file_path", "path", "notebook_path", "glob", "pattern")


def main() -> None:
    event = load_event()
    tool = event.get("tool_name", "")
    tin = event.get("tool_input") or {}
    if tool == "Bash":
        for toks in split_commands(str(tin.get("command", ""))):
            verb = Path(toks[0]).name.lower().removesuffix(".exe")
            if verb in PRINT_VERBS and any(is_env_file(t) for t in toks[1:]):
                block(
                    "printing local env file contents to the terminal is not allowed: credential values "
                    "must never appear in logs or summaries. Use the Read/Edit tools for authorized config work."
                )
            for tok in toks:
                if "=" in tok and not tok.startswith("="):
                    tok = tok.split("=", 1)[1] or tok  # --file=.env, KEY=truth/x
                if is_secret_path(tok):
                    block(
                        f"command touches protected path {tok!r}. .env*, secrets/ and truth/ are "
                        "off-limits to the agent (CLAUDE.md, docs/security.md)."
                    )
        return
    for key in PATH_KEYS:
        val = tin.get(key)
        if isinstance(val, str) and is_secret_path(val):
            block(
                f"{tool} on protected path {val!r}. .env*, secrets/ and truth/ are off-limits "
                "to the agent (CLAUDE.md, docs/security.md)."
            )


if __name__ == "__main__":
    main()
