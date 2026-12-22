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


def test_a_stale_claude_code_server_exits_so_claude_code_starts_the_new_one(hub, record, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-1")
    exits = []

    async def run():
        server = build_server("claude", lambda: hub.root, build=Build.at_start(record), exit_soon=lambda: exits.append(1))
        async with Client(server) as claude:
            reinstall(record)
            out = await claude.call_tool("inbox", {})
            assert out.is_error and "call the same tool again" in text(out)

    anyio.run(run)
    assert exits == [1]


@pytest.mark.parametrize("agent", ["claude", "gpt", "gemini"])
def test_apps_that_dont_start_a_server_again_keep_it_and_get_the_message(hub, record, monkeypatch, agent):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    exits = []

    async def run():
        server = build_server(agent, lambda: hub.root, build=Build.at_start(record), exit_soon=lambda: exits.append(1))
        async with Client(server) as client:
            reinstall(record)
            out = await client.call_tool("inbox", {})
            assert out.is_error and "then ask me again" in text(out) and "call the same tool again" not in text(out)

    anyio.run(run)
    assert exits == []


# ---------- finding old servers: doctor and setup ----------

FAKE_TREE = {
    100: (1, "/Applications/Claude.app/Contents/MacOS/Claude"),
    101: (100, "/Applications/Claude.app/Contents/Helpers/disclaimer"),
    102: (101, "/opt/python/Python"),                                       # Claude desktop's server
    110: (101, "/Users/p/Library/Application Support/Claude/claude-code/claude.app/Contents/MacOS/claude"),
    111: (110, "/opt/python/Python"),                                       # a Code tab session's server
    200: (1, "/Applications/ChatGPT.app/Contents/MacOS/ChatGPT"),
    201: (200, "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"),
    202: (201, "/opt/python/Python"),                                       # ChatGPT's (Codex) server
    300: (1, "/Applications/Antigravity.app/Contents/MacOS/Antigravity"),
    301: (300, "/Applications/Antigravity.app/Contents/Resources/bin/language_server"),
    302: (301, "/opt/python/Python"),                                       # Antigravity's server
    400: (1, "/usr/local/bin/claude"),
    401: (400, "/opt/python/Python"),                                       # a run's server: left out
    402: (400, "/opt/python/Python"),                                       # started after the install
}
EXE = "/Users/p/.local/bin/llm-hub"
INSTALLED = 1_000_000.0


def fake_ps():
    def serve(agent, *extra):
        return ["/opt/python/Python", EXE, "serve", "--agent", agent, *extra]
    procs = {
        101: (INSTALLED - 500, ["/Applications/Claude.app/Contents/Helpers/disclaimer", "--pgroup", "--", EXE, "serve",
                                "--agent", "claude"]),  # the wrapper isn't a server
        102: (INSTALLED - 500, serve("claude")),
        111: (INSTALLED - 400, serve("claude")),
        202: (INSTALLED - 9000, serve("gpt")),
        302: (INSTALLED - 300, serve("gemini")),
        401: (INSTALLED - 100, serve("claude", "--thread", "T-0001", "--root", "/r")),
        402: (INSTALLED + 60, serve("claude")),
    }
    return FAKE_TREE, procs


def fake_record(tmp_path):
    record = tmp_path / "RECORD"
    record.write_text("x")
    os.utime(record, (INSTALLED, INSTALLED))
    return lambda exe: record if exe == EXE else None


def test_each_running_server_is_put_down_to_its_app():
    from llm_hub.servers import running_servers
    found = {s.pid: (s.agent, s.app) for s in running_servers(fake_ps)}
    assert found == {102: ("claude", "claude-desktop"), 111: ("claude", "claude-code"), 202: ("gpt", "codex"),
                     302: ("gemini", "antigravity"), 402: ("claude", "claude-code")}


def test_doctor_lists_the_apps_still_running_an_older_server(tmp_path):
    from llm_hub.doctor import stale_hub_servers
    from llm_hub.servers import stale_servers
    checks = stale_hub_servers(lambda: stale_servers(fake_ps, fake_record(tmp_path)))
    by_name = {c.name: c for c in checks}
    assert set(by_name) == {"Hub server · Claude desktop", "Hub server · a Claude Code session",
                            "Hub server · ChatGPT desktop or Codex", "Hub server · Antigravity"}
    assert all(c.status == "warn" for c in checks)
    assert by_name["Hub server · Claude desktop"].fix.startswith("Quit Claude desktop with Cmd+Q")
    assert "1 server for gpt" in by_name["Hub server · ChatGPT desktop or Codex"].detail
    assert stale_hub_servers(lambda: [])[0].status == "ok"
    assert stale_hub_servers(lambda: 1 / 0)[0].status == "skip"  # a failing ps doesn't break doctor


def test_setup_names_the_apps_to_restart(tmp_path, monkeypatch):
    from llm_hub import cli, servers
    record = fake_record(tmp_path)
    original = servers.stale_servers
    monkeypatch.setattr(servers, "stale_servers", lambda: original(fake_ps, record))
    text = cli._restart_text()
    assert "These apps still run the LLM Hub from before this update" in text
    assert "Claude desktop (1 server for claude" in text and "Antigravity (1 server for gemini" in text
    monkeypatch.setattr(servers, "stale_servers", lambda: [])
    assert "No app is running an older hub server" in cli._restart_text()
