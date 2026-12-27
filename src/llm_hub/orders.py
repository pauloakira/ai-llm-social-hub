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
import tempfile
from dataclasses import dataclass, field, fields
from importlib.resources import files as package_files
from pathlib import Path

import yaml

from .store import HubError, normalize_thread_id, slugify

# ---------- agent files ----------

MODELS = ("claude", "gpt")  # which CLI runs an agent: Claude Code (`claude -p`) or Codex (`codex exec`)
REVIEWERS = ("claude", "gpt", "gemini")  # who may review an agent's change; gemini reviews through `agy`, with no tools
DEFAULT_AGENT = "default"
AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
MAX_BUDGET_TURNS = 200
MAX_BUDGET_MINUTES = 600
INSTRUCTIONS_LIMIT = 20_000
AGENT_KEYS = {"name", "description", "model", "reviewer", "repository", "base_branch", "max_turns", "max_minutes"}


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
    reviewer: str | None = None  # who reviews its change; None: the other of claude and gpt, as before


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
    if model == "grok":
        raise HubError(f"{where}: Grok takes part only from Grok Bot's chat window, so it can't run work orders. "
                       "Use claude or gpt.")
    if model == "gemini":
        raise HubError(f"{where}: Gemini (Antigravity) can't run work orders yet, because LLM Hub can't yet lock its "
                       "command-line tool down the way it does Claude Code and Codex. Use claude or gpt.")
    if model not in MODELS:
        raise HubError(f"{where}: model must be one of {', '.join(MODELS)}.")
    reviewer = str(meta.get("reviewer") or "").strip() or None
    if reviewer == "grok":
        raise HubError(f"{where}: Grok takes part only from Grok Bot's chat window, so it can't review work orders. "
                       f"Use {', '.join(REVIEWERS)}, or leave reviewer out.")
    if reviewer is not None and reviewer not in REVIEWERS:
        raise HubError(f"{where}: reviewer must be one of {', '.join(REVIEWERS)}, or left out.")
    if reviewer == model:
        raise HubError(f"{where}: reviewer must be a different model from the agent's own ({model}), so the change "
                       "gets a second opinion.")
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
        path=path, source=source, reviewer=reviewer,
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



# ---------- writing agent files (the app's agent editor; never the MCP server or a run) ----------

AGENT_FIELDS = ("name", "description", "model", "reviewer", "repository", "base_branch", "max_turns", "max_minutes")
WRITABLE_SOURCES = ("project", "user")
SOURCE_LABELS = {"project": "this project", "user": "all projects", "built-in": "built-in"}


def agents_folder(hub_root: Path, source: str) -> Path:
    for name, folder, _ in _agent_dirs(hub_root):
        if name == source:
            return folder
    raise HubError(f"Unknown place {source!r}: use project or user.")


def _relative_base(hub_root: Path, source: str) -> Path:
    return next(base for name, _, base in _agent_dirs(hub_root) if name == source)


def file_version(text: str) -> str:
    """A short fingerprint of a file's text, so an editor can tell if the file changed since it was opened."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_agent_file(path: Path) -> dict:
    """One agent file as written, for an editor: the header values as they are (a relative folder stays relative),
    the instructions, and the reason it can't be loaded, if any. Works on broken files as far as it can."""
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        return {"path": str(path), "fields": {}, "instructions": "", "version": None, "error": f"{path}: {exc}"}
    try:
        meta, body = _split_front(text, path)
    except HubError:
        meta, body = {}, text
    fields_ = {k: meta.get(k) for k in AGENT_FIELDS if meta.get(k) is not None}
    fields_.setdefault("name", path.stem)
    return {"path": str(path), "fields": fields_, "instructions": body.strip(), "version": file_version(text),
            "extra_keys": sorted(set(meta) - AGENT_KEYS), "error": None}


def agent_files(hub_root: Path, name: str) -> list[dict]:
    """Every file for this agent name, highest precedence first; the first one without an error is in effect."""
    result = []
    for source, folder, base in _agent_dirs(hub_root):
        path = folder / f"{name}.md"
        if not path.is_file():
            continue
        entry = {"source": source, **read_agent_file(path)}
        if entry["error"] is None:
            try:
                parse_agent(path.read_text(), path, source, base)
            except HubError as exc:
                entry["error"] = str(_no_prefix(exc, path))
            except (OSError, UnicodeDecodeError) as exc:
                entry["error"] = str(exc)
        result.append(entry)
    in_effect = next((f["source"] for f in result if not f["error"]), None)
    for entry in result:
        entry["in_effect"] = entry["source"] == in_effect
    return result


def agent_names(hub_root: Path) -> list[str]:
    names = set()
    for _, folder, _ in _agent_dirs(hub_root):
        if folder.is_dir():
            names.update(p.stem for p in folder.glob("*.md"))
    return sorted(names, key=lambda n: (n != DEFAULT_AGENT, n))


def render_agent(fields_: dict, instructions: str) -> str:
    meta = {k: fields_[k] for k in AGENT_FIELDS if fields_.get(k) not in (None, "")}
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000)
    return f"---\n{front}---\n\n{instructions.strip()}\n"


def _clean_fields(raw: dict) -> dict:
    out = {}
    for key in AGENT_FIELDS:
        value = raw.get(key)
        if isinstance(value, str):
            value = value.strip()
            if key in ("max_turns", "max_minutes") and value.isdigit():
                value = int(value)
        out[key] = None if value == "" else value
    return out


def _no_prefix(exc: HubError, path: Path) -> HubError:
    message = str(exc)
    for prefix in (f"{path}: ", "agent file: "):
        message = message.removeprefix(prefix)
    for key, label in (("max_turns", "Max turns"), ("max_minutes", "Max minutes")):
        if message.startswith(key):
            return HubError(label + message[len(key):])
    return HubError(message[:1].upper() + message[1:])


def _check_version(path: Path, expected: str | None) -> None:
    if expected is not None and path.is_file() and file_version(path.read_text()) != expected:
        raise HubError(f"{path.name} changed since you opened it. Reload the agent and make your change again.")


def save_agent(
    hub_root: Path,
    fields_: dict,
    instructions: str,
    source: str = "project",
    *,
    previous: tuple[str, str] | None = None,
    expected_version: str | None = None,
) -> AgentDef:
    """Write one agent file for this project ('project') or for all projects ('user'), checked by the same rules as
    a hand-written file. `previous` is the (name, source) being edited: a different name renames it (refused if the
    name is taken), and a different source moves it. Editing a built-in agent writes your own copy, which replaces it.
    Only the human calls this (the app); no MCP tool or run can."""
    if source not in WRITABLE_SOURCES:
        raise HubError("Built-in agents can't be changed. Save your own copy for this project or for all projects.")
    clean = _clean_fields(fields_)
    name = str(clean.get("name") or "")
    folder = agents_folder(hub_root, source)
    target = folder / f"{name}.md"
    text = render_agent(clean, instructions or "")
    try:
        agent = parse_agent(text, target if AGENT_NAME.fullmatch(name) else None, source,
                            _relative_base(hub_root, source))
    except HubError as exc:
        raise _no_prefix(exc, target) from None

    old_path = None
    if previous:
        old_name, old_source = previous
        if old_source in WRITABLE_SOURCES:
            old_path = agents_folder(hub_root, old_source) / f"{old_name}.md"
            if not old_path.is_file():
                raise HubError(f"The file for {old_name} is gone. Reload the agents.")
            _check_version(old_path, expected_version)
        if old_name != name and name in agent_names(hub_root):
            raise HubError(f"There's already an agent named {name}. Choose another name.")
    if target.is_file() and target != old_path:
        where = SOURCE_LABELS[source]
        raise HubError(f"There's already an agent named {name} for {where}. Open that one, or choose another name.")

    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    if old_path is not None and old_path != target:
        old_path.unlink(missing_ok=True)
    agent.path = target
    return agent


def delete_agent(hub_root: Path, name: str, source: str, *, expected_version: str | None = None) -> str | None:
    """Delete this agent's file for this project or for all projects. Returns the source now in effect for the name
    (a user or built-in agent it was hiding), or None. Built-in agents can't be deleted."""
    if source not in WRITABLE_SOURCES:
        raise HubError("Built-in agents can't be deleted.")
    if not AGENT_NAME.fullmatch(name or ""):
        raise HubError(f"{name!r} isn't an agent name.")
    path = agents_folder(hub_root, source) / f"{name}.md"
    if not path.is_file():
        raise HubError(f"There's no {name} agent for {SOURCE_LABELS[source]}.")
    _check_version(path, expected_version)
    path.unlink()
    return next((f["source"] for f in agent_files(hub_root, name) if f["in_effect"]), None)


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
    approved_agent: dict | None = None  # the agent approved with: model, source, fingerprint (shown on the card)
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
            "approved_digest": self.approved_digest,
            "approved_agent": self.approved_agent, "report": self.report, "pr_url": self.pr_url,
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
        decline_reason=meta.get("decline_reason"), approved_digest=meta.get("approved_digest"),
        approved_agent=meta.get("approved_agent") if isinstance(meta.get("approved_agent"), dict) else None, report=_text(meta, "report"), pr_url=meta.get("pr_url"),
        extra={k: v for k, v in meta.items() if k not in known}, path=path,
    )


def agent_fingerprint(agent: AgentDef) -> str:
    """sha256 over what an agent changes about a run: its name, model, instructions, default turn and time
    limits (used when the order sets none) and, when it names one, its reviewer (an agent without one keeps the
    fingerprint it had before reviewers could be chosen, so its approved orders still run). Taken from the parsed file, so reformatting it (header order, quoting,
    trailing spaces, extra blank lines) doesn't change it. Not included: the description (never reaches the agent),
    the default folder and branch (copied into the order before approval), and which file it came from (an
    identical copy elsewhere runs the same way)."""
    lines = [line.rstrip() for line in agent.instructions.strip().splitlines()]
    instructions = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    what = {"name": agent.name, "model": agent.model, "instructions": instructions,
            "max_turns": agent.max_turns, "max_minutes": agent.max_minutes}
    if agent.reviewer:
        what["reviewer"] = agent.reviewer
    canonical = json.dumps(what, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def approval_digest(order: WorkOrder, agent_print: str | None = None) -> str:
    """sha256 over a canonical form of everything the human approves: what runs, where, on what budget, and (since
    approvals bind the agent) the agent's fingerprint. Stored in the order's header and, separately, in the hub's
    .state folder when the order is approved, so a later edit to the file (a different command, folder or status)
    or to the agent no longer matches. Without `agent_print` it is the older digest, which didn't bind the agent.
    Tamper-evidence, not a security boundary: a process that can write both files can forge both."""
    what = {
        "id": order.id, "thread": order.thread, "goal": order.goal,
        "check": {"command": order.check.command, "description": order.check.description},
        "agent": order.agent, "repository": order.repository, "base_branch": order.base_branch,
        "files": list(order.files), "budget": {"turns": order.budget.turns, "minutes": order.budget.minutes},
    }
    if agent_print is not None:
        what["agent_fingerprint"] = agent_print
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
