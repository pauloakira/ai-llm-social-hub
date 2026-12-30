"""Keep every test off the real Mac: its home folder, its apps and their settings.

A test once ran `llm-hub setup` with the real `claude` on PATH, and `claude mcp add` wrote a test path into the
user's real ~/.claude.json, which broke the hub in Claude Code. These fixtures make that kind of mistake fail the
test instead of reaching the user's settings.
"""

import os
import subprocess
from pathlib import Path

import pytest

# Programs that change the user's apps or settings, or open windows, when run for real.
REAL_TOOLS = {"claude", "codex", "agy", "gh", "open", "osascript"}


def pytest_configure(config):
    config.addinivalue_line("markers", "real_tools: let this test start the real claude, codex, agy, gh or open")


@pytest.fixture(autouse=True)
def _private_home(tmp_path_factory, monkeypatch):
    """LLM Hub's own folder ($LLM_HUB_HOME) and the home folder in temporary places for every test, so nothing a test
    does (review rounds' answers, run folders, app settings) lands in the real ~/.llm-hub or ~. A test that sets
    either itself overrides it."""
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path_factory.mktemp("llm-hub-home")))
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    # git reads ~/.gitconfig for who commits; tests that commit get a fixed identity instead.
    for key, value in (("GIT_AUTHOR_NAME", "Test"), ("GIT_AUTHOR_EMAIL", "test@example.com"),
                       ("GIT_COMMITTER_NAME", "Test"), ("GIT_COMMITTER_EMAIL", "test@example.com")):
        monkeypatch.setenv(key, value)


def _program(args) -> str | None:
    if isinstance(args, (str, bytes, os.PathLike)):
        args = [args]
    try:
        first = os.fsdecode(list(args)[0])
    except (IndexError, TypeError):
        return None
    return first.split()[0] if first.strip() else None


@pytest.fixture(autouse=True)
def _no_real_tools(request, tmp_path_factory, monkeypatch):
    """Refuse to start the real claude, codex, agy, gh or open. Fakes inside the test's temporary folders are fine.
    Mark a test `real_tools` to allow it. The test fails even when the code under test catches the refusal, as
    setup does for each app."""
    if request.node.get_closest_marker("real_tools"):
        yield
        return
    refused: list[str] = []
    base = Path(tmp_path_factory.getbasetemp()).resolve()
    real_popen = subprocess.Popen

    class GuardedPopen(real_popen):
        def __init__(self, args, *a, **kw):
            program = _program(args)
            if program and Path(program).name in REAL_TOOLS:
                path = Path(program).resolve() if os.sep in program else None
                if path is None or not path.is_relative_to(base):
                    refused.append(program)
                    raise RuntimeError(f"A test tried to run the real {program!r}; use a fake in tmp_path, or mark "
                                       "the test real_tools.")
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    yield
    if refused:
        pytest.fail(f"The test tried to run the real {', '.join(sorted(set(refused)))}; it was refused. Use a fake "
                    "in tmp_path, or mark the test real_tools.")
