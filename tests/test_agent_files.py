"""Writing agent files: what the app's agent editor does. Only the human can (no MCP tool, nothing in a run)."""
import anyio
import pytest
from mcp import Client

from llm_hub import orders
from llm_hub.orders import agent_files, delete_agent, read_agent_file, save_agent
from llm_hub.server import build_server
from llm_hub.store import Hub, HubError

HAND_WRITTEN = """---
name: backend-fixer
description: Fixes backend bugs.
model: gpt
repository: services/api
base_branch: develop
max_turns: 25
max_minutes: 20
---

Run the tests first.

- Keep migrations reversible.
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    return Hub.init(tmp_path / "repo" / "llm-hub").root


def fields(**kw):
    base = {"name": "docs-writer", "description": "Writes docs.", "model": "claude"}
    return {**base, **kw}


def test_hand_written_file_round_trips(root):
    folder = orders.project_agents_dir(root)
    folder.mkdir()
    (folder / "backend-fixer.md").write_text(HAND_WRITTEN)
    raw = read_agent_file(folder / "backend-fixer.md")
    assert raw["fields"]["repository"] == "services/api" and raw["fields"]["max_turns"] == 25  # as written
    save_agent(root, raw["fields"], raw["instructions"], "project", previous=("backend-fixer", "project"),
               expected_version=raw["version"])
    assert (folder / "backend-fixer.md").read_text() == HAND_WRITTEN
    agent = orders.get_agent(root, "backend-fixer")
    assert agent.repository == str((root.parent / "services" / "api").resolve())


def test_create_from_form_values(root):
    agent = save_agent(root, fields(max_turns="30", max_minutes="", repository=" ", base_branch=""), "  Be brief. \n")
    assert agent.source == "project" and agent.max_turns == 30 and agent.max_minutes is None
    text = (orders.project_agents_dir(root) / "docs-writer.md").read_text()
    assert text == "---\nname: docs-writer\ndescription: Writes docs.\nmodel: claude\nmax_turns: 30\n---\n\nBe brief.\n"
    with pytest.raises(HubError, match="already an agent named docs-writer for this project"):
        save_agent(root, fields(), "Again.")


@pytest.mark.parametrize("change, message", [
    ({"model": "llama"}, "^Model must be one of claude, gpt"),
    ({"name": "Docs Writer"}, "^Name must be lowercase"),
    ({"description": ""}, "^Add a one-line description"),
    ({"max_turns": "lots"}, "^Max turns must be a whole number"),
    ({"max_minutes": "0"}, "^Max minutes must be a whole number from 1 to 600"),
])
def test_form_errors_use_the_file_rules_without_the_path(root, change, message):
    with pytest.raises(HubError, match=message):
        save_agent(root, fields(**change), "Do it.")
    assert not orders.project_agents_dir(root).exists() or not list(orders.project_agents_dir(root).glob("*.md"))


def test_instructions_limit_and_empty(root):
    with pytest.raises(HubError, match="instructions below the header"):
        save_agent(root, fields(), "   ")
    with pytest.raises(HubError, match="20,001 characters; the limit is 20,000"):
        save_agent(root, fields(), "x" * 20_001)
    save_agent(root, fields(), "x" * 20_000)


def test_builtin_is_read_only_and_a_copy_replaces_it(root):
    with pytest.raises(HubError, match="Built-in agents can't be changed"):
        save_agent(root, fields(name="default"), "x", "built-in")
    with pytest.raises(HubError, match="Built-in agents can't be deleted"):
        delete_agent(root, "default", "built-in")
    builtin = read_agent_file(orders.builtin_agents_dir() / "default.md")
    copy = save_agent(root, {**builtin["fields"], "model": "gpt"}, builtin["instructions"], "project",
                      previous=("default", "built-in"))
    assert copy.source == "project" and orders.get_agent(root, "default").model == "gpt"
    files = agent_files(root, "default")
    assert [(f["source"], f["in_effect"]) for f in files] == [("project", True), ("built-in", False)]
    assert delete_agent(root, "default", "project") == "built-in"
    assert orders.get_agent(root, "default").model == "claude"


def test_project_shadows_user_and_save_for_all_projects_moves_it(root):
    save_agent(root, fields(description="user copy"), "Do it.", "user")
    save_agent(root, fields(description="project copy"), "Do it.", "project")
    files = agent_files(root, "docs-writer")
    assert [(f["source"], f["in_effect"]) for f in files] == [("project", True), ("user", False)]
    assert orders.get_agent(root, "docs-writer").description == "project copy"
    # Saving the project agent for all projects can't silently overwrite the user one.
    with pytest.raises(HubError, match="already an agent named docs-writer for all projects"):
        save_agent(root, fields(), "Do it.", "user", previous=("docs-writer", "project"))
    assert delete_agent(root, "docs-writer", "user") == "project"
    moved = save_agent(root, fields(description="moved"), "Do it.", "user", previous=("docs-writer", "project"))
    assert moved.source == "user" and not (orders.project_agents_dir(root) / "docs-writer.md").exists()
    assert orders.get_agent(root, "docs-writer").description == "moved"


def test_rename_and_taken_names(root):
    save_agent(root, fields(), "Do it.")
    save_agent(root, fields(name="reviewer"), "Review.", "user")
    with pytest.raises(HubError, match="already an agent named reviewer"):
        save_agent(root, fields(name="reviewer"), "Do it.", previous=("docs-writer", "project"))
    with pytest.raises(HubError, match="already an agent named default"):
        save_agent(root, fields(name="default"), "Do it.", previous=("docs-writer", "project"))
    save_agent(root, fields(name="doc-writer"), "Do it.", previous=("docs-writer", "project"))
    assert sorted(p.stem for p in orders.project_agents_dir(root).glob("*.md")) == ["doc-writer"]


def test_stale_version_is_refused(root):
    save_agent(root, fields(), "Do it.")
    raw = read_agent_file(orders.project_agents_dir(root) / "docs-writer.md")
    save_agent(root, fields(description="someone else"), "Do it.", previous=("docs-writer", "project"))
    with pytest.raises(HubError, match="changed since you opened it"):
        save_agent(root, fields(), "Mine.", previous=("docs-writer", "project"), expected_version=raw["version"])
    with pytest.raises(HubError, match="changed since you opened it"):
        delete_agent(root, "docs-writer", "project", expected_version=raw["version"])


def test_broken_file_is_listed_and_can_be_fixed(root):
    folder = orders.project_agents_dir(root)
    folder.mkdir()
    (folder / "oops.md").write_text("---\nname: oops\nmodel: llama\ncolour: red\n---\n\nHi.\n")
    [entry] = agent_files(root, "oops")
    assert entry["error"] and entry["error"].startswith("Unknown header key(s) colour") and not entry["in_effect"]
    assert entry["fields"] == {"name": "oops", "model": "llama"} and entry["extra_keys"] == ["colour"]
    save_agent(root, fields(name="oops"), entry["instructions"], previous=("oops", "project"),
               expected_version=entry["version"])
    assert orders.get_agent(root, "oops").model == "claude"
    (folder / "bad.md").write_text("no header at all")
    [bad] = agent_files(root, "bad")
    assert bad["error"] and bad["fields"] == {"name": "bad"} and bad["instructions"] == "no header at all"


def test_no_mcp_tool_writes_agents(root):
    async def run():
        for server in (build_server("claude", lambda: root), build_server("gpt", lambda: root, thread="T-0001")):
            async with Client(server) as client:
                names = {t.name for t in (await client.list_tools()).tools}
                agent_tools = {n for n in names if "agent" in n}
                assert agent_tools <= {"list_agents"}
                assert not any(w in n for n in names for w in ("save", "delete", "edit", "write_agent", "create_agent"))
    anyio.run(run)
