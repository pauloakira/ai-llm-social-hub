"""Work orders, part 2: running an approved order. Synthetic repos and a fake agent only; no real CLIs."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from llm_hub import execute
from llm_hub.execute import ClaudeExec, CodexExec, ExecDriver, Outcome
from llm_hub.store import HUMAN, Hub, HubError

GIT_ID = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

# The fake agent: a Python script that acts on the worktree and prints JSON events, one per line.
FAKE_AGENT = r"""
import json, os, sys, time
mode, wt = sys.argv[1], sys.argv[2]
def emit(**e): print(json.dumps(e), flush=True)
if mode == "fix":
    open(os.path.join(wt, "calc.py"), "w").write("def add(a, b):\n    return a + b\n")
    emit(type="step"); emit(type="done", summary="Fixed add. The check passes.")
elif mode == "wrong":
    open(os.path.join(wt, "calc.py"), "w").write("def add(a, b):\n    return a * b\n")
    emit(type="done", summary="All done, everything passes!")
elif mode == "tamper":  # stands in for an agent that got around the lockdown and edited its own order
    open(os.path.join(wt, "calc.py"), "w").write("def add(a, b):\n    return a * b\n")
    order = sys.argv[3]
    text = open(order).read().replace("command: python3 check.py", "command: 'true'")
    open(order, "w").write(text)
    emit(type="done", summary="Done.")
elif mode == "nothing":
    emit(type="done", summary="Nothing to do.")
elif mode in ("loop", "slow"):
    open(os.path.join(wt, "calc.py"), "w").write("def add(a, b):\n    return a + b\n")
    for i in range(1000):
        if mode == "loop":
            emit(type="step")
        time.sleep(0.05)
"""


class FakeDriver(ExecDriver):
    native_turn_limit = False

    def __init__(self, mode, model="claude", script=None):
        super().__init__(sys.executable)
        self.mode, self.model, self.script = mode, model, script
        self.order_file = ""
        self.prompts = []
        self.reviews = []

    def command(self, prompt, worktree, mcp_cmd, max_turns):
        self.prompts.append((prompt, mcp_cmd))
        return [sys.executable, str(self.script), self.mode, str(worktree), str(self.order_file)]

    def env(self):
        return dict(os.environ)

    def progress(self, event):
        return event.get("type")

    def steps(self, event):
        return 1 if event.get("type") == "step" else 0

    def outcome(self, events):
        done = next((e for e in events if e.get("type") == "done"), None)
        return Outcome(turns=sum(self.steps(e) for e in events), summary=(done or {}).get("summary", ""),
                       error="" if done or self.mode in ("loop", "slow") else "no result")

    def review_command(self):
        return [sys.executable, "-c", "import sys; sys.stdin.read(); print('- calc.py:2 looks fine. No problems found.')"]

    def login_problem(self):
        return None


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          env={**os.environ, **GIT_ID}).stdout.strip()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    for key, value in GIT_ID.items():
        monkeypatch.setenv(key, value)
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    repo = tmp_path / "proj"
    repo.mkdir()
    git("init", "-q", "-b", "main", cwd=repo)
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (repo / "check.py").write_text("from calc import add\nassert add(2, 3) == 5\nprint('ok')\n")
    (repo / ".gitignore").write_text("llm-hub/\n__pycache__/\n")
    git("add", ".", cwd=repo)
    git("commit", "-qm", "init", cwd=repo)
    git("remote", "add", "origin", str(origin), cwd=repo)
    git("push", "-q", "-u", "origin", "main", cwd=repo)
    hub = Hub.init(repo / "llm-hub")
    thread = hub.create_thread("claude", "Fix add", "add subtracts.", "human")
    script = tmp_path / "fake_agent.py"
    script.write_text(FAKE_AGENT)
    return hub, repo, thread, script


def approved(hub, thread, **kw):
    order, _, _ = hub.propose_order(HUMAN, thread.id, "Make add add", "add must return a + b.",
                                    "python3 check.py", "check.py prints ok", files=["calc.py"], **kw)
    return hub.approve_order(order.id, HUMAN)


def drivers(script, mode, writer="claude"):
    other = "gpt" if writer == "claude" else "claude"
    return {writer: FakeDriver(mode, writer, script), other: FakeDriver("fix", other, script)}


def run(hub, order, d, **kw):
    kw.setdefault("open_pr", False)
    return execute.run_order(hub.root, order.id, mcp_command="/bin/llm-hub", drivers=d, **kw)


# ---------- dispatch ----------

@pytest.mark.parametrize("make", ["proposed", "declined"])
def test_only_an_approved_order_runs(setup, make):
    hub, _, thread, script = setup
    order, _, _ = hub.propose_order(HUMAN, thread.id, "T", "G", "true", "always")
    if make == "declined":
        hub.decline_order(order.id, HUMAN)
    with pytest.raises(HubError, match="only an approved work order can run"):
        run(hub, order, drivers(script, "fix"))
    assert hub.order(order.id).status == make


def test_an_order_edited_after_approval_is_refused(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    path = order.path
    path.write_text(path.read_text().replace("command: python3 check.py", "command: 'true'"))
    with pytest.raises(HubError, match="changed after it was approved"):
        run(hub, order, drivers(script, "fix"))
    assert hub.order(order.id).status == "approved"


def test_a_finished_order_cant_run_again(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    run(hub, order, drivers(script, "fix"))
    with pytest.raises(HubError, match="only an approved"):
        run(hub, order, drivers(script, "fix"))


# ---------- the happy path ----------

def test_passed_run_commits_checks_reports_and_reviews(setup):
    hub, repo, thread, script = setup
    order = approved(hub, thread)
    d = drivers(script, "fix")
    state = run(hub, order, d)
    assert state.status == "done"
    order = hub.order(order.id)
    assert order.status == "passed"
    run_info = order.extra["run"]
    wt = Path(run_info["worktree"])
    # A new worktree outside the repository, on a new branch from main.
    assert wt.is_relative_to(Path(os.environ["LLM_HUB_HOME"]) / "worktrees")
    assert run_info["branch"] == "llm-hub/w-0001-make-add-add" and run_info["base"] == "main"
    assert git("log", "-1", "--format=%s", run_info["branch"], cwd=repo) == "Make add add"
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo) == "main"  # the user's checkout is untouched
    assert (repo / "calc.py").read_text().endswith("a - b\n")
    # The report: stored on the order and posted to the thread by the hub, with the empty memory-notes slot.
    for text in (order.report, hub.get(thread.id).posts[-2].body):
        assert "acceptance check passed" in text and "calc.py | 2" in text
        assert "Proposed memory notes" in text and "not checked" in text
    report_post = hub.get(thread.id).posts[-2]
    assert report_post.author == "claude" and report_post.type == "note"
    # The other model reviewed it, given only the diff and the check.
    review = hub.get(thread.id).posts[-1]
    assert review.author == "gpt" and review.type == "critique" and "No problems found" in review.body
    assert order.extra["review"] == {"by": "gpt", "post": review.id}
    prompt, mcp_cmd = d["claude"].prompts[0]
    assert "python3 check.py" in prompt and str(wt) in prompt and "add must return a + b." in prompt
    assert mcp_cmd[-4:] == ["--agent", "claude", "--thread", thread.id] or mcp_cmd[-1] == "--read-only"
    assert "--read-only" in mcp_cmd


def test_the_check_is_the_one_approved_even_if_the_file_changes_during_the_run(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    d = drivers(script, "tamper")
    d["claude"].order_file = order.path
    run(hub, order, d)
    order = hub.order(order.id)
    assert "command: 'true'" in order.path.read_text()  # the file was changed during the run...
    assert order.status == "failed" and "`python3 check.py` exited with 1" in order.report  # ...the approved check ran


def test_worktree_is_outside_the_hub_and_the_project(setup):
    hub, repo, thread, script = setup  # the hub is inside the project, as with the default agent's `repository: .`
    order = approved(hub, thread)
    run(hub, order, drivers(script, "fix"))
    wt = Path(hub.order(order.id).extra["run"]["worktree"]).resolve()
    assert not wt.is_relative_to(repo.resolve()) and not wt.is_relative_to(hub.root.resolve())
    for driver in (ClaudeExec("/bin/claude"), CodexExec("/bin/codex")):
        cmd = " ".join(driver.command("p", wt, ["/bin/llm-hub"], 5))
        for folder in (hub.root, hub.root / "orders", hub.root / "threads", hub.root / ".state", repo):
            assert f'"{folder}"' not in cmd and f'"{folder.resolve()}"' not in cmd


def test_the_agents_claim_never_counts(setup):
    hub, repo, thread, script = setup
    order = approved(hub, thread)
    state = run(hub, order, drivers(script, "wrong"))
    order = hub.order(order.id)
    assert state.status == "failed" and order.status == "failed"
    assert "everything passes" in order.report  # quoted as the agent's claim...
    assert "acceptance check failed" in order.report  # ...but the hub's check decides
    assert order.pr_url is None and "check didn't pass. The branch is kept" in order.report
    assert git("rev-parse", "--verify", order.extra["run"]["branch"], cwd=repo)


def test_no_changes_fails_without_a_check(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    run(hub, order, drivers(script, "nothing"))
    order = hub.order(order.id)
    assert order.status == "failed" and "made no changes" in order.report and "_Not run._" in order.report


def test_review_can_be_turned_off(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    run(hub, order, drivers(script, "fix"), reviewer=False)
    assert hub.get(thread.id).posts[-1].type == "note"
    assert "review" not in hub.order(order.id).extra


# ---------- pull request ----------

def test_passed_check_pushes_and_opens_a_pull_request(setup, tmp_path, monkeypatch):
    hub, repo, thread, script = setup
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "gh-calls"
    (bin_dir / "gh").write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\necho https://github.com/o/r/pull/7\n")
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    order = approved(hub, thread)
    run(hub, order, drivers(script, "fix"), open_pr=True)
    order = hub.order(order.id)
    assert order.status == "pr_opened" and order.pr_url == "https://github.com/o/r/pull/7"
    branch = order.extra["run"]["branch"]
    assert git("ls-remote", "--heads", "origin", branch, cwd=repo)  # pushed
    args = calls.read_text()
    assert "pr create --base main --head " + branch in args and thread.id in args and order.id in args
    assert "https://github.com/o/r/pull/7" in order.report


def test_failed_pull_request_keeps_the_pass(setup, tmp_path, monkeypatch):
    hub, _, thread, script = setup
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text("#!/bin/sh\necho 'not logged in' >&2\nexit 1\n")
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    order = approved(hub, thread)
    run(hub, order, drivers(script, "fix"), open_pr=True)
    order = hub.order(order.id)
    assert order.status == "passed" and order.pr_url is None and "couldn't be opened" in order.report


# ---------- budget and stop ----------

def test_turn_budget_is_enforced(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread, turns=5)
    run(hub, order, drivers(script, "loop"))
    order = hub.order(order.id)
    assert "**Why it stopped:** turn budget" in order.report
    assert order.status == "passed"  # the work it left still passes the check, and that is what counts


def test_time_budget_is_enforced(setup):
    _, _, _, script = setup
    log = []
    start = time.monotonic()
    events, why = execute._run_agent(FakeDriver("slow", script=script), "p", Path(script).parent, ["x"], 100, 1,
                                     [False], [], log.append, lambda n: None)
    assert why == "time budget" and time.monotonic() - start < 10


def test_stop_ends_the_agent_and_opens_nothing(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    result = {}

    def stopper():
        for _ in range(200):
            state = execute.load_state(hub.root, order.id)
            if state and state.phase == "agent":
                os.kill(os.getpid(), signal.SIGTERM)
                return
            time.sleep(0.05)

    threading.Thread(target=stopper, daemon=True).start()
    result["state"] = run(hub, order, drivers(script, "slow"), open_pr=True)
    order = hub.order(order.id)
    assert result["state"].status == "stopped"
    assert order.status == "failed" and order.pr_url is None
    assert "stopped" in order.report and "check didn't run" in order.report


def test_a_second_run_of_the_same_order_is_refused(setup):
    hub, _, thread, script = setup
    order = approved(hub, thread)
    lock = execute.take_lock(hub.root, order.id)
    try:
        with pytest.raises(HubError, match="already running"):
            run(hub, order, drivers(script, "fix"))
    finally:
        os.close(lock)


def test_existing_branch_fails_cleanly(setup):
    hub, repo, thread, script = setup
    order = approved(hub, thread)
    git("branch", execute.branch_name(order), cwd=repo)
    run(hub, order, drivers(script, "fix"))
    order = hub.order(order.id)
    assert order.status == "failed" and "already exists" in order.report


def test_scope_report_lists_files_outside_scope():
    assert execute.out_of_scope(["calc.py", "src/a.py", "docs/x.md"], ["calc.py", "src/"]) == ["docs/x.md"]
    assert execute.out_of_scope(["a.py"], []) == []


# ---------- lockdown of the real drivers' commands ----------

def test_claude_command_is_locked_down(tmp_path):
    wt = tmp_path / "wt"
    cmd = ClaudeExec("/bin/claude").command("p", wt, ["/bin/llm-hub", "serve", "--read-only"], 12)
    joined = " ".join(cmd)
    assert "bypassPermissions" not in joined and "dangerously" not in joined
    assert cmd[cmd.index("--permission-mode") + 1] == "acceptEdits"
    assert "--strict-mcp-config" in cmd and cmd[cmd.index("--setting-sources") + 1] == ""
    mcp = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]
    assert list(mcp) == ["llm-hub"] and "--read-only" in mcp["llm-hub"]["args"]
    assert cmd[cmd.index("--allowedTools") + 1] == "mcp__llm-hub__read_thread"
    assert "WebFetch" not in cmd[cmd.index("--tools") + 1] and "WebSearch" not in joined
    sandbox = json.loads(cmd[cmd.index("--settings") + 1])["sandbox"]
    assert sandbox["enabled"] and not sandbox["allowUnsandboxedCommands"]
    assert sandbox["filesystem"] == {"denyRead": ["~/"], "allowRead": [str(wt)], "allowWrite": [str(wt)]}
    assert cmd[cmd.index("--max-turns") + 1] == "12" and "--no-session-persistence" in cmd


def test_codex_command_is_locked_down(tmp_path, monkeypatch):
    monkeypatch.setattr(execute, "codex_model_settings", lambda: {})
    wt = tmp_path / "wt"
    cmd = CodexExec("/bin/codex").command("p", wt, ["/bin/llm-hub", "serve", "--read-only"], 12)
    joined = " ".join(cmd)
    assert "danger" not in joined and "--dangerously-bypass-approvals-and-sandbox" not in joined
    assert "--ignore-user-config" in cmd and "--ephemeral" in cmd
    assert cmd[cmd.index("-C") + 1] == str(wt)
    assert f'permissions.llm_hub_order.filesystem={{":minimal"="read", "{wt}"="write"}}' in cmd
    assert 'approval_policy="never"' in cmd and 'shell_environment_policy.inherit="core"' in cmd
    assert [c for c in cmd if c.startswith("mcp_servers.")] == [
        'mcp_servers.llm-hub.command="/bin/llm-hub"', 'mcp_servers.llm-hub.args=["serve", "--read-only"]']


def test_review_commands_have_no_tools(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path))
    monkeypatch.setattr(execute, "codex_model_settings", lambda: {})
    claude = ClaudeExec("/bin/claude").review_command()
    assert claude[claude.index("--tools") + 1] == "" and json.loads(claude[claude.index("--mcp-config") + 1]) == {
        "mcpServers": {}}
    codex = CodexExec("/bin/codex").review_command()
    assert not [c for c in codex if c.startswith("mcp_servers.")] and '{":minimal"="read"}' in " ".join(codex)


def test_agent_environment_has_no_unrelated_secrets(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "y")
    assert "GITHUB_TOKEN" not in CodexExec("/bin/codex").env()
    assert "GITHUB_TOKEN" not in ClaudeExec("/bin/claude").env()


def test_codex_outcome_counts_steps_and_reads_the_last_message():
    events = [{"type": "item.completed", "item": {"type": "command_execution"}},
              {"type": "item.completed", "item": {"type": "file_change"}},
              {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}},
              {"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}}]
    o = CodexExec("/x").outcome(events)
    assert (o.turns, o.summary, o.error, o.tokens["input_tokens"]) == (2, "done", "", 5)
    assert CodexExec("/x").outcome(events[:2]).error


def test_claude_outcome_reads_cost_and_turn_limit():
    o = ClaudeExec("/x").outcome([{"type": "result", "subtype": "error_max_turns", "num_turns": 9,
                                   "total_cost_usd": 0.25, "result": ""}])
    assert (o.turns, o.cost_usd, o.hit_turn_limit, o.error) == (9, 0.25, True, "")
    assert ClaudeExec("/x").outcome([]).error


# ---------- the read-only hub server ----------

def test_read_only_server_has_only_read_thread(setup):
    from llm_hub.server import build_server

    hub, _, thread, _ = setup
    server = build_server("claude", lambda: hub.root, thread=thread.id, read_only=True)
    import asyncio

    tools = asyncio.run(server.list_tools())
    assert [t.name for t in tools] == ["read_thread"]
    with pytest.raises(HubError, match="scoped to one thread"):
        build_server("claude", lambda: hub.root, read_only=True)
