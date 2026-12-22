"""The gate a Gemini run's `agy` asks before every tool call (an Antigravity `PreToolUse` hook).

Antigravity's permission rules merge the session's settings with the user's own, so on their own they hold only as
long as the user allows nothing more. A hook's "deny" wins over every allow rule and over other hooks' "allow", and
unlike a permission refusal it doesn't end the turn: the model is told and carries on. So each run folder gets
`.agents/hooks.json` pointing here, with a small JSON file that says what the turn may use:

- the scoped hub server's tools (`call_mcp_tool` with that server and one of its tools): allowed;
- read-only file tools, when every path they name resolves (links followed) inside the run's folders: "ask", which
  leaves the call to Antigravity's own rules (plain mode reads the workspace without asking); anywhere else: denied;
- everything else (commands, writes, the web, the browser, other MCP servers, subagents, scheduling, …): denied.

Antigravity lets a workspace hook that fails pass the call, so this never raises: anything unexpected denies.

Run as `python -I -m llm_hub.agy_gate <gate.json>`, with the hook's JSON on stdin and the decision on stdout.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

READ_TOOLS = frozenset({"read_file", "view_file", "view_file_outline", "view_code_item", "list_dir", "grep_search",
                        "find_by_name", "codebase_search"})
PATH_KEYS = ("path", "dir", "file", "uri")  # argument names that hold a location (Path, DirectoryPath, SearchPath, …)
REASON = "LLM Hub runs allow only the hub's tools and reading the project."


def _paths(args: dict) -> list[str]:
    found = []
    for key, value in args.items():
        if any(k in key.lower() for k in PATH_KEYS):
            values = value if isinstance(value, list) else [value]
            found += [v for v in values if isinstance(v, str) and v]
    return found


def _inside(path: str, roots: list[Path]) -> bool:
    if path.startswith("file://"):
        path = path[len("file://"):]
    if not os.path.isabs(path):
        return False
    real = Path(os.path.realpath(path))
    return any(real == root or root in real.parents for root in roots)


def decide(call: dict, gate: dict) -> tuple[str, str]:
    name = call.get("name") or ""
    args = call.get("args") or {}
    if not isinstance(args, dict):
        return "deny", REASON
    if name == "call_mcp_tool":
        if args.get("ServerName") == gate["server"] and args.get("ToolName") in gate["tools"]:
            return "allow", ""
        return "deny", REASON
    if name in READ_TOOLS:
        roots = [Path(os.path.realpath(r)) for r in gate["read_roots"]]
        paths = _paths(args)
        if paths and all(_inside(p, roots) for p in paths):
            return "ask", ""
        return "deny", "LLM Hub runs can read only the project's own files."
    return "deny", REASON


def main(argv: list[str]) -> int:
    try:
        gate = json.loads(Path(argv[1]).read_text())
        call = json.load(sys.stdin).get("toolCall") or {}
        decision, reason = decide(call, gate)
    except Exception:  # noqa: BLE001 - a gate that fails must still deny
        decision, reason = "deny", REASON
    out = {"decision": decision}
    if reason:
        out["reason"] = reason
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
