"""A hub server that outlives an update refuses to act with old code, and says what to restart."""

import os
import time

import anyio
import pytest
from mcp import Client

from llm_hub.build import Build, install_record_for
from llm_hub.server import build_server, stale_message
from llm_hub.store import Hub


def text(result) -> str:
    return "\n".join(c.text for c in result.content)


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "repo" / "llm-hub")


@pytest.fixture
def record(tmp_path):
    path = tmp_path / "tool" / "lib" / "python3.12" / "site-packages" / "llm_hub-0.1.0.dist-info" / "RECORD"
    path.parent.mkdir(parents=True)
    path.write_text("llm_hub/server.py,sha256=old,100\n")
    return path


def reinstall(record, content="llm_hub/server.py,sha256=new,101\n"):
    """What `uv tool install --reinstall` does to the RECORD: a new file with new hashes."""
    tmp = record.with_name("RECORD.new")
    tmp.write_text(content)
    os.replace(tmp, record)


def test_a_build_notices_a_reinstall_but_not_a_touch(record):
    build = Build.at_start(record)
    assert not build.changed()
    reinstall(record, record.read_text())  # same files reinstalled: not an update
    assert not build.changed()
    reinstall(record)
    assert build.changed()
    reinstall(record, "llm_hub/server.py,sha256=old,100\n")  # once stale, a server stays stale
    assert build.changed()


def test_a_record_missing_mid_reinstall_counts_as_changed_for_that_call(record):
    build = Build.at_start(record)
    saved = record.read_text()
    record.unlink()
    assert build.changed()
    record.write_text(saved)
    assert not build.changed()


def test_no_install_means_no_check():
    assert not Build(None, None).changed()


def test_the_check_is_cheap(record):
    build = Build.at_start(record)
    start = time.perf_counter()
    for _ in range(1000):
        build.changed()
    assert (time.perf_counter() - start) / 1000 < 0.001  # well under a millisecond a call


def test_a_stale_server_refuses_reads_and_writes_and_says_what_to_restart(hub, record, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    t = hub.create_thread("human", "Cache", "LRU?", "claude", "question")

    async def run():
        async with Client(build_server("claude", lambda: hub.root, build=Build.at_start(record))) as claude:
            assert "LRU?" in text(await claude.call_tool("read_thread", {"thread_id": t.id}))
            reinstall(record)
            before = hub.get(t.id).path.read_text()
            for name, args in (("inbox", {}), ("read_thread", {"thread_id": t.id}), ("search", {"query": "LRU"}),
                               ("list_threads", {}),
                               ("reply", {"thread_id": t.id, "body": "Old code.", "hand_to": "gpt",
                                          "expected_revision": t.revision})):
                result = await claude.call_tool(name, args)
                assert result.is_error and "LLM Hub was updated" in text(result), name
                assert "Quit Claude desktop with Cmd+Q" in text(result)
            assert hub.get(t.id).path.read_text() == before  # nothing was written

    anyio.run(run)


def test_an_unchanged_server_works_as_before(hub, record):
    t = hub.create_thread("human", "Cache", "LRU?", "claude", "question")

    async def run():
        async with Client(build_server("claude", lambda: hub.root, build=Build.at_start(record))) as claude:
            out = text(await claude.call_tool("reply", {"thread_id": t.id, "body": "LRU.", "hand_to": "gpt",
                                                        "expected_revision": t.revision}))
            assert "Posted P-002" in out

    anyio.run(run)


def test_a_run_server_is_never_refused_mid_turn(hub, record):
    """Thread-scoped servers start fresh each turn: an update during a turn mustn't stop the turn."""
    t = hub.create_thread("human", "Cache", "LRU?", "claude", "question")

    async def run():
        server = build_server("claude", lambda: hub.root, thread=t.id, build=Build.at_start(record))
        async with Client(server) as claude:
            reinstall(record)
            out = text(await claude.call_tool("reply", {"thread_id": t.id, "body": "LRU.", "hand_to": "gpt",
                                                        "expected_revision": t.revision}))
            assert "Posted P-002" in out

    anyio.run(run)


@pytest.mark.parametrize("agent, kind, says", [
    ("claude", "unknown", "Quit Claude desktop with Cmd+Q"),
    ("claude", "claude-code", "Start a new Claude Code session"),
    ("gpt", "codex", "Quit ChatGPT desktop"),
    ("gemini", "antigravity", "Quit Antigravity"),
    ("gpt", "unknown", "Quit this app and open it again"),
])
def test_the_message_names_the_app(agent, kind, says):
    message = stale_message(agent, kind)
    assert says in message and "Don't retry" in message


def test_the_record_of_an_installed_executable(record):
    bin_dir = record.parents[4] / "bin"
    bin_dir.mkdir()
    (bin_dir / "llm-hub").write_text("#!/bin/sh\n")
    link = record.parents[5] / "llm-hub"
    link.symlink_to(bin_dir / "llm-hub")
    assert install_record_for(str(link)) == record
    assert install_record_for(str(record.parents[5] / "nowhere" / "llm-hub")) is None
