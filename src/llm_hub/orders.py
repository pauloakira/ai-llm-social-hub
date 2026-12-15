"""Agent files and work orders.

An *agent file* is a markdown file with a YAML header that says which model runs the agent, where it works by
default and with what budget; the body is its instructions. Agents are looked up by name, first in the project's
`<hub>/agents/`, then in the user's `~/.llm-hub/agents/` (`$LLM_HUB_HOME/agents/`), then among the built-in ones
shipped with LLM Hub (`llm_hub/agents/`). A project or user file with a built-in agent's name replaces it.

A *work order* is one implementation or fix that a thread identified, to be done by a coding agent. Models can only
propose one; the human approves or declines it before anything runs. Each order is one file,
`<hub>/orders/W-0001-<title>.md`, written only by the hub. Its YAML header is the record; the markdown body below it
is regenerated from the header on every save, for people reading the file, and is never parsed. Like a thread, every
change bumps `revision`, and writers may pass the revision they read (compare-and-swap).

Status flow:

    proposed ─► approved ─► running ─► passed ─► pr_opened
        │           │          └─────► failed
        └───────────┴─► declined

Keys this module doesn't know are kept as they are, so later versions can add fields without breaking older readers.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field, fields
from importlib.resources import files as package_files
from pathlib import Path

import yaml

from .store import HubError, normalize_thread_id, slugify

# ---------- agent files ----------

MODELS = ("claude", "gpt")  # which CLI runs an agent: Claude Code (`claude -p`) or Codex (`codex exec`)
DEFAULT_AGENT = "default"
AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
MAX_BUDGET_TURNS = 200
MAX_BUDGET_MINUTES = 600
INSTRUCTIONS_LIMIT = 20_000
AGENT_KEYS = {"name", "description", "model", "repository", "base_branch", "max_turns", "max_minutes"}


@dataclass
class AgentDef:
    """One agent file. `repository` is an absolute path, or None to choose one at each dispatch."""

    name: str
    description: str
    model: str
    instructions: str
    repository: str | None = None
    base_branch: str | None = None
    max_turns: int | None = None
    max_minutes: int | None = None
    path: Path | None = None
    source: str = "built-in"  # project | user | built-in


def user_agents_dir() -> Path:
    return Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser() / "agents"


def builtin_agents_dir() -> Path:
    return Path(str(package_files("llm_hub").joinpath("agents")))


def project_agents_dir(hub_root: Path) -> Path:
    return Path(hub_root) / "agents"


def _split_front(text: str, path: Path | None) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        raise HubError(f"{path}: an agent file starts with a header between two '---' lines.")
    parts = text.split("---\n", 2)
    if len(parts) < 3:
        raise HubError(f"{path}: the header has no closing '---' line.")
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as exc:
        raise HubError(f"{path}: the header isn't valid YAML ({exc}).") from None
    if not isinstance(meta, dict):
        raise HubError(f"{path}: the header must be 'key: value' lines.")
    return meta, parts[2]


def _budget(value, key: str, limit: int, where: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= limit:
        raise HubError(f"{where}: {key} must be a whole number from 1 to {limit}.")
    return value


def resolve_repository(value: str | None, base: Path) -> str | None:
    """An absolute path for `value` (`~` expanded; relative paths are taken from `base`)."""
    if value is None or not str(value).strip():
        return None
    path = Path(str(value).strip()).expanduser()
    return str((path if path.is_absolute() else Path(base) / path).resolve())


def parse_agent(text: str, path: Path | None = None, source: str = "built-in", base: Path | None = None) -> AgentDef:
    """Parse and check one agent file. `base` is the folder a relative `repository` is taken from."""
    where = str(path) if path else "agent file"
    meta, body = _split_front(text, path)
    unknown = sorted(set(meta) - AGENT_KEYS)
    if unknown:
        raise HubError(f"{where}: unknown header key(s) {', '.join(unknown)}. Known: {', '.join(sorted(AGENT_KEYS))}.")
    name = str(meta.get("name") or "").strip()
    if not AGENT_NAME.fullmatch(name):
        raise HubError(f"{where}: name must be lowercase letters, digits and dashes, such as 'backend-fixer'.")
    if path is not None and path.stem != name:
        raise HubError(f"{where}: the file must be named {name}.md, after the agent.")
    description = str(meta.get("description") or "").strip()
    if not description:
        raise HubError(f"{where}: add a one-line description, so people know when to pick this agent.")
    model = str(meta.get("model") or "").strip()
    if model not in MODELS:
        raise HubError(f"{where}: model must be one of {', '.join(MODELS)}.")
    instructions = body.strip()
    if not instructions:
        raise HubError(f"{where}: write the agent's instructions below the header.")
    if len(instructions) > INSTRUCTIONS_LIMIT:
        raise HubError(f"{where}: the instructions are {len(instructions):,} characters; the limit is "
                       f"{INSTRUCTIONS_LIMIT:,}. Keep them short: conventions and pitfalls, not what the code says.")
    return AgentDef(
        name=name, description=description, model=model, instructions=instructions,
        repository=resolve_repository(meta.get("repository"), base or Path.cwd()),
        base_branch=str(meta.get("base_branch") or "").strip() or None,
        max_turns=_budget(meta.get("max_turns"), "max_turns", MAX_BUDGET_TURNS, where),
        max_minutes=_budget(meta.get("max_minutes"), "max_minutes", MAX_BUDGET_MINUTES, where),
        path=path, source=source,
    )


def _agent_dirs(hub_root: Path) -> list[tuple[str, Path, Path]]:
    """(source, folder, base for a relative repository), highest precedence first. Project agents take relative
    repositories from the project folder; user agents from the home folder."""
    project = Path(hub_root).parent
    return [("project", project_agents_dir(hub_root), project),
            ("user", user_agents_dir(), Path.home()),
            ("built-in", builtin_agents_dir(), project)]


def load_agents(hub_root: Path) -> tuple[dict[str, AgentDef], list[str]]:
    """Every agent a hub can use, by name, plus a message for each file that couldn't be loaded (one broken file
    doesn't hide the rest)."""
    agents: dict[str, AgentDef] = {}
    problems: list[str] = []
    for source, folder, base in reversed(_agent_dirs(hub_root)):  # lowest first, so higher sources replace them
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            try:
                agent = parse_agent(path.read_text(), path, source, base)
            except (HubError, OSError, UnicodeDecodeError) as exc:
                problems.append(str(exc))
                continue
            agents[agent.name] = agent
    return agents, problems


def get_agent(hub_root: Path, name: str) -> AgentDef:
    agents, problems = load_agents(hub_root)
    if name in agents:
        return agents[name]
    broken = [p for p in problems if f"/{name}.md" in p]
    if broken:
        raise HubError(broken[0])
    raise HubError(f"No agent named {name!r}. Agents: {', '.join(sorted(agents)) or 'none'}.")


# ---------- work orders ----------

STATUSES = ("proposed", "approved", "declined", "running", "passed", "failed", "pr_opened")
TRANSITIONS = {
    "proposed": {"approved", "declined"},
    "approved": {"running", "declined"},
    "running": {"passed", "failed"},
    "passed": {"pr_opened"},
    "declined": set(),
    "failed": set(),
    "pr_opened": set(),
}
GOAL_LIMIT = 20_000
CHECK_LIMIT = 2_000
MAX_FILES = 200


@dataclass
class Check:
    """The acceptance check: a command that must exit 0, and what it shows in plain language."""

    command: str
    description: str


@dataclass
class Budget:
    turns: int | None = None
    minutes: int | None = None


@dataclass
class WorkOrder:
    id: str
    title: str
    thread: str
    goal: str
    check: Check
    agent: str
    status: str = "proposed"
    revision: int = 1
    files: list[str] = field(default_factory=list)  # paths or globs in scope; empty means not limited
    repository: str | None = None  # absolute; the agent's default when proposed, may change until approved
    base_branch: str | None = None  # None: the repository's default branch
    budget: Budget = field(default_factory=Budget)
    notes_loaded: list[str] = field(default_factory=list)  # memory notes the run loaded (empty for now)
    proposed_by: str = ""
    proposed_in: str | None = None  # the post that proposed it, e.g. P-004
    created: str = ""
    updated: str = ""
    decided_by: str | None = None  # who approved or declined it (always the human)
    decided_at: str | None = None
    decline_reason: str | None = None
    approved_digest: str | None = None  # approval_digest() of what the human approved
    report: str = ""  # the run report (filled by the runner)
    pr_url: str | None = None  # the pull request LLM Hub opened after the check passed (filled by the runner)
    extra: dict = field(default_factory=dict)  # keys this version doesn't know, kept as they are
    path: Path | None = None

    def to_meta(self) -> dict:
        meta = {
            "id": self.id, "title": self.title, "status": self.status, "revision": self.revision,
            "thread": self.thread, "proposed_by": self.proposed_by, "proposed_in": self.proposed_in,
            "agent": self.agent, "repository": self.repository, "base_branch": self.base_branch,
            "budget": {"turns": self.budget.turns, "minutes": self.budget.minutes},
            "goal": self.goal, "check": {"command": self.check.command, "description": self.check.description},
            "files": list(self.files), "notes_loaded": list(self.notes_loaded),
            "decided_by": self.decided_by, "decided_at": self.decided_at, "decline_reason": self.decline_reason,
            "approved_digest": self.approved_digest, "report": self.report, "pr_url": self.pr_url,
            "created": self.created, "updated": self.updated,
        }
        return {**meta, **{k: v for k, v in self.extra.items() if k not in meta}}

    def render(self) -> str:
        front = yaml.safe_dump(self.to_meta(), sort_keys=False, allow_unicode=True, width=1000).strip()
        origin = f"{self.thread} {self.proposed_in}" if self.proposed_in else self.thread
        lines = [f"# {self.id} · {self.title}", "",
                 "_Written by LLM Hub. Edits to this file are lost; use `llm-hub order` or the app._", "",
                 f"**Status:** {self.status} · **Agent:** {self.agent} · **From:** {origin}", "",
                 "## Goal", "", self.goal.strip(), "",
                 "## Acceptance check", "", self.check.description.strip(), "", "```", self.check.command.strip(), "```"]
        if self.files:
            lines += ["", "## Files in scope", "", *[f"- `{f}`" for f in self.files]]
        if self.report.strip():
            lines += ["", "## Run report", "", self.report.strip()]
        return f"---\n{front}\n---\n\n" + "\n".join(lines) + "\n"


def _text(meta: dict, key: str) -> str:
    value = meta.get(key)
    return "" if value is None else str(value)


def parse_order(text: str, path: Path | None = None) -> WorkOrder:
    if not text.startswith("---\n"):
        raise HubError(f"{path}: missing header")
    parts = text.split("---\n", 2)
    try:
        meta = yaml.safe_load(parts[1]) if len(parts) == 3 else None
    except yaml.YAMLError as exc:
        raise HubError(f"{path}: unreadable header ({exc})") from None
    if not isinstance(meta, dict):
        raise HubError(f"{path}: unreadable header")
    known = {f.name for f in fields(WorkOrder)} - {"extra", "path"}
    check = meta.get("check") or {}
    budget = meta.get("budget") or {}
    return WorkOrder(
        id=_text(meta, "id"), title=_text(meta, "title"), thread=_text(meta, "thread"), goal=_text(meta, "goal"),
        check=Check(command=_text(check, "command"), description=_text(check, "description")),
        agent=_text(meta, "agent"), status=_text(meta, "status") or "proposed",
        revision=int(meta.get("revision") or 0), files=[str(f) for f in meta.get("files") or []],
        repository=meta.get("repository"), base_branch=meta.get("base_branch"),
        budget=Budget(turns=budget.get("turns"), minutes=budget.get("minutes")),
        notes_loaded=[str(n) for n in meta.get("notes_loaded") or []],
        proposed_by=_text(meta, "proposed_by"), proposed_in=meta.get("proposed_in"),
        created=_text(meta, "created"), updated=_text(meta, "updated"),
        decided_by=meta.get("decided_by"), decided_at=meta.get("decided_at"),
        decline_reason=meta.get("decline_reason"), approved_digest=meta.get("approved_digest"), report=_text(meta, "report"), pr_url=meta.get("pr_url"),
        extra={k: v for k, v in meta.items() if k not in known}, path=path,
    )


def approval_digest(order: WorkOrder) -> str:
    """sha256 over a canonical form of everything the human approves: what runs, where, and on what budget.
    Stored in the order's header and, separately, in the hub's .state folder when the order is approved, so a
    later edit to the file (a different command, folder or status) no longer matches. Tamper-evidence, not a
    security boundary: a process that can write both files can forge both."""
    what = {
        "id": order.id, "thread": order.thread, "goal": order.goal,
        "check": {"command": order.check.command, "description": order.check.description},
        "agent": order.agent, "repository": order.repository, "base_branch": order.base_branch,
        "files": list(order.files), "budget": {"turns": order.budget.turns, "minutes": order.budget.minutes},
    }
    canonical = json.dumps(what, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def check_git_repository(path: str, base_branch: str | None) -> None:
    """The folder must be a git work tree, and the base branch, if given, must exist there."""
    def git(*args: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=15)
        except FileNotFoundError:
            raise HubError("git isn't installed, so the hub can't check the repository.") from None
        except subprocess.TimeoutExpired:
            raise HubError(f"git took too long to answer about {path}.") from None

    if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        raise HubError(f"{path} isn't a git repository. Choose the folder of a git checkout.")
    if base_branch and git("rev-parse", "--verify", "--quiet", f"{base_branch}^{{commit}}").returncode != 0:
        raise HubError(f"There's no branch {base_branch!r} in {path}. Choose a branch that exists there, "
                       f"or leave it empty for the repository's default branch.")


def normalize_order_id(raw: str) -> str:
    m = re.fullmatch(r"(?:W-?)?0*(\d+)", str(raw).strip(), re.IGNORECASE)
    if not m:
        raise HubError(f"Invalid work order id {raw!r}; expected something like W-0003.")
    return f"W-{int(m.group(1)):04d}"


def check_proposal(title: str, goal: str, check_command: str, check_description: str, files: list[str] | None,
                   turns: int | None, minutes: int | None) -> None:
    """Shape checks for a new order; raises HubError with a message the proposer can act on."""
    if not title.strip():
        raise HubError("Give the work order a short title.")
    if not goal.strip():
        raise HubError("Say what the work order should achieve (goal).")
    if len(goal) > GOAL_LIMIT:
        raise HubError(f"The goal is {len(goal):,} characters; the limit is {GOAL_LIMIT:,}. Point to the thread instead.")
    if not check_command.strip() or not check_description.strip():
        raise HubError("An order needs an acceptance check: a command that exits 0 when the work is done "
                       "(check_command), and what it shows in plain language (check_description).")
    if len(check_command) > CHECK_LIMIT or len(check_description) > CHECK_LIMIT:
        raise HubError(f"Keep the acceptance check under {CHECK_LIMIT:,} characters.")
    if files and len(files) > MAX_FILES:
        raise HubError(f"List at most {MAX_FILES} files or globs in scope.")
    _budget(turns, "turns", MAX_BUDGET_TURNS, "budget")
    _budget(minutes, "minutes", MAX_BUDGET_MINUTES, "budget")


def check_transition(order: WorkOrder, status: str) -> None:
    if status not in STATUSES:
        raise HubError(f"Unknown status {status!r}. Use one of: {', '.join(STATUSES)}.")
    if status not in TRANSITIONS.get(order.status, set()):
        raise HubError(f"{order.id} is {order.status}; it can't become {status}.")


def check_revision(order: WorkOrder, expected_revision: int | None) -> None:
    if expected_revision is not None and int(expected_revision) != order.revision:
        raise HubError(f"{order.id} changed since you read it (revision {order.revision}, you sent "
                       f"{expected_revision}). Read it again first.")


def order_filename(order_id: str, title: str) -> str:
    return f"{order_id}-{slugify(title)}.md"


def new_order_id(orders_dir: Path) -> str:
    existing = [int(p.name[2:6]) for p in orders_dir.glob("W-*.md") if p.name[2:6].isdigit()]
    return f"W-{max(existing, default=0) + 1:04d}"


def thread_id(raw: str) -> str:
    return normalize_thread_id(raw)
