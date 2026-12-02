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
