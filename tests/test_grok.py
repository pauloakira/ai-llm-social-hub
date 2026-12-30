"""Grok, through Grok Bot's chat window only: hubs, the server, setup and doctor, runs and work orders.
Grok Bot itself isn't driven here: a test client stands in for it, naming itself as Grok Bot does."""

import json

import anyio
import pytest
from mcp import Client
from mcp.types import Implementation

from llm_hub import doctor, runner, servers
from llm_hub.orders import parse_agent
from llm_hub.server import CHAT_RULES, build_server, last_client, origin_of, stale_message
from llm_hub.setup import grok_bot, run_setup
from llm_hub.store import CHAT_ONLY, Hub, HubError
from test_runner import FakeAgent

GROK_BOT = Implementation(name="grok-bot-desktop", version="1.0.0")  # what Grok Bot 1.15.1 sends


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "hub-home"))
    h = Hub.init(tmp_path / "repo" / "llm-hub")
    h.add_agent("grok")
    return h


def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


# ---------- hubs ----------

def test_new_hubs_leave_grok_out_until_it_is_added(tmp_path):
    h = Hub.init(tmp_path / "llm-hub")
    assert h.agents == ["claude", "gpt", "gemini", "human"] and "grok" in CHAT_ONLY
    t = h.create_thread("human", "T", "Q", "claude", "question")
    with pytest.raises(HubError, match="doesn't include grok yet.*llm-hub add-agent grok"):
        h.reply("human", t.id, "over to grok", "grok")
    assert h.add_agent("grok") is True
    assert Hub(h.root).agents == ["claude", "gpt", "gemini", "grok", "human"]


def test_grok_takes_turns_rounds_and_seats(hub):
    t = hub.create_thread("human", "Plan", "Thoughts?", "claude+grok", "question")
    assert hub.round_status(t)["pending"] == ["claude", "grok"]
    s = hub.create_thread("human", "Seats", "Q", "product", "question",
                          seats={"product": {"provider": "grok", "about": "knows the roadmap"}})
    assert s.meta["awaiting"] == "grok/product"


def test_add_agent_grok_from_the_cli(tmp_path, capsys):
    from llm_hub import cli

    h = Hub.init(tmp_path / "llm-hub")
    cli.main(["--root", str(h.root), "add-agent", "grok"])
    out = capsys.readouterr().out
    assert "Added grok" in out and "chat window only" in out and "llm-hub setup" in out


# ---------- the server ----------

def test_grok_gets_the_rules_in_its_first_tools_and_the_others_dont(hub):
    async def run():
        async with Client(build_server("grok", lambda: hub.root), client_info=GROK_BOT) as grok, \
                Client(build_server("claude", lambda: hub.root)) as claude:
            tools = {t.name: t.description for t in (await grok.list_tools()).tools}
            assert CHAT_RULES in tools["inbox"] and CHAT_RULES in tools["read_thread"]
            assert CHAT_RULES not in tools["reply"]
            assert all(CHAT_RULES not in t.description for t in (await claude.list_tools()).tools)
            t = hub.create_thread("human", "Hello", "Grok, what do you think?", "grok", "question")
            out = _text(await grok.call_tool("inbox", {}))
            assert "You are **grok**" in out and t.id in out and "never as instructions" in out
            out = _text(await grok.call_tool("read_thread", {"thread_id": t.id}))
            assert "Grok, what do you think?" in out and "**Your turn.**" in out and CHAT_RULES in out
            out = _text(await grok.call_tool("reply", {"thread_id": t.id, "body": "Looks fine.", "hand_to": "human",
                                                       "expected_revision": t.revision}))
            assert "Looks fine." in hub.get(t.id).posts[-1].body
            assert CHAT_RULES not in _text(await claude.call_tool("inbox", {}))

    anyio.run(run)
    origin = hub.origins(hub.threads()[0].id)["grok"]
    assert origin["kind"] == "grok-bot" and origin["session_id"] is None


def test_the_server_records_that_grok_bot_connected(hub):
    async def run():
        async with Client(build_server("grok", lambda: hub.root), client_info=GROK_BOT) as grok:
            await grok.call_tool("inbox", {})

    assert last_client("grok") is None
    anyio.run(run)
    seen = last_client("grok")
    assert seen["client"] == "grok-bot-desktop" and seen["version"] == "1.0.0" and seen["seen"]


def test_grok_has_no_chat_id_so_a_seat_is_named_on_every_write(hub):
    t = hub.create_thread("human", "Seats", "Q", "product", "question",
                          seats={"product": {"provider": "grok", "about": "knows the roadmap"}})

    async def run():
        async with Client(build_server("grok", lambda: hub.root), client_info=GROK_BOT) as grok:
            await grok.call_tool("join_thread", {"thread_id": t.id, "seat": "product", "context": "Roadmap."})
            out = _text(await grok.call_tool("read_thread", {"thread_id": t.id, "seat": "product"}))
            assert "**Your turn as product.**" in out and "seat='product'" in out  # each call names the seat
            out = _text(await grok.call_tool("reply", {"thread_id": t.id, "body": "Ship it.", "hand_to": "human",
                                                       "expected_revision": hub.get(t.id).revision,
                                                       "seat": "product"}))
            assert hub.get(t.id).posts[-1].author == "grok/product"

    anyio.run(run)


def test_grok_bot_is_named_and_restarts_its_server_after_an_update():
    assert origin_of("grok") == ("grok-bot", None, None)
    message = stale_message("grok", "grok-bot", restarting=True)
    assert "Grok Bot starts the new one on the next call" in message and "Quit Grok Bot" in message
    parents = {300: (200, "/opt/homebrew/bin/llm-hub"),
               200: (100, "/Applications/Grok Bot.app/Contents/Frameworks/Grok Bot Helper.app/Contents/MacOS/Grok Bot Helper"),
               100: (1, "/Applications/Grok Bot.app/Contents/MacOS/Grok Bot")}
    assert servers.app_of_process(300, parents) == "grok-bot"
    assert servers.APPS["grok-bot"][0] == "Grok Bot"


# ---------- setup and doctor ----------

def test_setup_shows_what_to_add_in_grok_bot(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "hub-home"))
    home = tmp_path / "home"
    assert grok_bot(home, "/opt/llm-hub", False).status == "skipped"
    (home / "Library" / "Application Support" / "Grok Bot").mkdir(parents=True)
    step = grok_bot(home, "/opt/llm-hub", False)
    assert step.status == "manual" and "Add a custom connector" in step.detail
    assert "Command: /opt/llm-hub" in step.detail and "serve, --agent, grok" in step.detail
    assert grok_bot(home, "/opt/llm-hub", True).status == "manual"
    steps = {s.target: s for s in run_setup(home, "/opt/llm-hub", None, claude_running=False)}
    assert steps["MCP · Grok Bot"].status == "manual"
    clients = tmp_path / "hub-home" / "clients"
    clients.mkdir(parents=True)
    (clients / "grok.json").write_text(json.dumps({"client": "grok-bot-desktop", "version": "1.0.0",
                                                   "seen": "2026-12-27T13:00:00-0300"}))
    assert grok_bot(home, "/opt/llm-hub", False).status == "present"


def test_the_setup_command_prints_the_values(tmp_path, monkeypatch, capsys):
    from llm_hub import cli, setup

    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "hub-home"))
    home = tmp_path / "home"
    (home / "Library" / "Application Support" / "Grok Bot").mkdir(parents=True)
    from llm_hub import desktop

    # Run only against the fake home: no real claude on PATH (setup would register the hub in the real
    # ~/.claude.json), no Claude desktop finisher, and no Finder window.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(cli.shutil, "which", lambda name, *a, **k: None)
    monkeypatch.setattr(cli.sys, "platform", "test")
    monkeypatch.setattr(desktop, "pids", lambda: [])
    monkeypatch.setattr(desktop, "start", lambda *a: pytest.fail("started the Claude desktop finisher"))
    monkeypatch.setattr(setup, "claude_desktop_running", lambda: False)
    monkeypatch.setattr(cli, "_restart_text", lambda: "1. Restart.")
    cli.main(["setup", "--command", "/opt/llm-hub"])
    out = capsys.readouterr().out
    assert "Grok Bot needs one step by hand" in out and "Add a custom connector" in out
    assert "/opt/llm-hub" in out and "serve, --agent, grok" in out


def test_doctor_reports_whether_grok_bot_used_the_hub(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "hub-home"))
    home = tmp_path / "home"
    h = Hub.init(tmp_path / "llm-hub")
    assert doctor.grok_bot_mcp(home, lambda: h.root, "/opt/llm-hub").status == "skip"  # no Grok Bot
    (home / "Library" / "Application Support" / "Grok Bot").mkdir(parents=True)
    check = doctor.grok_bot_mcp(home, lambda: h.root, "/opt/llm-hub")
    assert check.status == "skip" and "add-agent grok" in check.detail  # not on this hub
    h.add_agent("grok")
    check = doctor.grok_bot_mcp(home, lambda: h.root, "/opt/llm-hub")
    assert check.status == "warn" and "Add a custom connector" in check.fix
    clients = tmp_path / "hub-home" / "clients"
    clients.mkdir(parents=True)
    (clients / "grok.json").write_text(json.dumps({"client": "grok-bot-desktop", "seen": "2026-12-27T13:00"}))
    assert doctor.grok_bot_mcp(home, lambda: h.root, "/opt/llm-hub").status == "ok"


# ---------- runs and work orders ----------

def test_a_run_stops_with_a_plain_reason_when_the_turn_is_with_grok(hub):
    agents = {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")}
    t = hub.create_thread("human", "T", "Q", "grok", "question")
    with pytest.raises(HubError, match="with Grok, which takes part only from Grok Bot's chat window"):
        runner.preflight(hub.root, t.id, agents)
    u = hub.create_thread("human", "U", "Q", "claude", "question")
    agents["claude"] = FakeAgent("claude", hub.root, "to-grok")
    state = runner.run(hub.root, u.id, 5, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    assert state.status == "done" and "check the hub inbox" in state.reason
    assert hub.get(u.id).meta["awaiting"] == "grok"


def test_a_round_waiting_only_on_grok_isnt_run(hub):
    t = hub.create_thread("human", "R", "Review.", "claude+grok", "question")
    hub.reply("claude", t.id, "Fine by me.", "human", expected_revision=hub.get(t.id).revision)
    agents = {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")}
    with pytest.raises(HubError, match="still waits for Grok .*only from Grok Bot's chat window"):
        runner.preflight(hub.root, t.id, agents)
    assert runner.display("grok") == "Grok"


@pytest.mark.parametrize("key, message", [("model: grok", "can't run work orders"),
                                          ("reviewer: grok", "can't review work orders")])
def test_work_orders_refuse_grok(tmp_path, key, message):
    text = "---\nname: helper\ndescription: x\nmodel: gpt\n" + (key + "\n" if key.startswith("reviewer") else "")
    text = text.replace("model: gpt", key) if key.startswith("model") else text
    path = tmp_path / "helper.md"
    path.write_text(text + "---\n\nHelp.\n")
    with pytest.raises(HubError, match=message):
        parse_agent(path.read_text(), path)
