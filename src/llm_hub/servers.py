"""The `llm-hub serve` processes running on this Mac, which app started each, and which predate the installed build.

An app keeps its hub server running until the app (or session) restarts, so after an update some apps may still run
the old code. These are found from `ps`: a server started before its install's RECORD was last written is stale. Run
servers (`serve --thread`) are left out: each lives for one turn.
"""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .build import install_record_for

APPS = {  # app key -> (name, what to do)
    "claude-code": ("a Claude Code session", "start a new Claude Code session (or run /mcp and reconnect llm-hub)"),
    "claude-desktop": ("Claude desktop", "quit Claude desktop with Cmd+Q and open it again"),
    "codex": ("ChatGPT desktop or Codex", "quit ChatGPT desktop (or the Codex session) and open it again"),
    "antigravity": ("Antigravity", "quit Antigravity and open it again"),
    "agy": ("an `agy` session", "start a new `agy` session"),
    "grok-bot": ("Grok Bot", "quit Grok Bot and open it again"),
    "unknown": ("another app", "restart the app that started it"),
}


@dataclass
class Server:
    pid: int
    agent: str
    app: str  # a key of APPS
    started: float  # epoch seconds
    exe: str  # the llm-hub it runs

    @property
    def app_name(self) -> str:
        return APPS[self.app][0]

    @property
    def restart(self) -> str:
        return APPS[self.app][1]


def _ps() -> tuple[dict[int, tuple[int, str]], dict[int, tuple[float, list[str]]]]:
    """({pid: (ppid, executable path)}, {pid: (start time, argv)}) from ps; empty when ps fails."""
    env = {**os.environ, "LC_ALL": "C"}  # English month and day names for strptime
    try:
        tree = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=10,
                              env=env).stdout
        full = subprocess.run(["ps", "-axww", "-o", "pid=,lstart=,command="], capture_output=True, text=True,
                              timeout=10, env=env).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}, {}
    parents = {}
    for line in tree.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            parents[int(parts[0])] = (int(parts[1]), parts[2])
    procs = {}
    for line in full.splitlines():
        parts = line.split(None, 6)  # pid, then lstart's five words ("Mon Dec 21 18:54:11 2026"), then the command
        if len(parts) < 7 or not parts[0].isdigit() or "serve" not in parts[6]:
            continue
        try:
            started = time.mktime(time.strptime(" ".join(parts[1:6]), "%a %b %d %H:%M:%S %Y"))
        except ValueError:
            continue
        procs[int(parts[0])] = (started, parts[6].split())
    return parents, procs


def app_of_process(pid: int, parents: dict[int, tuple[int, str]]) -> str:
    """Which app started a process, from the nearest ancestor that names one. A `claude` binary comes first: Claude
    desktop's Code tab runs Claude Code sessions under Claude.app."""
    seen = set()
    pid = parents.get(pid, (0, ""))[0]
    while pid > 1 and pid not in seen and pid in parents:
        seen.add(pid)
        ppid, exe = parents[pid]
        name = Path(exe).name
        if name == "claude":
            return "claude-code"
        if name == "agy":
            return "agy"
        if "/Grok Bot.app/" in exe:  # its helper process, then Grok Bot itself
            return "grok-bot"
        if "/Antigravity.app/" in exe or name == "language_server":
            return "antigravity"
        if name == "codex" or "/ChatGPT.app/" in exe or "/Codex.app/" in exe:
            return "codex"
        if "/Claude.app/" in exe:
            return "claude-desktop"
        pid = ppid
    return "unknown"


def _server_args(argv: list[str]) -> tuple[str, str] | None:
    """(llm-hub executable, agent) for a chat server's argv (`[python] …/llm-hub serve --agent X`), else None.
    Wrappers (Claude's `disclaimer -- llm-hub serve`) and run servers (`--thread`) aren't chat servers."""
    for i, arg in enumerate(argv[:3]):
        if Path(arg).name == "llm-hub" and argv[i + 1:i + 2] == ["serve"]:
            if i > 0 and not Path(argv[0]).name.lower().startswith("python"):
                return None
            rest = argv[i + 2:]
            if "--thread" in rest:
                return None
            agent = rest[rest.index("--agent") + 1] if "--agent" in rest and rest.index("--agent") + 1 < len(rest) else "?"
            return arg, agent
    return None


def running_servers(ps: Callable[[], tuple[dict, dict]] = _ps) -> list[Server]:
    parents, procs = ps()
    found = []
    for pid, (started, argv) in sorted(procs.items()):
        args = _server_args(argv)
        if args:
            found.append(Server(pid, args[1], app_of_process(pid, parents), started, args[0]))
    return found


def stale_servers(ps: Callable[[], tuple[dict, dict]] = _ps,
                  record_for: Callable[[str], Path | None] = install_record_for) -> list[tuple[Server, float]]:
    """[(server, when its install was written)] for chat servers started before the LLM Hub they run was installed
    (to the second: ps gives start times in whole seconds)."""
    stale = []
    for server in running_servers(ps):
        record = record_for(server.exe)
        try:
            installed = record.stat().st_mtime if record else None
        except OSError:
            installed = None
        if installed is not None and server.started < int(installed):
            stale.append((server, installed))
    return stale


def describe(stale: list[tuple[Server, float]]) -> list[str]:
    """One line per app: "Claude desktop (2 servers, since 18:56): quit Claude desktop with Cmd+Q and open it again"."""
    by_app: dict[str, list[Server]] = {}
    for server, _ in stale:
        by_app.setdefault(server.app, []).append(server)
    lines = []
    for app, servers in by_app.items():
        since = time.strftime("%H:%M", time.localtime(min(s.started for s in servers)))
        name = "Claude Code sessions" if app == "claude-code" and len(servers) > 1 else APPS[app][0]
        count = f"{len(servers)} servers" if len(servers) > 1 else "1 server"
        agents = ", ".join(sorted({s.agent for s in servers}))
        lines.append(f"{name} ({count} for {agents}, running since {since}): {APPS[app][1]}")
    return lines
