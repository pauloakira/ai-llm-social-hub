import pytest


@pytest.fixture(autouse=True)
def _private_home(tmp_path_factory, monkeypatch):
    """LLM Hub's own folder ($LLM_HUB_HOME) in a temporary place for every test, so nothing a test does (review
    rounds' answers, run folders) lands in the real ~/.llm-hub. A test that sets LLM_HUB_HOME itself overrides it."""
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path_factory.mktemp("llm-hub-home")))
