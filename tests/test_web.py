import json
import os
import plistlib
import subprocess
import threading

import pytest
from starlette.testclient import TestClient

from llm_hub.setup import app_launcher
from llm_hub.store import HUMAN, Hub, HubError
from llm_hub.web.app import COOKIE, AppConfig, create_app

TOKEN = "s3cret-token"
BASE = "http://127.0.0.1:8770"


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "repo" / "llm-hub")


def make_client(config: AppConfig, signed_in: bool = True) -> TestClient:
    client = TestClient(create_app(config), base_url=BASE)
    if signed_in:
        client.cookies.set(COOKIE, TOKEN)
    return client


@pytest.fixture
def client(hub):
    return make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, poll_interval=0.05))


# ---------- security ----------

def test_api_needs_the_session_cookie(hub):
    anon = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN), signed_in=False)
    assert anon.get("/api/threads").status_code == 401
    assert anon.get("/api/ping").json() == {"app": "llm-hub"}  # no data, so no auth


def test_open_trades_the_token_for_a_cookie(hub):
    anon = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN), signed_in=False)
    assert anon.get("/open?t=wrong", follow_redirects=False).status_code == 401
    resp = anon.get(f"/open?t={TOKEN}", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    cookie = resp.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert anon.get("/api/threads").status_code == 200


def test_rejects_other_hosts_and_cross_site_origins(client):
    assert client.get("/api/threads", headers={"host": "evil.example:8770"}).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 403
    resp = client.post("/api/threads", json={"title": "x", "body": "y", "to": "claude"},
                       headers={"origin": "https://evil.example"})
    assert resp.status_code == 403
    assert client.get("/api/threads", headers={"origin": BASE}).status_code == 200


# ---------- threads ----------

def test_index_is_versioned_and_locked_down(client):
    resp = client.get("/")
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]
    assert resp.headers["cache-control"] == "no-store"
    assert "app.js?v=" in resp.text and "__VERSION__" not in resp.text


def test_state_reports_the_hub(client, hub):
    state = client.get("/api/state").json()
    assert state["hub"]["root"] == str(hub.root)
    assert state["hub"]["agents"] == ["claude", "gpt", "gemini"]
    assert "note" in state["post_types"]


def test_state_without_a_hub(tmp_path):
    def missing():
        raise HubError("No hub selected.")

    state = make_client(AppConfig(resolve=missing, token=TOKEN, recent_hubs=lambda: ["/a"])).get("/api/state").json()
    assert state["hub"] is None and state["recent"] == ["/a"]


def test_create_list_read_reply_resolve(client, hub):
    resp = client.post("/api/threads", json={"title": "Pick a DB", "body": "Postgres or SQLite?", "to": "claude",
                                             "tags": "db, storage"})
    assert resp.status_code == 201
    tid = resp.json()["id"]

    hub.reply("claude", tid, "Postgres.", "human", "answer", expected_revision=1)

    [item] = client.get("/api/threads").json()["threads"]
    assert item["id"] == tid and item["awaiting"] == "human" and item["tags"] == ["db", "storage"]
    assert item["unread"] == 1 and item["last"]["author"] == "claude"

    thread = client.get(f"/api/threads/{tid}").json()
    assert [p["author"] for p in thread["posts"]] == ["human", "claude"]
    assert thread["first_unread"] == "P-002"
    assert client.get("/api/threads").json()["threads"][0]["unread"] == 0  # reading marks it read

    resp = client.post(f"/api/threads/{tid}/posts", json={"body": "Why?", "hand_to": "claude",
                                                         "expected_revision": thread["revision"]})
    assert resp.status_code == 201 and resp.json()["post"]["type"] == "note"
    revision = resp.json()["revision"]

    assert client.post(f"/api/threads/{tid}/resolve", json={"decision": "Postgres", "expected_revision": revision}).status_code == 200
    assert hub.get(tid).meta["status"] == "resolved"
    assert client.get(f"/api/threads/{tid}").json()["decision"] == "Postgres"


def test_close_without_a_decision(client, hub):
    tid = client.post("/api/threads", json={"title": "T", "body": "B", "to": "claude"}).json()["id"]
    assert client.get(f"/api/threads/{tid}").json()["decision"] is None  # open threads have none
    assert client.post(f"/api/threads/{tid}/resolve", json={"decision": "  "}).status_code == 200
    thread = hub.get(tid)
    assert thread.meta["status"] == "resolved" and thread.posts[-1].type == "decision"
    assert thread.posts[-1].body  # agents still see a closing post
    assert client.get(f"/api/threads/{tid}").json()["decision"] is None


def test_reply_refuses_to_post_over_unseen_news(client, hub):
    tid = client.post("/api/threads", json={"title": "T", "body": "B", "to": "claude"}).json()["id"]
    seen = client.get(f"/api/threads/{tid}").json()["revision"]
    hub.reply("claude", tid, "Meanwhile…", "human", "answer", expected_revision=seen)
    resp = client.post(f"/api/threads/{tid}/posts", json={"body": "Hi", "hand_to": "claude", "expected_revision": seen})
    assert resp.status_code == 409 and resp.json()["code"] == "changed"
    assert len(hub.get(tid).posts) == 2


def test_rule_violations_come_back_as_messages(client):
    resp = client.post("/api/threads", json={"title": "", "body": "", "to": "claude"})
    assert resp.status_code == 400 and "required" in resp.json()["error"]
    assert client.get("/api/threads/T-0099").status_code == 400


def test_search(client):
    client.post("/api/threads", json={"title": "Retry policy", "body": "exponential backoff?", "to": "gpt"})
    client.post("/api/threads", json={"title": "Pick a DB", "body": "Postgres?", "to": "gpt"})
    assert [t["title"] for t in client.get("/api/threads?q=backoff").json()["threads"]] == ["Retry policy"]


def test_events_announce_changed_threads(hub):
    tid = hub.create_thread("human", "T", "B", "claude", "question").id
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, poll_interval=0.05, max_events=1))
    # The test client returns only once the stream ends, so the agent posts from another thread meanwhile.
    agent = threading.Timer(0.3, lambda: hub.reply("claude", tid, "Answer", "human", "answer", expected_revision=1))
    agent.start()
    text = client.get("/api/events").text
    agent.join()
    events = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("event:")]
    assert events == ["hello", "change"]
    data = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]
    assert data[-1] == {"threads": [tid], "hub": False}
    # hello carries the app's version, the same one the page's scripts are loaded with, so an old page can reload
    page = client.get("/").text
    assert data[0]["version"] and f"app.js?v={data[0]['version']}" in page


# ---------- hubs, setup, health ----------

def test_switch_hub_by_path_or_picker(hub, tmp_path):
    used = []
    config = AppConfig(resolve=lambda: hub.root, token=TOKEN, use_hub=lambda p: used.append(p) or p,
                       pick_folder=lambda: None)
    c = make_client(config)
    assert c.post("/api/hubs", json={"path": str(tmp_path)}).json() == {"root": str(tmp_path)}
    assert c.post("/api/hubs", json={"pick": True}).json() == {"cancelled": True}
    assert used == [tmp_path]


def test_health_is_cached_and_setup_clears_it(hub):
    calls = []
    config = AppConfig(resolve=lambda: hub.root, token=TOKEN,
                       health=lambda: calls.append(1) or [{"name": "x", "status": "ok", "detail": "", "fix": ""}],
                       setup=lambda: [{"target": "t", "status": "added", "detail": ""}])
    c = make_client(config)
    assert c.get("/api/health").json()["checks"][0]["status"] == "ok"
    c.get("/api/health")
    assert len(calls) == 1
    assert c.post("/api/setup").json()["steps"][0]["status"] == "added"
    c.get("/api/health")
    assert len(calls) == 2


def test_missing_features_say_so(client):
    assert client.get("/api/health").status_code == 501
    assert client.post("/api/setup").status_code == 501
    assert client.post("/api/reveal", json={"what": "anything"}).status_code == 400


# ---------- launcher ----------

def test_launcher_app_bundle(tmp_path):
    home = tmp_path / "home"
    (home / "Library").mkdir(parents=True)
    assert app_launcher(home, "/x/llm-hub", dry_run=False, uninstall=False).status == "added"
    app = home / "Applications" / "LLM Hub.app"
    script = app / "Contents" / "MacOS" / "LLM Hub"
    assert '"/x/llm-hub" app' in script.read_text() and script.stat().st_mode & 0o111
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "LLM Hub" and info["LSUIElement"] is True
    assert info["CFBundleIconFile"] == "AppIcon"
    assert (app / "Contents" / "Resources" / "AppIcon.icns").read_bytes()[:4] == b"icns"
    assert app_launcher(home, "/x/llm-hub", dry_run=False, uninstall=False).status == "present"
    assert app_launcher(home, "/y/llm-hub", dry_run=False, uninstall=False).status == "updated"
    assert app_launcher(home, "/y/llm-hub", dry_run=False, uninstall=True).status == "removed"
    assert not app.exists()
    assert app_launcher(tmp_path / "linux-home", "/x", dry_run=False, uninstall=False).status == "skipped"


# ---------- the runner ----------

class SignedIn:
    def __init__(self, ok=True):
        self.ok = ok

    def login_problem(self):
        return None if self.ok else "Claude Code isn't signed in."


def runner_client(hub, started, signed_in=True):
    agents = lambda: {"claude": SignedIn(signed_in), "gpt": SignedIn()}  # noqa: E731
    return make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, agents=agents,
                                 start_run=lambda root, tid, n: started.append((root, tid, n))))


def test_start_a_run(hub):
    from llm_hub import runner

    started = []
    c = runner_client(hub, started)
    tid = c.post("/api/threads", json={"title": "T", "body": "B", "to": "claude"}).json()["id"]
    resp = c.post(f"/api/threads/{tid}/run", json={"max_turns": 12})
    assert resp.status_code == 202 and started == [(hub.root, tid, 12)]
    assert c.post(f"/api/threads/{tid}/run", json={"max_turns": 500}).status_code == 400

    lock = runner.take_lock(hub.root, tid)  # what a live run holds
    try:
        runner.save_state(hub.root, runner.RunState(thread=tid, pid=os.getpid(), agent="claude", max_turns=12))
        run = c.get(f"/api/threads/{tid}").json()["run"]
        assert run["status"] == "running" and run["agent"] == "claude"
        assert c.get("/api/threads").json()["threads"][0]["run"]["status"] == "running"
        resp = c.post(f"/api/threads/{tid}/run", json={})
        assert resp.status_code == 400 and "already running" in resp.json()["error"]
    finally:
        os.close(lock)


def test_run_refuses_with_a_reason(hub):
    started = []
    tid = hub.create_thread("human", "T", "B", "claude", "question").id
    c = runner_client(hub, started, signed_in=False)
    resp = c.post(f"/api/threads/{tid}/run", json={})
    assert resp.status_code == 400 and "isn't signed in" in resp.json()["error"] and not started
    hub.reply("human", tid, "Mine", "human", "note")
    resp = runner_client(hub, started).post(f"/api/threads/{tid}/run", json={})
    assert resp.status_code == 400 and "your turn" in resp.json()["error"]


def test_stop_a_run(hub, client):
    tid = hub.create_thread("human", "T", "B", "claude", "question").id
    assert client.post(f"/api/threads/{tid}/run/stop").json() == {"stopping": False}
    assert client.post(f"/api/threads/{tid}/run", json={}).status_code == 501


def test_run_progress_is_a_live_update(hub):
    from llm_hub import runner

    tid = hub.create_thread("human", "T", "B", "claude", "question").id
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, poll_interval=0.05, max_events=1))
    progress = threading.Timer(0.3, lambda: runner.save_state(hub.root, runner.RunState(thread=tid, pid=1)))
    progress.start()
    text = client.get("/api/events").text
    progress.join()
    change = [line for line in text.splitlines() if line.startswith("data:")][-1]
    assert json.loads(change[5:])["threads"] == [tid]


def test_read_and_edit_the_context(client, hub):
    tid = client.post("/api/threads", json={"title": "Cache", "body": "LRU?", "to": "gpt",
                                            "context": "**Goal:** pick a cache"}).json()["id"]
    thread = client.get(f"/api/threads/{tid}").json()
    assert thread["context"] == "**Goal:** pick a cache" and thread["context_by"] == "human"

    resp = client.post(f"/api/threads/{tid}/context", json={"context": "**Goal:** LFU", "expected_revision": 1})
    assert resp.status_code == 200 and resp.json()["revision"] == 2
    assert hub.get(tid).context == "**Goal:** LFU"

    # Edits made against an old copy are refused, like replies.
    resp = client.post(f"/api/threads/{tid}/context", json={"context": "stale", "expected_revision": 1})
    assert resp.status_code == 409 and resp.json()["code"] == "changed"

    resp = client.post(f"/api/threads/{tid}/context", json={"context": "x" * 20_001, "expected_revision": 2})
    assert resp.status_code == 400 and "limit" in resp.json()["error"]

    # The human can edit it even when the thread is closed, and an empty one removes it.
    client.post(f"/api/threads/{tid}/resolve", json={})
    revision = hub.get(tid).revision
    resp = client.post(f"/api/threads/{tid}/context", json={"context": "", "expected_revision": revision})
    assert resp.status_code == 200
    thread = client.get(f"/api/threads/{tid}").json()
    assert thread["context"] == "" and thread["context_by"] is None
    assert "## Context" not in hub.get(tid).path.read_text()


def test_new_thread_without_context(client):
    tid = client.post("/api/threads", json={"title": "Plain", "body": "b", "to": "gpt"}).json()["id"]
    assert client.get(f"/api/threads/{tid}").json()["context"] == ""


# ---------- briefs from your chats ----------

def test_chat_context_shows_refreshes_and_removes_briefs(hub, tmp_path, monkeypatch):
    from llm_hub import handoff

    tid = hub.create_thread("human", "Retry policy", "Which backoff?", "gpt", "question").id
    hub.record_origin(tid, "claude", "claude-code", "11111111-2222-4333-8444-555555555555", "/repo")
    built = []

    def fake_build(current, thread_id, agents, force=False, log=None):
        brief, _, meta = handoff.paths(current.root, thread_id, "claude")
        handoff.atomic_write(brief, "## Goal\n- Pick a backoff.")
        handoff.atomic_write(meta, json.dumps({"agent": "claude", "kind": "claude-code", "session_id": "s1",
                                               "transcript": "/chats/s1.jsonl", "messages": 4}))
        built.append((thread_id, force, agents))
        return [{"agent": "claude", "status": "built"}]

    monkeypatch.setattr(handoff, "build", fake_build)
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, agents=lambda: {"claude": "cli"}))
    assert client.get(f"/api/threads/{tid}/chat-context").json() == {"enabled": True, "briefs": [], "origins": ["claude"]}
    data = client.post(f"/api/threads/{tid}/chat-context/refresh", json={}).json()
    assert built == [(tid, True, {"claude": "cli"})] and data["errors"] == []
    [brief] = data["briefs"]
    assert brief["source"] == "Claude Code" and brief["transcript"] == "/chats/s1.jsonl" and "Pick a backoff" in brief["brief"]
    data = client.post(f"/api/threads/{tid}/chat-context/claude/remove", json={}).json()
    assert data["removed"] == ["claude"] and data["briefs"] == []
    assert client.post(f"/api/threads/{tid}/chat-context/claude/remove", json={},
                       headers={"origin": "https://evil.example"}).status_code == 403


def test_chat_context_refresh_is_refused_when_reading_chats_is_off(hub):
    import yaml

    (hub.root / "hub.yaml").write_text(yaml.safe_dump({**hub.config, "chat_context": False}))
    tid = hub.create_thread("human", "T", "Body", "gpt", "question").id
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN, agents=lambda: {}))
    assert client.get(f"/api/threads/{tid}/chat-context").json()["enabled"] is False
    resp = client.post(f"/api/threads/{tid}/chat-context/refresh", json={})
    assert resp.status_code == 400 and "chat_context: false" in resp.json()["error"]


def test_work_order_cards_approve_and_decline(client, hub, tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    tid = client.post("/api/threads", json={"title": "Retry bug", "body": "Fix?", "to": "claude"}).json()["id"]
    order, _, _ = hub.propose_order("claude", tid, "Cap retries", "At most 5.", "uv run pytest -q", "Tests pass.",
                                    expected_revision=1)
    second, _, _ = hub.propose_order("human", tid, "Log retries", "Log each one.", "true", "Always passes.")

    thread = client.get(f"/api/threads/{tid}").json()
    cards = {o["id"]: o for o in thread["orders"]}
    assert cards["W-0001"]["status"] == "proposed" and cards["W-0001"]["check"]["command"] == "uv run pytest -q"
    assert client.get("/api/agents").json()["agents"][0]["name"] == "default"

    other = tmp_path / "other-repo"
    other.mkdir()
    resp = client.post("/api/orders/W-0001/approve", json={"expected_revision": 1, "repository": str(other)})
    assert resp.status_code == 400 and "isn't a git repository" in resp.json()["error"]
    run = lambda *a: subprocess.run(["git", "-C", str(other), *a], check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "start")
    run("branch", "develop")
    resp = client.post("/api/orders/W-0001/approve", json={"expected_revision": 99})
    assert resp.status_code == 409 and resp.json()["code"] == "changed"
    resp = client.post("/api/orders/W-0001/approve", json={"expected_revision": 1, "repository": str(other),
                                                            "agent": "default", "base_branch": "develop"})
    assert resp.status_code == 200 and resp.json()["status"] == "approved"
    assert hub.order("1").repository == str(other.resolve()) and hub.order("1").base_branch == "develop"

    resp = client.post("/api/orders/W-0002/approve", json={"expected_revision": 1, "repository": "no/such/dir"})
    assert resp.status_code == 400 and "no folder" in resp.json()["error"]
    resp = client.post("/api/orders/W-0002/decline", json={"expected_revision": 1, "reason": "Later."})
    assert resp.status_code == 200 and hub.order("2").status == "declined"
    assert client.post("/api/orders/W-0002/approve", json={}).status_code == 400  # declined is final


def test_work_order_run_button_starts_only_approved_orders(hub, tmp_path, monkeypatch):
    from llm_hub import execute

    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(execute, "gh_problem", lambda: None)
    repo = tmp_path / "repo-for-run"
    repo.mkdir()
    def git(*a):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "start")

    class Ready(execute.ClaudeExec):
        def login_problem(self):
            return None

    started = []
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN,
                                   order_drivers=lambda: {"claude": Ready("/bin/claude")},
                                   start_order=lambda root, oid: started.append(oid)))
    tid = hub.create_thread("human", "Retry bug", "Fix?", "claude").id
    order, _, _ = hub.propose_order("human", tid, "Cap retries", "At most 5.", "true", "Always.",
                                    repository=str(repo))
    resp = client.post(f"/api/orders/{order.id}/run", json={})
    assert resp.status_code == 400 and "only an approved" in resp.json()["error"] and not started
    order = hub.approve_order(order.id, HUMAN)
    resp = client.post(f"/api/orders/{order.id}/run", json={"expected_revision": order.revision - 1})
    assert resp.status_code == 409 and not started
    monkeypatch.setattr(execute, "gh_problem", lambda: "gh isn't installed")
    resp = client.post(f"/api/orders/{order.id}/run", json={"expected_revision": order.revision})
    assert resp.status_code == 400 and "gh isn't installed" in resp.json()["error"] and not started
    monkeypatch.setattr(execute, "gh_problem", lambda: None)
    resp = client.post(f"/api/orders/{order.id}/run", json={"expected_revision": order.revision})
    assert resp.status_code == 202 and started == [order.id]
    card = client.get(f"/api/threads/{tid}").json()["orders"][0]
    assert card["status"] == "approved" and card["run"] is None
    assert client.post(f"/api/orders/{order.id}/stop", json={}).json() == {"stopping": False}
    off = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN))
    assert off.post(f"/api/orders/{order.id}/run", json={}).status_code == 501


# ---------- agent editor ----------

def test_agent_editor_api(client, hub, tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    rows = {r["name"]: r for r in client.get("/api/agents").json()["rows"]}
    assert rows["default"]["source"] == "built-in" and rows["default"]["label"] == "built-in"

    form = {"name": "docs-writer", "description": "Writes docs.", "model": "gpt", "max_turns": "12"}
    bad = client.post("/api/agents", json={"fields": {**form, "model": "llama"}, "instructions": "Be brief."})
    assert bad.status_code == 400 and bad.json()["error"].startswith("Model must be one of")
    made = client.post("/api/agents", json={"fields": form, "instructions": "Be brief."}).json()
    [file] = made["files"]
    assert file["source"] == "project" and file["in_effect"] and file["fields"]["max_turns"] == 12
    assert made["usage"] == {} and made["limit"] == 20_000

    # Usage: orders by status for this agent name.
    tid = client.post("/api/threads", json={"title": "Docs", "body": "Write them?", "to": "claude"}).json()["id"]
    hub.propose_order("human", tid, "Write the docs", "Docs for X.", "true", "Always passes.", agent="docs-writer")
    detail = client.get("/api/agents/docs-writer").json()
    assert detail["usage"] == {"proposed": 1} and detail["open_orders"] == 1

    # Edit with the version it was opened at; a stale version is refused.
    saved = client.post("/api/agents/docs-writer", json={"fields": {**form, "description": "Docs, briefly."},
                        "instructions": "Be brief.", "from_source": "project", "version": file["version"]})
    assert saved.status_code == 200 and saved.json()["files"][0]["fields"]["description"] == "Docs, briefly."
    stale = client.post("/api/agents/docs-writer", json={"fields": form, "instructions": "x",
                        "from_source": "project", "version": file["version"]})
    assert stale.status_code == 400 and "changed since you opened it" in stale.json()["error"]

    # Editing the built-in saves your own copy, which replaces it; deleting the copy brings it back.
    builtin = client.get("/api/agents/default").json()["files"][0]
    copy = client.post("/api/agents/default", json={"fields": {**builtin["fields"], "max_turns": 5},
                       "instructions": builtin["instructions"], "from_source": "built-in", "source": "user"}).json()
    assert [(f["source"], f["in_effect"]) for f in copy["files"]] == [("user", True), ("built-in", False)]
    assert (tmp_path / "home" / "agents" / "default.md").is_file()
    rows = {r["name"]: r for r in client.get("/api/agents").json()["rows"]}
    assert rows["default"]["source"] == "user" and rows["default"]["hidden"] == ["built-in"]
    gone = client.post("/api/agents/default/delete", json={"source": "user"}).json()
    assert gone == {"deleted": "default", "in_effect": "built-in"}
    assert client.post("/api/agents/default/delete", json={"source": "built-in"}).status_code == 400

    # A broken file is listed with its reason.
    (hub.root / "agents" / "oops.md").write_text("---\nname: oops\ndescription: x\nmodel: llama\n---\n\nHi.\n")
    rows = {r["name"]: r for r in client.get("/api/agents").json()["rows"]}
    assert rows["oops"]["problem"].startswith("Model must be one of") and rows["oops"]["broken_source"] == "project"
    assert client.get("/api/agents/nobody").status_code == 400


def test_agent_editor_needs_the_cookie_and_same_origin(hub):
    anon = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN), signed_in=False)
    assert anon.get("/api/agents/default").status_code == 401
    assert anon.post("/api/agents", json={}).status_code == 401
    client = make_client(AppConfig(resolve=lambda: hub.root, token=TOKEN))
    evil = {"origin": "https://evil.example"}
    assert client.post("/api/agents", json={}, headers=evil).status_code == 403
    assert client.post("/api/agents/default/delete", json={"source": "project"}, headers=evil).status_code == 403


def test_order_card_shows_the_agent_and_approve_again(client, hub, tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "home"))
    repo = hub.root.parent
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "start")
    tid = client.post("/api/threads", json={"title": "T", "body": "B", "to": "claude"}).json()["id"]
    hub.propose_order("human", tid, "Do it", "Goal.", "true", "Passes.")
    card = client.get(f"/api/threads/{tid}").json()["orders"][0]
    assert card["agent_in_effect"] == {"model": "claude", "source": "built-in", "source_label": "built-in"}
    client.post("/api/orders/W-0001/approve", json={"expected_revision": 1})
    card = client.get(f"/api/threads/{tid}").json()["orders"][0]
    assert card["approved_agent"]["model"] == "claude" and card["approval_problem"] is None

    builtin = client.get("/api/agents/default").json()["files"][0]
    client.post("/api/agents/default", json={"fields": {**builtin["fields"], "model": "gpt"},
                "instructions": builtin["instructions"], "from_source": "built-in", "source": "project"})
    card = client.get(f"/api/threads/{tid}").json()["orders"][0]
    assert "default agent changed since you approved" in card["approval_problem"] and card["approve_again"]
    resp = client.post("/api/orders/W-0001/approve", json={"expected_revision": card["revision"], "agent": "default"})
    assert resp.status_code == 200 and resp.json()["approved_agent"]["model"] == "gpt"
    assert resp.json()["approval_problem"] is None


def test_the_human_declares_seats_and_the_thread_shows_who_holds_them(client, hub):
    seats = {"backend": {"provider": "claude", "about": "has read the backend repo"},
             "reviewer": {"provider": "claude", "about": "reviews with fresh eyes"}}
    r = client.post("/api/threads", json={"title": "Retry", "body": "Which backoff?", "to": "backend", "seats": seats})
    assert r.status_code == 201
    tid = r.json()["id"]
    hub.join_seat(tid, "claude", "backend", "Wrote retry.py.", conversation="claude:claude-code:a")
    data = client.get(f"/api/threads/{tid}").json()
    assert data["awaiting"] == "claude/backend"
    assert data["seats"][0] == {"name": "backend", "provider": "claude", "about": "has read the backend repo",
                                "speaker": "claude/backend", "held": True, "since": data["seats"][0]["since"],
                                "joined_in": "P-002"}
    assert data["seats"][1]["held"] is False and "claude-code" not in json.dumps(data)
    assert data["posts"][1]["type"] == "join" and data["posts"][1]["author"] == "claude/backend"
    r = client.post(f"/api/threads/{tid}/posts", json={"body": "x", "hand_to": "claude", "expected_revision": 2})
    assert r.status_code == 400 and "hand the turn to one of them" in r.json()["error"]
    r = client.post(f"/api/threads/{tid}/posts", json={"body": "Review it", "hand_to": "claude/reviewer",
                                                       "expected_revision": 2})
    assert r.status_code == 201
    r = client.post(f"/api/threads/{tid}/seats", json={"seats": {"backend": seats["backend"]}, "expected_revision": 3})
    assert r.status_code == 400 and "with the reviewer seat" in r.json()["error"]
    r = client.post(f"/api/threads/{tid}/seats", json={"seats": {**seats, "data": {"provider": "gpt", "about": "schema"}},
                                                       "expected_revision": 2})
    assert r.status_code == 409
    r = client.post(f"/api/threads/{tid}/seats", json={"seats": {**seats, "data": {"provider": "gpt", "about": "schema"}},
                                                       "expected_revision": 3})
    assert r.status_code == 200 and [s["name"] for s in r.json()["seats"]] == ["backend", "reviewer", "data"]
