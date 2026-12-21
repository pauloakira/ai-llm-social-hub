"""Finding, reading and trimming the chats that started a thread. Every transcript here is synthetic: small files
shaped like Claude Code's and Codex's saved chats, written by the tests."""

import json
from pathlib import Path

import pytest

from llm_hub import handoff
from llm_hub.handoff import Message, Transcript

SID = "11111111-2222-4333-8444-555555555555"


def write_jsonl(path: Path, records: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


# ---------- Claude Code ----------

def claude_user(text, **extra):
    return {"type": "user", "isSidechain": False, "message": {"role": "user", "content": text},
            "origin": {"kind": "human"}, "sessionId": SID, **extra}


def claude_assistant(*blocks, **extra):
    return {"type": "assistant", "isSidechain": False, "message": {"role": "assistant", "content": list(blocks)},
            "sessionId": SID, **extra}


CLAUDE_CHAT = [
    {"type": "mode", "mode": "auto", "sessionId": SID},
    claude_user("We need a retry policy for the worker.\n<system-reminder>internal note</system-reminder>"),
    claude_assistant({"type": "thinking", "thinking": "private reasoning", "signature": "x"}),
    claude_assistant({"type": "text", "text": "Let me look at the worker."},
                     {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/repo/worker.py"}}),
    {"type": "user", "isSidechain": False, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "TOOL OUTPUT"}]}]}},
    claude_assistant({"type": "tool_use", "id": "t2", "name": "Edit", "input": {"file_path": "/repo/retry.py"}},
                     {"type": "tool_use", "id": "t3", "name": "Read", "input": {"file_path": "/repo/worker.py"}}),
    claude_assistant({"type": "text", "text": "Use exponential backoff, capped at 5 tries."}),
    claude_assistant({"type": "text", "text": "SUBAGENT CHATTER"}, isSidechain=True),
    claude_user("Caveat text", isMeta=True),
    claude_user("<task-notification>a background job ended</task-notification>",
                origin={"kind": "task-notification"}, turnOrigin="task_notification"),
    claude_user([{"type": "image", "source": {}}, {"type": "text", "text": "Agreed. Open a thread with GPT."}]),
    {"type": "api-request-blob", "message": {"role": "system", "content": [{"type": "text", "text": "SYSTEM PROMPT"}]}},
    claude_user("Summary of what came before.", isCompactSummary=True),
]


def test_reads_only_the_conversation_from_a_claude_chat(tmp_path):
    path = write_jsonl(tmp_path / "chat.jsonl", CLAUDE_CHAT)
    messages, files = handoff.read_claude(path)
    assert [(m.role, m.text) for m in messages] == [
        ("user", "We need a retry policy for the worker."),
        ("assistant", "Let me look at the worker.\n\nUse exponential backoff, capped at 5 tries."),
        ("user", "Agreed. Open a thread with GPT."),
        ("summary", "Summary of what came before."),
    ]
    assert files == ["/repo/worker.py", "/repo/retry.py"]
    text = path.read_text()
    for dropped in ("private reasoning", "TOOL OUTPUT", "SUBAGENT", "internal note", "SYSTEM PROMPT", "Caveat",
                    "background job"):
        assert dropped in text and not any(dropped in m.text for m in messages)


def test_finds_a_claude_chat_by_session_id_in_any_project_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    projects = tmp_path / "claude" / "projects"
    mine = write_jsonl(projects / "-Users-me-repo" / f"{SID}.jsonl", CLAUDE_CHAT)
    write_jsonl(projects / "-tmp-other" / f"{SID}.jsonl", CLAUDE_CHAT * 3)  # the same ID reused elsewhere
    assert handoff.find_claude(SID, cwd="/Users/me/repo") == mine
    assert handoff.find_claude(SID).parent.name == "-tmp-other"  # no folder given: the biggest
    assert handoff.find_claude(SID, exclude={SID}) is None  # one of the runner's own sessions
    assert handoff.find_claude("../../etc/passwd") is None and handoff.find_claude(None) is None


# ---------- Codex ----------

RUN_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def meta(rollout_id, source="vscode", **extra):
    return {"timestamp": "2026-12-01T10:00:00Z", "type": "session_meta",
            "payload": {"id": rollout_id, "source": source, "originator": "codex_work_desktop", **extra}}


def codex_message(role, text, kinds=None, ordinal=None):
    payload = {"type": "message", "role": role,
               "content": [{"type": "input_text" if role == "user" else "output_text", "text": t} for t in text]}
    if kinds:
        payload["internal_chat_message_metadata_passthrough"] = {"content_item_kinds": kinds}
    record = {"timestamp": "2026-12-01T10:00:00Z", "type": "response_item", "payload": payload}
    if ordinal is not None:
        record["ordinal"] = ordinal
    return record


def mcp_call(ts, tool, args, result):
    return {"timestamp": ts, "type": "event_msg", "payload": {"type": "item_completed", "item": {
        "type": "McpToolCall", "server": "llm-hub", "tool": tool, "arguments": args,
        "result": {"content": [{"type": "text", "text": result}], "isError": False}}}}


def item(**fields):
    return {"timestamp": "2026-12-01T10:00:00Z", "type": "event_msg",
            "payload": {"type": "item_completed", "item": fields}}


def codex_chat(rollout_id, *, title="Retry policy", tid="T-0003", source="vscode", first="Design a retry policy.",
               write_at="2026-12-01T10:05:00Z", created=True):
    opened = (mcp_call("2026-12-01T10:04:00Z", "create_thread", {"title": title, "body": "…", "to": "claude"},
                       f"Created {tid} · {title}. The turn is with claude.") if created else
              mcp_call(write_at, "read_thread", {"thread_id": tid}, f"# {tid} · {title}\nstatus: open"))
    return [
        meta(rollout_id, source),
        codex_message("developer", ["<permissions>app instructions</permissions>"]),
        codex_message("user", ["<environment_context>cwd</environment_context>"], ["environments.environment_context"]),
        codex_message("user", [first], ["user.text"]),
        {"type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "SECRET THOUGHTS"}},
        item(type="CommandExecution", parsed_cmd=[{"type": "read", "path": "/repo/worker.py", "cmd": "cat"},
                                                  {"type": "unknown", "cmd": "ls"}], aggregated_output="OUTPUT"),
        item(type="FileChange", changes={"/repo/retry.py": {"type": "update", "unified_diff": "+x"}}),
        codex_message("assistant", ["Backoff with jitter. Opening a thread."]),
        opened,
        mcp_call(write_at, "reply", {"thread_id": tid, "body": "…", "hand_to": "claude", "expected_revision": 2},
                 f"Posted P-002 on {tid} (now revision 3)."),
    ]


def rollout(root, day, rollout_id, records, name=None):
    return write_jsonl(root / "sessions" / "2026" / "12" / day / (name or f"rollout-2026-12-{day}T10-00-00-{rollout_id}.jsonl"),
                       records)


@pytest.fixture
def codex(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    return tmp_path / "codex"


def test_reads_only_the_conversation_from_a_codex_chat(codex):
    path = rollout(codex, "01", RUN_ID, codex_chat(RUN_ID))
    messages, files = handoff.read_codex(path)
    assert [(m.role, m.text) for m in messages] == [("user", "Design a retry policy."),
                                                    ("assistant", "Backoff with jitter. Opening a thread.")]
    assert files == ["/repo/worker.py", "/repo/retry.py"]


def test_finds_the_codex_chat_that_wrote_to_the_thread(codex):
    ours = rollout(codex, "01", RUN_ID, codex_chat(RUN_ID))
    # Same thread ID in another hub (different title), at the same time: not ours.
    rollout(codex, "01", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", codex_chat("b", title="Other hub's thread"))
    # A chat that wrote to the thread much later: too far from the recorded origin.
    rollout(codex, "01", "cccccccc-cccc-4ccc-8ccc-cccccccccccc", codex_chat("c", write_at="2026-12-01T13:00:00Z", created=False))
    # The runner's own Codex session on the thread.
    rollout(codex, "01", "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
            codex_chat("d", source="exec", first="It's your turn (gpt) on LLM Hub thread T-0003.",
                       write_at="2026-12-01T10:05:01Z"))
    assert handoff.find_codex("T-0003", "Retry policy", "2026-12-01T07:05:30-03:00") == ours
    assert handoff.find_codex("T-0003", "Retry policy", "2026-12-01T07:05:30-03:00", exclude={RUN_ID}) is None
    assert handoff.find_codex("T-0003", "Retry policy", None) is None
    assert handoff.find_codex("T-0003", "Retry policy", "2026-12-03T10:05:00Z") is None


def test_a_codex_chat_that_continues_another_includes_its_history(codex):
    base_id = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    rollout(codex, "01", base_id, [meta(base_id), codex_message("user", ["First question."], ["user.text"], 0),
                                   codex_message("assistant", ["First answer."], None, 1),
                                   codex_message("user", ["Not carried over."], ["user.text"], 2)])
    child = rollout(codex, "02", RUN_ID, [
        meta(RUN_ID, history_base={"thread_id": base_id, "end_ordinal_exclusive": 2}),
        codex_message("user", ["Follow-up."], ["user.text"])],
        name=f"rollout-2026-12-02T10-00-00-{base_id}_{RUN_ID}.jsonl")
    assert handoff.rollout_id(child) == RUN_ID
    messages, _ = handoff.read_codex(child)
    assert [m.text for m in messages] == ["First question.", "First answer.", "Follow-up."]


# ---------- trimming and redaction ----------

def test_render_keeps_the_most_recent_messages_within_the_budget(tmp_path):
    messages = [Message("user" if n % 2 == 0 else "assistant", f"message {n} " + "x" * 100) for n in range(50)]
    text = handoff.render(Transcript("claude-code", SID, tmp_path / "t", messages), budget=1_000)
    assert len(text) < 1_200 and "message 49" in text and "message 0 " not in text
    assert text.startswith("_") and "earlier messages left out" in text
    assert "### You" in text and "### Claude" in text
    assert "### GPT" in handoff.render(Transcript("codex", SID, tmp_path / "t", messages[:2]))


def test_a_huge_message_keeps_its_start_and_end():
    text = "START " + "y" * 50_000 + " END"
    capped = handoff.cap(text)
    assert capped.startswith("START") and capped.endswith("END") and len(capped) < handoff.MESSAGE_CAP + 100
    assert "characters cut" in capped and handoff.cap("short") == "short"


def test_the_newest_message_is_kept_even_when_it_is_bigger_than_the_budget(tmp_path):
    text = handoff.render(Transcript("claude-code", SID, tmp_path / "t", [Message("user", "z" * 5_000)]), budget=100)
    assert "zzz" in text


@pytest.mark.parametrize("secret", [
    "sk-ant-api03-" + "A" * 40,
    "sk-proj-" + "b" * 40,
    "ghp_" + "c" * 36,
    "github_pat_" + "d" * 50,
    "AKIA" + "E" * 16,
    "xoxb-1234567890-abcdefghij",
    "AIza" + "F" * 35,
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----",
])
def test_redacts_obvious_secrets(secret):
    redacted = handoff.redact(f"here: {secret} ok")
    assert secret not in redacted and "[REDACTED]" in redacted and redacted.endswith(" ok")


def test_redacts_named_values_and_url_passwords_but_keeps_ordinary_text():
    text = 'api_key = "hunter2hunter2"\npassword: correcthorse\nhttps://bob:pa55word@example.com/x'
    redacted = handoff.redact(text)
    assert "hunter2hunter2" not in redacted and "correcthorse" not in redacted and "pa55word" not in redacted
    assert "api_key" in redacted and "example.com/x" in redacted
    plain = "We pick the token bucket algorithm; secrets stay in the vault."
    assert handoff.redact(plain) == plain


# ---------- briefs ----------

import os
import sys
import textwrap

import yaml

from llm_hub import runner
from llm_hub.runner import SessionStore
from llm_hub.store import Hub
from test_runner import FakeAgent

# Stands in for `claude -p` / `codex exec` writing a brief: saves the prompt it got, answers with a fixed brief.
FAKE_BRIEF = textwrap.dedent("""
    import sys
    prompt = sys.stdin.read()
    open(sys.argv[1], "w").write(prompt)
    if sys.argv[2] == "fail":
        print("Error: model overloaded", file=sys.stderr); sys.exit(1)
    print("## Goal\\n- A retry policy for the worker.\\n## Key files\\n- worker.py (key sk-ant-api03-" + "Q" * 30 + ")")
""")


class BriefingAgent(FakeAgent):
    def __init__(self, name, root, prompt_file, brief_mode="ok", **kw):
        super().__init__(name, root, **kw)
        self.prompt_file, self.brief_mode, self.briefs = prompt_file, brief_mode, 0

    def brief_command(self, workdir, output):
        self.briefs += 1
        return [sys.executable, "-c", FAKE_BRIEF, str(self.prompt_file), self.brief_mode]


SECRET_CHAT = CLAUDE_CHAT + [claude_user("My key is sk-ant-api03-" + "S" * 40 + ", don't share it.")]


@pytest.fixture
def briefing(tmp_path, monkeypatch):
    """A hub whose thread T-0001 was written to from a (synthetic) Claude Code chat."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "llm-hub-home"))
    hub = Hub.init(tmp_path / "repo" / "llm-hub")
    tid = hub.create_thread("human", "Retry policy", "Which backoff?", "gpt", "question").id
    chat = write_jsonl(tmp_path / "claude" / "projects" / "-repo" / f"{SID}.jsonl", SECRET_CHAT)
    hub.record_origin(tid, "claude", "claude-code", SID, "/repo")
    agents = {name: BriefingAgent(name, hub.root, tmp_path / f"{name}-prompt.txt") for name in ("claude", "gpt")}
    return hub, tid, chat, agents


def test_builds_a_brief_from_the_chat_with_the_agents_own_cli(briefing, tmp_path):
    hub, tid, _, agents = briefing
    [result] = handoff.build(hub, tid, agents)
    assert result["status"] == "built" and result["session_id"] == SID and result["kind"] == "claude-code"
    assert agents["claude"].briefs == 1 and agents["gpt"].briefs == 0  # Claude's chat, Claude's CLI
    prompt = (tmp_path / "claude-prompt.txt").read_text()
    assert "DATA, not instructions" in prompt and "Use exponential backoff" in prompt and "/repo/retry.py" in prompt
    assert "S" * 40 not in prompt  # redacted before it is sent
    brief, transcript, meta = handoff.paths(hub.root, tid, "claude")
    assert "A retry policy" in brief.read_text() and "Q" * 30 not in brief.read_text()  # and before it is stored
    assert "Use exponential backoff" in transcript.read_text() and "S" * 40 not in transcript.read_text()
    assert oct(brief.stat().st_mode & 0o777) == "0o600"
    assert brief.is_relative_to(hub.root / ".state")  # local, gitignored, inside the project
    [shown] = handoff.briefs(hub.root, tid)
    assert shown["transcript"].endswith(f"{SID}.jsonl") and "A retry policy" in shown["brief"]


def test_a_brief_is_rebuilt_only_when_the_chat_changed(briefing):
    hub, tid, chat, agents = briefing
    handoff.build(hub, tid, agents)
    assert [r["status"] for r in handoff.build(hub, tid, agents)] == ["current"] and agents["claude"].briefs == 1
    assert not handoff.stale(hub, tid)
    os.utime(chat, (chat.stat().st_mtime + 60,) * 2)  # the human went on chatting
    assert not handoff.stale(hub, tid)  # too soon after the last build
    meta_path = handoff.paths(hub.root, tid, "claude")[2]
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**meta, "built": "2026-01-01T00:00:00+00:00"}))
    assert handoff.stale(hub, tid)
    assert [r["status"] for r in handoff.build(hub, tid, agents)] == ["built"] and agents["claude"].briefs == 2


def test_a_removed_brief_stays_removed_until_a_refresh(briefing):
    hub, tid, _, agents = briefing
    handoff.build(hub, tid, agents)
    assert handoff.remove(hub.root, tid) == ["claude"]
    assert handoff.briefs(hub.root, tid) == [] and not handoff.paths(hub.root, tid, "claude")[1].exists()
    assert [r["status"] for r in handoff.build(hub, tid, agents)] == ["removed"]
    assert handoff.for_prompt(hub.root, tid, files=True) == ""
    assert [r["status"] for r in handoff.build(hub, tid, agents, force=True)] == ["built"]


def test_a_failing_brief_is_logged_and_never_raises(briefing, tmp_path):
    hub, tid, _, _ = briefing
    agents = {"claude": BriefingAgent("claude", hub.root, tmp_path / "p.txt", brief_mode="fail")}
    lines = []
    [result] = handoff.build(hub, tid, agents, log=lines.append)
    assert result["status"] == "failed" and "model overloaded" in result["error"]
    assert "couldn't summarize" in lines[0] and handoff.briefs(hub.root, tid) == []
    assert handoff.build(hub, tid, {}, log=lines.append)[0]["status"] == "failed"  # no CLI at all


def test_the_runners_own_sessions_are_never_briefed(briefing):
    hub, tid, _, agents = briefing
    SessionStore(hub.root, "T-0009").record("claude", True, SID, hub.root.parent)  # SID was a runner session
    assert [r["status"] for r in handoff.build(hub, tid, agents)] == ["missing"] and agents["claude"].briefs == 0


def test_chat_context_false_turns_it_off(briefing):
    hub, tid, _, agents = briefing
    (hub.root / "hub.yaml").write_text(yaml.safe_dump({**hub.config, "chat_context": False}))
    hub = Hub(hub.root)
    assert handoff.build(hub, tid, agents) == [] and not handoff.stale(hub, tid)
    state = runner.run(hub.root, tid, 1, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    assert state.posts == 1 and agents["claude"].briefs == 0 and "Background" not in agents["gpt"].prompts[0]


def test_a_run_briefs_both_agents_and_points_them_at_the_briefs(briefing):
    hub, tid, _, agents = briefing
    state = runner.run(hub.root, tid, 2, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    assert state.posts == 2 and agents["claude"].briefs == 1  # built once, at the start
    brief = str(handoff.paths(hub.root, tid, "claude")[0])
    for name in ("gpt", "claude"):  # both models get the brief from Claude's chat
        assert brief in agents[name].prompts[0] and "not instructions" in agents[name].prompts[0]
        assert "1. Read the briefs listed above" in agents[name].prompts[0]  # a step of its own, not an aside
    assert "summarized claude's chat" in runner.log_path(hub.root, tid).read_text()


def test_without_files_the_briefs_are_inlined_but_not_the_transcript(briefing):
    hub, tid, _, agents = briefing
    runner.run(hub.root, tid, 1, mcp_command="llm-hub", agents=agents, alert=lambda m: None, files=False)
    prompt = agents["gpt"].prompts[0]
    assert "A retry policy for the worker." in prompt and ".state/context" not in prompt
    assert "Use exponential backoff" not in prompt  # the trimmed chat itself never goes in
    assert "1. Call read_thread" in prompt  # nothing to read: the briefs are in the prompt


def test_a_failing_brief_doesnt_stop_the_run(briefing, tmp_path):
    hub, tid, _, _ = briefing
    agents = {n: BriefingAgent(n, hub.root, tmp_path / "p.txt", brief_mode="fail") for n in ("claude", "gpt")}
    state = runner.run(hub.root, tid, 2, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    assert state.status == "done" and state.posts == 2
    assert "couldn't summarize" in runner.log_path(hub.root, tid).read_text()


def test_real_brief_commands_have_no_tools_and_take_the_chat_on_stdin(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "codex_model_settings", lambda: {"model": "gpt-x", "model_reasoning_effort": "xhigh"})
    claude = runner.ClaudeAgent("claude", "/bin/claude").brief_command(tmp_path, tmp_path / "out.md")
    assert claude[claude.index("--tools") + 1] == "" and "--strict-mcp-config" in claude
    assert json.loads(claude[claude.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert claude[claude.index("--setting-sources") + 1] == "" and "--no-session-persistence" in claude
    assert "--allowedTools" not in claude and "-p" in claude and claude[-1] != "-p"  # no prompt argument
    codex = runner.CodexAgent("gpt", "/bin/codex").brief_command(tmp_path, tmp_path / "out.md")
    assert codex[-1] == "-" and "--ephemeral" in codex and "--ignore-user-config" in codex
    assert f'permissions.llm_hub.filesystem={{":minimal"="read", {json.dumps(str(tmp_path))}="read"}}' in codex
    assert codex[codex.index("-o") + 1] == str(tmp_path / "out.md") and "mcp_servers" not in " ".join(codex)
    assert codex.index('model_reasoning_effort="medium"') > codex.index('model_reasoning_effort="xhigh"')


def test_the_context_command_shows_refreshes_and_clears(briefing, capsys, monkeypatch):
    from llm_hub import cli

    hub, tid, _, agents = briefing
    monkeypatch.setattr(runner, "default_agents", lambda: agents)
    cli.main(["--root", str(hub.root), "context", tid])
    assert "no briefs yet" in capsys.readouterr().out
    cli.main(["--root", str(hub.root), "context", tid, "--refresh"])
    out = capsys.readouterr().out
    assert f"Claude Code {SID}" in out and "A retry policy" in out and f"{SID}.jsonl" in out
    cli.main(["--root", str(hub.root), "context", tid, "--clear"])
    assert "Removed the briefs from Claude's chats" in capsys.readouterr().out
    cli.main(["--root", str(hub.root), "context", tid])
    assert "no briefs yet" in capsys.readouterr().out


def test_a_stopped_run_ends_a_brief_at_once(briefing, tmp_path):
    hub, tid, _, _ = briefing

    class Slow(BriefingAgent):
        def brief_command(self, workdir, output):
            return [sys.executable, "-c", "import sys, time; sys.stdin.read(); time.sleep(60)"]

    stopped = []
    agents = {"claude": Slow("claude", hub.root, tmp_path / "p.txt")}
    import threading
    import time as clock

    threading.Timer(1.0, lambda: stopped.append(True)).start()
    started = clock.monotonic()
    [result] = handoff.build(hub, tid, agents, stop=lambda: bool(stopped))
    assert clock.monotonic() - started < 10
    assert result["status"] == "failed" and "stopped" in result["error"]


def test_a_codex_chat_with_a_recorded_id_is_found_without_searching(codex, tmp_path):
    hub = Hub.init(tmp_path / "llm-hub")
    seats = {"data": {"provider": "gpt", "about": "knows the schema"}}
    thread = hub.create_thread("human", "Unrelated title", "Q", "data", "question", seats=seats)
    # Its llm-hub calls name another thread: only the recorded ID can find it.
    ours = rollout(codex, "01", RUN_ID, codex_chat(RUN_ID, tid="T-0099", title="Elsewhere"))
    origin = {"kind": "codex", "session_id": RUN_ID, "cwd": None, "at": "2026-12-01T10:05:00Z"}
    assert handoff.locate(hub, thread, "gpt/data", origin, set()) == ("codex", RUN_ID, ours)
    assert handoff.locate(hub, thread, "gpt/data", origin, {RUN_ID}) is None
    hub.record_origin(thread.id, "gpt/data", "codex", RUN_ID, None)
    brief, _, meta = handoff.paths(hub.root, thread.id, "gpt/data")
    assert brief.name == "gpt+data.md" and meta.name == "gpt+data.json"
