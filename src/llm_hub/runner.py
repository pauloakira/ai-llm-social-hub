"""`llm-hub run`: let the agents take turns on a thread by themselves, so nobody has to tell each app "check the hub".

The desktop apps can't be scripted, so each turn runs the agent headless: `claude -p` for claude, `codex exec` for gpt,
`agy -p` (Antigravity's CLI) for gemini.
Each session gets only the thread-scoped hub server (`serve --thread`: read_thread, reply, update_summary, resolve)
and, optionally, read-only access to the hub's project folder and nothing else on disk: Claude's Read/Grep/Glob are
left to its default rule (the working directory only; anything else is denied unattended), and Codex runs under a
permissions profile that can read only the project and system files. Antigravity can't be told to load only some MCP
servers, so `agy` gets the thread-scoped server under its own name in a workspace of its own (the project is added to
it), runs in its plain mode, and gets session settings that allow only that server's tools and deny the hub server
registered for chats, writes, commands and the web. Because those settings merge with the user's own, a hook
(`agy_gate`) decides every tool call first and denies all but that server's tools and reads inside the project, and
a run refuses to start while the user's Antigravity settings allow more. None gets the user's other MCP servers' tools or environment variables beyond what it needs to start and sign in. It runs until an agent hands the turn
to the human or closes the thread, the turn budget runs out, an agent fails to post twice in a row, or someone stops
the run.

Progress is kept in <hub>/.state/runs/<thread>.json (and .log) so the app and `llm-hub run --status` can show it.
A run holds an exclusive lock on <thread>.lock for its whole life, so two runs can't start on one thread and a run
that died reads as stopped. The agent taking a turn is recorded too, so if the run itself is killed, its agent can
still be found and stopped.

Each agent keeps one headless session per thread and resumes it on its later turns, so it remembers what it read and
thought in its earlier turns, also across runs (<thread>.sessions.json). A session that can't be resumed is replaced
by a fresh one, never failing the run, and a session is retired after `memory_turns` turns to bound its growth.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import tomllib
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import handoff
from .store import CHAT_ONLY, HUMAN, NOBODY, Hub, HubError, normalize_thread_id, now, provider_of, seat_of

DEFAULT_TURNS = 20
TURN_TIMEOUT = 20 * 60  # seconds one agent may take for one turn
MEMORY_TURNS = 6  # turns one agent session may take before a fresh one starts (hub.yaml `memory_turns`; 0 = off)
HUB_TOOLS = ("read_thread", "reply", "update_summary", "update_context", "propose_order", "resolve")
READ_TOOLS = ("Read", "Grep", "Glob")
AUTH_ERRORS = ("Not logged in", "Please run /login", "Failed to authenticate", "OAuth session expired", "401 Unauthorized",
               "authentication required")
# A session that has grown too big for the model: retire it so the next turn starts fresh.
# Kept to the CLIs' exact error texts: a thread that merely talks about context windows mustn't trigger it.
CONTEXT_ERRORS = ("Prompt is too long", "context_length_exceeded", "ran out of room in the model's context window")

PROMPT = """It's your turn ({agent}) on LLM Hub thread {thread}. You are running unattended: nobody reads this session, \
so if you need something from the human, ask in the thread and hand the turn to human.
{memory}{background}{round}
1. {read_briefs}Call read_thread('{thread}').
2. {files}
3. Take your turn by the hub rules: optionally update_summary, then exactly one reply (hand_to another agent, or to \
human when you need a decision or information only the human has), or resolve when the thread's goal is met.
4. Stop after posting. Nobody reads your final message here.

This run allows about {left} more agent posts. Don't pad the thread: when the goal is met, resolve it."""

FILES_ON = ("The project is your working directory ({repo}). You can read its files (read-only) to check claims "
            "yourself instead of asking for excerpts. You can't edit files, run builds or use the internet.")
FILES_OFF = "You only have the thread: you can't read the project's files."
ROUND_TURN = ("\nThis turn is your review in a review round: {asker} asked {asked} to review {question}. Give your own, "
              "independent review in exactly one reply (hand_to='{asker}'). You can't see the other reviews and they "
              "can't see yours until all are in; then the turn goes back to {asker}, who decides. Don't update the "
              "summary or context, propose a work order or resolve the thread in this turn.\n")
READ_BRIEFS = "Read the briefs listed above first (they may have changed since your last turn). "
RESUMED = ("\nYou took earlier turns on this thread in this session, so you may remember what you read and worked out "
           "then. The thread may have changed since: still read it again and go by what it says now.\n")


# ---------- the agents' command-line tools ----------

# What every agent CLI needs to start, find its sign-in and reach the internet (proxies, company certificates).
BASE_VARS = ("HOME", "USER", "LOGNAME", "PATH", "SHELL", "TMPDIR", "LANG", "TERM", "__CF_USER_TEXT_ENCODING",
             "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy",
             "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE")
BASE_PREFIXES = ("LC_", "LLM_HUB_")
# Each agent's own settings (a user may sign in with an API key or a cloud provider).
CLAUDE_PREFIXES = ("ANTHROPIC_", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_", "AWS_", "CLOUD_ML_REGION", "VERTEX_REGION_",
                   "GOOGLE_APPLICATION_CREDENTIALS")
CODEX_PREFIXES = ("OPENAI_", "CODEX_")
AGY_PREFIXES = ("GEMINI_", "GOOGLE_CLOUD_", "GOOGLE_APPLICATION_CREDENTIALS", "ANTIGRAVITY_")
# A host Claude Code session's variables, which must not leak into the agents (see agent_env).
SESSION_VARS = ("ANTHROPIC_BASE_URL",)


# Where command-line tools usually live on a Mac. Started outside a terminal (by a desktop app, say), the hub gets
# only the system folders on PATH, and gh, uv or node can't be found.
TOOL_DIRS = ("/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin", "~/.local/bin")


def extend_path() -> None:
    """Add the usual tool folders that exist to this process's PATH, after what is already there, so the order the
    user set still wins. What the hub starts (agents, checks, git, gh) inherits it."""
    have = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    extra = [d for d in map(os.path.expanduser, TOOL_DIRS) if d not in have and os.path.isdir(d)]
    os.environ["PATH"] = os.pathsep.join(have + extra)


def agent_env(prefixes: tuple[str, ...] = ()) -> dict[str, str]:
    """A minimal environment for an agent CLI: the basics plus the agent's own settings, never the user's other
    variables (which may hold secrets). Started from inside a Claude Code session (CLAUDECODE is set), the runner
    also inherits that session's variables, and ANTHROPIC_BASE_URL then points `claude` at the host app instead of
    the user's own sign-in, so those are dropped too."""
    hosted = "CLAUDECODE" in os.environ
    env = {}
    for key, value in os.environ.items():
        if hosted and (key.startswith("CLAUDE") or key in SESSION_VARS):
            continue
        if key in BASE_VARS or key.startswith(BASE_PREFIXES + prefixes):
            env[key] = value
    return env


def _works(path: str | None, prefixes: tuple[str, ...], *args: str) -> bool:
    if not path or not os.access(path, os.X_OK):
        return False
    try:
        return subprocess.run([path, *args], capture_output=True, timeout=30, env=agent_env(prefixes)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_claude() -> str | None:
    """The `claude` CLI (Claude Code). The desktop app's bundled copy can't sign in on its own, so it isn't used."""
    home = Path.home()
    candidates = [os.environ.get("LLM_HUB_CLAUDE"), shutil.which("claude"), str(home / ".local/bin/claude"),
                  str(home / ".claude/local/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"]
    return next((c for c in candidates if _works(c, CLAUDE_PREFIXES, "--version")), None)


def find_codex() -> str | None:
    """`codex`, preferring the copy inside ChatGPT desktop (an npm-installed one can be missing its binary)."""
    home = Path.home()
    candidates = [os.environ.get("LLM_HUB_CODEX"), "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
                  str(home / ".codex/plugins/.plugin-appserver/codex-cli/bin/codex"), shutil.which("codex")]
    return next((c for c in candidates if _works(c, CODEX_PREFIXES, "--version")), None)


@dataclass
class Session:
    """The agent session a turn runs in. `resume` continues an earlier session; otherwise a new, saved one starts,
    whose ID is `id` when the CLI lets us choose it, or read from its output afterwards (`Agent.session_id`)."""

    id: str | None
    resume: bool = False


@dataclass
class Agent:
    """How to run one agent for one turn."""

    name: str
    exe: str | None
    env_prefixes = ()
    remembers = False  # whether turns can run in a saved session that later turns resume
    optional = False  # an app a Mac may lack: checked only when the turn is with it, so it never blocks the others

    def command(self, prompt: str, mcp_cmd: list[str], repo: Path, files: bool,
                session: Session | None = None) -> list[str]:
        """The command line for one turn. With no `session` it runs in a throwaway session that isn't saved."""
        raise NotImplementedError

    def new_session(self) -> Session:
        return Session(None)

    def session_id(self, output: str, session: Session) -> str | None:
        """The ID of the session a turn ran in, to resume it next time."""
        return session.id

    def workdir(self, repo: Path, files: bool) -> Path:
        """The folder the agent's session runs in (and is saved under)."""
        return Path(repo)

    def launch_dir(self, repo: Path, files: bool, mcp_cmd: list[str]) -> Path:
        """The folder the turn's process starts in."""
        return Path(repo)

    def brief_command(self, workdir: Path, output: Path) -> list[str]:
        """A one-shot command that answers the prompt on stdin with no tools, no MCP servers and nothing saved (used
        to summarize a chat transcript). Its answer is on stdout, or in `output` when the CLI writes it there."""
        raise NotImplementedError

    def env(self) -> dict[str, str]:
        return agent_env(self.env_prefixes)

    def login_problem(self) -> str | None:
        """A sentence telling the human how to fix sign-in, or None when signed in."""
        return None


class ClaudeAgent(Agent):
    env_prefixes = CLAUDE_PREFIXES
    remembers = True

    def command(self, prompt: str, mcp_cmd: list[str], repo: Path, files: bool,
                session: Session | None = None) -> list[str]:
        mcp = {"mcpServers": {"llm-hub": {"command": mcp_cmd[0], "args": mcp_cmd[1:]}}}
        # Only the hub tools are pre-approved. Read/Grep/Glob are offered but not approved, so Claude's default rule
        # applies: reading inside the working directory (the project) is allowed, and reading anywhere else would
        # need a prompt, which dontAsk turns into a refusal. Pre-approving them would allow reading the whole disk.
        # No setting sources: the user's or project's allow rules, extra directories and hooks can't widen that.
        # A resumed session gets exactly the same flags: nothing from the earlier turns carries over but the chat.
        if session is None:
            memory = ["--no-session-persistence"]
        else:
            memory = ["--resume", session.id] if session.resume else ["--session-id", session.id]
        return [self.exe, "-p", prompt, "--mcp-config", json.dumps(mcp), "--strict-mcp-config",
                "--tools", ",".join(READ_TOOLS) if files else "",
                "--allowedTools", ",".join(f"mcp__llm-hub__{t}" for t in HUB_TOOLS),
                "--permission-mode", "dontAsk", "--setting-sources", "", *memory]

    def env(self) -> dict[str, str]:
        # Claude Code 2.1 connects --mcp-config servers in the background in -p mode, so the model may answer before
        # the hub tools exist and end the turn without posting. This makes it wait for them, as earlier versions did.
        return {**agent_env(self.env_prefixes), "MCP_CONNECTION_NONBLOCKING": "0"}

    def new_session(self) -> Session:
        return Session(str(uuid.uuid4()))  # Claude lets us choose the ID up front

    def brief_command(self, workdir: Path, output: Path) -> list[str]:
        # No tools at all, an empty MCP config, no settings, nothing saved; the prompt comes on stdin, so the chat
        # excerpt never shows up in the process list.
        return [self.exe, "-p", "--tools", "", "--mcp-config", json.dumps({"mcpServers": {}}), "--strict-mcp-config",
                "--permission-mode", "dontAsk", "--setting-sources", "", "--no-session-persistence"]

    def login_problem(self) -> str | None:
        if not self.exe:
            return "Claude Code isn't installed. Install it (https://claude.com/claude-code), then sign in."
        try:
            out = subprocess.run([self.exe, "auth", "status"], capture_output=True, text=True, timeout=30, env=self.env())
            if json.loads(out.stdout or "{}").get("loggedIn"):
                return None
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        return "Claude Code isn't signed in. Open Terminal, run `claude auth login` once, then start again."


CODEX_PROFILE = "llm_hub"


def no_files_dir() -> Path:
    """An empty folder for agents that may not read the project."""
    path = Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser() / "no-files"
    path.mkdir(parents=True, exist_ok=True)
    return path


CODEX_SESSION_ID = re.compile(r"^session id: ([0-9a-fA-F-]{36})\s*$", re.MULTILINE)


class CodexAgent(Agent):
    env_prefixes = CODEX_PREFIXES
    remembers = True

    def command(self, prompt: str, mcp_cmd: list[str], repo: Path, files: bool,
                session: Session | None = None) -> list[str]:
        workdir = self.workdir(repo, files)
        # The built-in read-only sandbox can still read the whole disk. This profile lets the shell read only the
        # system files a command needs (":minimal") and the working folder, and write nothing; with no network
        # section it has no network either. The hub server runs outside it, so posting still works.
        # A resumed turn (`exec <same options> resume <id> <prompt>`) gets every option below again; the sandbox
        # was checked to refuse the same reads on a resumed turn as on a fresh one.
        readable = {":minimal": "read", str(workdir): "read"}
        table = "{" + ", ".join(f"{json.dumps(k)}={json.dumps(v)}" for k, v in readable.items()) + "}"
        saved = [] if session is not None else ["--ephemeral"]
        cmd = [self.exe, "exec", "--skip-git-repo-check", *saved, "--ignore-user-config", "-C", str(workdir),
               "-c", f"permissions.{CODEX_PROFILE}.filesystem={table}",
               "-c", f'default_permissions="{CODEX_PROFILE}"',
               "-c", 'shell_environment_policy.inherit="core"',  # shell commands see only HOME, PATH and the like
               "-c", f"mcp_servers.llm-hub.command={json.dumps(mcp_cmd[0])}",
               "-c", f"mcp_servers.llm-hub.args={json.dumps(mcp_cmd[1:])}",
               "-c", 'approval_policy="never"']
        # --ignore-user-config keeps the user's other MCP servers out; carry over their model choice.
        for key, value in codex_model_settings().items():
            cmd += ["-c", f"{key}={json.dumps(value)}"]
        if session is not None and session.resume:
            cmd += ["resume", session.id]
        return [*cmd, prompt]

    def workdir(self, repo: Path, files: bool) -> Path:
        return Path(repo) if files else no_files_dir()

    def brief_command(self, workdir: Path, output: Path) -> list[str]:
        # Codex can't be given no tools, so its shell gets the same profile as a run, reading only system files and
        # the empty `workdir`, with no network, no MCP servers (--ignore-user-config) and nothing saved. The prompt
        # comes on stdin ("-"); the answer alone goes to `output`.
        table = "{" + f'":minimal"="read", {json.dumps(str(workdir))}="read"' + "}"
        cmd = [self.exe, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "-C", str(workdir),
               "-c", f"permissions.{CODEX_PROFILE}.filesystem={table}",
               "-c", f'default_permissions="{CODEX_PROFILE}"',
               "-c", 'shell_environment_policy.inherit="core"',
               "-c", 'approval_policy="never"']
        for key, value in codex_model_settings().items():
            cmd += ["-c", f"{key}={json.dumps(value)}"]
        # A summary doesn't need the user's top reasoning effort, which can take many minutes.
        return [*cmd, "-c", 'model_reasoning_effort="medium"', "-o", str(output), "-"]

    def session_id(self, output: str, session: Session) -> str | None:
        """Codex picks a new session's ID itself and prints it in its header ("session id: …")."""
        if session.resume:
            return session.id
        found = CODEX_SESSION_ID.search(output or "")
        return found.group(1) if found else None

    def login_problem(self) -> str | None:
        if not self.exe:
            return "Codex wasn't found. Install ChatGPT desktop (it includes Codex), then sign in."
        try:
            if subprocess.run([self.exe, "login", "status"], capture_output=True, timeout=30, env=self.env()).returncode == 0:
                return None
        except (OSError, subprocess.TimeoutExpired):
            pass
        return "Codex isn't signed in. Open ChatGPT desktop and sign in, then start again."


RUN_SERVER = "llm-hub-run"  # the name a run's thread-scoped server has in agy, apart from the chats' `llm-hub`
AGY_SESSION_ID = re.compile(r'"conversation_id"\s*:\s*"([0-9a-fA-F-]{36})"')


def find_agy() -> str | None:
    """`agy`, Antigravity's command-line tool."""
    home = Path.home()
    candidates = [os.environ.get("LLM_HUB_AGY"), shutil.which("agy"), str(home / ".local/bin/agy"),
                  "/opt/homebrew/bin/agy", "/usr/local/bin/agy"]
    return next((c for c in candidates if _works(c, AGY_PREFIXES, "--version")), None)


def agy_runs_dir() -> Path:
    return Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser() / "agy-runs"


# A grant for the hub's own servers widens nothing: a run denies the chats' `llm-hub` and allows `llm-hub-run` anyway.
HARMLESS_GRANT = re.compile(r"^mcp\(llm-hub(-run)?/[^()]*\)$")
GRANT_RULE = re.compile(r"^[a-z_]+\(.*\)$")


def _grant_rules(container) -> list[str]:
    """The grants in a permission-grants container: rule strings found as keys or values, nested. Flags (booleans)
    and empty containers are nothing. Anything else that isn't a readable rule counts as "" (an unknown grant), so
    a format LLM Hub doesn't know never reads as "nothing allowed"."""
    if isinstance(container, bool) or container is None or container in ("", [], {}):
        return []
    if isinstance(container, str):
        return [container] if GRANT_RULE.match(container) else [""]
    if isinstance(container, list):
        return [rule for item in container for rule in _grant_rules(item)]
    if isinstance(container, dict):
        rules: list[str] = []
        for key, value in container.items():
            if isinstance(key, str) and GRANT_RULE.match(key):
                rules.append(key)  # {"command(ls)": "allow"}: the key is the rule
            else:
                rules += _grant_rules(value)
        return rules
    return [""]


def agy_settings_problem(home: Path | None = None) -> str | None:
    """Why Gemini runs must not start: Antigravity's own settings allow something beyond the hub's tools. A run's
    hook denies such tools anyway; this keeps the limits from resting on the hook alone. None when nothing is allowed
    (or the settings can't be read: Antigravity then has none of its own)."""
    gemini = (home or Path.home()) / ".gemini"
    found: list[tuple[str, Path]] = []

    def load(path: Path):
        try:
            return json.loads(path.read_text() or "{}")
        except (OSError, ValueError):
            return {}

    cli = gemini / "antigravity-cli" / "settings.json"
    permissions = load(cli).get("permissions") if isinstance(load(cli), dict) else None
    if isinstance(permissions, dict):
        allow = permissions.get("allow") or []
        found += [(rule if isinstance(rule, str) else "", cli) for rule in (allow if isinstance(allow, list) else [allow])]
    app = gemini / "config" / "config.json"
    user = load(app).get("userSettings") if isinstance(load(app), dict) else None
    if isinstance(user, dict):
        for key, value in user.items():
            if ("grant" in key.lower() or "allow" in key.lower()) and not isinstance(value, bool):
                found += [(rule, app) for rule in _grant_rules(value)]
    for project in sorted((gemini / "config" / "projects").glob("*.json")):
        data = load(project)
        if isinstance(data, dict):
            found += [(rule, project) for rule in _grant_rules(data.get("permissionGrants"))]
    for rule, where in found:
        if not HARMLESS_GRANT.match(rule):
            what = f"allows `{rule}`" if rule else "has a permission grant LLM Hub can't read"
            return (f"Gemini can't take turns on its own while Antigravity {what} ({where}). Runs need Antigravity's "
                    "own settings to allow nothing beyond the hub's tools. Remove it in Antigravity's settings "
                    "(Permission Grants) or from that file, then start again.")
    return None


def agy_workspace(workspace: Path, servers: dict, gate: dict) -> None:
    """Make `workspace` an agy workspace with only `servers` as its MCP servers and `llm_hub.agy_gate` deciding every
    tool call by `gate` ({"server", "tools", "read_roots"})."""
    agents = workspace / ".agents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / "mcp_config.json").write_text(json.dumps({"mcpServers": servers}, indent=2))
    gate_file = agents / "llm-hub-gate.json"
    gate_file.write_text(json.dumps(gate, indent=2))
    hook = [{"type": "command", "command": shlex.join([sys.executable, "-I", "-m", "llm_hub.agy_gate", str(gate_file)]),
             "timeout": 30}]
    (agents / "hooks.json").write_text(
        json.dumps({"llm-hub-gate": {"PreToolUse": [{"matcher": "*", "hooks": hook}]}}, indent=2))


class AgyAgent(Agent):
    """Gemini through Antigravity's CLI. Antigravity loads every MCP server in the user's global config and offers
    no flag to load only some, so a turn:
    - starts in a folder of its own (one per hub and thread) whose `.agents/mcp_config.json` holds only the
      thread-scoped hub server, named `llm-hub-run` so it can't be mistaken for the chats' `llm-hub`;
    - adds the project to its workspace with --add-dir (only when it may read files);
    - runs in Antigravity's plain mode ("agentMode": ""), where reading outside the workspace needs an approval,
      which a headless turn can't get, so it's refused (the default "auto" mode would allow it);
    - allows the scoped server's tools and denies the chats' `llm-hub` server, file writes, commands and the web;
      every other MCP server's tools need an approval and are refused the same way;
    - runs with an embedded language server (--no-server), so stopping the turn stops all of it.
    Those settings merge with the user's own Antigravity settings, so a rule the user added (or an "Always allow"
    clicked in Antigravity) would widen them. Two things close that:
    - the folder's `.agents/hooks.json` makes `llm_hub.agy_gate` decide every tool call first; its deny beats any allow
      rule and other hooks' allows, and it allows only the scoped server's tools and reads inside the run's folders;
    - a run refuses to start while the user's settings allow anything beyond the hub's tools (agy_settings_problem).
    The settings apply to the session only and are never saved. The user's model choice applies, or
    LLM_HUB_GEMINI_MODEL."""

    env_prefixes = AGY_PREFIXES
    remembers = True
    optional = True  # Antigravity is the third app: a Mac without it is fine

    def settings(self) -> dict:
        return {
            "agentMode": "",
            "toolPermission": "request-review",
            "allowNonWorkspaceAccess": False,
            "disableSlashCommands": True,
            "permissions": {
                "allow": [f"mcp({RUN_SERVER}/{tool})" for tool in HUB_TOOLS],
                "deny": ["mcp(llm-hub/*)", "write_file(*)", "command(*)", "read_url(*)", "execute_url(*)"],
            },
        }

    def launch_dir(self, repo: Path, files: bool, mcp_cmd: list[str]) -> Path:
        key = hashlib.sha1(json.dumps([str(repo), files, mcp_cmd]).encode()).hexdigest()[:16]
        return agy_runs_dir() / key

    def command(self, prompt: str, mcp_cmd: list[str], repo: Path, files: bool,
                session: Session | None = None) -> list[str]:
        workspace = self.launch_dir(repo, files, mcp_cmd)
        agy_workspace(workspace, {RUN_SERVER: {"command": mcp_cmd[0], "args": mcp_cmd[1:]}},
                      {"server": RUN_SERVER, "tools": list(HUB_TOOLS),
                       "read_roots": [str(workspace)] + ([str(repo)] if files else [])})
        cmd = [self.exe, "-p", prompt, "--no-server", "--output-format", "json",
               "--settings", json.dumps(self.settings())]
        if files:
            cmd += ["--add-dir", str(repo)]
        if model := os.environ.get("LLM_HUB_GEMINI_MODEL"):
            cmd += ["--model", model]
        if session is not None and session.resume:
            cmd += ["--conversation", session.id]
        return cmd

    def session_id(self, output: str, session: Session) -> str | None:
        """agy picks a new conversation's ID itself and reports it in its JSON result."""
        if session.resume:
            return session.id
        found = AGY_SESSION_ID.findall(output or "")
        return found[-1] if found else None

    def brief_command(self, workdir: Path, output: Path) -> list[str]:
        raise NotImplementedError("Antigravity's saved conversations aren't summarized yet.")

    def login_problem(self) -> str | None:
        if problem := agy_settings_problem():
            return problem
        if not self.exe:
            return ("Antigravity's command-line tool (agy) isn't installed. Install it from Antigravity, then run "
                    "`agy login` in Terminal.")
        try:
            if subprocess.run([self.exe, "models"], capture_output=True, timeout=60, env=self.env()).returncode == 0:
                return None
        except (OSError, subprocess.TimeoutExpired):
            pass
        return "Antigravity isn't signed in. Open Terminal, run `agy login` once, then start again."


def codex_model_settings() -> dict[str, str]:
    try:
        config = tomllib.loads((Path.home() / ".codex" / "config.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return {k: config[k] for k in ("model", "model_reasoning_effort") if isinstance(config.get(k), str)}


def default_agents() -> dict[str, Agent]:
    return {"claude": ClaudeAgent("claude", find_claude()), "gpt": CodexAgent("gpt", find_codex()),
            "gemini": AgyAgent("gemini", find_agy())}


# ---------- run state ----------

@dataclass
class RunState:
    thread: str
    status: str = "running"  # running | done | stopped | failed
    pid: int = 0
    max_turns: int = DEFAULT_TURNS
    posts: int = 0
    agent: str | None = None  # who is taking a turn right now
    agent_pgid: int = 0  # the process group of that agent's session
    reason: str = ""
    started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)


def runs_dir(hub_root: Path) -> Path:
    return Path(hub_root) / ".state" / "runs"


def state_path(hub_root: Path, thread: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_thread_id(thread)}.json"


def log_path(hub_root: Path, thread: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_thread_id(thread)}.log"


def lock_path(hub_root: Path, thread: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_thread_id(thread)}.lock"


def sessions_path(hub_root: Path, thread: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_thread_id(thread)}.sessions.json"


class SessionStore:
    """Each agent's saved session on one thread: {"sessions": {key: {"agent", "id", "cwd", "files", "created",
    "turns"}}, "retired": {agent: [old ids]}}. Runs with and without the project's files keep separate sessions
    (key "claude" vs "claude/no-files"): they run in different folders and must not share what they read. Retired
    IDs are kept so a chat handoff never mistakes one of the runner's own sessions for the human's chat. Only the
    run holding the thread's lock writes it."""

    KEEP_RETIRED = 50

    def __init__(self, hub_root: Path, thread: str):
        self.path = sessions_path(hub_root, thread)
        try:
            self.data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("sessions", {})
        self.data.setdefault("retired", {})

    @staticmethod
    def key(agent: str, files: bool) -> str:
        return agent if files else f"{agent}/no-files"

    def get(self, agent: str, files: bool, cwd: Path, max_turns: int) -> dict | None:
        """The session to resume, or None when there's none or it has done its share of turns (`max_turns`) or ran
        in another folder."""
        entry = self.data["sessions"].get(self.key(agent, files))
        if not entry or not entry.get("id") or entry.get("cwd") != str(cwd):
            return None
        if int(entry.get("turns", 0)) >= max_turns:
            self.retire(agent, files)
            return None
        return entry

    def record(self, agent: str, files: bool, session_id: str, cwd: Path) -> None:
        """A turn ran in `session_id`: count it, or start counting a new session (retiring the old one)."""
        key = self.key(agent, files)
        entry = self.data["sessions"].get(key)
        if entry and entry.get("id") == session_id:
            entry["turns"] = int(entry.get("turns", 0)) + 1
        else:
            self.retire(agent, files)
            self.data["sessions"][key] = {"agent": agent, "id": session_id, "cwd": str(cwd), "files": files,
                                          "created": now(), "turns": 1}
        self.save()

    def retire(self, agent: str, files: bool) -> None:
        entry = self.data["sessions"].pop(self.key(agent, files), None)
        if entry and entry.get("id"):
            old = self.data["retired"].setdefault(agent, [])
            old.append(entry["id"])
            del old[: -self.KEEP_RETIRED]
            self.save()

    def clear(self) -> None:
        for key, entry in list(self.data["sessions"].items()):
            self.retire(entry.get("agent", key.split("/")[0]), entry.get("files", "/" not in key))

    def ids(self, agent: str | None = None) -> set[str]:
        """Every session the runner has used for `agent` (or anyone) on this thread, current and retired."""
        current = {e["id"] for e in self.data["sessions"].values() if e.get("id") and agent in (None, e.get("agent"))}
        retired = {i for a, ids in self.data["retired"].items() if agent in (None, a) for i in ids}
        return current | retired

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2))
        os.replace(tmp, self.path)


def memory_turns(hub: Hub) -> int:
    """How many turns one agent session may take (hub.yaml `memory_turns`); 0 turns memory off."""
    try:
        return max(0, int(hub.config.get("memory_turns", MEMORY_TURNS)))
    except (TypeError, ValueError):
        return MEMORY_TURNS


def take_lock(hub_root: Path, thread: str) -> int | None:
    """Take the thread's run lock and record our PID in it. Returns the open lock (keep it for the run's life;
    the OS releases it when the process ends, however it ends), or None when another run holds it."""
    path = lock_path(hub_root, thread)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd


def runner_pid(hub_root: Path, thread: str) -> int | None:
    """The PID of the run holding the thread's lock (0 if it can't be read), or None when no run is alive."""
    path = lock_path(hub_root, thread)
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:  # held: a run is alive
            text = os.read(fd, 32).decode(errors="replace").strip()
            return int(text) if text.isdigit() else 0
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def save_state(hub_root: Path, state: RunState) -> None:
    state.updated = time.time()
    path = state_path(hub_root, state.thread)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2))
    os.replace(tmp, path)


def agent_group(state: RunState) -> int | None:
    """The recorded agent's process group, if it's still running. A group is only taken to be the agent's when one
    of its processes names the thread (every agent session's command line does), so a reused ID is never touched."""
    pgid = state.agent_pgid
    if pgid <= 0:
        return None
    try:
        os.killpg(pgid, 0)
    except OSError:
        return None
    try:
        out = subprocess.run(["ps", "-A", "-o", "pgid=,command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        group, _, command = line.strip().partition(" ")
        if group == str(pgid) and state.thread in command:
            return pgid
    return None


def kill_group(pgid: int, grace: float = 3.0) -> None:
    """SIGTERM a process group, then SIGKILL whatever is left after `grace` seconds."""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except OSError:
            return
        time.sleep(0.1)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except OSError:
        pass


def read_state(hub_root: Path, thread: str) -> RunState | None:
    """The thread's run file as written."""
    try:
        data = json.loads(state_path(hub_root, thread).read_text())
        return RunState(**{k: v for k, v in data.items() if k in RunState.__dataclass_fields__})
    except (OSError, ValueError, TypeError):
        return None


ORPHAN = "The run ended unexpectedly, but {agent} is still taking its turn. Stop it, or wait for it to finish."


def load_state(hub_root: Path, thread: str) -> RunState | None:
    """The thread's latest run, as it is now. A 'running' run whose process is gone reads as stopped, unless its
    agent is still taking a turn: then it still reads as running (so it can be stopped) and says what happened."""
    state = read_state(hub_root, thread)
    if not state or state.status != "running":
        return state
    if (pid := runner_pid(hub_root, thread)) is not None:
        state.pid = pid
    elif agent_group(state):
        state.pid, state.reason = 0, ORPHAN.format(agent=display(state.agent or "an agent"))
    else:
        state.status, state.agent, state.agent_pgid = "stopped", None, 0
        state.reason = "The run ended unexpectedly. See its log."
    return state


def stop(hub_root: Path, thread: str) -> bool:
    """Stop a running run. A live run is asked to stop (it ends its agent's turn and records why); an agent left
    behind by a run that died is stopped directly. Returns whether anything was running."""
    state = load_state(hub_root, thread)
    if not state or state.status != "running":
        return False
    if state.pid > 0:
        os.kill(state.pid, signal.SIGTERM)
        return True
    if pgid := agent_group(state):
        kill_group(pgid)
    if lock := take_lock(hub_root, thread):  # record it, unless a new run started meanwhile
        try:
            if (current := read_state(hub_root, thread)) and current.status == "running":
                current.status, current.agent, current.agent_pgid = "stopped", None, 0
                current.reason = "Stopped. The thread is as the agents left it."
                save_state(hub_root, current)
        finally:
            os.close(lock)
    return True


def notify(message: str) -> None:
    if sys.platform == "darwin":
        script = f"display notification {json.dumps(message)} with title \"LLM Hub\""
        subprocess.run(["osascript", "-e", script], capture_output=True)


# ---------- the loop ----------

def display(agent: str) -> str:
    return {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini", "grok": "Grok", HUMAN: "You"}.get(agent, agent)


def chat_turn(tid: str, awaiting: str) -> str:
    """Why a run doesn't take a chat-only agent's turn (Grok): it takes part only from its app's chat."""
    return (f"The turn on {tid} is with {display(awaiting)}, which takes part only from Grok Bot's chat window: ask it "
            "there to check the hub inbox. Runs drive only Claude, GPT and Gemini.")


def preflight(hub_root: Path, thread_id: str, agents: dict[str, Agent], *, locked: bool = False) -> tuple[Hub, str]:
    """Everything that would stop a run from starting, as a HubError with a sentence for the human. `locked` means
    the caller holds the thread's run lock (so no other run is alive; only a left-behind agent can still be)."""
    hub = Hub(hub_root)
    thread = hub.get(thread_id)
    tid = thread.id
    if locked:
        previous = read_state(hub.root, tid)
        if previous and previous.status == "running" and agent_group(previous):
            raise HubError(ORPHAN.format(agent=display(previous.agent or "an agent")))
    elif runner_pid(hub.root, tid) is not None or (
        (previous := load_state(hub.root, tid)) and previous.status == "running"
    ):  # the lock comes first: a run holds it a moment before it records that it's running
        raise HubError(f"{tid} is already running. Stop it first.")
    if thread.meta["status"] != "open":
        raise HubError(f"{tid} is closed. Reply to reopen it first.")
    awaiting = thread.meta["awaiting"]
    if status := hub.round_status(thread):
        # A review round: the run takes the plain agents that haven't answered; it can't start if none of them can.
        stuck = round_blockers(status, agents, set(), {})
        runnable = [a for a in status["pending"] if a not in stuck]
        if not runnable:
            raise HubError(round_stuck(tid, status, stuck))
        for name in sorted(a for a in hub.agents if a in agents and not getattr(agents[a], "optional", False)):
            if problem := agents[name].login_problem():
                raise HubError(problem)
        return hub, tid
    if seat_of(awaiting):
        raise HubError(seat_turn(tid, awaiting))
    if awaiting in CHAT_ONLY:
        raise HubError(chat_turn(tid, awaiting))
    if awaiting not in agents:
        who = "your" if awaiting == HUMAN else "nobody's" if awaiting == NOBODY else f"{awaiting}'s"
        names = [display(a) for a in hub.agents if a in agents]
        listed = " or ".join([", ".join(names[:-1]), names[-1]] if len(names) > 2 else names) or "an agent"
        raise HubError(f"It's {who} turn on {tid}. Post and hand the turn to {listed} first.")
    # An optional agent (Gemini) is checked only when the turn is with it, so a Mac without Antigravity, or with
    # Antigravity signed out or allowing too much, can still run Claude and GPT. The run checks it again if the turn
    # reaches it later.
    for name in sorted(a for a in hub.agents if a in agents and (a == awaiting or not getattr(agents[a], "optional", False))):
        if problem := agents[name].login_problem():
            raise HubError(problem)
    return hub, tid


def round_blockers(status: dict, agents: dict[str, Agent], checked: set, known: dict[str, str]) -> dict[str, str]:
    """{participant: why a run can't take its answer} for the round's pending participants: seats are for chats, and
    an agent may be missing or (an optional one) unable to run. `known` keeps reasons found earlier in the run, and
    `checked` the optional agents already checked, so each is checked once."""
    stuck = dict(known)
    for name in status["pending"]:
        if name in stuck:
            continue
        agent = agents.get(name)
        if seat_of(name):
            stuck[name] = f"the {seat_of(name)} seat ({display(provider_of(name))}): ask the chat in that seat to " \
                          "check the hub"
        elif name in CHAT_ONLY:
            stuck[name] = "it takes part only from Grok Bot's chat window: ask it there to check the hub"
        elif agent is None:
            stuck[name] = f"there's no way to run {name} here"
        elif getattr(agent, "optional", False):
            if name not in checked:
                checked.add(name)
                if problem := agent.login_problem():
                    stuck[name] = f"{display(name)} can't take it: {problem}"
        elif not agent.exe:
            stuck[name] = f"there's no way to run {name} here"
    return stuck


def round_stuck(tid: str, status: dict, stuck: dict[str, str]) -> str:
    waiting = "; ".join(f"{display(n) if not seat_of(n) else seat_of(n)} ({why})" for n, why in stuck.items()
                        if n in status["pending"])
    return (f"The review round on {tid} ({status['question']}) still waits for {waiting}. The round stays open; the "
            "answers so far are kept.")


def seat_turn(tid: str, awaiting: str) -> str:
    """Why a run doesn't take a seat's turn: seats are for chats, each knowing something of its own."""
    return (f"The turn on {tid} is with the {seat_of(awaiting)} seat ({display(provider_of(awaiting))}). Runs drive "
            "only plain Claude, GPT and Gemini, not seats: ask the chat in that seat to check the hub.")


def run(
    hub_root: Path,
    thread_id: str,
    max_turns: int = DEFAULT_TURNS,
    *,
    mcp_command: str,
    agents: dict[str, Agent] | None = None,
    files: bool = True,
    turn_timeout: float = TURN_TIMEOUT,
    on_change: Callable[[RunState], None] = lambda s: None,
    alert: Callable[[str], None] = notify,
    fresh: bool = False,
) -> RunState:
    """Run agents on the thread until it needs the human. `mcp_command` is the llm-hub that serves each session.
    `fresh` starts every agent in a new session instead of resuming the one from earlier turns."""
    agents = default_agents() if agents is None else agents
    lock = take_lock(Hub(hub_root).root, thread_id)
    if lock is None:
        raise HubError(f"{normalize_thread_id(thread_id)} is already running. Stop it first.")
    try:
        return _run(hub_root, thread_id, max_turns, mcp_command, agents, files, turn_timeout, on_change, alert, fresh)
    finally:
        os.close(lock)


def _run(hub_root, thread_id, max_turns, mcp_command, agents, files, turn_timeout, on_change, alert,
         fresh=False) -> RunState:
    hub, tid = preflight(hub_root, thread_id, agents, locked=True)
    hub.allow_turns(tid, max_turns)
    state = RunState(thread=tid, pid=os.getpid(), max_turns=max_turns)
    sessions = SessionStore(hub.root, tid)
    session_turns = memory_turns(hub)
    if fresh:
        sessions.clear()
    child: list[subprocess.Popen] = []
    stopping = [False]

    def on_sigterm(signum, frame):
        stopping[0] = True
        if child:
            try:
                os.killpg(child[0].pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    old_handler = signal.signal(signal.SIGTERM, on_sigterm)
    log = log_path(hub.root, tid)
    log.parent.mkdir(parents=True, exist_ok=True)

    def update(**changes) -> None:
        for key, value in changes.items():
            setattr(state, key, value)
        save_state(hub.root, state)
        on_change(state)

    def finish(status: str, reason: str) -> RunState:
        update(status=status, agent=None, reason=reason)
        alert(f"{tid}: {reason}")
        return state

    update()
    failures = 0
    checked = {hub.get(tid).meta["awaiting"]}  # preflight checked the first agent; optional ones are checked on reaching them
    stuck: dict[str, str] = {}  # round participants this run can't take, and why
    try:
        with log.open("a") as out:
            out.write(f"\n=== run started {time.strftime('%Y-%m-%d %H:%M:%S')} · up to {max_turns} agent posts ===\n")
            note = lambda line: (out.write(line + "\n"), out.flush())  # noqa: E731
            handoff.build(hub, tid, agents, log=note, stop=lambda: stopping[0])  # briefs of the starting chats
            for _ in range(max_turns * 2 + 4):  # a safety net; the budget and the checks below end the run first
                if stopping[0]:
                    return finish("stopped", "Stopped. The thread is as the agents left it.")
                t = hub.get(tid)
                meta = t.meta
                if meta["status"] != "open":
                    by = meta.get("resolved_by")
                    return finish("done", f"Closed by {display(by)}." if by and by != HUMAN else "The thread was closed.")
                awaiting = meta["awaiting"]
                if awaiting == HUMAN:
                    if int(meta.get("turns", 0)) >= int(meta.get("max_turns", max_turns)):
                        return finish("done", f"Used its {max_turns} turns. It's your turn.")
                    last = t.posts[-1].author if t.posts else "someone"
                    return finish("done", f"{display(last)} handed it to you.")
                if awaiting == NOBODY:
                    return finish("done", "Nothing is pending.")
                status = hub.round_status(t)
                if status:  # a review round: take the next participant this run can, one after the other
                    stuck = round_blockers(status, agents, checked, stuck)
                    runnable = [a for a in status["pending"] if a not in stuck]
                    if not runnable:
                        only_seats = all(seat_of(n) or n in CHAT_ONLY for n in status["pending"])
                        return finish("done" if only_seats else "failed", round_stuck(tid, status, stuck))
                    awaiting = runnable[0]
                    if files and (problem := round_exposed(hub, tid)):
                        return finish("failed", problem)
                if seat_of(awaiting):
                    return finish("done", seat_turn(tid, awaiting))
                if awaiting in CHAT_ONLY:
                    return finish("done", chat_turn(tid, awaiting))
                agent = agents.get(awaiting)
                if agent and getattr(agent, "optional", False) and awaiting not in checked:
                    checked.add(awaiting)
                    if problem := agent.login_problem():  # the turn stays with it; nothing is posted
                        return finish("failed", f"It's {display(awaiting)}'s turn, and it can't take it: {problem}")
                if not agent or not agent.exe:
                    return finish("failed", f"There's no way to run {awaiting} here.")

                before = len(t.posts)
                # The agent's own session from its earlier turns, else a new saved one (None: memory is off).
                session = None
                session_dir = agent.workdir(hub.root.parent, files)
                if agent.remembers and session_turns:
                    saved = sessions.get(awaiting, files, session_dir, session_turns)
                    session = Session(saved["id"], resume=True) if saved else agent.new_session()
                if handoff.stale(hub, tid):  # the human went on in that chat: summarize it again
                    handoff.build(hub, tid, agents, log=note, stop=lambda: stopping[0])
                prompt = PROMPT.format(agent=awaiting, thread=tid, left=max(1, max_turns - state.posts),
                                       files=(FILES_ON if files else FILES_OFF).format(repo=hub.root.parent),
                                       memory=RESUMED if session and session.resume else "",
                                       background=(about := background(hub, tid, files)),
                                       read_briefs=READ_BRIEFS if about and files else "",
                                       round=ROUND_TURN.format(asker=status["asker"], asked=", ".join(status["asked"]),
                                                               question=status["question"]) if status else "")
                mcp_cmd = [mcp_command, "--root", str(hub.root), "serve", "--agent", awaiting, "--thread", tid]
                update(agent=awaiting)
                how = f" · resuming session {session.id}" if session and session.resume else ""
                out.write(f"\n--- {awaiting} · {time.strftime('%H:%M:%S')}{how} ---\n")
                out.flush()
                command = agent.command(prompt, mcp_cmd, hub.root.parent, files, session=session)
                proc = subprocess.Popen(command, cwd=agent.launch_dir(hub.root.parent, files, mcp_cmd),
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, start_new_session=True, env=agent.env())
                child[:] = [proc]
                update(agent_pgid=proc.pid)  # so the agent can still be found if this run dies
                if stopping[0]:  # a stop that arrived while the agent was starting didn't see it yet
                    os.killpg(proc.pid, signal.SIGTERM)
                try:
                    output, _ = proc.communicate(timeout=turn_timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    output, _ = proc.communicate()
                    output += f"\n[llm-hub] {awaiting} took longer than {turn_timeout:.0f}s and was stopped.\n"
                child.clear()
                update(agent_pgid=0)
                if status:
                    # A review's output may repeat the review, and this log is in the project, where the next
                    # reviewer's run can read it: keep it with the round's answers, outside the project.
                    private = round_log(hub, tid)
                    with private.open("a") as held:
                        held.write(f"\n--- {awaiting} · {time.strftime('%H:%M:%S')} ---\n{output or ''}")
                    out.write(f"[llm-hub] {awaiting}'s review turn; its output is kept outside the project until the "
                              f"round ends: {private}\n")
                else:
                    out.write(output or "")
                out.flush()

                after = hub.get(tid)
                # In a round only the answer counts (a work order's report can land under the reviewer's name).
                mine = [] if status else [p for p in after.posts[before:] if p.author == awaiting]
                after_round = hub.round_status(after)
                answered = bool(status) and (not after_round or awaiting in after_round["answered"])
                if mine or answered or after.meta["status"] != "open":
                    failures = 0
                    if session:
                        remember(sessions, agent, files, session, output, session_dir, out)
                    update(posts=state.posts + (len(mine) or int(answered)), agent=None)
                    continue
                if stopping[0]:
                    continue
                if any(err in (output or "") for err in AUTH_ERRORS):
                    return finish("failed", agent.login_problem() or f"{awaiting} couldn't sign in.")
                if session and session.resume:
                    # Memory must never cost a run: drop the session and give the turn again in a fresh one.
                    sessions.retire(awaiting, files)
                    out.write(f"\n[llm-hub] {awaiting} didn't post in its resumed session; trying a fresh session.\n")
                    out.flush()
                    update(agent=None)
                    continue
                failures += 1
                update(agent=None)
                if failures >= 2:
                    return finish("failed", f"{display(awaiting)} didn't post, twice. See the run's log.")
            return finish("done", "Stopped after its safety limit.")
    except Exception as exc:  # record why, so the app doesn't show a run that silently vanished
        finish("failed", f"The run crashed: {type(exc).__name__}: {exc}"[:300])
        raise
    finally:
        signal.signal(signal.SIGTERM, old_handler)
        if child:  # never leave an agent running behind a run that ended (a crash, Ctrl-C)
            kill_group(child[0].pid, grace=1.0)
            state.agent_pgid = 0


def round_exposed(hub: Hub, tid: str) -> str | None:
    """Why a review turn can't be given the project's files: the folder where the round's answers wait is inside the
    project (say, LLM_HUB_HOME is in it, or the project is the home folder), so a reviewer could read the others'."""
    project = Path(os.path.realpath(hub.root.parent))
    rounds = Path(os.path.realpath(hub._round_path(tid).parent.parent))
    if rounds == project or project in rounds.parents:
        return (f"A review round's answers wait in {rounds}, which is inside this project, so a reviewer that can "
                f"read the project could read the others' answers. Run the round without project files (`llm-hub run "
                f"{tid} --no-files` in Terminal), or set LLM_HUB_HOME to a folder outside the project.")
    return None


def round_log(hub: Hub, tid: str) -> Path:
    """Where a run keeps the output of review turns: beside the round's answers, outside the project."""
    hub._round_dir(tid)
    path = hub._round_path(tid).with_suffix(".log")
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    path.chmod(0o600)
    return path


def background(hub: Hub, tid: str, files: bool) -> str:
    """The part of a turn's prompt about the briefs of the human's chats; never fails a turn."""
    try:
        text = handoff.for_prompt(hub.root, tid, files) if handoff.enabled(hub) else ""
    except Exception:  # noqa: BLE001
        return ""
    return f"\n{text}" if text else ""


def remember(sessions: SessionStore, agent: Agent, files: bool, session: Session, output: str, workdir: Path,
             log) -> None:
    """After a turn that posted: keep its session for the agent's next turn, unless it has outgrown the model."""
    if any(err in (output or "") for err in CONTEXT_ERRORS):
        sessions.retire(agent.name, files)
        log.write(f"\n[llm-hub] {agent.name}'s session is getting too long; its next turn starts a fresh one.\n")
        return
    if session_id := agent.session_id(output, session):
        sessions.record(agent.name, files, session_id, workdir)
    else:
        sessions.retire(agent.name, files)


def start_detached(command: str, hub_root: Path, thread: str, max_turns: int, files: bool = True,
                   wait: float = 15.0) -> int:
    """Start `llm-hub run` in the background (used by the app) and wait until it holds the thread's run lock, so a
    second start right after this one is refused. Returns its PID; raises HubError if it ended without starting."""
    args = [command, "--root", str(hub_root), "run", normalize_thread_id(thread), "--max-turns", str(max_turns)]
    if not files:
        args.append("--no-files")
    log = log_path(hub_root, thread)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as fh:
        offset = fh.tell()
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if runner_pid(hub_root, thread) == proc.pid:
            break
        if proc.poll() is not None:
            with log.open("rb") as fh:
                fh.seek(offset)
                lines = [line.strip() for line in fh.read().decode(errors="replace").splitlines() if line.strip()]
            raise HubError(lines[-1].removeprefix("error: ") if lines else "The run didn't start. See its log.")
        time.sleep(0.05)
    return proc.pid
