import json
import tomllib
import zipfile
from pathlib import Path

import pytest

from llm_hub.setup import bundled_skills, run_setup, skill_zips

CMD = "/opt/llm-hub/bin/llm-hub"
FAKE_CLAUDE = """#!/bin/sh
state="$(dirname "$0")/state"
case "$2" in
  get) [ -f "$state" ] && cat "$state" && exit 0; echo "No MCP server found" >&2; exit 1;;
  add) shift 2; printf 'llm-hub:\\n  Command: %s\\n  Args: %s %s %s\\n' "$5" "$6" "$7" "$8" > "$state";;
  remove) rm -f "$state";;
esac
"""
CODEX_CONFIG = """model = "gpt-5"

[mcp_servers.node_repl]
command = "/bin/node_repl"

[mcp_servers.node_repl.env]
A = "1"

[desktop]
followUpQueueMode = "queue"
"""


GROK = "MCP · Grok Bot"  # can't be set up by a file: its own tests are below


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".codex").mkdir()
    (home / ".codex" / "config.toml").write_text(CODEX_CONFIG)
    app = home / "Library" / "Application Support" / "Claude"
    app.mkdir(parents=True)
    (app / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"sqlite": {"command": "uv"}}, "preferences": {"x": True}})
    )
    (home / ".gemini" / "config").mkdir(parents=True)
    (home / ".gemini" / "config" / "mcp_config.json").write_text(json.dumps(AGY_CONFIG))
    return home


AGY_CONFIG = {"mcpServers": {"fs": {"command": "npx", "args": ["fs"], "disabled": False, "env": {"B": "2"}}}}


def agy_config(home):
    return json.loads((home / ".gemini/config/mcp_config.json").read_text())


@pytest.fixture
def claude_bin(tmp_path):
    path = tmp_path / "bin" / "claude"
    path.parent.mkdir()
    path.write_text(FAKE_CLAUDE)
    path.chmod(0o755)
    return str(path)


def setup(home, claude_bin, **kw):
    kw.setdefault("claude_running", False)
    return {s.target: s for s in run_setup(home, CMD, claude_bin, **kw)}


def desktop_config(home):
    return json.loads((home / "Library/Application Support/Claude/claude_desktop_config.json").read_text())


def test_fresh_install_then_idempotent(home, claude_bin):
    steps = setup(home, claude_bin)
    chat = steps.pop("skill · Claude Chat tab")
    assert {s.status for t, s in steps.items() if t != GROK} == {"added"}, steps
    assert chat.status == "upload" and "Settings → Capabilities → Skills" in chat.detail
    assert "llm-hub/SKILL.md" in zipfile.ZipFile(home / ".llm-hub/skills/llm-hub-claude-skill.zip").namelist()

    assert (home / ".claude/skills/llm-hub/SKILL.md").exists()
    assert (home / ".codex/skills/llm-hub/agents/openai.yaml").exists()
    assert "You are **gpt**" in (home / ".codex/skills/llm-hub/SKILL.md").read_text()

    cfg = desktop_config(home)
    assert cfg["mcpServers"]["llm-hub"] == {"command": CMD, "args": ["serve", "--agent", "claude"]}
    assert cfg["mcpServers"]["sqlite"] == {"command": "uv"} and cfg["preferences"] == {"x": True}

    codex = tomllib.loads((home / ".codex/config.toml").read_text())
    assert codex["mcp_servers"]["llm-hub"] == {"command": CMD, "args": ["serve", "--agent", "gpt"]}
    assert codex["mcp_servers"]["node_repl"]["env"] == {"A": "1"} and codex["desktop"]

    assert (home / ".codex/config.toml.bak-llm-hub").read_text() == CODEX_CONFIG

    agy = agy_config(home)
    assert agy["mcpServers"]["llm-hub"] == {"command": CMD, "args": ["serve", "--agent", "gemini"]}
    assert agy["mcpServers"]["fs"] == AGY_CONFIG["mcpServers"]["fs"]
    assert "You are **gemini**" in (home / ".gemini/config/skills/llm-hub/SKILL.md").read_text()

    again = setup(home, claude_bin)
    assert {s.status for t, s in again.items() if t != GROK} == {"present"}, again


def test_new_command_path_updates_every_registration(home, claude_bin):
    setup(home, claude_bin)
    steps = {s.target: s for s in run_setup(home, "/new/llm-hub", claude_bin, claude_running=False)}
    assert steps["MCP · Claude Code"].status == "updated"
    assert steps["MCP · Claude desktop"].status == "updated"
    assert steps["MCP · ChatGPT/Codex"].status == "updated"
    assert steps["MCP · Antigravity"].status == "updated"
    assert agy_config(home)["mcpServers"]["llm-hub"]["command"] == "/new/llm-hub"
    text = (home / ".codex/config.toml").read_text()
    assert text.count("[mcp_servers.llm-hub]") == 1 and "/new/llm-hub" in text
    assert tomllib.loads(text)["mcp_servers"]["node_repl"]["env"] == {"A": "1"}


def test_dry_run_changes_nothing(home, claude_bin):
    before = (home / ".codex/config.toml").read_text(), desktop_config(home)
    steps = setup(home, claude_bin, dry_run=True)
    assert steps.pop("skill · Claude Chat tab").status == "upload"
    assert {s.status for t, s in steps.items() if t != GROK} == {"added"}
    assert ((home / ".codex/config.toml").read_text(), desktop_config(home)) == before
    assert agy_config(home) == AGY_CONFIG
    assert not (home / ".claude/skills/llm-hub").exists() and not (home / ".llm-hub").exists()


def test_uninstall_removes_everything_and_keeps_the_rest(home, claude_bin):
    setup(home, claude_bin)
    steps = setup(home, claude_bin, uninstall=True)
    assert {s.status for t, s in steps.items() if t != GROK} == {"removed"}, steps
    assert not (home / ".claude/skills/llm-hub").exists() and not (home / ".llm-hub/skills").exists()
    assert "llm-hub" not in desktop_config(home)["mcpServers"]
    codex = tomllib.loads((home / ".codex/config.toml").read_text())
    assert "llm-hub" not in codex["mcp_servers"] and codex["mcp_servers"]["node_repl"]["env"] == {"A": "1"}
    assert agy_config(home) == AGY_CONFIG and not (home / ".gemini/config/skills/llm-hub").exists()
    assert {s.status for t, s in setup(home, claude_bin, uninstall=True).items() if t != GROK} == {"absent"}


def test_running_claude_desktop_is_deferred_not_edited(home, claude_bin):
    before = desktop_config(home)
    steps = setup(home, claude_bin, claude_running=True, claude_loaded=False)
    assert steps["MCP · Claude desktop"].status == "pending"
    assert "quit Claude" in steps["MCP · Claude desktop"].detail
    assert desktop_config(home) == before
    assert steps["MCP · ChatGPT/Codex"].status == "added"


def test_entry_in_file_but_not_loaded_is_still_pending(home, claude_bin):
    setup(home, claude_bin)
    # Claude started before the entry was written: its in-memory copy lacks it and may be written back.
    assert setup(home, claude_bin, claude_running=True, claude_loaded=False)["MCP · Claude desktop"].status == "pending"
    assert setup(home, claude_bin, claude_running=True, claude_loaded=True)["MCP · Claude desktop"].status == "present"


def test_uninstall_while_claude_runs_is_deferred(home, claude_bin):
    setup(home, claude_bin)
    steps = setup(home, claude_bin, uninstall=True, claude_running=True, claude_loaded=True)
    assert steps["MCP · Claude desktop"].status == "pending"
    assert "llm-hub" in desktop_config(home)["mcpServers"]


def test_setup_command_starts_the_finisher_only_when_pending(monkeypatch, home, claude_bin):
    from llm_hub import cli, desktop

    started, stopped = [], []
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{Path(claude_bin).parent}:/usr/bin:/bin")  # the fake claude needs sh tools
    monkeypatch.setattr(cli.sys, "platform", "test")  # don't open Finder
    monkeypatch.setattr(desktop, "start", lambda h, cmd, uninstall: started.append((h, cmd, uninstall)))
    monkeypatch.setattr(desktop, "stop", lambda h: stopped.append(h))
    monkeypatch.setattr(desktop, "load_state", lambda h: ("not-loaded", ""))

    monkeypatch.setattr(desktop, "pids", lambda: [4242])
    cli.main(["setup", "--command", CMD])
    assert started == [(home, CMD, False)] and "llm-hub" not in desktop_config(home)["mcpServers"]

    monkeypatch.setattr(desktop, "pids", lambda: [])
    cli.main(["setup", "--command", CMD])
    assert stopped == [home] and desktop_config(home)["mcpServers"]["llm-hub"]["command"] == CMD


def test_missing_apps_are_skipped(tmp_path):
    steps = {s.target: s for s in run_setup(tmp_path, CMD, None, claude_running=False)}
    assert {s.status for t, s in steps.items() if t != GROK} == {"skipped"}


def test_bundled_skills_and_zips(tmp_path):
    for flavor, name in (("claude", "claude"), ("gpt", "gpt")):
        assert f"You are **{name}**" in (bundled_skills() / flavor / "llm-hub" / "SKILL.md").read_text()
    claude_zip, gpt_zip = skill_zips(tmp_path / "dist")
    assert "llm-hub/SKILL.md" in zipfile.ZipFile(claude_zip).namelist()
    assert "llm-hub/agents/openai.yaml" in zipfile.ZipFile(gpt_zip).namelist()


def test_setup_never_registers_a_temporary_environment(monkeypatch, tmp_path):
    from llm_hub import cli, runner

    monkeypatch.setattr(runner, "TOOL_DIRS", ())  # don't find this machine's own install

    cache = tmp_path / ".cache" / "uv" / "archive-v0" / "abc" / "bin"
    real = tmp_path / "local" / "bin"
    for d in (cache, real):
        d.mkdir(parents=True)
        (d / "llm-hub").write_text("#!/bin/sh\n")
        (d / "llm-hub").chmod(0o755)
    monkeypatch.setattr(cli.sys, "argv", [str(cache / "llm-hub")])
    monkeypatch.setenv("PATH", f"{cache}:{real}")
    assert cli._llm_hub_command() == str(real / "llm-hub")
    monkeypatch.setenv("PATH", str(cache))
    assert cli._llm_hub_command() is None
    with pytest.raises(SystemExit, match="No permanent llm-hub install"):
        cli.main(["setup", "--dry-run"])


def test_antigravity_without_its_folder_is_skipped_and_an_empty_config_is_fine(home, claude_bin):
    import shutil

    (home / ".gemini/config/mcp_config.json").write_text("")  # Antigravity ships it empty
    steps = setup(home, claude_bin)
    assert steps["MCP · Antigravity"].status == "added"
    assert agy_config(home)["mcpServers"]["llm-hub"]["args"] == ["serve", "--agent", "gemini"]
    shutil.rmtree(home / ".gemini")
    steps = setup(home, claude_bin)
    assert steps["MCP · Antigravity"].status == "skipped" and steps["skill · Antigravity"].status == "skipped"


def test_antigravity_keeps_a_turned_off_entry_turned_off(home, claude_bin):
    setup(home, claude_bin)
    cfg = agy_config(home)
    cfg["mcpServers"]["llm-hub"]["disabled"] = True  # what `agy mcp disable llm-hub` writes
    (home / ".gemini/config/mcp_config.json").write_text(json.dumps(cfg))
    assert setup(home, claude_bin)["MCP · Antigravity"].status == "present"
    steps = {s.target: s for s in run_setup(home, "/new/llm-hub", claude_bin, claude_running=False)}
    assert steps["MCP · Antigravity"].status == "updated"
    assert agy_config(home)["mcpServers"]["llm-hub"] == {"command": "/new/llm-hub", "args": ["serve", "--agent", "gemini"],
                                                          "disabled": True}
