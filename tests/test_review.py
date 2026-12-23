# ruff: noqa: F811 - `setup` is test_execute's fixture, taken as an argument
"""Choosing who reviews an agent's change, and Gemini as a reviewer with no tools. Fake reviewers only; no real CLIs."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from llm_hub import orders
from llm_hub.agy_gate import decide
from llm_hub.execute import AgyReview
from llm_hub.store import HUMAN, HubError
from test_execute import FakeDriver, approved, run, setup  # noqa: F401 - the fixture

BUILTIN = (orders.builtin_agents_dir() / "default.md").read_text()


def with_reviewer(reviewer, model="claude"):
    text = BUILTIN.replace("model: claude\n", f"model: {model}\nreviewer: {reviewer}\n")
    assert "reviewer:" in text
    return text


# ---------- the agent file ----------

def test_an_agent_file_can_name_its_reviewer():
    agent = orders.parse_agent(with_reviewer("gemini"))
    assert agent.model == "claude" and agent.reviewer == "gemini"
    assert orders.parse_agent(BUILTIN).reviewer is None
    with pytest.raises(HubError, match="reviewer must be one of claude, gpt, gemini"):
        orders.parse_agent(with_reviewer("llama"))
    with pytest.raises(HubError, match=r"reviewer must be a different model from the agent's own \(claude\)"):
        orders.parse_agent(with_reviewer("claude"))
    with pytest.raises(HubError, match=r"different model from the agent's own \(gpt\)"):
        orders.parse_agent(with_reviewer("gpt", model="gpt"))


def test_an_agent_without_a_reviewer_keeps_its_fingerprint():
    agent = orders.parse_agent(BUILTIN)
    lines = [line.rstrip() for line in agent.instructions.strip().splitlines()]
    what = {"name": agent.name, "model": agent.model, "instructions": "\n".join(lines),
            "max_turns": agent.max_turns, "max_minutes": agent.max_minutes}  # the fingerprint before reviewers
    before = "sha256:" + hashlib.sha256(json.dumps(what, sort_keys=True, ensure_ascii=False,
                                                    separators=(",", ":")).encode()).hexdigest()
    assert orders.agent_fingerprint(agent) == before
    gemini = orders.agent_fingerprint(orders.parse_agent(with_reviewer("gemini")))
    gpt = orders.agent_fingerprint(orders.parse_agent(with_reviewer("gpt")))
    assert len({before, gemini, gpt}) == 3


def test_changing_the_reviewer_after_approval_needs_approval_again(setup):
    hub, _, thread, script = setup
    folder = orders.project_agents_dir(hub.root)
    folder.mkdir()
    (folder / "default.md").write_text(with_reviewer("gpt"))
    order = approved(hub, thread)
    (folder / "default.md").write_text(with_reviewer("gemini"))
    with pytest.raises(HubError, match="The default agent changed since you approved this order"):
        hub.verify_approved_agent(order.id)
    hub.approve_order(order.id, HUMAN)
    assert hub.verify_approved_agent(order.id)[1].reviewer == "gemini"


def test_the_editor_saves_and_reads_the_reviewer(setup):
    hub = setup[0]
    fields = {"name": "fixer", "description": "Fixes.", "model": "gpt", "reviewer": "gemini"}
    orders.save_agent(hub.root, fields, "Fix it.", "project")
    [entry] = orders.agent_files(hub.root, "fixer")
    assert entry["fields"]["reviewer"] == "gemini" and entry["error"] is None
    with pytest.raises(HubError, match="^Reviewer must be a different model"):
        orders.save_agent(hub.root, {**fields, "reviewer": "gpt"}, "Fix it.", "project",
                          previous=("fixer", "project"))
    orders.save_agent(hub.root, {**fields, "reviewer": ""}, "Fix it.", "project", previous=("fixer", "project"))
    assert "reviewer" not in (orders.project_agents_dir(hub.root) / "fixer.md").read_text()


# ---------- Gemini's review command: no tools at all ----------

def test_a_gemini_review_can_use_no_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path))
    monkeypatch.setenv("LLM_HUB_GEMINI_MODEL", "gemini-test")
    agy = AgyReview("/bin/agy")
    workspace = agy.review_dir()
    agents = workspace / ".agents"
    assert json.loads((agents / "mcp_config.json").read_text()) == {"mcpServers": {}}
    gate = json.loads((agents / "llm-hub-gate.json").read_text())
    assert gate == {"server": "", "tools": [], "read_roots": []}
    hook = json.loads((agents / "hooks.json").read_text())["llm-hub-gate"]["PreToolUse"][0]
    assert hook["matcher"] == "*" and "llm_hub.agy_gate" in hook["hooks"][0]["command"]
    inside = str(workspace / ".agents" / "hooks.json")
    for call in ({"name": "view_file", "args": {"AbsolutePath": inside}},
                 {"name": "list_dir", "args": {"DirectoryPath": str(workspace)}},
                 {"name": "call_mcp_tool", "args": {"ServerName": "", "ToolName": ""}},
                 {"name": "call_mcp_tool", "args": {"ServerName": "llm-hub", "ToolName": "reply"}},
                 {"name": "run_command", "args": {"CommandLine": "ls"}},
                 {"name": "write_to_file", "args": {"TargetFile": inside}},
                 {"name": "search_web", "args": {"query": "x"}},
                 {"name": "invoke_subagent", "args": {}}):
        assert decide(call, gate)[0] == "deny", call
    cmd = agy.review_command()
    assert cmd[-1] == "-p=" and "--no-server" in cmd and cmd[cmd.index("--model") + 1] == "gemini-test"
    assert cmd[cmd.index("--input-format") + 1] == "stream-json"
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert settings["permissions"]["allow"] == [] and settings["agentMode"] == ""
    assert "mcp(*)" in settings["permissions"]["deny"] and settings["allowNonWorkspaceAccess"] is False


def test_the_diff_goes_on_stdin_and_the_answer_is_read_back():
    agy = AgyReview("/bin/agy")
    big = "x" * 500_000  # far past any one argument's length: stdin has no such limit
    message = json.loads(agy.review_input(big))
    assert message == {"event": "user", "message": {"content": big}} and big not in " ".join(agy.review_command())
    ok = ('{"event":"init","conversation_id":"c"}\n'
          '{"event":"result","result":{"conversation_id":"c","status":"SUCCESS","response":"No problems found.\\n"}}\n')
    assert agy.review_text(ok) == "No problems found."
    failed = '{"event":"result","result":{"status":"ERROR","response":"partial","error":"quota"}}\n'
    assert agy.review_text(failed) == "" and agy.review_text("not json") == ""


def test_gemini_cant_carry_out_an_order():
    with pytest.raises(HubError, match="can only review"):
        AgyReview("/bin/agy").command("p", Path("/tmp"), ["x"], 1)
    with pytest.raises(HubError, match="Gemini \\(Antigravity\\) can't run work orders yet"):
        orders.parse_agent(BUILTIN.replace("model: claude", "model: gemini"))


def test_the_review_conversation_is_deleted(tmp_path, monkeypatch):
    calls = tmp_path / "calls"
    agy = tmp_path / "agy"
    agy.write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\n")
    agy.chmod(0o755)
    cid = "d671bb36-77eb-4fc4-8c6a-07ad26acfe01"
    AgyReview(str(agy)).after_review(f'{{"event":"result","result":{{"conversation_id":"{cid}","status":"SUCCESS"}}}}')
    assert calls.read_text().split() == ["conversations", "clean", "--yes", cid]
    AgyReview(str(agy)).after_review('{"event":"result","result":{"conversation_id":"--all"}}')  # not an ID: nothing
    assert len(calls.read_text().splitlines()) == 1


# ---------- who reviews, and what falls back ----------

class FakeGemini(FakeDriver):
    def __init__(self, script, problem=None, answer="- calc.py:2 Gemini says fine."):
        super().__init__("fix", "gemini", script)
        self.problem, self.answer = problem, answer

    def review_command(self):
        code = f"import sys; sys.stdin.read(); print({self.answer!r})" if self.answer else "import sys; sys.exit(3)"
        return [sys.executable, "-c", code]

    def login_problem(self):
        return self.problem


def agent_with(hub, reviewer):
    folder = orders.project_agents_dir(hub.root)
    folder.mkdir(exist_ok=True)
    (folder / "default.md").write_text(with_reviewer(reviewer) if reviewer else BUILTIN)


def three(script, **gemini):
    return {"claude": FakeDriver("fix", "claude", script), "gpt": FakeDriver("fix", "gpt", script),
            "gemini": FakeGemini(script, **gemini)}


def test_the_chosen_reviewer_reviews(setup):
    hub, _, thread, script = setup
    agent_with(hub, "gemini")
    order = approved(hub, thread)
    run(hub, order, three(script))
    review = hub.get(thread.id).posts[-1]
    assert review.author == "gemini" and review.type == "critique" and "Gemini says fine" in review.body
    assert "with no tools" in review.body and "instead" not in review.body
    assert hub.order(order.id).extra["review"] == {"by": "gemini", "post": review.id}


def test_without_a_reviewer_its_the_other_model_as_before(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    run(hub, order, three(script))
    assert hub.get(thread.id).posts[-1].author == "gpt"


@pytest.mark.parametrize("why, kw", [
    ("Antigravity isn't signed in", {"problem": "Antigravity isn't signed in. Open Terminal, run `agy login`."}),
    ("its review failed", {"answer": None}),
])
def test_a_gemini_that_cant_review_falls_back_to_the_default(setup, why, kw):
    hub, _, thread, script = setup
    agent_with(hub, "gemini")
    order = approved(hub, thread)
    state = run(hub, order, three(script, **kw))
    assert state.status == "done" and hub.order(order.id).status == "passed"  # the order doesn't fail
    review = hub.get(thread.id).posts[-1]
    assert review.author == "gpt" and review.type == "critique"
    assert "Gemini was chosen to review this agent's changes but couldn't (" + why in review.body
    assert "so GPT reviewed it instead." in review.body


def test_gemini_not_installed_falls_back_too(setup):
    hub, _, thread, script = setup
    agent_with(hub, "gemini")
    order = approved(hub, thread)
    d = three(script)
    d["gemini"].exe = None
    run(hub, order, d)
    assert "couldn't (it isn't installed)" in hub.get(thread.id).posts[-1].body


def test_with_no_reviewer_at_all_the_thread_is_told(setup):
    hub, _, thread, script = setup
    agent_with(hub, "gemini")
    order = approved(hub, thread)
    d = three(script, problem="Gemini can't take turns on its own while Antigravity allows `command(ls)`.")
    d["gpt"].exe = None
    state = run(hub, order, d)
    assert state.status == "done"
    note = hub.get(thread.id).posts[-1]
    assert note.type == "note" and note.author == "claude" and "**No review of" in note.body
    assert "allows `command(ls)`" in note.body and "Review the branch yourself." in note.body
    assert "review" not in hub.order(order.id).extra
