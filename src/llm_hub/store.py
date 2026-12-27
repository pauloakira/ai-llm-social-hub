"""Thread storage: one append-only markdown file per thread.

The hub directory looks like:

    llm-hub/
      hub.yaml              # agents + turn budget
      threads/T-0001-some-title.md
      .state/cursors.json   # read positions: per conversation where the app gives an ID, else per agent or seat
      .state/origins/T-0001.json  # which chat each agent or seat last wrote from (local, gitignored)
      .state/seats/T-0001.json    # which conversation holds each of the thread's seats (local, gitignored)
      .state/writers/T-0001.json  # which conversation wrote each post, where known (local, gitignored)
      .state/lock           # flock target for writers

Review rounds: a post may hand the turn to several participants at once ("claude+gemini"). Each answers once, and
their answers stay out of the thread until the last one is in, so no reviewer reads another's answer first. Until
then they're kept outside the project, in $LLM_HUB_HOME/rounds/<hub>/<thread>.json, where a run with read access to
the project can't see them; when the round ends they're appended in the order they came, and the turn goes back to
whoever asked.

All writes go through `Hub`, which serializes them with an exclusive flock and
replaces files atomically, so several server processes (one per agent) can
share the same directory.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator

import yaml

HUMAN = "human"
NOBODY = "none"
POST_TYPES = ("proposal", "question", "answer", "critique", "decision", "note")
STATUSES = ("open", "resolved")
# The agents LLM Hub knows how to reach: Claude (Claude Code, Claude desktop), GPT (ChatGPT desktop, Codex), Gemini
# (Antigravity) and Grok (Grok Bot's chat window only). New hubs list the first three; a hub keeps the agents its
# hub.yaml lists, so an older one gets Gemini, and any hub gets Grok, only when the human adds it
# (`llm-hub add-agent gemini`, `llm-hub add-agent grok`). Grok needs manual steps in Grok Bot and a paid plan.
KNOWN_AGENTS = ("claude", "gpt", "gemini", "grok")
CHAT_ONLY = ("grok",)  # agents that take part only from their app's chat: runs and work orders never drive them
DEFAULT_CONFIG = {"agents": [*(a for a in KNOWN_AGENTS if a not in CHAT_ONLY), HUMAN], "max_turns": 8}
LEGACY_AGENTS = ["claude", "gpt", HUMAN]  # a hub.yaml that names no agents predates Gemini
# Seats: named places on one thread, each for a provider, so several chats of the same app can take part. Only the
# human declares them; a chat takes one with a joining note. Posts by a seat are by "<provider>/<seat>".
JOIN = "join"  # the type of a joining note; only join_seat writes it, and it neither spends nor takes a turn
MAX_SEATS = 4
SEAT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")  # the shape of agent names
SEAT_ABOUT_LIMIT = 200  # characters in a seat's one-line description
JOIN_NOTE_LIMIT = 4_000  # characters in a joining note
CONTEXT_LIMIT = 20_000  # characters in a thread's Context section (the handoff brief)
ROUND_JOIN = "+"  # "claude+gemini": a hand-off to several participants at once opens a review round


def home_dir() -> Path:
    """LLM Hub's own folder outside any project ($LLM_HUB_HOME, default ~/.llm-hub)."""
    return Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser()


def round_names(hand_to) -> list[str]:
    """The participants a hand-off names: ["claude", "gemini"] for "claude+gemini", "claude, gemini" or a list."""
    if isinstance(hand_to, (list, tuple)):
        raw = [str(x) for x in hand_to]
    else:
        raw = re.split(r"[+,]", str(hand_to or ""))
    return [n.strip() for n in raw if n.strip()]

POST_HEADER = re.compile(
    r"^### (?P<id>P-\d+) · (?P<author>\S+) → (?P<hand_to>\S+) · (?P<type>\w+)"
    r"(?: · re:(?P<re>P-\d+))? · (?P<ts>\S+)$"
)
# Lines in user text that would be mistaken for file structure get a leading backslash.
_STRUCTURAL = re.compile(r"^(\\*)(## Context|## Summary|## Posts|### P-\d)")


class HubError(Exception):
    """A rule violation or bad input. The message is shown to the agent."""


def provider_of(speaker: str) -> str:
    """'claude/backend' -> 'claude'; 'claude' -> 'claude'."""
    return speaker.split("/", 1)[0]


def seat_of(speaker: str) -> str | None:
    """'claude/backend' -> 'backend'; 'claude' -> None."""
    return speaker.split("/", 1)[1] if "/" in speaker else None


@dataclass
class Post:
    id: str
    author: str
    hand_to: str
    type: str
    ts: str
    body: str
    re: str | None = None

    def render(self) -> str:
        re_part = f" · re:{self.re}" if self.re else ""
        header = f"### {self.id} · {self.author} → {self.hand_to} · {self.type}{re_part} · {self.ts}"
        return f"{header}\n\n{_escape(self.body.strip())}\n"


@dataclass
class Thread:
    meta: dict
    summary: str
    posts: list[Post] = field(default_factory=list)
    path: Path | None = None
    context: str = ""  # the pinned handoff brief: what a fresh session needs to know; "" when the file has none

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def title(self) -> str:
        return self.meta["title"]

    @property
    def revision(self) -> int:
        """Bumped by every change to the thread; agents must send the one they read (compare-and-swap)."""
        return int(self.meta.get("revision", 0))

    def render(self) -> str:
        front = yaml.safe_dump(self.meta, sort_keys=False, allow_unicode=True).strip()
        context = f"## Context\n\n{_escape(self.context.strip())}\n\n" if self.context.strip() else ""
        summary = _escape(self.summary.strip()) or "_No summary yet._"
        posts = "\n".join(p.render() for p in self.posts)
        return f"---\n{front}\n---\n\n# {self.title}\n\n{context}## Summary\n\n{summary}\n\n## Posts\n\n{posts}"

    @property
    def seats(self) -> dict[str, dict]:
        """{name: {"provider", "about"}} as the human declared them; {} for a thread without seats."""
        raw = self.meta.get("seats")
        if not isinstance(raw, dict):
            return {}
        return {str(name): {"provider": str(v["provider"]), "about": str(v.get("about") or "")}
                for name, v in raw.items() if isinstance(v, dict) and v.get("provider")}

    def speaker(self, seat: str) -> str:
        """The author name of a seat's posts: '<provider>/<seat>'."""
        return f"{self.seats[seat]['provider']}/{seat}"

    @property
    def round(self) -> dict | None:
        """The open review round, {"asker", "asked", "question"}, or None. A round is open only while the thread is
        open and still awaits exactly the participants it asked; anything else (an older LLM Hub moved the turn) is a
        round that ended outside one that knows rounds."""
        raw = self.meta.get("round")
        if not isinstance(raw, dict) or self.meta.get("status") != "open":
            return None
        asked = [str(a) for a in raw.get("asked") or []]
        if len(asked) < 2 or self.meta.get("awaiting") != ROUND_JOIN.join(asked):
            return None
        return {"asker": str(raw.get("asker")), "asked": asked, "question": str(raw.get("question"))}

    def post(self, post_id: str) -> Post | None:
        return next((p for p in self.posts if p.id == post_id), None)

    def posts_after(self, post_id: str | None) -> list[Post]:
        if post_id is None:
            return list(self.posts)
        ids = [p.id for p in self.posts]
        return self.posts[ids.index(post_id) + 1 :] if post_id in ids else list(self.posts)


def _escape(text: str) -> str:
    return "\n".join(_STRUCTURAL.sub(r"\\\1\2", line) for line in text.splitlines())


def _unescape(text: str) -> str:
    return "\n".join(
        line[1:] if line.startswith("\\") and _STRUCTURAL.match(line[1:]) else line
        for line in text.splitlines()
    )


def parse_thread(text: str, path: Path | None = None) -> Thread:
    if not text.startswith("---\n"):
        raise HubError(f"{path}: missing frontmatter")
    _, front, rest = text.split("---\n", 2)
    meta = yaml.safe_load(front) or {}

    summary_start = rest.find("\n## Summary\n")
    posts_start = rest.find("\n## Posts\n")
    if summary_start < 0 or posts_start < 0:
        raise HubError(f"{path}: missing '## Summary' or '## Posts' section")
    summary = rest[summary_start + len("\n## Summary\n") : posts_start].strip()
    # Optional, and only before the summary: older files have no Context section, and their posts may contain an
    # unescaped "## Context" line from before it existed.
    context_start = rest.find("\n## Context\n", 0, summary_start)
    context = rest[context_start + len("\n## Context\n") : summary_start].strip() if context_start >= 0 else ""
    if summary == "_No summary yet._":
        summary = ""

    posts: list[Post] = []
    current: dict | None = None
    body_lines: list[str] = []

    def flush() -> None:
        if current is not None:
            posts.append(Post(body=_unescape("\n".join(body_lines).strip()), **current))

    for line in rest[posts_start + len("\n## Posts\n") :].splitlines():
        m = POST_HEADER.match(line)
        if m:
            flush()
            current, body_lines = m.groupdict(), []
        elif current is not None:
            body_lines.append(line)
    flush()
    return Thread(meta=meta, summary=_unescape(summary), posts=posts, path=path, context=_unescape(context))


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:40].rstrip("-") or "thread"


def web_url(remote: str) -> str:
    """git@github.com:owner/repo.git or https://github.com/owner/repo.git -> https://github.com/owner/repo"""
    remote = remote.strip()
    m = re.fullmatch(r"(?:ssh://)?git@([^:/]+)[:/](.+?)(?:\.git)?/?", remote)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    return re.sub(r"(?:\.git)?/?$", "", re.sub(r"^(https?://)[^@/]+@", r"\1", remote))


def check_context(context: str) -> str:
    context = context.strip()
    if len(context) > CONTEXT_LIMIT:
        raise HubError(
            f"The context is {len(context):,} characters; the limit is {CONTEXT_LIMIT:,}. Keep it to what a newcomer "
            "needs: the goal, decisions and why, constraints, short excerpts of the files that matter, open questions."
        )
    return context


def normalize_thread_id(raw: str) -> str:
    m = re.fullmatch(r"(?:T-?)?0*(\d+)", raw.strip(), re.IGNORECASE)
    if not m:
        raise HubError(f"Invalid thread id {raw!r}; expected something like T-0007.")
    return f"T-{int(m.group(1)):04d}"


class Hub:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        if not (self.root / "hub.yaml").exists():
            raise HubError(f"No hub at {self.root} (hub.yaml missing). Run `llm-hub init <repo>`.")
        self.config = {**DEFAULT_CONFIG, "agents": LEGACY_AGENTS,
                       **(yaml.safe_load((self.root / "hub.yaml").read_text()) or {})}
        self.threads_dir = self.root / "threads"
        self.state_dir = self.root / ".state"
        self.threads_dir.mkdir(exist_ok=True)
        self.state_dir.mkdir(exist_ok=True)

    # ---------- setup ----------

    @staticmethod
    def init(root: Path, agents: list[str] | None = None, max_turns: int | None = None) -> "Hub":
        root = Path(root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        if not (root / "hub.yaml").exists():
            config = dict(DEFAULT_CONFIG)
            if agents:
                config["agents"] = [*dict.fromkeys([*agents, HUMAN])]
            if max_turns:
                config["max_turns"] = max_turns
            (root / "hub.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
        (root / "threads").mkdir(exist_ok=True)
        (root / ".gitignore").write_text(".state/\n")
        return Hub(root)

    @property
    def agents(self) -> list[str]:
        return list(self.config["agents"])

    def add_agent(self, name: str) -> bool:
        """Add one of the known agents to this hub's hub.yaml (before the human). False if it's there already."""
        name = name.strip().lower()
        if name not in KNOWN_AGENTS:
            raise HubError(f"Unknown agent {name!r}. LLM Hub can add: {', '.join(KNOWN_AGENTS)}.")
        if name in self.agents:
            return False
        with self._lock():
            path = self.root / "hub.yaml"
            config = yaml.safe_load(path.read_text()) or {}
            agents = [a for a in config.get("agents", LEGACY_AGENTS) if a != HUMAN]
            config["agents"] = [*agents, name, HUMAN]
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(yaml.safe_dump(config, sort_keys=False))
            tmp.replace(path)
            self.config["agents"] = config["agents"]
        return True

    @property
    def max_turns(self) -> int:
        return int(self.config["max_turns"])

    @property
    def repo_url(self) -> str | None:
        """Where agents without repo access can read the code: `repo_url` in hub.yaml, else the git origin."""
        if "repo_url" in self.config:
            return self.config["repo_url"] or None
        try:
            out = subprocess.run(
                ["git", "-C", str(self.root.parent), "remote", "get-url", "origin"],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return web_url(out.stdout) if out.returncode == 0 and out.stdout.strip() else None

    # ---------- low-level io ----------

    @contextmanager
    def _lock(self) -> Iterator[None]:
        with open(self.state_dir / "lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _thread_path(self, thread_id: str) -> Path:
        tid = normalize_thread_id(thread_id)
        matches = sorted(self.threads_dir.glob(f"{tid}*.md"))
        if not matches:
            raise HubError(f"Thread {tid} not found.")
        return matches[0]

    def _save(self, thread: Thread) -> None:
        assert thread.path is not None
        self._atomic_write(thread.path, thread.render())

    def _cursors(self) -> dict:
        path = self.state_dir / "cursors.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def _origins_path(self, thread_id: str) -> Path:
        return self.state_dir / "origins" / f"{normalize_thread_id(thread_id)}.json"

    def _set_cursor(self, key: str, thread: Thread) -> None:
        """Mark the thread read up to its latest post for `key`: a conversation, else an agent or seat."""
        if not thread.posts:
            return
        cursors = self._cursors()
        cursors.setdefault(key, {})[thread.id] = thread.posts[-1].id
        self._atomic_write(self.state_dir / "cursors.json", json.dumps(cursors, indent=2))

    def _clear_cursor(self, key: str, thread_id: str) -> None:
        cursors = self._cursors()
        if cursors.get(key, {}).pop(thread_id, None) is not None:
            self._atomic_write(self.state_dir / "cursors.json", json.dumps(cursors, indent=2))

    def _cursor_for(self, thread: Thread, speaker: str, conversation: str | None) -> str | None:
        """Where `speaker` stopped reading. A conversation has its own position; one that never read this thread
        starts at the top on a thread with seats, and on one without at the agent's shared position from before
        conversations were told apart (which chats with an ID no longer move). Without an ID: per agent or seat."""
        cursors = self._cursors()
        if conversation:
            if thread.id in cursors.get(conversation, {}):
                return cursors[conversation][thread.id]
            return None if thread.seats else cursors.get(provider_of(speaker), {}).get(thread.id)
        return cursors.get(speaker, {}).get(thread.id)

    def _state_json(self, folder: str, thread_id: str) -> dict:
        try:
            data = json.loads((self.state_dir / folder / f"{normalize_thread_id(thread_id)}.json").read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_state_json(self, folder: str, thread_id: str, data: dict) -> None:
        path = self.state_dir / folder / f"{normalize_thread_id(thread_id)}.json"
        path.parent.mkdir(exist_ok=True)
        self._atomic_write(path, json.dumps(data, indent=2))

    def seat_holders(self, thread_id: str) -> dict[str, dict]:
        """{seat: {"conversation", "kind", "since", "post"}} for each seat a chat took (the post is its joining
        note). conversation is None when the chat's app gives no ID."""
        return {k: v for k, v in self._state_json("seats", thread_id).items() if isinstance(v, dict)}

    def writers(self, thread_id: str) -> dict[str, str]:
        """{post id: conversation} for posts written from a chat whose app gives an ID."""
        return self._state_json("writers", thread_id)

    def held_seat(self, thread_id: str, conversation: str | None) -> str | None:
        """The seat this conversation holds on the thread, if any."""
        if not conversation:
            return None
        return next((seat for seat, h in self.seat_holders(thread_id).items()
                     if h.get("conversation") == conversation), None)

    def speaker_on(self, thread: Thread, provider: str, seat: str | None = None,
                   conversation: str | None = None) -> str | None:
        """Who a chat of `provider` is on this thread, without raising: the provider itself on a thread without
        seats; on one with seats, the seat passed or held, or None when it has none."""
        if provider == HUMAN or not thread.seats:
            return provider
        seat = seat or self.held_seat(thread.id, conversation)
        if seat and seat in thread.seats and thread.seats[seat]["provider"] == provider:
            return thread.speaker(seat)
        return None

    # ---------- review rounds ----------

    def _round_path(self, thread_id: str) -> Path:
        """Where an open round's answers wait: outside the project, so a run that can read the project can't."""
        hub_id = hashlib.sha1(str(self.root).encode()).hexdigest()[:16]
        return home_dir() / "rounds" / hub_id / f"{normalize_thread_id(thread_id)}.json"

    def _round_file(self, thread_id: str, question: str) -> dict:
        """{"question", "answers": [...]} for the round that `question` opened; an empty one when there's none."""
        try:
            data = json.loads(self._round_path(thread_id).read_text())
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict) or data.get("question") != question or not isinstance(data.get("answers"), list):
            return {"question": question, "answers": []}
        return data

    def _round_dir(self, thread_id: str) -> Path:
        """The folder of this hub's open rounds, created owner-only (0700, like the rounds folder above it)."""
        folder = self._round_path(thread_id).parent
        for path in (folder.parent, folder):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.chmod(0o700)
        return folder

    def _save_round_file(self, thread_id: str, data: dict) -> None:
        self._round_dir(thread_id)
        self._atomic_write(self._round_path(thread_id), json.dumps(data, indent=2))  # mkstemp: 0600

    def round_answers(self, thread: Thread) -> list[dict]:
        """The open round's answers so far, in the order they came: {"author", "body", "type", "re", "ts", ...}.
        Only the human's views and the answering reviewer's own read show them."""
        rnd = thread.round
        return list(self._round_file(thread.id, rnd["question"])["answers"]) if rnd else []

    def round_status(self, thread: Thread) -> dict | None:
        """The open round with who has answered and who hasn't, or None."""
        rnd = thread.round
        if not rnd:
            return None
        answers = self.round_answers(thread)
        answered = [a["author"] for a in answers]
        return {**rnd, "answered": answered, "pending": [a for a in rnd["asked"] if a not in answered],
                "answers": answers}

    def pending_answer(self, thread: Thread, speaker: str) -> Post | None:
        """`speaker`'s own answer in the open round, as a post without an ID yet (shown only to its author)."""
        answer = next((a for a in self.round_answers(thread) if a["author"] == speaker), None)
        if answer is None:
            return None
        return Post("pending", speaker, thread.round["asker"], answer["type"], answer["ts"], answer["body"],
                    answer.get("re"))

    def _round_busy(self, thread: Thread, speaker: str) -> str:
        rnd = thread.round
        asked = ", ".join(rnd["asked"])
        if speaker in rnd["asked"]:
            return (f"{thread.id} is in a review round: answer {rnd['question']} with one reply. The summary, the "
                    f"context, work orders and closing the thread wait until the round ends and {rnd['asker']} "
                    "has decided.")
        if speaker == rnd["asker"]:
            return (f"You asked {asked} for a review on {thread.id} ({rnd['question']}). Wait for their answers: "
                    "the turn comes back to you, with all of them, when the last one is in.")
        return f"{thread.id} is in a review round: {asked} are answering {rnd['question']} for {rnd['asker']}."

    def _settle(self, thread: Thread) -> None:
        """Before a write: a round that ended outside a round-aware LLM Hub (an older one moved the turn) gets its
        answers appended where the thread now is; answers left by a crash after their round ended are dropped.
        Must be called under the store lock."""
        raw = thread.meta.get("round")
        if isinstance(raw, dict) and thread.round is None:
            self._close_round(thread, "outside", round_meta=raw)
        elif not isinstance(raw, dict):
            self._round_path(thread.id).unlink(missing_ok=True)

    def _load(self, thread_id: str) -> Thread:
        """A thread to write to (under the store lock), settled first."""
        thread = self.get(thread_id)
        self._settle(thread)
        return thread

    def _close_round(self, thread: Thread, ended: str, round_meta: dict | None = None) -> list[str]:
        """End the round: append its answers in the order they came (they get their IDs now), give the turn to the
        asker (to the human when the turn budget ran out, or as it is when an older LLM Hub already moved it), and
        record the round in `last_round`. One save, then the answers file goes. Under the store lock."""
        rnd = round_meta if round_meta is not None else thread.round
        asker, asked, question = str(rnd.get("asker")), [str(a) for a in rnd.get("asked") or []], str(rnd.get("question"))
        data = self._round_file(thread.id, question)
        answers = data["answers"]
        meta = thread.meta
        notes: list[str] = []
        turns = int(meta.get("turns", 0)) + len(answers)
        meta["turns"] = turns
        if ended == "outside":
            nxt = meta.get("awaiting") or NOBODY
        else:
            nxt = asker
            if asker != HUMAN and turns >= int(meta.get("max_turns", self.max_turns)):
                notes.append(f"Turn budget ({meta.get('max_turns')}) reached: the turn goes to human instead of "
                             f"{asker}.")
                nxt = HUMAN
        writers = self.writers(thread.id)
        for i, answer in enumerate(answers):
            to = nxt if i == len(answers) - 1 else (asker if ended != "outside" else nxt)
            post = Post(f"P-{len(thread.posts) + 1:03d}", answer["author"], to, answer["type"], answer["ts"],
                        answer["body"], answer.get("re"))
            thread.posts.append(post)
            if answer.get("conversation"):
                writers[post.id] = answer["conversation"]
        answered = [a["author"] for a in answers]
        meta.pop("round", None)
        meta["awaiting"] = nxt
        meta["last_round"] = {"question": question, "asker": asker, "asked": asked, "answered": answered,
                              "ended": ended}
        participants = meta.setdefault("participants", [])
        for name in [*answered, nxt]:
            if name not in (NOBODY, "") and name not in participants:
                participants.append(name)
        self._bump(thread)
        self._save(thread)
        if any(a.get("conversation") for a in answers):
            self._save_state_json("writers", thread.id, writers)
        origins = self.origins(thread.id)
        for answer in answers:
            if isinstance(answer.get("origin"), dict):
                origins[answer["author"]] = answer["origin"]
        if any(isinstance(a.get("origin"), dict) for a in answers):
            path = self._origins_path(thread.id)
            path.parent.mkdir(exist_ok=True)
            self._atomic_write(path, json.dumps(origins, indent=2))
        self._round_path(thread.id).unlink(missing_ok=True)
        missing = [a for a in asked if a not in answered]
        if ended != "outside":
            done = "Everyone answered" if not missing else f"Not answered: {', '.join(missing)}"
            notes.append(f"The review round on {question} ended ({done}). The answers are posted and it's "
                         f"{nxt}'s turn.")
        return notes

    def _answer_round(self, thread: Thread, speaker: str, body: str, hand_to: str, post_type: str, re_: str | None,
                      expected_revision: int | None, conversation: str | None, resolve: bool) -> tuple[Post, list[str]]:
        """A reviewer's one answer in the open round. It's kept apart until the round ends: the thread file, its
        revision and what the other reviewers read stay as they were. Under the store lock."""
        rnd = thread.round
        asker = rnd["asker"]
        if resolve or post_type == "decision":
            raise HubError(f"{thread.id} is in a review round: give your answer, and {asker} makes the decision "
                           "when the round ends.")
        data = self._round_file(thread.id, rnd["question"])
        if any(a["author"] == speaker for a in data["answers"]):
            raise HubError(f"You've answered in this round already; each participant answers once. The turn comes "
                           f"back to {asker} when everyone has answered.")
        if expected_revision is None:
            raise HubError(f"Pass expected_revision: the revision read_thread showed for {thread.id}.")
        if expected_revision != thread.revision:
            raise HubError(
                f"{thread.id} changed since you read it (revision {thread.revision}, you sent {expected_revision}). "
                "Call read_thread again and rethink before writing."
            )
        if re_ and not thread.post(re_):
            raise HubError(f"Post {re_} doesn't exist in {thread.id}. In a round you can only refer to posts you "
                           "can read; the other answers appear when the round ends.")
        ts = now()
        data["answers"].append({"author": speaker, "body": body.strip(), "type": post_type, "re": re_, "ts": ts,
                                "conversation": conversation})
        self._save_round_file(thread.id, data)
        if conversation:
            self._set_cursor(conversation, thread)
        else:
            self._set_cursor(speaker, thread)
        notes: list[str] = []
        wanted = hand_to.strip() if isinstance(hand_to, str) else ""
        if wanted and wanted not in (asker, seat_of(asker) or asker):
            notes.append(f"In a review round the turn goes back to {asker} when everyone has answered; your hand_to "
                         f"({wanted}) was ignored.")
        answered = {a["author"] for a in data["answers"]}
        pending = [a for a in rnd["asked"] if a not in answered]
        budget_hit = int(thread.meta.get("turns", 0)) + len(data["answers"]) >= int(
            thread.meta.get("max_turns", self.max_turns))
        if not pending or budget_hit:
            notes += self._close_round(thread, "answered" if not pending else "budget")
            post = next(p for p in reversed(thread.posts) if p.author == speaker)
            return post, notes
        notes.append(f"Your answer is in. It stays hidden from the other reviewers until all of them have answered; "
                     f"then the turn goes back to {asker}. Still to answer: {', '.join(pending)}.")
        return Post("pending", speaker, asker, post_type, ts, body.strip(), re_), notes

    def end_round(self, thread_id: str, by: str = HUMAN) -> tuple[Thread, list[str]]:
        """The human ends the open round early: the answers so far are posted, the thread records who hadn't
        answered, and the turn goes to the asker (the human, if the human asked)."""
        if by != HUMAN:
            raise HubError("Only the human can end a review round early.")
        with self._lock():
            thread = self._load(thread_id)
            if not thread.round:
                raise HubError(f"{thread.id} has no open review round.")
            notes = self._close_round(thread, "human")
        return thread, notes

    # ---------- reads ----------

    def get(self, thread_id: str) -> Thread:
        path = self._thread_path(thread_id)
        return parse_thread(path.read_text(), path)

    def threads(self, status: str | None = None, tag: str | None = None) -> list[Thread]:
        result = []
        for path in sorted(self.threads_dir.glob("T-*.md")):
            thread = parse_thread(path.read_text(), path)
            if status and status != "all" and thread.meta.get("status") != status:
                continue
            if tag and tag not in (thread.meta.get("tags") or []):
                continue
            result.append(thread)
        return result

    def unread(self, agent: str, thread: Thread, conversation: str | None = None, seat: str | None = None) -> list[Post]:
        """Posts after the reader's position that it didn't write. With a conversation ID, "didn't write" means
        another conversation wrote it, so a second chat of the same provider sees the first one's posts."""
        speaker = self.speaker_on(thread, agent, seat, conversation) or agent
        cursor = self._cursor_for(thread, speaker, conversation)
        writers = self.writers(thread.id) if conversation else {}

        def own(post: Post) -> bool:
            if post.id in writers:
                return writers[post.id] == conversation
            return post.author == speaker

        return [p for p in thread.posts_after(cursor) if not own(p)]

    def inbox(self, agent: str, conversation: str | None = None) -> tuple[list[Thread], list[tuple[Thread, int]]]:
        """(threads waiting on `agent` or the seat this conversation holds, [(other thread, unread count)])."""
        my_turn, fyi = [], []
        for thread in self.threads(status="open"):
            me = self.speaker_on(thread, agent, None, conversation)
            awaiting = thread.meta.get("awaiting")
            status = self.round_status(thread)
            if status:  # a round: it's the turn of each participant that hasn't answered yet
                if agent in status["pending"] or (me and me in status["pending"]):
                    my_turn.append(thread)
                    continue
            elif awaiting == agent or (me and awaiting == me):
                my_turn.append(thread)
                continue
            if any(provider_of(p) == agent for p in thread.meta.get("participants") or []):
                n = len(self.unread(agent, thread, conversation))
                if n:
                    fyi.append((thread, n))
        return my_turn, fyi

    def my_rounds(self, agent: str, conversation: str | None = None) -> list[dict]:
        """The open rounds `agent` (or the seat this conversation holds) asked for: round_status() without the
        answers, so an asker waiting on a round sees who has answered, never what."""
        result = []
        for thread in self.threads(status="open"):
            status = self.round_status(thread)
            me = self.speaker_on(thread, agent, None, conversation) if status else None
            if status and status["asker"] in (agent, me):
                result.append({"thread": thread, **{k: status[k] for k in ("asked", "answered", "pending", "question")}})
        return result

    def open_seats(self, agent: str, conversation: str | None = None) -> list[Thread]:
        """Open threads whose turn is with a free seat of `agent`: one no chat has taken. A seat another chat
        holds isn't listed, so the inbox never invites a chat to replace its holder (only the human asks for that).
        A conversation that already holds a seat on the thread isn't offered another."""
        result = []
        for thread in self.threads(status="open"):
            status = self.round_status(thread)
            waiting = status["pending"] if status else [thread.meta.get("awaiting") or ""]
            holders = self.seat_holders(thread.id)
            if self.held_seat(thread.id, conversation):
                continue
            if any(seat_of(w) and provider_of(w) == agent and seat_of(w) not in holders for w in waiting):
                result.append(thread)
        return result

    def read(self, agent: str, thread_id: str, only_new: bool = True, *, conversation: str | None = None,
             seat: str | None = None) -> tuple[Thread, list[Post]]:
        """Return the thread and the posts to show; advances the reader's position (its conversation's, else its
        agent's or seat's)."""
        with self._lock():
            thread = self.get(thread_id)
            speaker = self.speaker_on(thread, agent, seat, conversation) or agent
            cursor = self._cursor_for(thread, speaker, conversation)
            posts = thread.posts_after(cursor) if only_new else list(thread.posts)
            self._set_cursor(conversation or speaker, thread)
        return thread, posts

    def search(self, query: str) -> list[tuple[Thread, list[Post]]]:
        q = query.lower()
        hits = []
        for thread in self.threads(status="all"):
            posts = [p for p in thread.posts if q in p.body.lower()]
            if posts or any(q in text.lower() for text in (thread.title, thread.summary, thread.context)):
                hits.append((thread, posts))
        return hits

    # ---------- writes ----------

    def _check_agent(self, name: str, role: str) -> None:
        if name in KNOWN_AGENTS and name not in self.agents:
            raise HubError(f"This hub doesn't include {name} yet. To add it, run `llm-hub add-agent {name}` in "
                           "Terminal.")
        if name not in self.agents:
            raise HubError(f"Unknown {role} {name!r}. Known agents: {', '.join(self.agents)}.")

    def _check_hand_to(self, author: str, hand_to: str, *, allow_self: bool = True,
                       seats: dict | None = None, thread_id: str = "This thread") -> str:
        """Check who the turn goes to and return it as stored. On a thread with seats it must be a seat ('reviewer'
        or 'claude/reviewer'), 'human' or 'none': a bare provider would let any of its chats answer. Two or more names
        ("claude+gemini", "claude, gemini" or a list) open a review round and come back joined with '+'."""
        names = round_names(hand_to)
        if len(names) > 1:
            checked = [self._check_hand_to(author, n, allow_self=allow_self, seats=seats, thread_id=thread_id)
                       for n in names]
            if HUMAN in checked or NOBODY in checked:
                raise HubError("A review round asks agents (or seats); 'human' and 'none' can't be in it.")
            if author in checked:
                raise HubError("You can't review in a round you open: ask the others, and you get the final word.")
            if len(set(checked)) != len(checked):
                raise HubError("Name each participant in the round once.")
            return ROUND_JOIN.join(checked)
        hand_to = names[0] if len(names) == 1 else str(hand_to or "").strip()
        if seats and hand_to not in (HUMAN, NOBODY):
            name = seat_of(hand_to) or hand_to
            if name not in seats or (seat_of(hand_to) and provider_of(hand_to) != seats[name]["provider"]):
                listed = ", ".join(f"{n} ({s['provider']})" for n, s in seats.items())
                raise HubError(f"{thread_id} has seats, so hand the turn to one of them: {listed}; or to 'human' or "
                               "'none'.")
            hand_to = f"{seats[name]['provider']}/{name}"
        elif hand_to != NOBODY:
            self._check_agent(hand_to, "hand_to")
        if hand_to == author and not allow_self:
            raise HubError("A new thread must go to someone else: another agent, 'human', or 'none'.")
        return hand_to

    def _check_seats(self, seats) -> dict[str, dict]:
        """Validate seats the human declares: {name: {"provider", "about"}} (or {name: (provider, about)})."""
        declared: dict[str, dict] = {}
        providers = [a for a in self.agents if a != HUMAN]
        for name, value in (seats or {}).items():
            provider, about = (value.get("provider"), value.get("about")) if isinstance(value, dict) else value
            name, provider, about = str(name).strip(), str(provider or "").strip(), " ".join(str(about or "").split())
            if not SEAT_NAME.fullmatch(name):
                raise HubError(f"Seat name {name!r} isn't valid: use lowercase letters, digits and dashes, "
                               "like 'backend' or 'code-review'.")
            if name in (HUMAN, NOBODY, *KNOWN_AGENTS, *self.agents):
                raise HubError(f"{name!r} can't be a seat name; it already means someone on every thread.")
            if provider not in providers:
                raise HubError(f"Seat {name!r} needs a provider: {', '.join(providers)}.")
            if not about:
                raise HubError(f"Say in one line what the {name} seat knows, e.g. 'has read the backend repo'.")
            if len(about) > SEAT_ABOUT_LIMIT:
                raise HubError(f"Keep the {name} seat's description under {SEAT_ABOUT_LIMIT} characters.")
            declared[name] = {"provider": provider, "about": about}
        if len(declared) > MAX_SEATS:
            raise HubError(f"A thread can have at most {MAX_SEATS} seats.")
        return declared

    def _writer(self, thread: Thread, author: str, seat: str | None, conversation: str | None) -> str:
        """Who `author` (the agent a server runs as) writes as on this thread. On a thread with seats that's the seat
        it passes or holds, which its conversation must hold. Must be called under the store lock."""
        if author == HUMAN:
            return HUMAN
        seats = thread.seats
        if not seats:
            if seat:
                raise HubError(f"{thread.id} has no seats. Write without `seat`.")
            return author
        mine = self.held_seat(thread.id, conversation)
        if seat:
            seat = seat_of(seat) or seat.strip()
        elif mine:
            seat = mine
        elif thread.meta.get("awaiting") == author:
            return author  # the turn was handed to the provider before the human declared seats
        else:
            listed = ", ".join(f"{n} ({s['provider']}: {s['about']})" for n, s in seats.items())
            how = ("Take one with join_thread first." if conversation else
                   "This app doesn't tell LLM Hub which chat is writing, so take one with join_thread and then pass "
                   "`seat` on every call.")
            raise HubError(f"{thread.id} has seats: {listed}. {how}")
        if seat not in seats:
            raise HubError(f"{thread.id} has no {seat!r} seat. Its seats: {', '.join(seats)}.")
        if seats[seat]["provider"] != author:
            raise HubError(f"The {seat} seat on {thread.id} is for {seats[seat]['provider']}, not {author}.")
        if mine and mine != seat:
            raise HubError(f"This chat holds the {mine} seat on {thread.id}; a chat takes one seat per thread.")
        holder = self.seat_holders(thread.id).get(seat)
        if holder is None:
            raise HubError(f"Take the {seat} seat first: join_thread('{thread.id}', '{seat}', context=...).")
        if holder.get("conversation") != conversation:
            raise HubError(f"Another chat holds the {seat} seat on {thread.id}. To take it over, call join_thread "
                           f"('{thread.id}', '{seat}', context=...).")
        return thread.speaker(seat)

    def _check_type(self, post_type: str) -> None:
        if post_type not in POST_TYPES:
            raise HubError(f"Invalid type {post_type!r}. Use one of: {', '.join(POST_TYPES)}.")

    def _check_agent_write(self, thread: Thread, author: str, expected_revision: int | None,
                           conversation: str | None = None) -> None:
        """Agents may change a thread only when it's open, nothing changed since they read it, and either it's
        their turn or they wrote the latest post (a follow-up before anyone else answers). `author` is the agent or
        seat. Joining notes don't count as the latest post, and where the hub knows which conversation wrote it,
        only that conversation can follow it up. The human is exempt. Must be called under the store lock."""
        if author == HUMAN:
            return
        meta = thread.meta
        if meta["status"] != "open":
            raise HubError(f"{thread.id} is {meta['status']}. Only the human can reopen it.")
        if thread.round:
            raise HubError(self._round_busy(thread, author))
        last = next((p for p in reversed(thread.posts) if p.type != JOIN), None)
        wrote_last = self.writers(thread.id).get(last.id) if last and conversation else None
        follow_up = last is not None and last.author == author and wrote_last in (None, conversation)
        if meta["awaiting"] not in (author, NOBODY) and not follow_up:
            raise HubError(
                f"It's {meta['awaiting']}'s turn on {thread.id}, not yours. You can post again only as a follow-up "
                "to your own latest post, before anyone else answers."
            )
        if expected_revision is None:
            raise HubError(f"Pass expected_revision: the revision read_thread showed for {thread.id}.")
        if expected_revision != thread.revision:
            raise HubError(
                f"{thread.id} changed since you read it (revision {thread.revision}, you sent {expected_revision}). "
                "Call read_thread again and rethink before writing."
            )

    @staticmethod
    def _bump(thread: Thread, ts: str | None = None) -> None:
        thread.meta["revision"] = thread.revision + 1
        thread.meta["updated"] = ts or now()

    def create_thread(
        self,
        author: str,
        title: str,
        body: str,
        to: str,
        post_type: str = "proposal",
        tags: list[str] | None = None,
        related: list[str] | None = None,
        context: str | None = None,
        *,
        seats: dict | None = None,
        conversation: str | None = None,
    ) -> Thread:
        self._check_agent(author, "author")
        if seats and author != HUMAN:
            raise HubError("Only the human declares seats.")
        declared = self._check_seats(seats)
        to = self._check_hand_to(author, to, allow_self=False, seats=declared, thread_id="The new thread")
        self._check_type(post_type)
        if not title.strip() or not body.strip():
            raise HubError("Title and body are required.")
        context = check_context(context or "")
        with self._lock():
            existing = [int(p.name[2:6]) for p in self.threads_dir.glob("T-*.md")]
            tid = f"T-{max(existing, default=0) + 1:04d}"
            ts = now()
            meta = {
                "id": tid,
                "title": title.strip(),
                "status": "open",
                **({"seats": declared} if declared else {}),
                "awaiting": to,
                "participants": [*dict.fromkeys([author, *to.split(ROUND_JOIN)] if to != NOBODY else [author])],
                "tags": tags or [],
                "related": [normalize_thread_id(r) for r in related or []],
                "turns": 0 if author == HUMAN else 1,
                "max_turns": self.max_turns,
                "revision": 1,
                "created": ts,
                "updated": ts,
            }
            if context:
                meta["context_by"] = author
            if ROUND_JOIN in to:
                meta["round"] = {"asker": author, "asked": to.split(ROUND_JOIN), "question": "P-001"}
            thread = Thread(meta=meta, summary="", path=self.threads_dir / f"{tid}-{slugify(title)}.md", context=context)
            thread.posts.append(Post("P-001", author, to, post_type, ts, body))
            self._save(thread)
            if conversation:
                self._save_state_json("writers", tid, {"P-001": conversation})
            self._set_cursor(conversation or author, thread)
        return thread

    def reply(
        self,
        author: str,
        thread_id: str,
        body: str,
        hand_to: str,
        post_type: str = "answer",
        re_: str | None = None,
        *,
        expected_revision: int | None = None,
        resolve: bool = False,
        seat: str | None = None,
        conversation: str | None = None,
    ) -> tuple[Thread, Post, list[str]]:
        """Append a post. `author` is the agent (or 'human'); on a thread with seats an agent writes as its seat.
        Returns (thread, post, notes for the author)."""
        self._check_agent(author, "author")
        self._check_type(post_type)
        if not body.strip():
            raise HubError("Body is required.")
        with self._lock():
            thread = self._load(thread_id)
            speaker = self._writer(thread, author, seat, conversation)
            ended: list[str] = []
            if thread.round and speaker != HUMAN:
                if speaker not in thread.round["asked"]:
                    raise HubError(self._round_busy(thread, speaker))
                post, notes = self._answer_round(thread, speaker, body, hand_to, post_type, re_, expected_revision,
                                                 conversation, resolve)
                return thread, post, notes
            if thread.round:  # the human replies: that ends the round first
                ended = self._close_round(thread, "human")
            hand_to = self._check_hand_to(speaker, hand_to, seats=thread.seats, thread_id=thread.id)
            self._check_agent_write(thread, speaker, expected_revision, conversation)
            post, notes = self._append_post(thread, speaker, body, hand_to, post_type, re_, resolve=resolve,
                                            conversation=conversation)
        return thread, post, ended + notes

    def _append_post(
        self, thread: Thread, author: str, body: str, hand_to: str, post_type: str, re_: str | None,
        *, resolve: bool = False, count_turn: bool = True, conversation: str | None = None, mark_read: bool = True,
        keep_round: bool = False,
    ) -> tuple[Post, list[str]]:
        """Append a post to `thread` and save it. The caller holds the lock and has checked the write rules.
        `count_turn=False` is for posts the hub itself writes (a work order's run report and review): they don't
        spend the thread's turn budget, and don't reset it either. `keep_round=True` (with hand_to the current
        `awaiting`) leaves an open review round as it is, like a joining note."""
        notes: list[str] = []
        meta = thread.meta
        if re_ and not thread.post(re_):
            raise HubError(f"Post {re_} doesn't exist in {thread.id}.")
        if author == HUMAN:
            meta["turns"] = 0
            if meta["status"] != "open":
                meta["status"] = "open"
                notes.append(f"{thread.id} reopened.")
        elif count_turn:
            meta["turns"] = int(meta.get("turns", 0)) + 1
            budget_hit = meta["turns"] >= int(meta.get("max_turns", self.max_turns))
            if budget_hit and not resolve and hand_to != HUMAN:
                notes.append(
                    f"Turn budget ({meta['max_turns']}) reached: the turn goes to human instead of {hand_to}."
                )
                hand_to = HUMAN

        post = Post(f"P-{len(thread.posts) + 1:03d}", author, hand_to, post_type, now(), body, re_)
        thread.posts.append(post)
        meta["awaiting"] = hand_to
        self._bump(thread, post.ts)
        if resolve:
            meta["status"] = "resolved"
            meta["resolved_by"] = author
        if post_type != JOIN and not keep_round:
            if ROUND_JOIN in hand_to:  # a hand-off to several opens a review round on this post
                meta["round"] = {"asker": author, "asked": hand_to.split(ROUND_JOIN), "question": post.id}
                self._round_path(thread.id).unlink(missing_ok=True)
            else:
                meta.pop("round", None)
        participants = meta.setdefault("participants", [])
        for name in (author, *hand_to.split(ROUND_JOIN)):
            if name != NOBODY and name not in participants:
                participants.append(name)
        self._save(thread)
        if conversation:
            writers = self.writers(thread.id)
            writers[post.id] = conversation
            self._save_state_json("writers", thread.id, writers)
        if mark_read:
            self._set_cursor(conversation or author, thread)
        return post, notes

    def set_seats(self, thread_id: str, seats: dict) -> Thread:
        """Declare the thread's seats (a human action): {name: {"provider", "about"}}, replacing the ones it had; {}
        removes them all. A seat that holds the turn can't be removed or moved to another provider. A chat that held
        a removed or moved seat no longer does."""
        declared = self._check_seats(seats)
        with self._lock():
            thread = self._load(thread_id)
            if thread.round:  # seats decide who may answer; changing them would change who is in the round
                raise HubError(f"{thread.id} is in a review round. End it first (End round in the app, or "
                               f"`llm-hub end-round {thread.id}`), then change the seats.")
            for awaiting in (thread.meta.get("awaiting") or "").split(ROUND_JOIN):
                if seat_of(awaiting) and f"{declared.get(seat_of(awaiting), {}).get('provider')}/{seat_of(awaiting)}" != awaiting:
                    raise HubError(f"The turn on {thread.id} is with the {seat_of(awaiting)} seat. Hand it to someone "
                                   "else before removing that seat or changing its provider.")
            old = thread.seats
            meta = {}
            for key, value in thread.meta.items():
                if key == "seats":
                    continue
                if key == "awaiting" and declared:
                    meta["seats"] = declared
                meta[key] = value
            thread.meta = meta
            holders = {seat: h for seat, h in self.seat_holders(thread.id).items()
                       if seat in declared and old.get(seat, {}).get("provider") == declared[seat]["provider"]}
            self._save_state_json("seats", thread.id, holders)
            self._bump(thread)
            self._save(thread)
        return thread

    def join_seat(self, thread_id: str, author: str, seat: str, context: str, *, conversation: str | None = None,
                  kind: str | None = None) -> tuple[Thread, Post, bool]:
        """A chat of `author` takes one of the thread's declared seats and posts its joining note: what it has read
        and what it knows that the other seats don't. The note is a post of type 'join' that keeps the turn where
        it was, doesn't spend the turn budget and doesn't count as the latest post for the follow-up rule. Taking a
        seat another chat holds is allowed (it was replaced); the note says so. The chat is shown the whole thread
        next time it reads. Returns (thread, note, took_over)."""
        if author == HUMAN:
            raise HubError("The human doesn't take seats; seats are for chats.")
        self._check_agent(author, "author")
        note = (context or "").strip()
        if not note:
            raise HubError("Pass `context`: what you've read and what you know that the other seats don't. It "
                           "becomes your joining note on the thread.")
        if len(note) > JOIN_NOTE_LIMIT:
            raise HubError(f"Keep the joining note under {JOIN_NOTE_LIMIT:,} characters. Put longer background in "
                           "the thread's context when it's your turn.")
        with self._lock():
            thread = self._load(thread_id)
            if thread.meta["status"] != "open":
                raise HubError(f"{thread.id} is {thread.meta['status']}. Only the human can reopen it.")
            seats = thread.seats
            if not seats:
                raise HubError(f"{thread.id} has no seats. Only the human declares them; without seats, just reply.")
            seat = seat_of(seat) or seat.strip()
            if seat not in seats:
                listed = ", ".join(f"{n} ({s['provider']}: {s['about']})" for n, s in seats.items())
                raise HubError(f"{thread.id} has no {seat!r} seat. Its seats: {listed}. Only the human adds seats.")
            if seats[seat]["provider"] != author:
                raise HubError(f"The {seat} seat on {thread.id} is for {seats[seat]['provider']}, not {author}.")
            mine = self.held_seat(thread.id, conversation)
            if mine == seat:
                raise HubError(f"This chat already holds the {seat} seat on {thread.id}. To see the whole thread "
                               "again, call read_thread with only_new=false.")
            if mine:
                raise HubError(f"This chat holds the {mine} seat on {thread.id}; a chat takes one seat per thread.")
            holders = self.seat_holders(thread.id)
            previous = holders.get(seat)
            speaker = thread.speaker(seat)
            head = f"Joined as **{seat}** ({seats[seat]['about']})."
            if previous:
                head += f" Took over the seat from the chat that joined in {previous.get('post') or 'an earlier post'}."
            post, _ = self._append_post(thread, speaker, f"{head}\n\n{note}", thread.meta["awaiting"], JOIN, None,
                                        count_turn=False, conversation=conversation, mark_read=False)
            holders[seat] = {"conversation": conversation, "kind": kind, "since": post.ts, "post": post.id}
            self._save_state_json("seats", thread.id, holders)
            self._clear_cursor(conversation or speaker, thread.id)  # a new chat in the seat reads the whole thread
        return thread, post, previous is not None

    def allow_turns(self, thread_id: str, n: int) -> Thread:
        """Let the agents post `n` more times before the turn comes back to the human (the runner's budget).
        A human action: it sets the thread's max_turns to the agent posts so far plus `n`."""
        if n < 1:
            raise HubError("Allow at least one turn.")
        with self._lock():
            thread = self.get(thread_id)
            if thread.meta["status"] != "open":
                raise HubError(f"{thread.id} is {thread.meta['status']}.")
            thread.meta["max_turns"] = int(thread.meta.get("turns", 0)) + n
            self._bump(thread)
            self._save(thread)
        return thread

    def update_summary(
        self, author: str, thread_id: str, summary: str, *, expected_revision: int | None = None,
        seat: str | None = None, conversation: str | None = None,
    ) -> Thread:
        self._check_agent(author, "author")
        with self._lock():
            thread = self._load(thread_id)
            author = self._writer(thread, author, seat, conversation)
            self._check_agent_write(thread, author, expected_revision, conversation)
            thread.summary = summary.strip()
            thread.meta["summary_by"] = author
            self._bump(thread)
            self._save(thread)
        return thread

    def update_context(
        self, thread_id: str, context: str, author: str, expected_revision: int | None = None, *,
        seat: str | None = None, conversation: str | None = None,
    ) -> Thread:
        """Replace the thread's pinned Context section (the handoff brief); an empty one removes it. Agents follow
        the posting rule: on their turn, or as a follow-up to their own latest post, against the current revision."""
        self._check_agent(author, "author")
        context = check_context(context)
        with self._lock():
            thread = self._load(thread_id)
            author = self._writer(thread, author, seat, conversation)
            self._check_agent_write(thread, author, expected_revision, conversation)
            thread.context = context
            if context:
                thread.meta["context_by"] = author
            else:
                thread.meta.pop("context_by", None)
            self._bump(thread)
            self._save(thread)
        return thread

    def resolve(
        self, author: str, thread_id: str, decision: str, *, expected_revision: int | None = None,
        seat: str | None = None, conversation: str | None = None,
    ) -> Thread:
        thread, _, _ = self.reply(
            author, thread_id, decision, NOBODY, "decision", expected_revision=expected_revision, resolve=True,
            seat=seat, conversation=conversation,
        )
        return thread

    # ---------- where threads came from ----------

    def record_origin(self, thread_id: str, agent: str, kind: str, session_id: str | None, cwd: str | None) -> None:
        """Remember which chat `agent` (an agent, or a seat as 'claude/backend') last wrote to the thread from (latest
        write wins), so a run can find that chat's saved transcript. Local state: `.state/origins/<thread>.json`."""
        path = self._origins_path(thread_id)
        with self._lock():
            try:
                thread = self.get(thread_id)
            except HubError:
                thread = None
            rnd = thread.round if thread else None
            if rnd and agent in rnd["asked"]:
                # A reviewer's chat holds its answer: a brief made from it now would show it to the others. Kept
                # with the answer and recorded when the round ends.
                data = self._round_file(thread.id, rnd["question"])
                for answer in data["answers"]:
                    if answer["author"] == agent:
                        answer["origin"] = {"kind": kind, "session_id": session_id, "cwd": cwd, "at": now()}
                        self._save_round_file(thread.id, data)
                return
            path.parent.mkdir(exist_ok=True)
            data = self.origins(thread_id)
            data[agent] = {"kind": kind, "session_id": session_id, "cwd": cwd, "at": now()}
            self._atomic_write(path, json.dumps(data, indent=2))

    def origins(self, thread_id: str) -> dict[str, dict]:
        """{agent: {"kind", "session_id", "cwd", "at"}} for each agent that wrote from a chat; {} when none did."""
        try:
            data = json.loads(self._origins_path(thread_id).read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    # ---------- work orders (see orders.py) ----------

    @property
    def orders_dir(self) -> Path:
        return self.root / "orders"

    def _order_path(self, order_id: str) -> Path:
        from .orders import normalize_order_id

        oid = normalize_order_id(order_id)
        matches = sorted(self.orders_dir.glob(f"{oid}*.md"))
        if not matches:
            raise HubError(f"Work order {oid} not found.")
        return matches[0]

    def order(self, order_id: str):
        """The work order with this ID (orders.WorkOrder)."""
        from .orders import parse_order

        path = self._order_path(order_id)
        return parse_order(path.read_text(), path)

    def orders(self, thread: str | None = None, status: str | None = None) -> list:
        """Work orders, oldest first; optionally only those from one thread or with one status."""
        from .orders import parse_order

        tid = normalize_thread_id(thread) if thread else None
        result = []
        for path in sorted(self.orders_dir.glob("W-*.md")) if self.orders_dir.is_dir() else []:
            try:
                order = parse_order(path.read_text(), path)
            except (HubError, OSError):
                continue
            if (tid is None or order.thread == tid) and (status is None or order.status == status):
                result.append(order)
        return result

    def _save_order(self, order, ts: str | None = None) -> None:
        order.revision += 1
        order.updated = ts or now()
        self._atomic_write(order.path, order.render())

    def _repository(self, value: str | None) -> str | None:
        """An existing folder for a work order: relative paths are taken from the project that holds the hub."""
        from .orders import resolve_repository

        path = resolve_repository(value, self.root.parent)
        if path is not None and not Path(path).is_dir():
            raise HubError(f"There's no folder at {path}. Give the repository's full path.")
        return path

    @staticmethod
    def _base_branch(value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}", value):
            raise HubError(f"{value!r} isn't a valid branch name.")
        return value

    def propose_order(
        self,
        author: str,
        thread_id: str,
        title: str,
        goal: str,
        check_command: str,
        check_description: str,
        *,
        agent: str | None = None,
        files: list[str] | None = None,
        repository: str | None = None,
        base_branch: str | None = None,
        turns: int | None = None,
        minutes: int | None = None,
        hand_to: str = HUMAN,
        expected_revision: int | None = None,
        seat: str | None = None,
        conversation: str | None = None,
    ):
        """Propose a work order from a thread and post a link to it there. Agents follow the posting rule (their turn
        or a follow-up, against the current revision). The order starts `proposed`: only the human can approve it.
        Returns (order, thread, post)."""
        from .orders import Budget, Check, WorkOrder, check_proposal, get_agent, new_order_id, order_filename

        self._check_agent(author, "author")
        check_proposal(title, goal, check_command, check_description, files, turns, minutes)
        spec = get_agent(self.root, (agent or "default").strip())
        repo = self._repository(repository) if repository else spec.repository
        branch = self._base_branch(base_branch) or spec.base_branch
        scope = [str(f).strip() for f in files or [] if str(f).strip()]
        with self._lock():
            thread = self._load(thread_id)
            author = self._writer(thread, author, seat, conversation)
            if thread.round:
                raise HubError(self._round_busy(thread, author))
            hand_to = self._check_hand_to(author, hand_to, seats=thread.seats, thread_id=thread.id)
            if ROUND_JOIN in hand_to:
                raise HubError("A work order proposal goes to one participant (usually 'human'), not to a round.")
            self._check_agent_write(thread, author, expected_revision, conversation)
            self.orders_dir.mkdir(exist_ok=True)
            oid = new_order_id(self.orders_dir)
            ts = now()
            order = WorkOrder(
                id=oid, title=title.strip(), thread=thread.id, goal=goal.strip(),
                check=Check(check_command.strip(), check_description.strip()), agent=spec.name, revision=0,
                files=scope, repository=repo, base_branch=branch,
                budget=Budget(turns or spec.max_turns, minutes or spec.max_minutes),
                proposed_by=author, proposed_in=f"P-{len(thread.posts) + 1:03d}", created=ts,
                path=self.orders_dir / order_filename(oid, title),
            )
            self._save_order(order, ts)
            where = order.repository or "a repository the human picks"
            body = (
                f"**Proposed work order {oid}: {order.title}**\n\n{order.goal}\n\n"
                f"- **Done when:** {order.check.description} (`{order.check.command}` exits 0)\n"
                f"- **Agent:** {order.agent} · **Repository:** {where}"
                + (f" · **Base branch:** {order.base_branch}" if order.base_branch else "")
                + ("\n- **Files in scope:** " + ", ".join(f"`{f}`" for f in scope) if scope else "")
                + f"\n\nNothing runs until the human approves it, in the LLM Hub app or with "
                  f"`llm-hub order approve {oid}`."
            )
            post, _ = self._append_post(thread, author, body, hand_to, "proposal", None, conversation=conversation)
            if post.id != order.proposed_in:  # can't happen under the lock; keep the record right if it ever does
                order.proposed_in = post.id
                self._save_order(order)
        return order, thread, post

    def approve_order(
        self,
        order_id: str,
        by: str,
        *,
        expected_revision: int | None = None,
        agent: str | None = None,
        repository: str | None = None,
        base_branch: str | None = None,
    ):
        """The human approves a proposed order, optionally choosing another agent, repository or base branch first.
        Only the human can: neither the MCP server nor a run has a way to call this as anyone else."""
        from .orders import (
            SOURCE_LABELS, agent_fingerprint, approval_digest, check_git_repository, check_revision, check_transition,
            get_agent,
        )

        if by != HUMAN:
            raise HubError("Only the human can approve a work order.")
        spec = get_agent(self.root, agent.strip()) if agent else None
        repo = self._repository(repository) if repository else None
        branch = self._base_branch(base_branch) if base_branch is not None else None
        with self._lock():
            order = self.order(order_id)
            check_revision(order, expected_revision)
            if order.status == "approved":
                # Approving again is only for an order whose agent changed (or that was approved before approvals
                # bound the agent); anything else about an approved order can't change.
                _, problem, again = self._approval_state(order)
                if problem is None:
                    raise HubError(f"{order.id} is already approved, and its agent hasn't changed.")
                if not again:
                    raise HubError(problem)
                if (repo and repo != order.repository) or (base_branch is not None and branch != order.base_branch):
                    raise HubError(f"Approving {order.id} again can only choose its agent. To change its folder or "
                                   f"branch, decline it and propose it again.")
            else:
                check_transition(order, "approved")
            if spec:
                order.agent = spec.name
            if repo:
                order.repository = repo
            if base_branch is not None:
                order.base_branch = branch
            if not order.repository:
                raise HubError(f"Choose the repository {order.id} should work in before approving it.")
            if not Path(order.repository).is_dir():
                raise HubError(f"There's no folder at {order.repository}. Choose another repository.")
            check_git_repository(order.repository, order.base_branch)
            in_effect = get_agent(self.root, order.agent)  # the agent this order will run with
            agent_print = agent_fingerprint(in_effect)
            ts = now()
            order.status, order.decided_by, order.decided_at = "approved", by, ts
            order.approved_agent = {"model": in_effect.model, "source": in_effect.source,
                                    "source_label": SOURCE_LABELS[in_effect.source], "fingerprint": agent_print}
            order.approved_digest = approval_digest(order, agent_print)
            self._save_order(order, ts)
            self._atomic_write(self._approval_path(order.id), json.dumps(
                {"id": order.id, "digest": order.approved_digest, "agent_fingerprint": agent_print,
                 "approved_by": by, "approved_at": ts}, indent=2))
        return order

    def _approval_path(self, order_id: str) -> Path:
        from .orders import normalize_order_id

        folder = self.state_dir / "approvals"
        folder.mkdir(exist_ok=True)
        return folder / f"{normalize_order_id(order_id)}.json"

    def _approval_state(self, order):
        """(agent in effect, problem, can approve again) for an approved order. No problem means the order and the
        agent in effect are exactly what the human approved, and the agent returned is the one to run."""
        from .orders import agent_fingerprint, approval_digest, get_agent

        try:
            kept = json.loads(self._approval_path(order.id).read_text())
            if not isinstance(kept, dict):
                kept = {}
        except (OSError, ValueError):
            kept = {}
        changed = (f"{order.id} changed after it was approved (its goal, check, agent, folder, branch, files or "
                   f"budget). Don't run it; approve it again from a fresh proposal.")
        if not order.approved_digest or not kept.get("digest"):
            return None, (f"{order.id} says it's approved, but the hub has no record of approving it. Don't run it; "
                          f"approve it again from a fresh proposal."), False
        approved_print = kept.get("agent_fingerprint")
        if not approved_print:  # approved before approvals bound the agent
            if not (order.approved_digest == kept["digest"] == approval_digest(order)):
                return None, changed, False
            return None, (f"{order.id} was approved before LLM Hub checked which agent runs it. Approve it again to "
                          f"run it with the {order.agent} agent as it is now."), True
        if not (order.approved_digest == kept["digest"] == approval_digest(order, approved_print)):
            return None, changed, False
        try:
            agent = get_agent(self.root, order.agent)
        except HubError as exc:
            return None, (f"The {order.agent} agent can't be used now ({exc}) Approve {order.id} again with another "
                          f"agent, or fix the agent."), True
        if agent_fingerprint(agent) != approved_print:
            return None, (f"The {order.agent} agent changed since you approved this order. Approve it again to run it "
                          f"with the agent as it is now."), True
        return agent, None, False

    def verify_approved_agent(self, order_id: str):
        """(order, agent) if the order is approved (or running) and both it and the agent in effect are still exactly
        what the human approved: the digest in the header and the hub's own copy in .state/approvals/ match the order
        and the agent's fingerprint. Run with the agent returned here, not one looked up again. Tamper-evidence
        only: it catches an edited order file or agent, not a process that rewrites every copy."""
        order = self.order(order_id)
        if order.status not in ("approved", "running"):
            raise HubError(f"{order.id} is {order.status}, not approved.")
        agent, problem, _ = self._approval_state(order)
        if problem:
            raise HubError(problem)
        return order, agent

    def verify_approved(self, order_id: str):
        """The order, if verify_approved_agent passes."""
        return self.verify_approved_agent(order_id)[0]

    def approval_problem(self, order) -> tuple[str | None, bool]:
        """For showing an approved order: (what's wrong, whether approving again fixes it), or (None, False)."""
        if order.status != "approved":
            return None, False
        _, problem, again = self._approval_state(order)
        return problem, again

    def decline_order(self, order_id: str, by: str, reason: str = "", *, expected_revision: int | None = None):
        """The human declines a proposed (or approved, not yet running) order."""
        from .orders import check_revision, check_transition

        if by != HUMAN:
            raise HubError("Only the human can decline a work order.")
        with self._lock():
            order = self.order(order_id)
            check_revision(order, expected_revision)
            check_transition(order, "declined")
            ts = now()
            order.status, order.decided_by, order.decided_at = "declined", by, ts
            order.decline_reason = reason.strip() or None
            self._save_order(order, ts)
        return order

    def update_order(
        self,
        order_id: str,
        *,
        expected_revision: int | None = None,
        status: str | None = None,
        report: str | None = None,
        pr_url: str | None = None,
        notes_loaded: list[str] | None = None,
        extra: dict | None = None,
    ):
        """Record a run's progress on an approved order (for the runner): status running → passed/failed →
        pr_opened, the run report, the pull request URL, the notes it loaded, and any extra fields. It can't approve
        or decline; those are `approve_order` and `decline_order`."""
        from .orders import check_revision, check_transition

        if status in ("approved", "declined", "proposed"):
            raise HubError(f"Use approve_order or decline_order; update_order can't make an order {status}.")
        with self._lock():
            order = self.order(order_id)
            check_revision(order, expected_revision)
            if status is not None:
                check_transition(order, status)
                order.status = status
            if report is not None:
                order.report = report
            if pr_url is not None:
                order.pr_url = pr_url
            if notes_loaded is not None:
                order.notes_loaded = [str(n) for n in notes_loaded]
            if extra:
                order.extra.update(extra)
            self._save_order(order)
        return order
