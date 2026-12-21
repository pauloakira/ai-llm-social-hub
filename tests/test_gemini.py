"""Gemini (Antigravity) as a third agent: hubs, setup checks, the server, runs and the limits on work orders."""

import json

import pytest
import yaml

from llm_hub import doctor
from llm_hub.store import Hub, HubError


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "llm-hub", max_turns=6)


def legacy(tmp_path, config: dict | None = None) -> Hub:
    """A hub made before Gemini: its hub.yaml lists claude and gpt (or names no agents at all)."""
    root = tmp_path / "old" / "llm-hub"
    root.mkdir(parents=True)
    (root / "hub.yaml").write_text(yaml.safe_dump(config if config is not None else
                                                  {"agents": ["claude", "gpt", "human"], "max_turns": 8}))
    return Hub(root)


# ---------- hubs ----------

def test_new_hubs_list_gemini_and_it_takes_turns(hub):
    assert hub.agents == ["claude", "gpt", "gemini", "human"]
    t = hub.create_thread("human", "Three", "Who first?", "gemini", "question")
    t, _, _ = hub.reply("gemini", t.id, "Me.", "claude", expected_revision=t.revision)
    assert t.meta["awaiting"] == "claude" and "gemini" in t.meta["participants"]


@pytest.mark.parametrize("config", [None, {"max_turns": 5}])
def test_an_older_hub_keeps_its_two_agents_until_gemini_is_added(tmp_path, config):
    old = legacy(tmp_path, config)
    assert old.agents == ["claude", "gpt", "human"]
    t = old.create_thread("human", "Topic", "Hi", "claude", "question")
    with pytest.raises(HubError, match="doesn't include gemini yet.*llm-hub add-agent gemini"):
        old.reply("gemini", t.id, "hello", "human", expected_revision=t.revision)
    with pytest.raises(HubError, match="doesn't include gemini yet"):
        old.reply("human", t.id, "over to gemini", "gemini")

    assert old.add_agent("gemini") is True
    assert old.add_agent("gemini") is False
    again = Hub(old.root)
    assert again.agents == ["claude", "gpt", "gemini", "human"]
    if config:
        assert again.max_turns == 5  # the rest of hub.yaml is kept
    old.reply("human", t.id, "over to gemini", "gemini")
    with pytest.raises(HubError, match="LLM Hub can add"):
        old.add_agent("grok")


def test_gemini_seats_and_agent_names_stay_reserved(tmp_path, hub):
    t = hub.create_thread("human", "Seats", "Q", "web", "question",
                          seats={"web": {"provider": "gemini", "about": "has read the web app"}})
    assert t.meta["awaiting"] == "gemini/web"
    old = legacy(tmp_path)  # even where gemini isn't an agent yet, a seat can't take its name
    with pytest.raises(HubError, match="can't be a seat name"):
        old.create_thread("human", "Seats", "Q", "gemini", "question",
                          seats={"gemini": {"provider": "claude", "about": "x"}})
    with pytest.raises(HubError, match="needs a provider: claude, gpt"):
        old.create_thread("human", "Seats", "Q", "web", "question",
                          seats={"web": {"provider": "gemini", "about": "x"}})


def test_add_agent_from_the_cli(tmp_path, capsys):
    from llm_hub import cli

    old = legacy(tmp_path)
    cli.main(["--root", str(old.root), "add-agent", "gemini"])
    assert "Added gemini" in capsys.readouterr().out
    assert Hub(old.root).agents == ["claude", "gpt", "gemini", "human"]
    cli.main(["--root", str(old.root), "add-agent", "gemini"])
    assert "already on" in capsys.readouterr().out


# ---------- the server ----------

def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


def test_antigravity_chats_are_told_apart_by_their_conversation_id(hub, monkeypatch):
    """Antigravity sends `antigravity.google/conversation_id` (and the root conversation, for subagents) in every
    call's _meta, even when the server inherited a Claude Code session's variables."""
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "11111111-1111-4111-8111-111111111111")
    seats = {"web": {"provider": "gemini", "about": "has read the web app"},
             "infra": {"provider": "gemini", "about": "has read the deploy scripts"}}
    t = hub.create_thread("human", "Deploy", "Does the app need a new env var?", "web", "question", seats=seats)
    one = {"antigravity.google/conversation_id": "a604dfcc-0000-4000-8000-00000000000a",
           "antigravity.google/root_conversation_id": "a604dfcc-0000-4000-8000-00000000000a"}
    two = {"antigravity.google/conversation_id": "a604dfcc-0000-4000-8000-00000000000b",
           "antigravity.google/root_conversation_id": "a604dfcc-0000-4000-8000-00000000000b"}
    sub = {"antigravity.google/conversation_id": "a604dfcc-0000-4000-8000-0000000000ff",  # a subagent of chat one
           "antigravity.google/root_conversation_id": "a604dfcc-0000-4000-8000-00000000000a"}

    async def run():
        async with Client(build_server("gemini", lambda: hub.root)) as gemini:
            call = lambda name, args, meta: gemini.call_tool(name, args, meta=meta)  # noqa: E731
            out = _text(await call("inbox", {}, one))
            assert "You are **gemini**" in out and "agents: claude, gpt, gemini" in out
            await call("join_thread", {"thread_id": t.id, "seat": "web", "context": "Read the web app."}, one)
            await call("join_thread", {"thread_id": t.id, "seat": "infra", "context": "Read the deploy."}, two)
            out = _text(await call("reply", {"thread_id": t.id, "body": "Yes: API_URL.", "hand_to": "infra",
                                             "expected_revision": 3}, sub))
            assert "The turn is with gemini/infra" in out
            out = _text(await call("read_thread", {"thread_id": t.id}, two))
            assert "Yes: API_URL." in out and "**Your turn as infra.**" in out

    anyio.run(run)
    origin = hub.origins(t.id)["gemini/web"]
    assert origin["kind"] == "antigravity" and origin["session_id"].endswith("0a")


# ---------- doctor ----------

def test_doctor_checks_antigravity(tmp_path, monkeypatch):
    from llm_hub.setup import run_setup

    home = tmp_path / "home"
    assert doctor.antigravity_mcp(home, "/opt/llm-hub").status == "skip"
    (home / ".gemini" / "config").mkdir(parents=True)
    check = doctor.antigravity_mcp(home, "/opt/llm-hub")
    assert check.status == "fail" and "llm-hub setup" in check.fix
    run_setup(home, "/opt/llm-hub", None, claude_running=False)
    monkeypatch.setattr(doctor, "_serving", lambda agent: False)
    assert doctor.antigravity_mcp(home, "/opt/llm-hub").status == "ok"
    path = home / ".gemini/config/mcp_config.json"
    cfg = json.loads(path.read_text())
    cfg["mcpServers"]["llm-hub"]["disabled"] = True
    path.write_text(json.dumps(cfg))
    check = doctor.antigravity_mcp(home, "/opt/llm-hub")
    assert check.status == "fail" and "agy mcp enable llm-hub" in check.fix
    skill = next(c for c in doctor.installed_skills(home) if c.name == "skill · Antigravity")
    assert skill.status == "ok"


def test_doctor_skips_gemini_runs_when_antigravity_isnt_installed():
    class Missing:
        exe = None
        optional = True

        def login_problem(self):
            return "Antigravity's command-line tool isn't installed."

    [check] = doctor.runner_agents({"gemini": Missing()})
    assert check.name == "runner · Gemini" and check.status == "skip"


# ---------- work orders ----------

def test_work_order_agents_cant_use_gemini_yet(tmp_path):
    from llm_hub.orders import parse_agent

    text = "---\nname: web\ndescription: Fixes the web app.\nmodel: gemini\n---\nDo the work.\n"
    with pytest.raises(HubError, match="Gemini \\(Antigravity\\) can't run work orders yet"):
        parse_agent(text, tmp_path / "web.md")


# ---------- runs ----------

def test_agy_turn_command_is_scoped_and_locked_down(tmp_path, monkeypatch):
    from llm_hub.runner import RUN_SERVER, AgyAgent, Session

    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("LLM_HUB_GEMINI_MODEL", raising=False)
    agent = AgyAgent("gemini", "/bin/agy")
    repo = tmp_path / "repo"
    mcp_cmd = ["/opt/llm-hub", "--root", str(repo / "llm-hub"), "serve", "--agent", "gemini", "--thread", "T-0007"]
    cmd = agent.command("Your turn.", mcp_cmd, repo, files=True, session=Session(None))
    workspace = agent.launch_dir(repo, True, mcp_cmd)
    assert workspace != repo and workspace.parent == tmp_path / "home" / "agy-runs"
    config = json.loads((workspace / ".agents" / "mcp_config.json").read_text())
    assert config == {"mcpServers": {RUN_SERVER: {"command": "/opt/llm-hub", "args": mcp_cmd[1:]}}}
    assert cmd[:3] == ["/bin/agy", "-p", "Your turn."] and "--no-server" in cmd
    assert cmd[cmd.index("--add-dir") + 1] == str(repo) and "--conversation" not in cmd and "--model" not in cmd
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert settings["agentMode"] == "" and settings["allowNonWorkspaceAccess"] is False
    assert sorted(settings["permissions"]["allow"]) == sorted(
        f"mcp(llm-hub-run/{t})" for t in ("read_thread", "reply", "update_summary", "update_context", "propose_order",
                                          "resolve"))
    assert set(settings["permissions"]["deny"]) == {"mcp(llm-hub/*)", "write_file(*)", "command(*)", "read_url(*)",
                                                     "execute_url(*)"}

    # No files: no project in the workspace; another thread gets a workspace of its own; resuming; a chosen model.
    monkeypatch.setenv("LLM_HUB_GEMINI_MODEL", "gemini-4-hydrogen-low")
    other = [*mcp_cmd[:-1], "T-0008"]
    cmd = agent.command("Your turn.", other, repo, files=False, session=Session("c0ffee00-0000-4000-8000-000000000001", True))
    assert "--add-dir" not in cmd and agent.launch_dir(repo, False, other) != workspace
    assert cmd[cmd.index("--conversation") + 1] == "c0ffee00-0000-4000-8000-000000000001"
    assert cmd[cmd.index("--model") + 1] == "gemini-4-hydrogen-low"


def test_agy_conversation_id_comes_from_its_json_result():
    from llm_hub.runner import AgyAgent, Session

    agent = AgyAgent("gemini", "/bin/agy")
    output = ('some log line\n{"conversation_id":"edbea227-8e74-4cbd-8013-4db8b6c14823","status":"SUCCESS",'
              '"response":"done"}\n')
    assert agent.session_id(output, Session(None)) == "edbea227-8e74-4cbd-8013-4db8b6c14823"
    assert agent.session_id("crashed", Session(None)) is None
    assert agent.session_id("", Session("x", resume=True)) == "x"


def test_runs_name_three_agents(tmp_path):
    from llm_hub import runner

    class Fake(runner.Agent):
        def login_problem(self):
            return None

    hub = Hub.init(tmp_path / "llm-hub")
    t = hub.create_thread("human", "Mine", "Q", "none", "question")
    agents = {name: Fake(name, "/bin/true") for name in ("claude", "gpt", "gemini")}
    with pytest.raises(HubError, match="nobody.s turn .* hand the turn to Claude, GPT or Gemini first"):
        runner.preflight(hub.root, t.id, agents)
    assert runner.display("gemini") == "Gemini"
