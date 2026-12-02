"""Brief a run from the chats that started its thread.

A thread is often opened from a long desktop chat (Claude Code, or ChatGPT/Codex desktop) that knows far more than the
thread says. A run's headless sessions see none of it. This module finds that chat's saved transcript, keeps only the
conversation (what the person and the assistant said, plus which files the chat read or edited), trims it to a budget,
redacts obvious secrets, and asks that agent's own CLI, with no tools, for a short brief. Both models then read both
briefs before their turns.

Where the chats are:
- Claude Code: `$CLAUDE_CONFIG_DIR` (default ~/.claude) `/projects/<folder slug>/<session id>.jsonl`. The hub server
  records the session ID it was started by (`Hub.origins`), so the file is found by name.
- Codex (ChatGPT desktop): `$CODEX_HOME` (default ~/.codex) `/sessions/YYYY/MM/DD/rollout-*.jsonl`. No session ID
  reaches the hub server, so the rollout is found by its llm-hub tool calls: one that names this thread by ID *and*
  title (thread IDs repeat across hubs), with a write to the thread close to the time the origin was recorded.

The runner's own sessions are never used: their IDs are in `.state/runs/*.sessions.json`, and Codex runner sessions
are also recognised by their first prompt. Everything is stored under `<hub>/.state/context/<thread>/`, which is local
and gitignored.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_BUDGET = 60_000  # characters of conversation kept for a brief (hub.yaml `chat_context_chars`)
MESSAGE_CAP = 8_000  # a single message longer than this (a pasted log, say) keeps its start and end
MATCH_WINDOW = timedelta(minutes=15)  # how far a Codex write may be from the recorded origin time
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
RUNNER_PROMPT_START = "It's your turn ("  # how every runner turn's prompt begins (runner.PROMPT)

# Wrappers the apps put around text that isn't the person's own words.
NOISE_TAGS = ("system-reminder", "task-notification", "local-command-caveat", "local-command-stdout",
              "local-command-stderr", "command-name", "command-message", "command-args", "bash-input", "bash-stdout",
              "bash-stderr", "user-prompt-submit-hook", "environment_context", "user_instructions", "turn_aborted",
              "side-sessions-event", "ci-monitor-event")
NOISE = re.compile(r"<(" + "|".join(map(re.escape, NOISE_TAGS)) + r")\b[^>]*>.*?</\1>", re.DOTALL)
FILE_TOOLS = {"Read": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "Write": "file_path",
              "NotebookEdit": "notebook_path"}


@dataclass
class Message:
    role: str  # "user" | "assistant" | "summary" (an app's own summary of an earlier part of the chat)
    text: str


@dataclass
class Transcript:
    kind: str  # "claude-code" | "codex"
    session_id: str
    path: Path
    messages: list[Message] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    @property
    def mtime(self) -> float:
        return self.path.stat().st_mtime


# ---------- where the apps keep their chats ----------

def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()


def claude_slug(cwd: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def find_claude(session_id: str | None, cwd: str | None = None, exclude: set[str] = frozenset()) -> Path | None:
    """The Claude Code transcript of `session_id`. The project folder's name is derived from the chat's folder, but
    the ID is searched for in every project folder rather than recomputed; if several hold it (the same ID reused
    from another folder), the one for `cwd` wins, else the biggest."""
    if not session_id or not UUID.match(session_id) or session_id in exclude:
        return None
    found = [p for p in (claude_home() / "projects").glob(f"*/{session_id}.jsonl") if p.is_file()]
    if not found:
        return None
    if cwd:
        for path in found:
            if path.parent.name == claude_slug(cwd):
                return path
    return max(found, key=lambda p: p.stat().st_size)


def _ts(value) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.astimezone()


def _hub_calls(path: Path):
    """(timestamp, tool, arguments, result text) of each llm-hub tool call in a Codex rollout."""
    with path.open(errors="replace") as fh:
        for line in fh:
            if '"McpToolCall"' not in line or "llm-hub" not in line:
                continue
            try:
                record = json.loads(line)
                item = record["payload"]["item"]
            except (ValueError, KeyError, TypeError):
                continue
            if item.get("type") != "McpToolCall" or item.get("server") != "llm-hub":
                continue
            args = item.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            yield _ts(record.get("timestamp")), item.get("tool"), args if isinstance(args, dict) else {}, \
                json.dumps(item.get("result") or "", ensure_ascii=False)


def _rollout_meta(path: Path) -> dict:
    with path.open(errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("type") == "session_meta":
                return record.get("payload") or {}
    return {}


def is_runner_rollout(path: Path) -> bool:
    """A session `llm-hub run` started: Codex `exec`, whose first message is the runner's turn prompt."""
    if _rollout_meta(path).get("source") != "exec":
        return False
    for message in _codex_messages(path, limit=1):
        return message.text.startswith(RUNNER_PROMPT_START)
    return False


def rollout_id(path: Path) -> str:
    """rollout-<time>-<id>.jsonl, or rollout-<time>-<base id>_<id>.jsonl for a session that continues another."""
    return path.stem.rsplit("_", 1)[-1][-36:]


def find_codex(thread_id: str, title: str, at: str | None, exclude: set[str] = frozenset(),
               max_days: int = 60) -> Path | None:
    """The Codex rollout of the desktop chat that wrote to `thread_id` at `at`. A rollout counts when one of its
    llm-hub calls shows this thread's ID and title together (create_thread, read_thread and inbox results do), and
    one of its writes to the thread falls within MATCH_WINDOW of `at`; the closest write wins."""
    when = _ts(at) if at else None
    if not when:
        return None
    root = codex_home() / "sessions"
    if not root.is_dir():
        return None
    write_tools = {"create_thread", "reply", "update_summary", "resolve", "update_context"}
    named = f"{thread_id} · {title}"
    oldest = (when - timedelta(days=max_days)).timestamp()
    best: tuple[timedelta, Path] | None = None
    for path in root.glob("*/*/*/rollout-*.jsonl"):
        try:
            if path.stat().st_mtime < when.timestamp() - MATCH_WINDOW.total_seconds() or path.stat().st_mtime < oldest:
                continue  # last written before the origin: it can't hold that write
        except OSError:
            continue
        if rollout_id(path) in exclude:
            continue
        titled, closest = False, None
        for ts, tool, args, result in _hub_calls(path):
            if named in result:
                titled = True
            created = tool == "create_thread" and f"Created {thread_id} " in result
            if ts and tool in write_tools and (args.get("thread_id") == thread_id or created):
                gap = abs(ts - when)
                closest = gap if closest is None else min(closest, gap)
        if titled and closest is not None and closest <= MATCH_WINDOW and (best is None or closest < best[0]):
            if not is_runner_rollout(path):
                best = (closest, path)
    return best[1] if best else None


# ---------- reading a transcript ----------

def _clean(text: str) -> str:
    return NOISE.sub("", text or "").strip()


def _merge(messages: list[Message]) -> list[Message]:
    """One message per speaker turn (the apps save one record per content block)."""
    merged: list[Message] = []
    for message in messages:
        if merged and merged[-1].role == message.role:
            merged[-1].text += "\n\n" + message.text
        else:
            merged.append(Message(message.role, message.text))
    return merged


def read_claude(path: Path) -> tuple[list[Message], list[str]]:
    """The person's messages and Claude's visible replies, in order, plus the files it read or edited. Tool calls
    and their output, thinking, images, subagents, system reminders and request records are dropped."""
    messages: list[Message] = []
    files: dict[str, None] = {}
    with path.open(errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            kind = record.get("type")
            if kind not in ("user", "assistant") or record.get("isSidechain") or record.get("isMeta"):
                continue
            content = (record.get("message") or {}).get("content")
            blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
            if kind == "user":
                origin = (record.get("origin") or {}).get("kind")
                if origin not in (None, "human") or record.get("turnOrigin") not in (None, "human"):
                    continue  # notifications and other text the app wrote itself
                text = "\n\n".join(_clean(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()
                if text:
                    messages.append(Message("summary" if record.get("isCompactSummary") else "user", text))
            else:
                for block in blocks:
                    if block.get("type") == "text" and (text := _clean(block.get("text", ""))):
                        messages.append(Message("assistant", text))
                    elif block.get("type") == "tool_use" and (key := FILE_TOOLS.get(block.get("name", ""))):
                        if isinstance(value := (block.get("input") or {}).get(key), str):
                            files[value] = None
    return _merge(messages), list(files)


def _codex_records(path: Path, depth: int = 0, until: int | None = None):
    """A rollout's records, starting with the history of the session it continues (`history_base`)."""
    with path.open(errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if until is not None and isinstance(record.get("ordinal"), int) and record["ordinal"] >= until:
                return
            if record.get("type") == "session_meta" and depth < 5:
                base = (record.get("payload") or {}).get("history_base") or {}
                if base.get("thread_id") and (base_path := _find_rollout(path, base["thread_id"])):
                    yield from _codex_records(base_path, depth + 1, base.get("end_ordinal_exclusive"))
            yield record


def _find_rollout(near: Path, rollout: str) -> Path | None:
    if not UUID.match(rollout):
        return None
    root = codex_home() / "sessions"
    for folder in (near.parent, root):
        found = sorted(p for p in folder.rglob(f"rollout-*{rollout}.jsonl") if p != near)
        if found:
            return found[0]
    return None


def _codex_messages(path: Path, limit: int | None = None):
    count = 0
    for record in _codex_records(path):
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        if record.get("type") != "response_item" or payload.get("type") != "message":
            continue
        role = payload.get("role")
        if role not in ("user", "assistant"):
            continue  # developer messages are the app's own instructions
        kinds = (payload.get("internal_chat_message_metadata_passthrough") or {}).get("content_item_kinds") or []
        parts = []
        for i, block in enumerate(payload.get("content") or []):
            if block.get("type") not in ("input_text", "output_text"):
                continue  # images
            kind = kinds[i] if i < len(kinds) else None
            if role == "user" and kind is not None and kind != "user.text":
                continue  # environment, skills and other context the app adds
            text = _clean(block.get("text", ""))
            if text and not (role == "user" and kind is None and text.startswith("<")):
                parts.append(text)
        if parts:
            yield Message(role, "\n\n".join(parts))
            count += 1
            if limit and count >= limit:
                return


def read_codex(path: Path) -> tuple[list[Message], list[str]]:
    """The person's messages and the assistant's visible replies, in order, plus the files it read or edited."""
    files: dict[str, None] = {}
    for record in _codex_records(path):
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        item = payload.get("item") or {} if payload.get("type") == "item_completed" else {}
        if item.get("type") == "CommandExecution":
            for parsed in item.get("parsed_cmd") or []:
                if parsed.get("type") == "read" and isinstance(parsed.get("path"), str):
                    files[parsed["path"]] = None
        elif item.get("type") == "FileChange" and isinstance(item.get("changes"), dict):
            files.update(dict.fromkeys(k for k in item["changes"] if isinstance(k, str)))
    return _merge(list(_codex_messages(path))), list(files)


def load(kind: str, session_id: str, path: Path) -> Transcript:
    messages, files = read_claude(path) if kind == "claude-code" else read_codex(path)
    return Transcript(kind, session_id, path, messages, files)


# ---------- trimming and redaction ----------

SECRETS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"),  # Anthropic and OpenAI keys
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # JWTs
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*"),
    re.compile(r"(?i)\b[a-z]+://[^\s:/@]+:[^\s@/]+@"),  # passwords in URLs
]
# `api_key = …`, `"password": "…"` and the like: keep the name, drop the value.
NAMED_SECRET = re.compile(
    r"(?i)((?:api[_-]?key|secret|token|passw(?:or)?d|client[_-]?secret|access[_-]?key)[\"']?\s*[:=]\s*[\"']?)"
    r"([^\s\"',;]{8,})")
REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    for pattern in SECRETS:
        text = pattern.sub(REDACTED, text)
    return NAMED_SECRET.sub(lambda m: m.group(1) + REDACTED, text)


def cap(text: str, limit: int = MESSAGE_CAP) -> str:
    """Keep a long message's start and end."""
    if len(text) <= limit:
        return text
    head, tail = text[: limit * 2 // 3], text[-(limit // 3):]
    return f"{head}\n\n[… {len(text) - len(head) - len(tail):,} characters cut …]\n\n{tail}"


SPEAKERS = {"user": "You", "summary": "Earlier conversation, as summarized by the app"}


def render(transcript: Transcript, budget: int = DEFAULT_BUDGET) -> str:
    """The conversation as markdown: the most recent messages that fit in `budget` characters (oldest dropped
    first, each capped at MESSAGE_CAP), secrets redacted."""
    assistant = "Claude" if transcript.kind == "claude-code" else "GPT"
    blocks: list[str] = []
    used = 0
    for message in reversed(transcript.messages):
        block = f"### {SPEAKERS.get(message.role, assistant)}\n\n{redact(cap(message.text))}\n"
        if blocks and used + len(block) > budget:
            break
        blocks.append(block)
        used += len(block)
    left_out = len(transcript.messages) - len(blocks)
    note = [f"_{left_out} earlier message{'s' if left_out != 1 else ''} left out to fit the budget._\n"] if left_out else []
    return "\n".join(note + list(reversed(blocks)))


# ---------- storage ----------

def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
