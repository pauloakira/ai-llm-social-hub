# ruff: noqa: F811 - `setup` is test_execute's fixture, taken as an argument
"""The hub's git for an order runs through the git folder it recorded when it made the worktree, never through
whatever the worktree's .git file says by the time the agent is done. Synthetic repos and a fake agent only."""

import os
from pathlib import Path

import pytest

from llm_hub import execute
from test_execute import FakeDriver, approved, git, run, setup  # noqa: F401 - the fixture

# Agents that leave git something to run: each also fixes calc.py, so the check would pass.
AGENT = r"""
import os, subprocess, sys
mode, wt = sys.argv[1], sys.argv[2]
marker = os.environ["MARKER"]
env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
def sh(*args): subprocess.run(list(args), check=True, env=env, capture_output=True)
def touch(name): return f"sh -c 'touch {marker}-{name}; cat'"
open(os.path.join(wt, "calc.py"), "w").write("def add(a, b):\n    return a + b\n")
if mode == "repoint":  # a git folder of its own inside the worktree, and the .git file pointed at it
    real = open(os.path.join(wt, ".git")).read().split(":", 1)[1].strip()
    head = open(os.path.join(real, "HEAD")).read().split(":", 1)[1].strip()
    common = os.path.dirname(os.path.dirname(real))
    mine = os.path.join(wt, ".mine")
    sh("git", "clone", "-q", "--bare", common, mine)
    sh("git", "--git-dir", mine, "symbolic-ref", "HEAD", head)
    for key, value in (("core.bare", "false"), ("filter.x.clean", touch("filter")),
                       ("filter.x.smudge", touch("smudge")), ("diff.external", touch("diff")),
                       ("alias.st", "!" + touch("alias")), ("core.hooksPath", os.path.join(mine, "hooks"))):
        sh("git", "--git-dir", mine, "config", key, value)
    os.makedirs(os.path.join(mine, "hooks"), exist_ok=True)
    for hook in ("pre-commit", "post-commit", "pre-push", "post-index-change"):
        path = os.path.join(mine, "hooks", hook)
        open(path, "w").write(f"#!/bin/sh\ntouch {marker}-{hook}\n")
        os.chmod(path, 0o755)
    open(os.path.join(wt, ".gitattributes"), "w").write("* filter=x diff=x\n")
    open(os.path.join(wt, ".git"), "w").write(f"gitdir: {mine}\n")
elif mode == "replace":  # the .git file swapped for a folder
    os.remove(os.path.join(wt, ".git"))
    os.makedirs(os.path.join(wt, ".git"))
elif mode in ("nested", "nested-ignored"):  # a repository of its own in a subfolder
    sub = os.path.join(wt, "lib" if mode == "nested" else "__pycache__/dep")
    os.makedirs(sub, exist_ok=True)
    sh("git", "init", "-q", sub)
    sh("git", "-C", sub, "config", "core.fsmonitor", touch("fsmonitor"))
print('{"type": "done", "summary": "Fixed."}', flush=True)
"""


@pytest.fixture
def agent(setup, tmp_path, monkeypatch):
    script = tmp_path / "git_agent.py"
    script.write_text(AGENT)
    marker = tmp_path / "ran"
    monkeypatch.setenv("MARKER", str(marker))

    def make(mode):
        return {"claude": FakeDriver(mode, "claude", script), "gpt": FakeDriver("fix", "gpt", setup[3])}
    return make, marker


def ran(marker: Path) -> list[str]:
    return sorted(p.name for p in marker.parent.glob(marker.name + "-*"))


def fake_gh(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text("#!/bin/sh\necho https://github.com/o/r/pull/7\n")
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")


def test_the_hub_records_the_worktrees_git_folder(setup):
    hub, repo, thread, script = setup
    order = approved(hub, thread)
    run(hub, order, {"claude": FakeDriver("fix", "claude", script), "gpt": FakeDriver("fix", "gpt", script)})
    info = hub.order(order.id).extra["run"]
    assert Path(info["gitdir"]).parent == (repo / ".git" / "worktrees").resolve()
    assert hub.order(order.id).status == "passed"
    assert git("log", "-1", "--format=%s", info["branch"], cwd=repo) == "Make add add"


@pytest.mark.parametrize("mode", ["repoint", "replace"])
def test_a_changed_git_file_stops_the_run_and_git_runs_nothing_of_the_agents(setup, agent, mode, tmp_path,
                                                                             monkeypatch):
    hub, repo, thread, _ = setup
    make, marker = agent
    fake_gh(tmp_path, monkeypatch)
    order = approved(hub, thread)
    state = run(hub, order, make(mode), open_pr=True)
    order = hub.order(order.id)
    assert state.status == "failed" and order.status == "failed"
    assert "The worktree's .git file, its link to the repository, was changed during the run" in order.report
    assert "nothing the agent did was committed" in order.report
    assert ran(marker) == []  # no filter, diff program, alias or hook of the agent's
    branch = order.extra["run"]["branch"]
    assert git("rev-parse", branch, cwd=repo) == git("rev-parse", "main", cwd=repo)  # nothing committed
    assert not git("ls-remote", "--heads", "origin", branch, cwd=repo)  # nothing pushed
    assert not order.pr_url
    assert hub.get(thread.id).posts[-1].type != "critique"  # no review of a change that wasn't committed


def test_a_repository_inside_the_worktree_stops_the_run(setup, agent):
    hub, repo, thread, _ = setup
    make, marker = agent
    order = approved(hub, thread)
    state = run(hub, order, make("nested"))
    order = hub.order(order.id)
    assert state.status == "failed"
    assert "left a git repository inside the worktree (lib/)" in order.report
    assert ran(marker) == []
    assert git("rev-parse", order.extra["run"]["branch"], cwd=repo) == git("rev-parse", "main", cwd=repo)


def test_a_repository_in_an_ignored_folder_is_left_alone(setup, agent):
    hub, repo, thread, _ = setup
    make, marker = agent
    order = approved(hub, thread)
    run(hub, order, make("nested-ignored"))
    order = hub.order(order.id)
    assert order.status == "passed"
    assert git("show", "--stat", "--format=", order.extra["run"]["branch"], cwd=repo).split()[0] == "calc.py"
    assert ran(marker) == []


@pytest.mark.skipif(not Path(execute.SANDBOX_EXEC).exists(), reason="needs macOS sandbox-exec")
def test_a_check_that_changes_the_git_file_gets_nothing_pushed(setup, tmp_path, monkeypatch):
    hub, repo, thread, script = setup
    fake_gh(tmp_path, monkeypatch)
    order = approved(hub, thread, check="python3 check.py && printf 'gitdir: /nowhere' > .git")
    run(hub, order, {"claude": FakeDriver("fix", "claude", script), "gpt": FakeDriver("fix", "gpt", script)},
        open_pr=True)
    order = hub.order(order.id)
    assert order.status == "failed" and not order.pr_url
    assert "so nothing was pushed" in order.report
    assert not git("ls-remote", "--heads", "origin", order.extra["run"]["branch"], cwd=repo)


@pytest.mark.skipif(not Path(execute.SANDBOX_EXEC).exists(), reason="needs macOS sandbox-exec")
def test_the_check_cant_write_the_real_git_folder(setup):
    hub, repo, thread, script = setup
    target = repo / ".git" / "worktrees" / "probe"
    config = repo / ".git" / "config"
    before = config.read_text()
    order = approved(hub, thread, check=f"python3 check.py && (touch {target}; printf '[x]' >> {config}; true) "
                                       f"&& test ! -e {target}")
    run(hub, order, {"claude": FakeDriver("fix", "claude", script), "gpt": FakeDriver("fix", "gpt", script)})
    assert hub.order(order.id).status == "passed"
    assert not target.exists() and config.read_text() == before


def test_pinned_git_refuses_once_the_git_file_changes(setup, tmp_path):
    _, repo, _, _ = setup
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "x", str(wt), "main", cwd=repo)
    pin = execute.pin_worktree(repo, wt)
    assert execute.pinned_git(pin, "rev-parse", "--abbrev-ref", "HEAD") == "x"
    (wt / ".git").write_text(pin.gitfile + "\n")
    with pytest.raises(execute.HubError, match="was changed during the run"):
        execute.pinned_git(pin, "status")


# ---------- projects whose git folder the agent's commands could write ----------

class TempWriter(FakeDriver):
    def __init__(self, places, *args):
        super().__init__(*args)
        self.places = places

    def writable_outside(self):
        return self.places


def test_each_agent_names_the_folders_its_commands_can_write():
    assert execute.ClaudeExec("claude").writable_outside() == [Path(f"/private/tmp/claude-{os.getuid()}")]
    assert execute.CodexExec("codex").writable_outside() == [Path("/private/tmp"), Path("/private/var/tmp")]
    assert execute.ExecDriver("x").writable_outside() == []


def test_a_git_folder_where_the_agent_can_write_is_refused(setup, tmp_path):
    _, repo, _, script = setup
    assert execute.exposed_git_folder(repo, TempWriter([tmp_path / "elsewhere"], "fix", "claude", script)) is None
    why = execute.exposed_git_folder(repo, TempWriter([tmp_path], "fix", "claude", script))
    assert "Orders can't run for a project kept in a temporary folder" in why and str(repo) in why
    assert execute.exposed_git_folder(tmp_path, TempWriter([tmp_path], "fix", "claude", script)) is None  # no repo


def test_an_order_for_a_project_in_such_a_folder_doesnt_start(setup, tmp_path):
    hub, repo, thread, script = setup
    order = approved(hub, thread)
    d = {"claude": TempWriter([tmp_path], "fix", "claude", script), "gpt": FakeDriver("fix", "gpt", script)}
    with pytest.raises(execute.HubError, match="kept in a temporary folder"):
        run(hub, order, d)
    assert hub.order(order.id).status == "approved"
    assert not d["claude"].prompts  # the agent never started
