"""`llm-hub order run`: carry out an approved work order with a coding agent, then check it.

An order runs only when the human approved it. The hub then:

1. makes a new git worktree and branch of the order's repository at its base branch, outside the repository
   (`$LLM_HUB_HOME/worktrees/`);
2. runs the order's agent there, headless and locked down: it may write only inside the worktree, it can't read the
   rest of the home folder, and the only MCP server it gets is the hub's, read-only and scoped to the order's thread.
   The turn and time budgets are enforced, and `llm-hub order stop` ends the run like `llm-hub run --stop`;
3. commits whatever the agent changed (the agent itself has no git access), then runs the order's acceptance check
   in the worktree itself. The agent's own claim of success never counts: only the check's exit code does;
4. on a passed check, pushes the branch and opens a pull request with `gh` (the human merges); on a failed one,
   keeps the branch and opens nothing;
5. posts a run report to the thread and stores it on the order, and asks another model, in a fresh session with
   only the diff and the check and no tools, to review the change: the agent's `reviewer` (claude, gpt or gemini),
   or else the other of claude and gpt. A chosen reviewer that can't review is replaced by that default, and the
   review says so. The writer is never made to apply the review.

Agents are driven through their one-shot CLIs (`claude -p --output-format stream-json`, `codex exec --json`) behind
the small `ExecDriver` interface, so a richer connection (the Claude Agent SDK, `codex app-server`) can replace a
driver later without touching the rest. See docs/work-orders.md for why.

Progress is kept in <hub>/.state/orders/<W-0001>.json (and .log); a lock on <W-0001>.lock is held for the run's life.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import selectors
import shlex
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .orders import AgentDef, WorkOrder, normalize_order_id
from .runner import (AGY_PREFIXES, CLAUDE_PREFIXES, CODEX_PREFIXES, AgyAgent, agent_env, agy_runs_dir,
                     agy_workspace, codex_model_settings, find_agy, find_claude, find_codex, kill_group)
from .store import HUMAN, Hub, HubError, slugify

DEFAULT_TURNS = 40
DEFAULT_MINUTES = 30
CHECK_TIMEOUT = 15 * 60  # seconds the acceptance check may take
REVIEW_TIMEOUT = 10 * 60
OUTPUT_TAIL = 4_000  # characters of the check's output kept in the report
DIFF_LIMIT = 60_000  # characters of diff a reviewer gets
DISPLAY = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini"}
REPORT_LIMIT = 30_000
PROPOSED_NOTES = ("### Proposed memory notes\n\n"
                  "_Reserved: notes the agent proposes for the repository's memory will go here. Not implemented yet._")
# Every git (and gh) command the hub runs ignores hooks and fsmonitor, so nothing the agent wrote in the worktree
# (a tracked hooks folder that core.hooksPath points at, say) runs outside its sandbox. Config from the environment
# wins over the repository's own config.
GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": "/dev/null",
    "GIT_CONFIG_KEY_1": "core.fsmonitor", "GIT_CONFIG_VALUE_1": "false",
}
# Changes to these never get pushed by the hub: a pull request from the same repository runs changed CI definitions
# with the repository's secrets. Patterns as in an order's `files`.
CI_PATHS = (".github/", ".gitlab-ci.yml", ".gitlab/", ".circleci/", "azure-pipelines.yml", ".azure-pipelines/",
            "Jenkinsfile", ".buildkite/", ".travis.yml", "bitbucket-pipelines.yml", ".drone.yml", ".woodpecker/",
            ".woodpecker.yml", "appveyor.yml", ".appveyor.yml", "cloudbuild.yaml", "cloudbuild.yml")
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# Keep the agent's tools from leaving caches in the worktree, where the hub's commit would pick them up.
NO_CACHES = {"PYTHONDONTWRITEBYTECODE": "1"}

PROMPT = """You are carrying out work order {oid} from LLM Hub thread {thread}. You are running unattended: nobody \
reads this session or can answer questions.

## Your instructions ({agent})

{instructions}

## The work order

**{title}**

{goal}

**Done when:** {check_description}
The hub will run this command in your folder after you finish, and only its exit code counts:

```
{check_command}
```

To run that same command yourself, use exactly `{check_run}`. It is a read-only copy; changing it changes nothing.
{files}
## How this run works

- Your working folder is {worktree}, a fresh git worktree on branch {branch}. You can read and change files only \
there. You have no internet access, and git isn't available to you: the hub commits your changes when you finish.
- Read the thread first with the hub's read_thread('{thread}') tool. It is the record of what was decided and why. \
You can't post to it.
- You have about {turns} turns and {minutes} minutes. Leave the folder in a state where the check can pass.
- End with a short summary: what you changed and why, whether you ran the check and what it showed, and anything \
left undone or uncertain. The hub puts it in the run report, marked as your own claim.
"""

REVIEW_PROMPT = """Review a code change made by another coding agent for LLM Hub work order {oid}: "{title}".

The change was meant to achieve:

{goal}

Its acceptance check is `{check_command}` ({check_description}). The hub ran it after the change: {check_result}.

Here is the change as a git diff{truncated}:

```diff
{diff}
```

Review only what this diff shows. List concrete problems, each tied to a file and line, a case that fails, or a \
broken requirement: bugs, missed requirements from the goal, risky or needless changes, changes that weaken the \
check. Say "No problems found." if there are none. Don't restate the diff or praise it. Keep it under 300 words. \
Plain markdown; no tools."""


# ---------- drivers: how to start, watch and read one agent's run ----------

@dataclass
class Outcome:
    """What the agent's run produced, as far as its own output says."""

    turns: int = 0
    cost_usd: float | None = None
    tokens: dict | None = None
    summary: str = ""
    error: str = ""
    hit_turn_limit: bool = False


class ExecDriver:
    """One way of running a coding agent for a work order. A driver builds the command, turns its streamed output
    into readable progress lines, counts steps for the turn budget, and reads the outcome. Drivers for a richer
    connection (an SDK or an app server) implement the same four methods."""

    model = ""
    native_turn_limit = False  # True when the CLI enforces the turn budget itself

    def __init__(self, exe: str | None):
        self.exe = exe

    def writable_outside(self) -> list[Path]:
        """Folders outside the worktree that the agent's commands can write. A project whose git folder is in one of
        them can't run an order: its own git config, which the hub's git honours, would be the agent's to change."""
        return []

    def command(self, prompt: str, worktree: Path, mcp_cmd: list[str], max_turns: int,
                check_script: Path | None = None) -> list[str]:
        raise NotImplementedError

    def env(self) -> dict[str, str]:
        raise NotImplementedError

    def progress(self, event: dict) -> str | None:
        """A one-line, human-readable account of a streamed event, or None to skip it."""
        return None

    def steps(self, event: dict) -> int:
        """How many budget turns this event uses (for CLIs without their own limit)."""
        return 0

    def outcome(self, events: list[dict]) -> Outcome:
        raise NotImplementedError

    def review_command(self) -> list[str]:
        """A command that answers the prompt given on stdin with no tools, no MCP and nothing saved."""
        raise NotImplementedError

    def review_text(self, stdout: str) -> str:
        """The answer in the output of `review_command`."""
        return stdout.strip()

    def review_input(self, prompt: str) -> str:
        """What `review_command` reads on stdin for this prompt."""
        return prompt

    def review_dir(self) -> Path:
        """The folder a review runs in."""
        return no_files_dir()

    def after_review(self, stdout: str) -> None:
        """Clean up after a review (for a CLI that saves its sessions anyway)."""

    def login_problem(self) -> str | None:
        from .runner import ClaudeAgent, CodexAgent

        cls = ClaudeAgent if self.model == "claude" else CodexAgent
        return cls(self.model, self.exe).login_problem()


def claude_settings(worktree: Path, check_script: Path | None = None) -> dict:
    """Claude Code's OS sandbox for shell commands: write only the worktree, read nothing else in the home folder,
    no network, and no way around it. Edit/Write/Read tools are kept to the working folder by acceptEdits mode, which
    an unattended run can't widen (a permission prompt nobody answers is a refusal). `check_script` can be read too."""
    wt = str(worktree)
    readable = [wt, *([str(check_script)] if check_script else [])]
    return {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                        "filesystem": {"denyRead": ["~/"], "allowRead": readable, "allowWrite": [wt]}}}


class ClaudeExec(ExecDriver):
    model = "claude"
    native_turn_limit = True
    TOOLS = ("Read", "Edit", "Write", "Glob", "Grep", "Bash")

    def writable_outside(self):
        return [Path(f"/private/tmp/claude-{os.getuid()}")]  # Claude Code's own temp folder, its sandbox's TMPDIR

    def command(self, prompt, worktree, mcp_cmd, max_turns, check_script=None):
        mcp = {"mcpServers": {"llm-hub": {"command": mcp_cmd[0], "args": mcp_cmd[1:]}}}
        return [self.exe, "-p", prompt, "--output-format", "stream-json", "--verbose",
                "--mcp-config", json.dumps(mcp), "--strict-mcp-config",
                "--tools", ",".join(self.TOOLS), "--allowedTools", "mcp__llm-hub__read_thread",
                "--permission-mode", "acceptEdits", "--setting-sources", "",
                "--settings", json.dumps(claude_settings(worktree, check_script)),
                "--max-turns", str(max_turns), "--no-session-persistence"]

    def env(self):
        return {**agent_env(CLAUDE_PREFIXES), **NO_CACHES, "MCP_CONNECTION_NONBLOCKING": "0"}

    def progress(self, event):
        if event.get("type") == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use":
                    inp = block.get("input") or {}
                    detail = inp.get("command") or inp.get("file_path") or inp.get("pattern") or ""
                    return f"{block.get('name')} {str(detail)[:160]}".strip()
        if event.get("type") == "result":
            return f"finished: {event.get('subtype')}"
        return None

    def outcome(self, events):
        result = next((e for e in reversed(events) if e.get("type") == "result"), None)
        if result is None:
            return Outcome(error="Claude ended without a result.")
        subtype = result.get("subtype") or ""
        return Outcome(turns=int(result.get("num_turns") or 0), cost_usd=result.get("total_cost_usd"),
                       tokens=result.get("usage"), summary=str(result.get("result") or ""),
                       error="" if subtype in ("success", "error_max_turns") else subtype,
                       hit_turn_limit=subtype == "error_max_turns")

    def review_command(self):
        return [self.exe, "-p", "--tools", "", "--mcp-config", json.dumps({"mcpServers": {}}), "--strict-mcp-config",
                "--permission-mode", "dontAsk", "--setting-sources", "", "--no-session-persistence"]


CODEX_PROFILE = "llm_hub_order"


class CodexExec(ExecDriver):
    model = "gpt"

    def writable_outside(self):
        return [Path("/private/tmp"), Path("/private/var/tmp")]  # /tmp and /var/tmp, as Codex's sandbox allows
    STEP_ITEMS = ("command_execution", "file_change", "mcp_tool_call")

    def _base(self, workdir: Path, readable: dict[str, str]) -> list[str]:
        table = "{" + ", ".join(f"{json.dumps(k)}={json.dumps(v)}" for k, v in readable.items()) + "}"
        cmd = [self.exe, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
               "-C", str(workdir),
               "-c", f"permissions.{CODEX_PROFILE}.filesystem={table}",
               "-c", f'default_permissions="{CODEX_PROFILE}"',
               "-c", 'shell_environment_policy.inherit="core"',
               "-c", "shell_environment_policy.set={" + ", ".join(f"{k}={json.dumps(v)}" for k, v in NO_CACHES.items()) + "}",
               "-c", 'approval_policy="never"']
        for key, value in codex_model_settings().items():
            cmd += ["-c", f"{key}={json.dumps(value)}"]
        return cmd

    def command(self, prompt, worktree, mcp_cmd, max_turns, check_script=None):
        # The profile lets the shell read system files (":minimal") and read and write the worktree, nothing else,
        # with no network. --ignore-user-config keeps the user's other MCP servers out (codex app-server can't).
        readable = {":minimal": "read", str(worktree): "write"}
        if check_script:
            readable[str(check_script)] = "read"
        return [*self._base(worktree, readable),
                "-c", f"mcp_servers.llm-hub.command={json.dumps(mcp_cmd[0])}",
                "-c", f"mcp_servers.llm-hub.args={json.dumps(mcp_cmd[1:])}", prompt]

    def env(self):
        return agent_env(CODEX_PREFIXES)

    def progress(self, event):
        item = event.get("item") or {}
        if event.get("type") == "item.started" and item.get("type") == "command_execution":
            return f"shell: {str(item.get('command'))[:160]}"
        if event.get("type") == "item.completed" and item.get("type") == "file_change":
            paths = [c.get("path") for c in item.get("changes") or []]
            return f"edit: {', '.join(map(str, paths))[:160]}"
        if event.get("type") == "item.completed" and item.get("type") == "mcp_tool_call":
            return f"hub: {item.get('tool')}"
        if event.get("type") in ("turn.completed", "turn.failed", "error"):
            return f"finished: {event.get('type')}"
        return None

    def steps(self, event):
        item = event.get("item") or {}
        return 1 if event.get("type") == "item.completed" and item.get("type") in self.STEP_ITEMS else 0

    def outcome(self, events):
        steps = sum(self.steps(e) for e in events)
        messages = [e["item"].get("text", "") for e in events
                    if e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message"]
        usage = next((e.get("usage") for e in reversed(events) if e.get("type") == "turn.completed"), None)
        failed = next((e for e in reversed(events) if e.get("type") in ("turn.failed", "error")), None)
        error = ""
        if failed:
            err = failed.get("error") or failed.get("message") or failed
            error = (err.get("message") if isinstance(err, dict) else str(err))[:500]
        elif usage is None:
            error = "Codex ended without finishing its turn."
        return Outcome(turns=steps, tokens=usage, summary=messages[-1] if messages else "", error=error)

    def review_command(self):
        # No MCP servers, and a sandbox that can read nothing but system files.
        return [*self._base(no_files_dir(), {":minimal": "read"}), "-"]

    def review_text(self, stdout):
        events = []
        for line in stdout.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        return self.outcome(events).summary.strip()


class AgyReview(ExecDriver):
    """Gemini, through Antigravity's `agy`, as a reviewer only: it can't carry out orders yet. A review runs in a
    workspace of its own with no MCP servers and `llm_hub.agy_gate` deciding every tool call with nothing allowed
    (no hub tools, no read roots), so every tool call is denied, whatever the user's own settings allow; it refuses
    to start while those settings grant anything (the settings guard). The diff goes on stdin as one stream-json
    message, so its size meets no command-line limit. agy saves every conversation, so the review's is deleted after.
    The user's model choice applies, or LLM_HUB_GEMINI_MODEL."""

    model = "gemini"

    def command(self, prompt, worktree, mcp_cmd, max_turns, check_script=None):
        raise HubError("Gemini can't carry out work orders yet; it can only review them.")

    def outcome(self, events):
        raise HubError("Gemini can't carry out work orders yet; it can only review them.")

    def env(self):
        return agent_env(AGY_PREFIXES)

    def review_dir(self) -> Path:
        workspace = agy_runs_dir() / "review"
        agy_workspace(workspace, {}, {"server": "", "tools": [], "read_roots": []})
        return workspace

    def review_command(self):
        settings = {**AgyAgent("gemini", None).settings(), "permissions": {
            "allow": [], "deny": ["mcp(*)", "write_file(*)", "command(*)", "read_url(*)", "execute_url(*)"]}}
        cmd = [self.exe, "--no-server", "--input-format", "stream-json", "--output-format", "stream-json",
               "--disable-slash-commands", "--settings", json.dumps(settings)]
        if model := os.environ.get("LLM_HUB_GEMINI_MODEL"):
            cmd += ["--model", model]
        return [*cmd, "-p="]  # an empty prompt here: the prompt comes on stdin

    def review_input(self, prompt):
        return json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"

    @staticmethod
    def _result(stdout: str) -> dict:
        for line in reversed(stdout.splitlines()):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("event") == "result" and isinstance(event.get("result"), dict):
                return event["result"]
        return {}

    def review_text(self, stdout):
        result = self._result(stdout)
        return str(result.get("response") or "").strip() if result.get("status") == "SUCCESS" else ""

    def after_review(self, stdout):
        conversation = str(self._result(stdout).get("conversation_id") or "")
        if re.fullmatch(r"[0-9a-fA-F-]{36}", conversation):
            try:
                subprocess.run([self.exe, "conversations", "clean", "--yes", conversation], capture_output=True,
                               timeout=60, env=self.env(), stdin=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def login_problem(self):
        return AgyAgent("gemini", self.exe).login_problem()


def no_files_dir() -> Path:
    from .runner import no_files_dir as nf

    return nf()


def default_drivers() -> dict[str, ExecDriver]:
    return {"claude": ClaudeExec(find_claude()), "gpt": CodexExec(find_codex()), "gemini": AgyReview(find_agy())}


DEFAULT_REVIEWERS = ("claude", "gpt")  # an agent without a `reviewer` gets the other of these, as before


# ---------- run state ----------

@dataclass
class OrderRun:
    order: str
    status: str = "running"  # running | done | stopped | failed
    phase: str = "starting"  # starting | agent | check | pull request | review | finished
    pid: int = 0
    agent_pgid: int = 0
    model: str = ""
    worktree: str = ""
    branch: str = ""
    turns: int = 0
    reason: str = ""
    started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)


def runs_dir(hub_root: Path) -> Path:
    return Path(hub_root) / ".state" / "orders"


def state_path(hub_root: Path, oid: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_order_id(oid)}.json"


def log_path(hub_root: Path, oid: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_order_id(oid)}.log"


def lock_path(hub_root: Path, oid: str) -> Path:
    return runs_dir(hub_root) / f"{normalize_order_id(oid)}.lock"


def take_lock(hub_root: Path, oid: str) -> int | None:
    path = lock_path(hub_root, oid)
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


def runner_pid(hub_root: Path, oid: str) -> int | None:
    """The PID of the run holding the order's lock (0 if unreadable), or None when no run is alive."""
    try:
        fd = os.open(lock_path(hub_root, oid), os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            text = os.read(fd, 32).decode(errors="replace").strip()
            return int(text) if text.isdigit() else 0
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def save_state(hub_root: Path, state: OrderRun) -> None:
    state.updated = time.time()
    path = state_path(hub_root, state.order)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2))
    os.replace(tmp, path)


def load_state(hub_root: Path, oid: str) -> OrderRun | None:
    """The order's latest run as it is now; a 'running' run whose process is gone reads as stopped."""
    try:
        data = json.loads(state_path(hub_root, oid).read_text())
        state = OrderRun(**{k: v for k, v in data.items() if k in OrderRun.__dataclass_fields__})
    except (OSError, ValueError, TypeError):
        return None
    if state.status == "running":
        pid = runner_pid(hub_root, oid)
        if pid is None:
            if state.agent_pgid > 0:
                kill_group(state.agent_pgid, grace=1.0)  # an agent left behind by a run that died
            state.status, state.agent_pgid = "stopped", 0
            state.reason = "The run ended unexpectedly. See its log."
        else:
            state.pid = pid
    return state


def stop(hub_root: Path, oid: str) -> bool:
    """Ask a running order to stop: it ends the agent, records why, and opens no pull request."""
    state = load_state(hub_root, oid)
    if not state or state.status != "running" or state.pid <= 0:
        return False
    os.kill(state.pid, signal.SIGTERM)
    return True


# ---------- git ----------

def git(*args: str, cwd: Path, check: bool = True, timeout: int = 120) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                         env={**os.environ, **GIT_ENV})
    if check and out.returncode != 0:
        raise HubError(f"git {' '.join(args[:2])} failed: {(out.stderr or out.stdout).strip()[:500]}")
    return out.stdout.strip()


def default_branch(repo: Path) -> str:
    ref = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=repo, check=False)
    if ref.startswith("origin/"):
        return ref.removeprefix("origin/")
    head = git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=repo, check=False)
    if not head:
        raise HubError(f"{repo} has no default branch to start from. Set a base branch on the order.")
    return head


def base_ref(repo: Path, branch: str) -> str:
    """The commit to start from: origin's copy of the branch when there is one (fetched first), else the local one."""
    if git("remote", cwd=repo, check=False).split():
        git("fetch", "--quiet", "origin", branch, cwd=repo, check=False, timeout=300)
        if git("rev-parse", "--verify", "--quiet", f"origin/{branch}", cwd=repo, check=False):
            return f"origin/{branch}"
    if git("rev-parse", "--verify", "--quiet", branch, cwd=repo, check=False):
        return branch
    raise HubError(f"There's no branch {branch!r} in {repo}.")


def worktrees_root() -> Path:
    return Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser() / "worktrees"


def worktree_path(repo: Path, order: WorkOrder) -> Path:
    tag = hashlib.sha1(str(repo).encode()).hexdigest()[:8]
    return worktrees_root() / f"{repo.name}-{tag}" / f"{order.id}-{slugify(order.title)[:40]}"


def branch_name(order: WorkOrder) -> str:
    return f"llm-hub/{order.id.lower()}-{slugify(order.title)[:40]}".rstrip("-")


@dataclass(frozen=True)
class GitPin:
    """The worktree's own git folder, recorded when the hub made the worktree. Every git command the hub runs for the
    order afterwards uses it (GIT_DIR and GIT_WORK_TREE), never git's discovery through the worktree's `.git` file,
    which the agent could rewrite to point at a git folder of its own, whose config would then apply."""

    worktree: Path
    gitdir: Path  # <repository>/.git/worktrees/<name>
    gitfile: str  # the worktree's .git file as git wrote it

    def env(self) -> dict[str, str]:
        return {**GIT_ENV, "GIT_DIR": str(self.gitdir), "GIT_WORK_TREE": str(self.worktree)}


# The hub's diffs are the plain text change: no external diff programs or text conversions from git config.
NO_DRIVERS = ("--no-ext-diff", "--no-textconv")
GIT_FILE_CHANGED = ("The worktree's .git file, its link to the repository, was changed during the run. LLM Hub "
                    "stopped there: it runs no git command on a worktree whose link was changed, so {what}. Don't use "
                    "anything from the worktree without reviewing it first: {path}")
NESTED_REPOSITORY = ("The agent left a git repository inside the worktree ({where}). LLM Hub doesn't commit nested "
                     "repositories, so it stopped before committing anything. Review the worktree before using any of "
                     "it: {path}")


def pin_worktree(repo: Path, worktree: Path) -> GitPin:
    """Record the git folder of a worktree the hub has just made (before any agent ran in it)."""
    gitfile = worktree / ".git"
    text = gitfile.read_text() if gitfile.is_file() and not gitfile.is_symlink() else ""
    target = text.strip().removeprefix("gitdir:").strip() if text.startswith("gitdir:") else ""
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=repo)).resolve()
    gitdir = Path(target).resolve() if target else None
    if gitdir is None or gitdir.parent != common / "worktrees" or not gitdir.is_dir():
        raise HubError(f"The new worktree {worktree} doesn't link to {repo}'s git folder as expected, so the order "
                       "didn't run.")
    return GitPin(worktree=worktree.resolve(), gitdir=gitdir, gitfile=text)


def pin_problem(pin: GitPin, what: str = "nothing more was done") -> str | None:
    """A sentence for the report when the worktree's .git file isn't the one git wrote, else None."""
    gitfile = pin.worktree / ".git"
    try:
        same = gitfile.is_file() and not gitfile.is_symlink() and gitfile.read_text() == pin.gitfile
    except OSError:
        same = False
    if same and pin.gitdir.is_dir():
        return None
    return GIT_FILE_CHANGED.format(what=what, path=pin.worktree)


def nested_repositories(pin: GitPin, limit: int = 5) -> list[str]:
    """Folders inside the worktree (below its top) holding a `.git` of their own that git doesn't ignore: `git add -A`
    would record them as embedded repositories, and git would look inside them, with their own config."""
    found: list[str] = []
    for folder, dirs, files in os.walk(pin.worktree):
        here = Path(folder)
        if here != pin.worktree and (".git" in dirs or ".git" in files):
            found.append(str(here.relative_to(pin.worktree)) + "/")
        if ".git" in dirs:
            dirs.remove(".git")  # never look inside a git folder
    if not found:
        return []
    out = subprocess.run(["git", "check-ignore", "--stdin"], cwd=pin.worktree, input="\n".join(found) + "\n",
                         capture_output=True, text=True, timeout=60, env={**os.environ, **pin.env()})
    ignored = set(out.stdout.splitlines()) if out.returncode in (0, 1) else set()
    return [f for f in found if f not in ignored][:limit]


def pinned_git(pin: GitPin, *args: str, check: bool = True, timeout: int = 120,
               what: str = "nothing more was done") -> str:
    """git for the order's worktree, through the git folder the hub recorded; refused if the .git file changed."""
    if problem := pin_problem(pin, what):
        raise HubError(problem)
    out = subprocess.run(["git", *args], cwd=pin.worktree, capture_output=True, text=True, timeout=timeout,
                         env={**os.environ, **pin.env()})
    if check and out.returncode != 0:
        raise HubError(f"git {' '.join(args[:2])} failed: {(out.stderr or out.stdout).strip()[:500]}")
    return out.stdout.strip()


def exposed_git_folder(repo: Path, driver: ExecDriver) -> str | None:
    """Why an order can't run for this project with this agent, when the project's git folder is somewhere the
    agent's commands can write; else None."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=repo, check=False)
    if not common:
        return None  # not a git repository: the worktree step says so
    gitdir = Path(common).resolve()
    for place in driver.writable_outside():
        place = place.resolve()
        if gitdir == place or gitdir.is_relative_to(place):
            return (f"Orders can't run for a project kept in a temporary folder ({repo} is in {place}), because the "
                    "agent's commands can change files there, including the project's git settings. Move the "
                    "project, for example under your home folder, and try again. The order is still approved.")
    return None


def make_worktree(repo: Path, order: WorkOrder) -> tuple[Path, str, str, str, GitPin]:
    """A new worktree and branch for the order. Returns (path, branch, base branch, base commit, its git pin)."""
    if not git("rev-parse", "--is-inside-work-tree", cwd=repo, check=False) == "true":
        raise HubError(f"{repo} isn't a git repository.")
    base = order.base_branch or default_branch(repo)
    ref = base_ref(repo, base)
    branch = branch_name(order)
    if git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=repo, check=False):
        raise HubError(f"The branch {branch} already exists in {repo}. Delete it or rename the order.")
    path = worktree_path(repo, order)
    if path.exists():
        raise HubError(f"{path} already exists. Remove it (git worktree remove) and run the order again.")
    path.parent.mkdir(parents=True, exist_ok=True)
    git("worktree", "add", "--quiet", "--no-track", "-b", branch, str(path), ref, cwd=repo)
    pin = pin_worktree(repo, path)
    return pin.worktree, branch, base, pinned_git(pin, "rev-parse", "HEAD"), pin


def write_check_script(worktree: Path, command: str) -> Path:
    """The approved check as a script beside the worktree, where the agent can read it but not write it. Claude Code
    refuses shell it can't analyse (`test "$(...)"`) when nobody is there to allow it, so the agent couldn't try the
    check as written. Only the agent uses this copy: the hub runs the command from the approved order."""
    path = worktree.with_name(worktree.name + ".check.sh")
    path.unlink(missing_ok=True)
    path.write_text(f"#!/bin/sh\n{command}\n")
    path.chmod(0o444)
    return path


def commit_changes(pin: GitPin, order: WorkOrder, model: str) -> bool:
    """Commit everything the agent left in the worktree. Returns whether there was anything to commit. Refused when
    the worktree's .git file changed or the agent left a git repository inside it."""
    what = "nothing the agent did was committed"
    if problem := pin_problem(pin, what):
        raise HubError(problem)
    if nested := nested_repositories(pin):
        raise HubError(NESTED_REPOSITORY.format(where=", ".join(nested), path=pin.worktree))
    pinned_git(pin, "add", "-A", what=what)
    if not pinned_git(pin, "status", "--porcelain", what=what):
        return False
    pinned_git(pin, "commit", "--quiet", "--no-verify", "-m", f"{order.title}\n\nLLM Hub work order {order.id} from "
               f"thread {order.thread}, carried out by the {order.agent} agent ({model}).", what=what)
    return True


def out_of_scope(changed: list[str], patterns: list[str]) -> list[str]:
    if not patterns:
        return []
    from fnmatch import fnmatch

    def inside(path: str) -> bool:
        return any(fnmatch(path, p) or path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/")
                   for p in patterns)

    return [p for p in changed if not inside(p)]


# ---------- the run ----------

@dataclass
class Result:
    """Everything the report says."""

    status: str  # passed | failed
    reason: str
    stopped_by: str  # finished | turn budget | time budget | stopped | agent error | no changes | setup
    outcome: Outcome = field(default_factory=Outcome)
    diffstat: str = ""
    changed: list[str] = field(default_factory=list)
    check_exit: int | None = None
    check_output: str = ""
    pr_url: str | None = None
    pr_note: str = ""


def check_read_paths(hub: Hub) -> list[str]:
    """Extra folders the check may read in your home folder (toolchains, caches): `check_read_paths` in hub.yaml."""
    paths = hub.config.get("check_read_paths") or []
    if not isinstance(paths, list):
        raise HubError("check_read_paths in hub.yaml must be a list of folders.")
    return [str(Path(os.path.expanduser(str(p))).resolve()) for p in paths]


def _sb(path: str) -> str:
    return json.dumps(path)  # a Seatbelt string literal: double quotes, backslash escapes


def check_profile(worktree: Path, tmp: Path, home: Path, extra_read: list[str]) -> str:
    """A macOS Seatbelt profile for the acceptance check: no network, writes only to the worktree and a temp folder,
    nothing in the home folder readable except the worktree and `extra_read`."""
    wt, tmp, home = str(worktree.resolve()), str(tmp.resolve()), str(home.resolve())
    readable = [wt, *extra_read]
    ancestors = sorted({str(a) for r in readable for a in Path(r).parents if str(a).startswith(home)})
    return "\n".join([
        "(version 1)",
        "(allow default)",
        "(deny network*)",
        "(deny file-write*)",
        f"(allow file-write* (subpath {_sb(wt)}) (subpath {_sb(tmp)}) (literal \"/dev/null\") (literal \"/dev/zero\")"
        " (literal \"/dev/dtracehelper\") (regex #\"^/dev/tty\") (regex #\"^/dev/fd/\"))",
        f"(deny file-read* (subpath {_sb(home)}))",
        "(allow file-read* " + " ".join(f"(subpath {_sb(r)})" for r in readable) + ")",
        *(["(allow file-read-metadata " + " ".join(f"(literal {_sb(a)})" for a in ancestors) + ")"] if ancestors else []),
        "",
    ])


def run_check(command: str, worktree: Path, *, extra_read: list[str] | None = None, timeout: int = CHECK_TIMEOUT,
              child: list | None = None) -> tuple[int, str]:
    """The acceptance check, run by the hub in the worktree inside a sandbox, because what it executes (tests,
    scripts) was just written by the agent. The human approved the command with the order."""
    import tempfile

    if not Path(SANDBOX_EXEC).exists():
        raise HubError("There's no sandbox for the acceptance check on this system (it needs macOS sandbox-exec), "
                       "so LLM Hub didn't run it. Review the branch and run the check yourself.")
    tmp = Path(tempfile.mkdtemp(prefix="llm-hub-check-"))
    try:
        profile = tmp / "check.sb"
        work_tmp = tmp / "tmp"
        work_tmp.mkdir()
        profile.write_text(check_profile(worktree, work_tmp, Path.home(), extra_read or []))
        env = {**agent_env(), **GIT_ENV, **NO_CACHES, "TMPDIR": str(work_tmp), "XDG_CACHE_HOME": str(work_tmp),
               "GIT_CONFIG_GLOBAL": "/dev/null"}
        out_file = tmp / "output"
        with out_file.open("w") as out:
            proc = subprocess.Popen([SANDBOX_EXEC, "-f", str(profile), "/bin/sh", "-c", command], cwd=worktree,
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                                    start_new_session=True)
            if child is not None:
                child[:] = [proc]  # Stop kills its process group
            try:
                code = proc.wait(timeout=timeout)
                note = ""
            except subprocess.TimeoutExpired:
                kill_group(proc.pid)
                proc.wait()
                code, note = 124, f"\n[llm-hub] The check took longer than {timeout // 60} minutes and was stopped."
            finally:
                kill_group(proc.pid, grace=1.0)  # anything it left running in the background
                if child is not None:
                    child[:] = []
        return code, out_file.read_text(errors="replace") + note
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def push_blockers(changed: list[str], files: list[str]) -> list[str]:
    """Why the hub won't push this change itself: it touches CI definitions, or files outside the order's scope."""
    reasons = []
    if ci := [p for p in changed if any(p == c or p.startswith(c) for c in CI_PATHS)]:
        reasons.append("it changes CI configuration (" + ", ".join(f"`{p}`" for p in ci[:5]) + ")")
    if strays := out_of_scope(changed, files):
        reasons.append("it changes files outside the order's scope (" + ", ".join(f"`{p}`" for p in strays[:5]) + ")")
    return reasons


def find_gh() -> str | None:
    """GitHub's command-line tool, which opens the pull request."""
    return shutil.which("gh")


def gh_problem() -> str | None:
    """Why a pull request can't be opened from this Mac, or None. Reads the saved sign-in, without the network."""
    exe = find_gh()
    if not exe:
        return "GitHub's command-line tool, gh, isn't installed. Install it (brew install gh), then run: gh auth login"
    try:
        # Prints the token: only the exit code is looked at.
        signed_in = subprocess.run([exe, "auth", "token"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        signed_in = False
    return None if signed_in else "GitHub's command-line tool, gh, isn't signed in. Run: gh auth login"


def open_pull_request(pin: GitPin, order: WorkOrder, branch: str, base: str, report: str) -> str:
    """Push the branch and open a pull request; returns its URL. gh finds the repository through git, so it gets the
    same pinned git folder."""
    pinned_git(pin, "push", "--quiet", "--no-verify", "-u", "origin", f"{branch}:{branch}", timeout=300,
               what="nothing was pushed")
    body = (f"Work order **{order.id}** from LLM Hub thread **{order.thread}**"
            + (f" (proposed in {order.proposed_in})" if order.proposed_in else "") + ".\n\n"
            f"## Goal\n\n{order.goal}\n\n## Acceptance check\n\n{order.check.description}\n\n"
            f"```\n{order.check.command}\n```\n\nThe hub ran it after the agent finished, and it passed.\n\n"
            f"<details><summary>Run report</summary>\n\n{report}\n\n</details>\n")
    out = subprocess.run([find_gh() or "gh", "pr", "create", "--base", base, "--head", branch, "--title", order.title,
                          "--body", body], cwd=pin.worktree, capture_output=True, text=True, timeout=120,
                         env={**os.environ, **pin.env()})
    if out.returncode != 0:
        raise HubError(f"gh pr create failed: {(out.stderr or out.stdout).strip()[:500]}")
    urls = re.findall(r"https://\S+/pull/\d+", out.stdout)
    return urls[-1] if urls else out.stdout.strip()


def format_report(order: WorkOrder, spec: AgentDef, model: str, result: Result, branch: str, base: str,
                  worktree: Path | None) -> str:
    verdict = {"passed": "✅ The acceptance check passed.", "failed": "❌ Not done."}[result.status]
    o = result.outcome
    usage = f"{o.turns} turns" if o.turns else ""
    if o.cost_usd is not None:
        usage += f", ${o.cost_usd:.2f}"
    elif o.tokens:
        total = sum(v for k, v in o.tokens.items() if k in ("input_tokens", "output_tokens") and isinstance(v, int))
        usage += f", {total:,} tokens" if total else ""
    lines = [f"**Run report for {order.id} · {order.title}** (written by LLM Hub, not by the agent)", "",
             f"- **Result:** {verdict} {result.reason}".rstrip(),
             f"- **Why it stopped:** {result.stopped_by}",
             f"- **Agent:** {spec.name} ({model})" + (f" · {usage.strip(', ')}" if usage.strip(", ") else ""),
             f"- **Branch:** `{branch}` from `{base}`" if branch else "- **Branch:** none"]
    if worktree:
        lines.append(f"- **Worktree:** `{worktree}`")
    if result.pr_url:
        lines.append(f"- **Pull request:** {result.pr_url}")
    elif result.pr_note:
        lines.append(f"- **Pull request:** {result.pr_note}")
    lines += ["", "### What changed", "", f"```\n{result.diffstat}\n```" if result.diffstat else "_Nothing._"]
    if strays := out_of_scope(result.changed, order.files):
        lines += ["", "Changed outside the order's files in scope: " + ", ".join(f"`{p}`" for p in strays)]
    lines += ["", "### Acceptance check", ""]
    if result.check_exit is None:
        lines.append("_Not run._")
    else:
        tail = result.check_output[-OUTPUT_TAIL:].strip()
        lines += [f"`{order.check.command}` exited with {result.check_exit}.", "",
                  f"```\n{tail}\n```" if tail else "_No output._"]
    if o.summary.strip():
        quoted = "\n".join(f"> {line}" for line in o.summary.strip()[:6_000].splitlines())
        lines += ["", "### The agent's own summary (its claim, not checked)", "", quoted]
    if o.error:
        lines += ["", f"Agent error: {o.error}"]
    lines += ["", PROPOSED_NOTES]
    text = "\n".join(lines)
    return text if len(text) <= REPORT_LIMIT else text[:REPORT_LIMIT] + "\n\n_(report cut to fit)_"


def post_to_thread(hub: Hub, thread_id: str, author: str, body: str, post_type: str = "note"):
    """Post a hub-written message on the order's thread, handing the turn to the human. The hub writes it, so it
    isn't held to the agents' turn rules and doesn't spend the thread's turn budget; the post says it was written
    by LLM Hub. During a review round it keeps the turn with the round instead: the report is posted for everyone
    (it holds nothing of the hidden answers), the round goes on, and the turn goes back to its asker as usual."""
    with hub._lock():
        thread = hub._load(thread_id)
        if thread.round:
            post, _ = hub._append_post(thread, author, body, thread.meta["awaiting"], post_type, None,
                                       count_turn=False, keep_round=True)
        else:
            post, _ = hub._append_post(thread, author, body, HUMAN, post_type, None, count_turn=False)
    return post


def review(driver: ExecDriver, order: WorkOrder, diff: str, result: Result, log) -> str | None:
    """The other model's review of the change, in a fresh session with only the diff and the check."""
    truncated = len(diff) > DIFF_LIMIT
    prompt = REVIEW_PROMPT.format(
        oid=order.id, title=order.title, goal=order.goal, check_command=order.check.command,
        check_description=order.check.description,
        check_result="it passed" if result.check_exit == 0 else f"it failed (exit {result.check_exit})",
        truncated=" (cut to fit)" if truncated else "", diff=diff[:DIFF_LIMIT])
    try:
        proc = subprocess.run(driver.review_command(), input=driver.review_input(prompt), capture_output=True,
                              text=True, timeout=REVIEW_TIMEOUT, env=driver.env(), cwd=driver.review_dir(),
                              start_new_session=True)
    except (OSError, subprocess.TimeoutExpired, HubError) as exc:
        log(f"review failed: {exc}")
        return None
    try:
        if proc.returncode != 0:
            log(f"review failed: {(proc.stderr or proc.stdout).strip()[-300:]}")
            return None
        return driver.review_text(proc.stdout) or None
    finally:
        driver.after_review(proc.stdout)


def reviewers(spec: AgentDef, drivers: dict[str, ExecDriver]) -> tuple[str | None, list[str]]:
    """(the reviewer the agent chose, or None) and the models to try in order: the chosen one, then the default
    (the other of claude and gpt)."""
    default = next((m for m in DEFAULT_REVIEWERS if m != spec.model), None)
    chosen = spec.reviewer if spec.reviewer and spec.reviewer != spec.model else None
    order = [m for m in (chosen, default) if m and m in drivers]
    return chosen, list(dict.fromkeys(order))


def review_change(drivers: dict[str, ExecDriver], spec: AgentDef, order: WorkOrder, diff: str, result: Result,
                  log) -> tuple[str | None, str | None, str]:
    """Ask for the review; returns (reviewer, review text, why the chosen reviewer didn't). A chosen reviewer that
    isn't installed, can't sign in or run, or gives no review is replaced by the default one."""
    chosen, candidates = reviewers(spec, drivers)
    skipped = ""
    for name in candidates:
        driver = drivers[name]
        problem = "it isn't installed" if not driver.exe else None
        if problem is None and name == chosen and name not in DEFAULT_REVIEWERS:
            problem = driver.login_problem()  # Gemini's guard and sign-in; the default reviewers fail at the call
        if problem is None:
            log(f"review by {name}")
            if text := review(driver, order, diff, result, log):
                return name, text, skipped
            problem = "its review failed (see the run's log)"
        log(f"no review by {name}: {problem}")
        if name == chosen:
            skipped = problem
    return None, None, skipped


def preflight(hub_root: Path, order_id: str, drivers: dict[str, ExecDriver] | None = None, *, open_pr: bool = True):
    """Everything that must hold before an order runs; raises HubError with what to do. Returns
    (hub, order, agent, driver, drivers). With `open_pr`, that includes being able to open the pull request, so a
    missing tool shows up before the agent does the work."""
    hub = Hub(hub_root)
    order = hub.order(order_id)
    if order.status != "approved":
        raise HubError(f"{order.id} is {order.status}; only an approved work order can run.")
    order, spec = hub.verify_approved_agent(order.id)  # the order and agent still exactly what the human approved
    drivers = drivers or default_drivers()
    driver = drivers.get(spec.model)
    if driver is None or not driver.exe:
        raise HubError(f"The {spec.model} CLI isn't installed, so the {spec.name} agent can't run.")
    if problem := driver.login_problem():
        raise HubError(problem)
    if not order.repository or not Path(order.repository).is_dir():
        raise HubError(f"{order.id} has no repository folder to work in ({order.repository}).")
    if problem := exposed_git_folder(Path(order.repository), driver):
        raise HubError(problem)
    if open_pr and (problem := gh_problem()):
        raise HubError(f"{order.id} can't open its pull request. {problem}. To run it without a pull request: "
                       f"llm-hub order run {order.id} --no-pr")
    if runner_pid(hub.root, order.id) is not None:
        raise HubError(f"{order.id} is already running.")
    return hub, order, spec, driver, drivers


def run_order(
    hub_root: Path,
    order_id: str,
    *,
    mcp_command: str,
    drivers: dict[str, ExecDriver] | None = None,
    open_pr: bool = True,
    reviewer: bool = True,
    on_change: Callable[[OrderRun], None] | None = None,
) -> OrderRun:
    """Run an approved work order to the end. Refuses any other status, or an order changed since approval."""
    hub, order, spec, driver, drivers = preflight(hub_root, order_id, drivers, open_pr=open_pr)
    lock = take_lock(hub.root, order.id)
    if lock is None:
        raise HubError(f"{order.id} is already running.")
    try:
        # Again, now that no other run can start: this order and this agent are what runs.
        order, spec = hub.verify_approved_agent(order.id)
        if order.status != "approved":
            raise HubError(f"{order.id} is {order.status}; only an approved work order can run.")
        return _run(hub, order, spec, driver, drivers, mcp_command, open_pr, reviewer, on_change)
    finally:
        os.close(lock)


class _Stopped(Exception):
    """Stop arrived while the check ran."""


def _run(hub, order, spec, driver, drivers, mcp_command, open_pr, reviewer, on_change) -> OrderRun:
    # `order` stays the approved order as verified before the lock was taken: the goal, files and check command
    # used here are never re-read from the file, which could have changed while the agent ran.
    oid = order.id
    state = OrderRun(order=oid, pid=os.getpid(), model=spec.model)
    stopping = [False]
    child: list[subprocess.Popen] = []

    def update(**changes) -> None:
        for key, value in changes.items():
            setattr(state, key, value)
        save_state(hub.root, state)
        if on_change:
            on_change(state)

    def on_term(signum, frame):  # noqa: ARG001
        stopping[0] = True
        for proc in child:
            kill_group(proc.pid)

    previous = signal.signal(signal.SIGTERM, on_term)
    logf = log_path(hub.root, oid).open("a")

    def log(text: str) -> None:
        logf.write(f"{time.strftime('%H:%M:%S')} {text}\n")
        logf.flush()

    repo = Path(order.repository)
    turns = order.budget.turns or spec.max_turns or DEFAULT_TURNS
    minutes = order.budget.minutes or spec.max_minutes or DEFAULT_MINUTES
    worktree: Path | None = None
    pin: GitPin | None = None
    branch = base = base_commit = ""
    result: Result
    try:
        update()
        log(f"--- {oid} · {order.title} · agent {spec.name} ({spec.model}) · {turns} turns, {minutes} minutes ---")
        worktree, branch, base, base_commit, pin = make_worktree(repo, order)
        log(f"worktree {worktree} on {branch} from {base} ({base_commit[:10]})")
        hub.update_order(oid, status="running", extra={"run": {
            "branch": branch, "base": base, "base_commit": base_commit, "worktree": str(worktree),
            "gitdir": str(pin.gitdir),
            "model": spec.model, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}})
        update(phase="agent", worktree=str(worktree), branch=branch)

        check_script = write_check_script(worktree, order.check.command)
        prompt = PROMPT.format(
            oid=oid, thread=order.thread, agent=spec.name, instructions=spec.instructions, title=order.title,
            goal=order.goal, check_description=order.check.description, check_command=order.check.command,
            check_run=f"sh {shlex.quote(str(check_script))}",
            files=("\n**Files in scope:** " + ", ".join(f"`{f}`" for f in order.files) + "\n") if order.files else "",
            worktree=worktree, branch=branch, turns=turns, minutes=minutes)
        mcp_cmd = [mcp_command, "--root", str(hub.root), "serve", "--agent", spec.model, "--thread", order.thread,
                   "--read-only"]
        try:
            events, stopped_by = _run_agent(driver, prompt, worktree, mcp_cmd, turns, minutes * 60, stopping, child,
                                            log, lambda n: update(turns=n, agent_pgid=state.agent_pgid), check_script)
        finally:
            check_script.unlink(missing_ok=True)
        update(agent_pgid=0)
        outcome = driver.outcome(events)
        if not driver.native_turn_limit:
            outcome.turns = min(outcome.turns, turns) if stopped_by == "turn budget" else outcome.turns
        if outcome.hit_turn_limit:
            stopped_by = "turn budget"
        if stopped_by == "finished" and outcome.error:
            stopped_by = "agent error"
        update(turns=outcome.turns)

        changed = commit_changes(pin, order, spec.model)
        diffstat = pinned_git(pin, "diff", *NO_DRIVERS, "--stat", base_commit, "HEAD") if changed else ""
        names = pinned_git(pin, "diff", *NO_DRIVERS, "--name-only", base_commit, "HEAD").splitlines() if changed else []
        result = Result(status="failed", reason="", stopped_by=stopped_by, outcome=outcome, diffstat=diffstat,
                        changed=names)
        if stopped_by == "stopped":
            result.reason = "You stopped the run, so the check didn't run."
        elif not changed:
            result.stopped_by = stopped_by if stopped_by != "finished" else "no changes"
            result.reason = "The agent made no changes."
        else:
            update(phase="check")
            log(f"check: {order.check.command}")
            code, output = run_check(order.check.command, worktree, extra_read=check_read_paths(hub), child=child)
            if stopping[0]:
                raise _Stopped
            result.check_exit, result.check_output = code, output
            log(f"check exited {code}")
            result.status = "passed" if code == 0 else "failed"
            result.reason = "" if code == 0 else f"The acceptance check failed (exit {code})."
    except _Stopped:
        log("stopped during the check")
        result.status, result.stopped_by = "failed", "stopped"
        result.check_exit, result.reason = None, "You stopped the run during the check, so the check didn't finish."
    except Exception as exc:  # noqa: BLE001 - always record the end of a run
        log(f"error: {exc if isinstance(exc, HubError) else repr(exc)}")
        reason = str(exc) if isinstance(exc, HubError) else f"The run failed: {exc}"
        if hub.order(oid).status == "approved":
            # Nothing ran (the worktree couldn't be made): the order stays approved, so it can run once it's fixed.
            signal.signal(signal.SIGTERM, previous)
            update(status="failed", phase="finished", reason=f"Didn't start: {reason} The order is still approved.")
            log(f"--- didn't start: {reason} ---")
            logf.close()
            return state
        result = Result(status="failed", reason=reason, stopped_by="setup")
    finally:
        signal.signal(signal.SIGTERM, previous)
    if result.status == "passed" and pin and (problem := pin_problem(pin, "nothing was pushed")):
        log("the worktree's .git file changed after the commit")  # by the check: it runs in the worktree
        result.status, result.reason = "failed", problem

    # Record the result, then the pull request, then the report (which links the pull request).
    hub.update_order(oid, status=result.status)
    report = format_report(order, spec, spec.model, result, branch, base, worktree)
    if result.status == "passed":
        if not open_pr:
            result.pr_note = "not opened (run with --no-pr)."
        elif stopping[0]:
            result.pr_note = "not opened (the run was stopped)."
        elif blockers := push_blockers(result.changed, order.files):
            result.pr_note = ("not pushed, because " + " and ".join(blockers) + ". Review the branch and push it "
                              "yourself if it's right.")
            log(f"pull request: not pushed: {'; '.join(blockers)}")
        else:
            update(phase="pull request")
            try:
                result.pr_url = open_pull_request(pin, order, branch, base, report)
                log(f"pull request: {result.pr_url}")
            except (HubError, OSError, subprocess.TimeoutExpired) as exc:
                result.pr_note = f"couldn't be opened: {exc}"
                log(f"pull request failed: {exc}")
    elif branch:
        result.pr_note = "not opened, because the check didn't pass. The branch is kept."
    report = format_report(order, spec, spec.model, result, branch, base, worktree)
    hub.update_order(oid, report=report, pr_url=result.pr_url,
                             status="pr_opened" if result.pr_url else None)
    try:
        post_to_thread(hub, order.thread, spec.model, report)
    except (HubError, OSError) as exc:
        log(f"couldn't post the report to {order.thread}: {exc}")

    if reviewer and result.changed and not stopping[0] and reviewers(spec, drivers)[1]:
        update(phase="review")
        try:
            diff = pinned_git(pin, "diff", *NO_DRIVERS, base_commit, "HEAD", what="it wasn't reviewed") if pin else ""
        except HubError as exc:
            log(f"no review: {exc}")
            diff = ""
        by, text, skipped = review_change(drivers, spec, order, diff, result, log) if diff else (None, None, "")
        chosen = spec.reviewer
        instead = (f" {DISPLAY.get(chosen, chosen)} was chosen to review this agent's changes but couldn't ({skipped}), "
                   f"so {DISPLAY.get(by, by)} reviewed it instead." if skipped and by else "")
        if text:
            body = (f"**Review of {order.id} · {order.title}** by {by}, in a fresh session given only the "
                    f"diff and the acceptance check, with no tools. The writer isn't bound to apply it.{instead}"
                    f"\n\n{text}")
            try:
                post = post_to_thread(hub, order.thread, by, body, "critique")
                hub.update_order(oid, extra={"review": {"by": by, "post": post.id}})
            except (HubError, OSError) as exc:
                log(f"couldn't post the review: {exc}")
        elif skipped:
            note = (f"**No review of {order.id} · {order.title}** (written by LLM Hub). {DISPLAY.get(chosen, chosen)} "
                    f"was chosen to review this agent's changes but couldn't ({skipped}), and no other reviewer was "
                    "available. Review the branch yourself.")
            try:
                post_to_thread(hub, order.thread, spec.model, note)
            except (HubError, OSError) as exc:
                log(f"couldn't post the note: {exc}")

    final = {"passed": "done", "failed": "failed"}[result.status] if not stopping[0] else "stopped"
    update(status=final, phase="finished", agent_pgid=0,
           reason=(result.pr_url or result.reason or "The acceptance check passed.") if final != "stopped"
           else "Stopped. The branch and worktree are kept.")
    log(f"--- {final}: {state.reason} ---")
    logf.close()
    return state


def _run_agent(driver: ExecDriver, prompt: str, worktree: Path, mcp_cmd: list[str], turns: int, seconds: int,
               stopping: list[bool], child: list, log, on_turns, check_script: Path | None = None) -> tuple[list[dict], str]:
    """Run the agent until it ends, uses its budget or is stopped. Returns its events and why it ended."""
    events: list[dict] = []
    proc = subprocess.Popen(driver.command(prompt, worktree, mcp_cmd, turns, check_script), cwd=worktree,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True, env=driver.env())
    child[:] = [proc]
    on_turns(0)
    deadline = time.monotonic() + seconds
    steps, why = 0, "finished"
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    while True:
        if stopping[0]:
            why = "stopped"
            break
        if time.monotonic() > deadline:
            why = "time budget"
            break
        if not sel.select(timeout=0.5):
            if proc.poll() is not None:
                break
            continue
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        try:
            event = json.loads(line)
        except ValueError:
            if line.strip():
                log(f"  {line.strip()[:300]}")
            continue
        events.append(event)
        if text := driver.progress(event):
            log(f"  {text}")
        if not driver.native_turn_limit:
            steps += driver.steps(event)
            on_turns(steps)
            if steps >= turns:
                why = "turn budget"
                break
    sel.close()
    if proc.poll() is None:
        kill_group(proc.pid)
    proc.wait()
    if why == "stopped" or stopping[0]:
        why = "stopped"
    log(f"agent ended: {why}")
    return events, why


def start_detached(command: str, hub_root: Path, oid: str, *, open_pr: bool = True, wait: float = 15.0) -> int:
    """Start `llm-hub order run` in the background (used by the app) and wait until it holds the order's lock."""
    oid = normalize_order_id(oid)
    args = [command, "--root", str(hub_root), "order", "run", oid]
    if not open_pr:
        args.append("--no-pr")
    log = log_path(hub_root, oid)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as fh:
        offset = fh.tell()
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if runner_pid(hub_root, oid) == proc.pid:
            break
        if proc.poll() is not None:
            with log.open("rb") as fh:
                fh.seek(offset)
                lines = [line.strip() for line in fh.read().decode(errors="replace").splitlines() if line.strip()]
            raise HubError(lines[-1].removeprefix("error: ") if lines else "The run didn't start. See its log.")
        time.sleep(0.05)
    return proc.pid
