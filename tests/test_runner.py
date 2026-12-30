import json
import os
import re
import signal
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path

import pytest
import yaml

from llm_hub import runner
from llm_hub.runner import Agent, ClaudeAgent, CodexAgent, RunState, Session, SessionStore
from llm_hub.store import Hub, HubError

# Stands in for `claude -p` / `codex exec`: takes one turn through the store, the way the real agents do via MCP.
FAKE_TURN = textwrap.dedent("""
    import sys, time, uuid
    from pathlib import Path
    from llm_hub.store import Hub
    root, tid, me, mode = sys.argv[1:5]
    sid, how = (sys.argv[5:7] + ["", ""])[:2]  # a saved session: its ID and "new" or "resume"
    h = Hub(Path(root)); t = h.get(tid)
    other = {"to-gemini": "gemini", "to-grok": "grok"}.get(mode) or ("gpt" if me == "claude" else "claude")
    # Sessions stand in for the CLIs' saved chats: a file per session that remembers its earlier turns.
    store = Path(root) / "fake-sessions"
    memory = ""
    if how == "resume":
        if not (store / sid).exists():
            print(f"No conversation found with session ID: {sid}"); sys.exit(1)
        memory = (store / sid).read_text()
    elif how == "new":
        sid = sid or str(uuid.uuid4())
        print(f"session id: {sid}")
    if how:
        store.mkdir(exist_ok=True)
        (store / sid).write_text(memory + "turn\\n")
    if mode == "silent":
        sys.exit(0)
    if mode == "auth":
        print("Not logged in · Please run /login"); sys.exit(1)
    if mode == "slow":
        time.sleep(30)
    if mode == "too-long":
        print("Prompt is too long")
    if mode == "resolve-at-4" and len(t.posts) >= 4:
        h.resolve(me, tid, "Done: we agree.", expected_revision=t.revision)
    elif mode == "round":  # open a review round, then hand the answers to the human
        if t.meta.get("last_round"):
            h.reply(me, tid, "Decided, see the reviews.", "human", "decision", expected_revision=t.revision)
        else:
            h.reply(me, tid, "Please review this plan.", "gpt+gemini", "proposal", expected_revision=t.revision)
    elif mode == "ask-human":
        h.reply(me, tid, "Which option do you prefer?", "human", "question", expected_revision=t.revision)
    else:
        h.reply(me, tid, f"{me} answers (remembers {memory.count('turn')})", other, "answer",
                expected_revision=t.revision)
""")


class FakeAgent(Agent):
    def __init__(self, name, root, mode="ping-pong", signed_in=True, remembers=False):
        super().__init__(name, sys.executable)
        self.root, self.mode, self.signed_in, self.remembers = root, mode, signed_in, remembers
        self.prompts, self.sessions = [], []

    def command(self, prompt, mcp_cmd, repo, files, session=None):
        self.prompts.append(prompt)
        self.sessions.append(session)
        tid = mcp_cmd[mcp_cmd.index("--thread") + 1]
        cmd = [sys.executable, "-c", FAKE_TURN, str(self.root), tid, self.name, self.mode]
        if session:
            cmd += [session.id or "", "resume" if session.resume else "new"]
        return cmd

    def new_session(self):
        return Session(str(uuid.uuid4()))  # like Claude: the ID is chosen up front

    def login_problem(self):
        return None if self.signed_in else f"{self.name} isn't signed in."


class FakeCodex(FakeAgent):
    """Like Codex: a new session's ID is only known from the CLI's output."""

    new_session = Agent.new_session
    session_id = CodexAgent.session_id


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "repo" / "llm-hub")


def start_thread(hub, to="gpt"):
    return hub.create_thread("human", "Pick a DB", "Postgres or SQLite?", to, "question").id


def run(hub, tid, modes=("ping-pong", "ping-pong"), max_turns=20, remembers=False, **kw):
    agents = {name: FakeAgent(name, hub.root, mode, remembers=remembers) for name, mode in zip(("claude", "gpt"), modes)}
    alerts = []
    state = runner.run(hub.root, tid, max_turns, mcp_command="llm-hub", agents=agents, alert=alerts.append, **kw)
    return state, agents, alerts


def test_agents_take_turns_until_the_budget_hands_it_to_the_human(hub):
    tid = start_thread(hub)
    state, agents, alerts = run(hub, tid, max_turns=3)
    thread = hub.get(tid)
    assert [p.author for p in thread.posts] == ["human", "gpt", "claude", "gpt"]
    assert thread.meta["awaiting"] == "human"
    assert (state.status, state.posts) == ("done", 3) and "3 turns" in state.reason
    assert alerts == [f"{tid}: {state.reason}"]
    assert runner.load_state(hub.root, tid).status == "done"
    assert "read_thread('T-0001')" in agents["gpt"].prompts[0] and "read-only" in agents["gpt"].prompts[0]


def test_stops_when_an_agent_closes_the_thread(hub):
    tid = start_thread(hub)
    state, _, _ = run(hub, tid, modes=("resolve-at-4", "resolve-at-4"))
    assert hub.get(tid).meta["status"] == "resolved"
    assert state.status == "done" and state.reason.startswith("Closed by")


def test_stops_when_an_agent_needs_the_human(hub):
    tid = start_thread(hub)
    state, _, _ = run(hub, tid, modes=("ping-pong", "ask-human"))
    assert state.posts == 1 and state.reason == "GPT handed it to you."


def test_an_agent_that_never_posts_fails_the_run_after_two_tries(hub):
    tid = start_thread(hub)
    state, agents, _ = run(hub, tid, modes=("ping-pong", "silent"))
    assert state.status == "failed" and "GPT didn't post" in state.reason
    assert len(agents["gpt"].prompts) == 2
    assert "--- gpt" in runner.log_path(hub.root, tid).read_text()


def test_a_sign_in_error_fails_at_once_with_how_to_fix_it(hub):
    tid = start_thread(hub)
    state, agents, _ = run(hub, tid, modes=("ping-pong", "auth"))
    assert state.status == "failed" and len(agents["gpt"].prompts) == 1


def test_files_off_tells_the_agent(hub):
    tid = start_thread(hub)
    _, agents, _ = run(hub, tid, modes=("ping-pong", "ask-human"), files=False)
    assert "can't read the project's files" in agents["gpt"].prompts[0]


@pytest.mark.parametrize("setup, message", [
    (lambda h, t: h.reply("human", t, "Over to me", "human", "note"), "your turn"),
    (lambda h, t: h.resolve("human", t, "Done"), "closed"),
])
def test_preflight_refuses_threads_that_are_not_an_agents_turn(hub, setup, message):
    tid = start_thread(hub)
    setup(hub, tid)
    with pytest.raises(HubError, match=message):
        run(hub, tid)


def test_preflight_checks_sign_in_before_changing_anything(hub):
    tid = start_thread(hub)
    revision = hub.get(tid).revision
    agents = {"claude": FakeAgent("claude", hub.root), "gpt": FakeAgent("gpt", hub.root, signed_in=False)}
    with pytest.raises(HubError, match="gpt isn't signed in"):
        runner.run(hub.root, tid, 5, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    assert hub.get(tid).revision == revision and runner.load_state(hub.root, tid) is None


@pytest.fixture(params=["not installed", "allows too much"])
def gemini_cant_run(request, tmp_path, monkeypatch):
    """Gemini listed on the hub but unable to take a turn: no agy, or Antigravity's own settings allow too much."""
    if request.param == "not installed":
        return runner.AgyAgent("gemini", None), "isn't installed"
    home = tmp_path / "home"
    (home / ".gemini" / "antigravity-cli").mkdir(parents=True)
    (home / ".gemini" / "antigravity-cli" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["read_file(*)"]}}))
    monkeypatch.setattr(Path, "home", lambda: home)
    return runner.AgyAgent("gemini", "/bin/true"), "allows `read_file(*)`"


def run_with_gemini(hub, tid, gemini, claude_mode="ping-pong", max_turns=3):
    agents = {"claude": FakeAgent("claude", hub.root, claude_mode), "gpt": FakeAgent("gpt", hub.root), "gemini": gemini}
    return runner.run(hub.root, tid, max_turns, mcp_command="llm-hub", agents=agents, alert=lambda m: None)


def test_gemini_that_cant_run_doesnt_block_claude_and_gpt(hub, gemini_cant_run):
    gemini, _ = gemini_cant_run
    assert "gemini" in hub.agents
    tid = start_thread(hub)
    state = run_with_gemini(hub, tid, gemini)
    assert state.status == "done" and [p.author for p in hub.get(tid).posts] == ["human", "gpt", "claude", "gpt"]


def test_a_run_whose_turn_is_with_gemini_says_why_it_cant_start(hub, gemini_cant_run):
    gemini, why = gemini_cant_run
    tid = start_thread(hub, to="gemini")
    with pytest.raises(HubError, match=re.escape(why)):
        run_with_gemini(hub, tid, gemini)
    assert runner.load_state(hub.root, tid) is None and hub.get(tid).meta["awaiting"] == "gemini"


def test_a_run_that_reaches_gemini_stops_there_with_why(hub, gemini_cant_run):
    gemini, why = gemini_cant_run
    tid = start_thread(hub, to="claude")
    state = run_with_gemini(hub, tid, gemini, claude_mode="to-gemini")
    thread = hub.get(tid)
    assert [p.author for p in thread.posts] == ["human", "claude"] and thread.meta["awaiting"] == "gemini"
    assert state.status == "failed" and state.reason.startswith("It's Gemini's turn, and it can't take it")
    assert why in state.reason and state.agent is None and state.posts == 1


def test_only_one_run_per_thread(hub):
    tid = start_thread(hub)
    lock = runner.take_lock(hub.root, tid)
    try:
        # the lock alone decides, even before the first run has written its state
        with pytest.raises(HubError, match="already running"):
            run(hub, tid)
        assert runner.take_lock(hub.root, tid) is None
    finally:
        os.close(lock)
    assert runner.runner_pid(hub.root, tid) is None
    state, _, _ = run(hub, tid, modes=("ping-pong", "ask-human"))
    assert state.status == "done"


def test_a_second_start_waits_for_the_first_to_hold_the_lock(hub, tmp_path):
    """Two starts in a row (a double click): the first holds the lock before start_detached returns, so the second
    one's checks see it running."""
    tid = start_thread(hub)
    script = slow_run_script(hub, tid, tmp_path)
    command = tmp_path / "llm-hub"
    command.write_text(f"#!/bin/sh\nexec {sys.executable} {script}\n")
    command.chmod(0o755)
    pid = runner.start_detached(str(command), hub.root, tid, 5)
    try:
        assert runner.runner_pid(hub.root, tid) == pid
        with pytest.raises(HubError, match="already running"):
            runner.preflight(hub.root, tid, {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")})
    finally:
        wait_for(lambda: (s := runner.load_state(hub.root, tid)) and s.agent_pgid)
        assert runner.stop(hub.root, tid)
        wait_for(lambda: runner.runner_pid(hub.root, tid) is None)


def test_preflight_sees_a_run_that_holds_the_lock_before_it_records_its_state(hub):
    """The window behind the flaky double-click test: the lock is taken, the state isn't written yet."""
    tid = start_thread(hub)
    lock = runner.take_lock(hub.root, tid)
    try:
        assert runner.read_state(hub.root, tid) is None
        with pytest.raises(HubError, match="already running"):
            runner.preflight(hub.root, tid, {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")})
    finally:
        os.close(lock)
    runner.preflight(hub.root, tid, {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")})  # free again


def test_start_detached_reports_why_a_run_didnt_start(hub, tmp_path):
    tid = start_thread(hub)
    command = tmp_path / "llm-hub"
    command.write_text("#!/bin/sh\necho 'error: Codex isn'\\''t signed in.'; exit 1\n")
    command.chmod(0o755)
    with pytest.raises(HubError, match="Codex isn't signed in"):
        runner.start_detached(str(command), hub.root, tid, 5)


def test_a_run_whose_process_died_reads_as_stopped(hub):
    tid = start_thread(hub)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    runner.save_state(hub.root, RunState(thread=tid, pid=dead.pid, agent="gpt"))
    state = runner.load_state(hub.root, tid)
    assert state.status == "stopped" and state.agent is None


def slow_run_script(hub, tid, tmp_path):
    """A script that runs the thread with agents that take 30 seconds a turn."""
    script = tmp_path / "run.py"
    script.write_text(textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(Path(__file__).parent)!r})
        from test_runner import FakeAgent
        from llm_hub import runner
        root = {str(hub.root)!r}
        agents = {{n: FakeAgent(n, root, "slow") for n in ("claude", "gpt")}}
        runner.run(root, {tid!r}, 5, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    """))
    return script


def wait_for(condition, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if result := condition():
            return result
        time.sleep(0.05)
    raise AssertionError("timed out")


def agent_turn_started(hub, tid):
    return wait_for(lambda: (s := runner.load_state(hub.root, tid)) and s.agent == "gpt" and s.agent_pgid and s)


def test_stop_ends_a_run_and_its_agent(hub, tmp_path):
    tid = start_thread(hub)
    proc = subprocess.Popen([sys.executable, str(slow_run_script(hub, tid, tmp_path))])
    agent_turn_started(hub, tid)
    assert runner.stop(hub.root, tid)
    proc.wait(timeout=20)
    state = runner.load_state(hub.root, tid)
    assert state.status == "stopped" and len(hub.get(tid).posts) == 1


def test_a_stop_while_the_agent_is_starting_still_stops_it(hub, monkeypatch):
    """SIGTERM between starting the agent and recording it used to be missed: the run then waited out the turn."""
    tid = start_thread(hub)
    real_popen = subprocess.Popen

    def popen(args, *a, **kw):
        proc = real_popen(args, *a, **kw)
        if FAKE_TURN in args:
            os.kill(os.getpid(), signal.SIGTERM)  # the handler runs here, before the run has recorded the agent
        return proc

    monkeypatch.setattr(runner.subprocess, "Popen", popen)
    started = time.monotonic()
    state, _, _ = run(hub, tid, modes=("slow", "slow"), turn_timeout=25)
    assert time.monotonic() - started < 10
    assert state.status == "stopped" and len(hub.get(tid).posts) == 1


def test_an_agent_left_behind_by_a_killed_run_can_be_stopped(hub, tmp_path):
    tid = start_thread(hub)
    proc = subprocess.Popen([sys.executable, str(slow_run_script(hub, tid, tmp_path))])
    pgid = agent_turn_started(hub, tid).agent_pgid
    proc.kill()  # the run dies without a chance to clean up; its agent keeps going
    proc.wait()
    state = runner.load_state(hub.root, tid)
    assert state.status == "running" and "still taking its turn" in state.reason
    with pytest.raises(HubError, match="still taking its turn"):
        run(hub, tid)
    assert runner.stop(hub.root, tid)
    wait_for(lambda: runner.agent_group(RunState(thread=tid, agent_pgid=pgid)) is None)
    state = runner.load_state(hub.root, tid)
    assert state.status == "stopped" and len(hub.get(tid).posts) == 1


def test_a_reused_process_group_is_never_taken_for_the_agent(hub):
    tid = start_thread(hub)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        assert runner.agent_group(RunState(thread=tid, agent_pgid=other.pid)) is None
    finally:
        other.kill()
        other.wait()


def test_allow_turns_sets_the_budget_from_the_posts_so_far(hub):
    tid = start_thread(hub)
    hub.reply("gpt", tid, "Hi", "claude", "answer", expected_revision=1)
    thread = hub.allow_turns(tid, 20)
    assert thread.meta["max_turns"] == 21
    with pytest.raises(HubError):
        hub.allow_turns(tid, 0)


def test_real_agent_commands_are_locked_down(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "codex_model_settings", lambda: {"model": "gpt-x", "model_reasoning_effort": "high"})
    mcp = ["/bin/llm-hub", "--root", "/r/llm-hub", "serve", "--agent", "claude", "--thread", "T-0001"]
    claude = ClaudeAgent("claude", "/bin/claude").command("PROMPT", mcp, tmp_path, files=True)
    assert "--strict-mcp-config" in claude and claude[claude.index("--tools") + 1] == "Read,Grep,Glob"
    # Read/Grep/Glob must not be pre-approved: approved, they'd read the whole disk instead of the project
    allowed = claude[claude.index("--allowedTools") + 1].split(",")
    assert set(allowed) == {"mcp__llm-hub__read_thread", "mcp__llm-hub__reply", "mcp__llm-hub__update_summary",
                            "mcp__llm-hub__update_context", "mcp__llm-hub__propose_order", "mcp__llm-hub__resolve"}
    assert claude[claude.index("--permission-mode") + 1] == "dontAsk"
    assert claude[claude.index("--setting-sources") + 1] == ""
    config = json.loads(claude[claude.index("--mcp-config") + 1])
    assert config["mcpServers"]["llm-hub"]["args"][-2:] == ["--thread", "T-0001"]
    no_files = ClaudeAgent("claude", "/bin/claude").command("PROMPT", mcp, tmp_path, files=False)
    assert no_files[no_files.index("--tools") + 1] == ""

    codex = CodexAgent("gpt", "/bin/codex").command("PROMPT", mcp, tmp_path, files=True)
    assert codex[:2] == ["/bin/codex", "exec"] and codex[-1] == "PROMPT"
    assert "--sandbox" not in codex and "--ignore-user-config" in codex
    assert 'default_permissions="llm_hub"' in codex and 'shell_environment_policy.inherit="core"' in codex
    assert f'permissions.llm_hub.filesystem={{":minimal"="read", {json.dumps(str(tmp_path))}="read"}}' in codex
    assert codex[codex.index("-C") + 1] == str(tmp_path)
    assert 'mcp_servers.llm-hub.command="/bin/llm-hub"' in codex and 'model="gpt-x"' in codex


def test_codex_without_files_reads_only_an_empty_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(runner, "codex_model_settings", lambda: {})
    codex = CodexAgent("gpt", "/bin/codex").command("PROMPT", ["/bin/llm-hub"], tmp_path / "repo", files=False)
    empty = tmp_path / "state" / "no-files"
    assert codex[codex.index("-C") + 1] == str(empty) and empty.is_dir() and not any(empty.iterdir())
    assert str(tmp_path / "repo") not in " ".join(codex)


def test_agents_get_a_minimal_environment(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    claude, codex = ClaudeAgent("claude", None).env(), CodexAgent("gpt", None).env()
    assert claude["MCP_CONNECTION_NONBLOCKING"] == "0"  # Claude waits for the hub tools before answering
    assert "GITHUB_TOKEN" not in claude and "GITHUB_TOKEN" not in codex  # the user's other secrets stay out
    assert claude["ANTHROPIC_API_KEY"] == "sk-ant" and "OPENAI_API_KEY" not in claude  # each gets only its own
    assert codex["OPENAI_API_KEY"] == "sk-openai" and "ANTHROPIC_API_KEY" not in codex
    assert "AWS_SECRET_ACCESS_KEY" not in codex
    for env in (claude, codex):
        assert env["HOME"] == os.environ["HOME"] and env["PATH"] == os.environ["PATH"] and env["LC_ALL"]


def test_agent_env_drops_a_host_claude_sessions_variables(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://host-app")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "abc")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/custom")
    monkeypatch.delenv("CLAUDECODE", raising=False)
    env = ClaudeAgent("claude", None).env()
    assert env["ANTHROPIC_BASE_URL"] == "http://host-app" and env["CLAUDE_CONFIG_DIR"] == "/custom"  # the user's own
    assert "CLAUDE_CODE_SESSION_ID" not in env
    monkeypatch.setenv("CLAUDECODE", "1")
    env = ClaudeAgent("claude", None).env()
    assert "ANTHROPIC_BASE_URL" not in env and "CLAUDE_CONFIG_DIR" not in env and "CLAUDECODE" not in env
    assert env["HOME"] == os.environ["HOME"]


# ---------- each agent resumes its own session ----------

def sessions_of(hub, tid):
    return SessionStore(hub.root, tid).data["sessions"]


def bodies(hub, tid, author):
    return [p.body for p in hub.get(tid).posts if p.author == author]


def test_each_agent_resumes_its_own_session_across_turns_and_runs(hub):
    tid = start_thread(hub)
    _, agents, _ = run(hub, tid, max_turns=4, remembers=True)
    gpt = agents["gpt"].sessions
    assert [s.resume for s in gpt] == [False, True] and gpt[0].id == gpt[1].id
    assert agents["claude"].sessions[0].id != gpt[0].id  # one session per agent
    assert bodies(hub, tid, "gpt") == ["gpt answers (remembers 0)", "gpt answers (remembers 1)"]
    assert "You took earlier turns" in agents["gpt"].prompts[1] and "You took earlier" not in agents["gpt"].prompts[0]
    assert "read_thread('T-0001')" in agents["gpt"].prompts[1]  # it must still read the thread again
    saved = sessions_of(hub, tid)
    assert saved["gpt"]["id"] == gpt[0].id and saved["gpt"]["turns"] == 2
    assert saved["gpt"]["cwd"] == str(hub.root.parent) and saved["gpt"]["files"] is True

    hub.reply("human", tid, "Go on", "gpt", "note")  # a later run on the same thread still remembers
    _, agents, _ = run(hub, tid, max_turns=1, remembers=True)
    assert agents["gpt"].sessions[0].resume and agents["gpt"].sessions[0].id == gpt[0].id
    assert bodies(hub, tid, "gpt")[-1] == "gpt answers (remembers 2)"


def test_a_session_that_cant_be_resumed_is_replaced_without_failing_the_run(hub):
    tid = start_thread(hub)
    store = SessionStore(hub.root, tid)
    store.record("gpt", True, "gone-session", hub.root.parent)  # e.g. its saved chat was deleted
    state, agents, _ = run(hub, tid, max_turns=2, remembers=True)
    assert state.status == "done" and state.posts == 2
    gpt = agents["gpt"].sessions
    assert (gpt[0].id, gpt[0].resume) == ("gone-session", True) and not gpt[1].resume
    assert sessions_of(hub, tid)["gpt"]["id"] == gpt[1].id
    assert "gone-session" in SessionStore(hub.root, tid).ids("gpt")
    assert "trying a fresh session" in runner.log_path(hub.root, tid).read_text()


def test_an_agent_that_fails_in_a_fresh_session_too_still_fails_the_run(hub):
    tid = start_thread(hub)
    SessionStore(hub.root, tid).record("gpt", True, "gone-session", hub.root.parent)
    state, agents, _ = run(hub, tid, modes=("ping-pong", "silent"), remembers=True)
    # one retry for the lost memory, then the usual two tries
    assert state.status == "failed" and [s.resume for s in agents["gpt"].sessions] == [True, False, False]


def test_a_session_id_chosen_by_the_cli_is_read_from_its_output(hub):
    tid = start_thread(hub)
    agents = {"claude": FakeAgent("claude", hub.root, remembers=True),
              "gpt": FakeCodex("gpt", hub.root, remembers=True)}
    runner.run(hub.root, tid, 3, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    first, second = agents["gpt"].sessions
    assert first.id is None and second.resume and second.id == sessions_of(hub, tid)["gpt"]["id"]
    assert bodies(hub, tid, "gpt")[-1] == "gpt answers (remembers 1)"


def test_a_session_is_retired_after_memory_turns(hub):
    (hub.root / "hub.yaml").write_text(yaml.safe_dump({**hub.config, "memory_turns": 2}))
    tid = start_thread(hub)
    _, agents, _ = run(hub, tid, max_turns=6, remembers=True)
    gpt = agents["gpt"].sessions
    assert [s.resume for s in gpt] == [False, True, False] and gpt[2].id != gpt[0].id
    assert gpt[0].id in SessionStore(hub.root, tid).ids("gpt")


def test_memory_turns_zero_turns_memory_off(hub):
    (hub.root / "hub.yaml").write_text(yaml.safe_dump({**hub.config, "memory_turns": 0}))
    tid = start_thread(hub)
    _, agents, _ = run(hub, tid, max_turns=3, remembers=True)
    assert agents["gpt"].sessions == [None, None] and not SessionStore(hub.root, tid).path.exists()


def test_a_session_that_grew_too_long_is_retired(hub):
    tid = start_thread(hub)
    _, agents, _ = run(hub, tid, modes=("ping-pong", "too-long"), max_turns=4, remembers=True)
    assert [s.resume for s in agents["gpt"].sessions] == [False, False]


def test_runs_with_and_without_files_keep_separate_sessions(hub):
    tid = start_thread(hub)
    run(hub, tid, max_turns=1, remembers=True)
    hub.reply("human", tid, "Go on", "gpt", "note")
    _, agents, _ = run(hub, tid, max_turns=1, remembers=True, files=False)
    assert not agents["gpt"].sessions[0].resume
    assert set(sessions_of(hub, tid)) == {"gpt", "gpt/no-files"}


def test_fresh_forgets_earlier_sessions(hub):
    tid = start_thread(hub)
    run(hub, tid, max_turns=1, remembers=True)
    first = sessions_of(hub, tid)["gpt"]["id"]
    hub.reply("human", tid, "Go on", "gpt", "note")
    _, agents, _ = run(hub, tid, max_turns=1, remembers=True, fresh=True)
    assert not agents["gpt"].sessions[0].resume and first in SessionStore(hub.root, tid).ids("gpt")


def test_resumed_turns_keep_every_lockdown_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "codex_model_settings", lambda: {"model": "gpt-x"})
    mcp = ["/bin/llm-hub", "--root", "/r/llm-hub", "serve", "--agent", "claude", "--thread", "T-0001"]
    claude = ClaudeAgent("claude", "/bin/claude")
    throwaway = claude.command("PROMPT", mcp, tmp_path, files=True)
    new = claude.command("PROMPT", mcp, tmp_path, files=True, session=Session("abc"))
    resumed = claude.command("PROMPT", mcp, tmp_path, files=True, session=Session("abc", resume=True))
    assert throwaway[-1] == "--no-session-persistence"
    assert new[:-2] == resumed[:-2] == throwaway[:-1]  # only the session flags differ
    assert new[-2:] == ["--session-id", "abc"] and resumed[-2:] == ["--resume", "abc"]
    assert uuid.UUID(claude.new_session().id)

    codex = CodexAgent("gpt", "/bin/codex")
    throwaway = codex.command("PROMPT", mcp, tmp_path, files=True)
    new = codex.command("PROMPT", mcp, tmp_path, files=True, session=Session(None))
    resumed = codex.command("PROMPT", mcp, tmp_path, files=True, session=Session("abc", resume=True))
    assert "--ephemeral" in throwaway and "--ephemeral" not in new
    assert [a for a in throwaway if a != "--ephemeral"] == new
    assert resumed == [*new[:-1], "resume", "abc", "PROMPT"]  # every option, then `resume <id> <prompt>`
    assert codex.session_id("…\nsession id: 01a23457-a575-7bf0-8346-58f12df45906\n…", Session(None)) \
        == "01a23457-a575-7bf0-8346-58f12df45906"
    assert codex.session_id("no header", Session(None)) is None
    assert codex.workdir(tmp_path, True) == tmp_path


def test_session_store_keeps_a_bounded_list_of_retired_ids(hub):
    store = SessionStore(hub.root, "T-0001")
    for n in range(SessionStore.KEEP_RETIRED + 5):
        store.record("claude", True, f"s{n}", hub.root.parent)
    assert len(store.data["retired"]["claude"]) == SessionStore.KEEP_RETIRED
    assert store.get("claude", True, hub.root.parent / "elsewhere", 6) is None  # ran in another folder
    assert store.get("claude", True, hub.root.parent, 6)["id"] == f"s{SessionStore.KEEP_RETIRED + 4}"


def test_extend_path_adds_tool_folders_after_the_users_own(tmp_path, monkeypatch):
    from llm_hub import runner

    brew, mine = tmp_path / "brew", tmp_path / "mine"
    brew.mkdir()
    mine.mkdir()
    monkeypatch.setattr(runner, "TOOL_DIRS", (str(brew), str(mine), str(tmp_path / "missing")))
    monkeypatch.setenv("PATH", f"{mine}:/usr/bin:/bin")
    runner.extend_path()
    runner.extend_path()  # adding twice changes nothing
    assert os.environ["PATH"] == f"{mine}:/usr/bin:/bin:{brew}"
    assert runner.agent_env()["PATH"] == os.environ["PATH"]  # agents and checks get it too


def test_a_run_does_not_take_a_seats_turn(hub):
    seats = {"backend": {"provider": "claude", "about": "has read the backend repo"}}
    tid = hub.create_thread("human", "Seated", "Over to the backend chat", "backend", "question", seats=seats).id
    with pytest.raises(HubError, match="with the backend seat \\(Claude\\). Runs drive only plain Claude, GPT and Gemini"):
        runner.preflight(hub.root, tid, {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")})
    assert runner.seat_turn(tid, "gpt/data").startswith(f"The turn on {tid} is with the data seat (GPT).")


# ---------- review rounds ----------

def test_a_run_takes_a_rounds_agents_one_after_the_other_then_the_asker(hub):
    tid = start_thread(hub, to="claude")
    agents = {"claude": FakeAgent("claude", hub.root, "round"), "gpt": FakeAgent("gpt", hub.root),
              "gemini": FakeAgent("gemini", hub.root)}
    state = runner.run(hub.root, tid, 10, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    thread = hub.get(tid)
    assert [p.author for p in thread.posts] == ["human", "claude", "gpt", "gemini", "claude"]
    assert thread.posts[1].hand_to == "gpt+gemini" and thread.posts[3].hand_to == "claude"
    assert state.status == "done" and state.posts == 4 and thread.meta["awaiting"] == "human"
    assert "review round" in agents["gpt"].prompts[0] and "hand_to='claude'" in agents["gemini"].prompts[0]
    # The reviews' output stays out of the project's run log.
    log = runner.log_path(hub.root, tid).read_text()
    assert "review turn; its output is kept outside the project" in log
    assert runner.round_log(hub, tid).is_file() and hub.root.parent not in runner.round_log(hub, tid).parents


def test_a_run_stops_at_a_round_participant_it_cant_take_and_keeps_the_round(hub):
    tid = start_thread(hub, to="claude")
    agents = {"claude": FakeAgent("claude", hub.root, "round"), "gpt": FakeAgent("gpt", hub.root),
              "gemini": runner.AgyAgent("gemini", None)}
    state = runner.run(hub.root, tid, 10, mcp_command="llm-hub", agents=agents, alert=lambda m: None)
    thread = hub.get(tid)
    assert state.status == "failed" and "still waits for Gemini" in state.reason and "isn't installed" in state.reason
    assert thread.round is not None and hub.round_status(thread)["answered"] == ["gpt"]
    assert [p.author for p in thread.posts] == ["human", "claude"]  # gpt's answer is still hidden
    # Starting again goes straight to the same reason.
    with pytest.raises(HubError, match="still waits for Gemini"):
        runner.preflight(hub.root, tid, agents)


def test_a_round_of_seats_isnt_run(hub):
    t = hub.create_thread("human", "Seated", "Review.", "web+data", "question",
                          seats={"web": {"provider": "claude", "about": "read the web app"},
                                 "data": {"provider": "gpt", "about": "read the pipeline"}})
    agents = {n: FakeAgent(n, hub.root) for n in ("claude", "gpt")}
    with pytest.raises(HubError, match="still waits for web .*the web seat.*data"):
        runner.preflight(hub.root, t.id, agents)
