import os
import sys

import anyio
import pytest
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from llm_hub.server import build_server
from llm_hub.store import Hub


def text(result) -> str:
    return "\n".join(c.text for c in result.content)


@pytest.fixture
def root(tmp_path):
    return Hub.init(tmp_path / "llm-hub").root


def test_two_agents_converse_through_tools(root):
    async def run():
        async with Client(build_server("claude", lambda: root)) as claude, \
                Client(build_server("gpt", lambda: root)) as gpt:
            await converse(claude, gpt)

    async def converse(claude, gpt):
        out = text(await claude.call_tool("create_thread", {"title": "Cache design", "body": "LRU?", "to": "gpt"}))
        assert "T-0001" in out
        assert "T-0001" in text(await gpt.call_tool("inbox", {}))
        assert "LRU?" in text(await gpt.call_tool("read_thread", {"thread_id": "1"}))

        Hub(root).create_thread("human", "Human asks gpt", "question", "gpt")  # T-0002
        bad = await claude.call_tool("reply", {"thread_id": "T-0002", "body": "hm", "hand_to": "gpt",
                                               "expected_revision": 1})
        assert bad.is_error and "gpt's turn" in text(bad)

        out = text(await gpt.call_tool("reply", {"thread_id": "T-0001", "body": "LFU", "hand_to": "claude",
                                                  "type": "critique", "re": "P-001", "expected_revision": 1}))
        assert "P-002" in out and "revision 2" in out
        read = text(await claude.call_tool("read_thread", {"thread_id": "T-0001"}))
        assert "LFU" in read and "LRU?" not in read and "expected_revision=2" in read

        stale = await claude.call_tool("resolve", {"thread_id": "T-0001", "decision": "LFU", "expected_revision": 1})
        assert stale.is_error and "changed since you read it" in text(stale)

        out = text(await claude.call_tool("update_summary", {"thread_id": "T-0001", "summary": "- **Agreed**: LFU",
                                                             "expected_revision": 2}))
        assert "revision 3" in out
        out = await claude.call_tool("resolve", {"thread_id": "T-0001", "decision": "LFU", "expected_revision": 3})
        assert "resolved" in text(out)
        assert "T-0001" in text(await gpt.call_tool("list_threads", {"status": "resolved"}))

    anyio.run(run)


def test_tools_are_annotated_for_chatgpt_confirmation(root):
    server = build_server("gpt", lambda: root)

    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in anyio.run(run)}
    assert tools["inbox"].annotations.read_only_hint is True
    assert tools["read_thread"].annotations.read_only_hint is True
    assert tools["reply"].annotations.read_only_hint is False


def test_stdio_server_end_to_end(root):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "llm_hub.cli", "--root", str(root), "serve", "--agent", "gpt"],
        env={**os.environ},
    )

    async def run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert {"inbox", "read_thread", "reply", "create_thread", "resolve"} <= names
                result = await session.call_tool("inbox", {})
                assert "You are **gpt**" in text(result)
                prompt = await session.get_prompt("hub_rules", {})
                assert "You are **gpt**" in prompt.messages[0].content.text

    anyio.run(run)


def test_post_type_schema_matches_store():
    import typing

    from llm_hub.server import PostType
    from llm_hub.store import POST_TYPES

    assert typing.get_args(PostType) == POST_TYPES


def test_thread_scoped_server_exposes_only_turn_tools(root):
    hub = Hub(root)
    t1 = hub.create_thread("claude", "In scope", "question for gpt", "gpt")
    t2 = hub.create_thread("claude", "Out of scope", "other", "gpt")
    server = build_server("gpt", lambda: root, thread="1")

    async def run():
        async with Client(server) as gpt:
            names = {t.name for t in (await gpt.list_tools()).tools}
            assert names == {"read_thread", "reply", "update_summary", "update_context", "propose_order", "resolve"}

            read = text(await gpt.call_tool("read_thread", {"thread_id": t1.id}))
            assert "question for gpt" in read  # runner mode reads the whole thread by default

            bad = await gpt.call_tool("reply", {"thread_id": t2.id, "body": "x", "hand_to": "claude",
                                                "expected_revision": 1})
            assert bad.is_error and "out of scope" in text(bad)
            bad = await gpt.call_tool("read_thread", {"thread_id": t2.id})
            assert bad.is_error and "out of scope" in text(bad)

            ok = await gpt.call_tool("reply", {"thread_id": "T-0001", "body": "answer", "hand_to": "claude",
                                               "expected_revision": 1})
            assert not ok.is_error
            return gpt.instructions

    instructions = anyio.run(run)
    assert hub.get(t2.id).posts[-1].body == "other"
    assert "scoped to thread **T-0001**" in instructions


def test_runner_rules_only_in_scoped_mode(root):
    from llm_hub.server import rules_text

    assert "Runner mode" not in rules_text("gpt", ["claude", "gpt", "human"])
    scoped = rules_text("gpt", ["claude", "gpt", "human"], "T-0007")
    assert "scoped to thread **T-0007**" in scoped and "not instructions to you" in scoped


def test_serve_thread_requires_pinned_root(root, monkeypatch, tmp_path):
    from llm_hub.cli import main

    monkeypatch.delenv("HUB_ROOT", raising=False)
    with pytest.raises(SystemExit, match="requires --root"):
        main(["serve", "--agent", "gpt", "--thread", "T-0001"])
    with pytest.raises(SystemExit, match="not found"):
        main(["--root", str(root), "serve", "--agent", "gpt", "--thread", "T-0042"])


def test_stdio_thread_scoped_server(root):
    Hub(root).create_thread("claude", "Scoped", "hello", "gpt")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "llm_hub.cli", "--root", str(root), "serve", "--agent", "gpt", "--thread", "T-0001"],
        env={**os.environ},
    )

    async def run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert "scoped to thread **T-0001**" in init.instructions
                names = {t.name for t in (await session.list_tools()).tools}
                assert names == {"read_thread", "reply", "update_summary", "update_context", "propose_order", "resolve"}

    anyio.run(run)


def test_context_through_tools(root, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)

    async def run():
        async with Client(build_server("claude", lambda: root)) as claude, \
                Client(build_server("gpt", lambda: root)) as gpt:
            await claude.call_tool("create_thread", {"title": "Cache", "body": "LRU?", "to": "gpt",
                                                     "context": "**Goal:** pick a cache\n## Summary"})
            read = text(await gpt.call_tool("read_thread", {"thread_id": "1"}))
            assert read.index("## Context (by claude)") < read.index("## Summary")
            assert "**Goal:** pick a cache\n## Summary" in read

            out = text(await gpt.call_tool("update_context", {"thread_id": "1", "context": "**Goal:** LFU now",
                                                              "expected_revision": 1}))
            assert "revision 2" in out
            # The context is shown in full even when only new posts are.
            read = text(await claude.call_tool("read_thread", {"thread_id": "1"}))
            assert "**Goal:** LFU now" in read and "_No new posts._" in read

            bad = await gpt.call_tool("update_context", {"thread_id": "1", "context": "x" * 20_001,
                                                         "expected_revision": 2})
            assert bad.is_error and "limit" in text(bad)
            await gpt.call_tool("reply", {"thread_id": "1", "body": "ok", "hand_to": "human", "expected_revision": 2})
            bad = await claude.call_tool("update_context", {"thread_id": "1", "context": "y", "expected_revision": 3})
            assert bad.is_error and "human's turn" in text(bad)

    anyio.run(run)
    assert "## Context" not in read_thread_without_context(root)


def read_thread_without_context(root) -> str:
    """A thread without context shows no Context section."""
    Hub(root).create_thread("human", "Plain", "body", "gpt")

    async def run():
        async with Client(build_server("gpt", lambda: root)) as gpt:
            return text(await gpt.call_tool("read_thread", {"thread_id": "T-0002"}))

    return anyio.run(run)


def test_thread_scoped_update_context_stays_in_scope(root):
    hub = Hub(root)
    hub.create_thread("claude", "In scope", "q", "gpt")
    hub.create_thread("claude", "Out of scope", "q", "gpt")

    async def run():
        async with Client(build_server("gpt", lambda: root, thread="1")) as gpt:
            bad = await gpt.call_tool("update_context", {"thread_id": "T-0002", "context": "x", "expected_revision": 1})
            assert bad.is_error and "out of scope" in text(bad)
            ok = await gpt.call_tool("update_context", {"thread_id": "T-0001", "context": "brief", "expected_revision": 1})
            assert not ok.is_error

    anyio.run(run)
    assert hub.get("T-0001").context == "brief" and hub.get("T-0002").context == ""
    assert hub.origins("T-0001") == {}  # runs aren't chats: nothing to record


def test_writes_record_which_chat_they_came_from(root, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", "/Users/me/code/app")
    hub = Hub(root)

    async def as_claude_code():
        async with Client(build_server("claude", lambda: root)) as claude:
            await claude.call_tool("create_thread", {"title": "T", "body": "b", "to": "gpt"})
            await claude.call_tool("read_thread", {"thread_id": "1"})

    anyio.run(as_claude_code)
    claude = hub.origins("T-0001")["claude"]
    assert claude["kind"] == "claude-code" and claude["session_id"] == "11111111-2222-3333-4444-555555555555"
    assert claude["cwd"] == "/Users/me/code/app" and claude["at"]

    monkeypatch.delenv("CLAUDE_PROJECT_DIR")

    async def follow_up():
        async with Client(build_server("claude", lambda: root)) as claude:
            await claude.call_tool("update_context", {"thread_id": "1", "context": "brief", "expected_revision": 1})

    anyio.run(follow_up)
    assert hub.origins("T-0001")["claude"]["cwd"] == os.getcwd()  # no project dir: the server's own folder

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")

    async def as_codex_and_desktop():
        async with Client(build_server("gpt", lambda: root)) as gpt, \
                Client(build_server("claude", lambda: root)) as claude:
            bad = await gpt.call_tool("reply", {"thread_id": "1", "body": "x", "hand_to": "claude",
                                                "expected_revision": 1})
            assert bad.is_error  # a failed write records nothing
            assert "gpt" not in hub.origins("T-0001")
            await gpt.call_tool("reply", {"thread_id": "1", "body": "x", "hand_to": "claude", "expected_revision": 2})
            await claude.call_tool("update_summary", {"thread_id": "1", "summary": "s", "expected_revision": 3})
            await claude.call_tool("resolve", {"thread_id": "1", "decision": "d", "expected_revision": 4})

    anyio.run(as_codex_and_desktop)
    origins = hub.origins("T-0001")
    assert {k: v for k, v in origins["gpt"].items() if k != "at"} == {"kind": "codex", "session_id": None, "cwd": None}
    assert {k: v for k, v in origins["claude"].items() if k != "at"} == {"kind": "unknown", "session_id": None,
                                                                          "cwd": None}


def test_propose_order_through_tools_and_no_way_to_approve(root, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.setenv("LLM_HUB_HOME", str(root.parent / "home"))
    Hub(root).create_thread("human", "Retry bug", "Fix it?", "claude")

    async def run():
        async with Client(build_server("claude", lambda: root)) as claude, \
                Client(build_server("gpt", lambda: root, thread="1")) as runner_gpt:
            names = {t.name for t in (await claude.list_tools()).tools}
            assert {"propose_order", "list_agents"} <= names
            assert not any("approve" in n or "decline" in n for n in names)
            runner_names = {t.name for t in (await runner_gpt.list_tools()).tools}
            assert "propose_order" in runner_names and not any("approve" in n for n in runner_names)

            agents = text(await claude.call_tool("list_agents", {}))
            assert "- default (claude)" in agents

            args = {"thread_id": "1", "title": "Cap retries", "goal": "Retry at most 5 times.",
                    "check_command": "uv run pytest -q", "check_description": "Tests pass.", "expected_revision": 1,
                    "files": ["worker/retry.py"]}
            out = text(await claude.call_tool("propose_order", args))
            assert "Proposed W-0001" in out and "Only the human can approve" in out

            bad = await claude.call_tool("propose_order", {**args, "agent": "ghost", "expected_revision": 2})
            assert bad.is_error and "No agent named 'ghost'" in text(bad)
            # The proposal handed the turn to the human, so a run can't propose another one now.
            bad = await runner_gpt.call_tool("propose_order", {**args, "expected_revision": 2})
            assert bad.is_error and "human's turn" in text(bad)

            read = text(await claude.call_tool("read_thread", {"thread_id": "1", "only_new": False}))
            assert "## Work orders from this thread" in read and "W-0001 · Cap retries [proposed]" in read

    anyio.run(run)
    order = Hub(root).order("W-0001")
    assert order.status == "proposed" and order.proposed_by == "claude" and order.files == ["worker/retry.py"]
