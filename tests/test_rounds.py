"""Review rounds: a hand-off to several participants, each answering once, unseen by the others until all are in."""

import json
import re
from pathlib import Path

import pytest

from llm_hub.store import POST_HEADER, Hub, HubError, parse_thread


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "repo" / "llm-hub")


def open_round(hub, to="claude+gemini", asker="gpt"):
    """A thread where `asker` has the turn, then its proposal handed to a round."""
    t = hub.create_thread("human", "Cache plan", "Plan the cache.", asker, "question")
    t, post, _ = hub.reply(asker, t.id, "Proposal: an LRU in front of the DB.", to, "proposal",
                           expected_revision=t.revision)
    return t, post


def test_a_hand_off_to_several_opens_a_round(hub):
    for to in ("claude+gemini", "claude, gemini", ["claude", "gemini"]):
        t, post = open_round(hub, to)
        assert post.hand_to == "claude+gemini" and t.meta["awaiting"] == "claude+gemini"
        assert t.round == {"asker": "gpt", "asked": ["claude", "gemini"], "question": post.id}
        assert {"claude", "gemini", "gpt"} <= set(t.meta["participants"]) and "claude+gemini" not in t.meta["participants"]
    # The file keeps the old header shape: an older LLM Hub parses it.
    text = hub.get(t.id).path.read_text()
    assert POST_HEADER.match(f"### {post.id} · gpt → claude+gemini · proposal · {post.ts}")
    assert parse_thread(text).posts[-1].hand_to == "claude+gemini"


@pytest.mark.parametrize("to, message", [
    ("claude+human", "'human' and 'none' can't be in it"),
    ("claude+none", "'human' and 'none' can't be in it"),
    ("claude+gpt", "can't review in a round you open"),
    ("claude+claude", "each participant in the round once"),
    ("claude+llama", "Unknown hand_to 'llama'"),
])
def test_who_can_be_in_a_round(hub, to, message):
    with pytest.raises(HubError, match=message):
        open_round(hub, to)


def test_a_new_thread_can_open_a_round(hub):
    t = hub.create_thread("human", "Review", "Please review.", "claude+gpt", "question")
    assert t.round == {"asker": "human", "asked": ["claude", "gpt"], "question": "P-001"}
    my_turn, _ = hub.inbox("claude")
    assert t.id in [x.id for x in my_turn]


def test_answers_stay_hidden_from_the_other_reviewers_until_the_last_is_in(hub):
    t, question = open_round(hub)
    revision, before = t.revision, t.path.read_text()
    # Both read; claude answers.
    _, seen = hub.read("claude", t.id)
    hub.read("gemini", t.id)
    t2, pending, notes = hub.reply("claude", t.id, "LRU is fine; watch the TTL. PINEAPPLE", "gpt", "critique",
                                   expected_revision=revision)
    assert pending.id == "pending" and "hidden from the other reviewers" in notes[-1] and "gemini" in notes[-1]
    # Nothing of it in the thread file, its revision or its last change; nor in another reviewer's reads.
    fresh = hub.get(t.id)
    assert fresh.path.read_text() == before and fresh.revision == revision
    _, new_for_gemini = hub.read("gemini", t.id)
    assert new_for_gemini == []
    _, everything = hub.read("gemini", t.id, only_new=False)
    assert all("PINEAPPLE" not in p.body for p in everything)
    assert hub.search("PINEAPPLE") == []
    assert all(n == 0 for _, n in hub.inbox("gpt")[1])
    # The answer is kept outside the project.
    assert not any("PINEAPPLE" in f.read_text() for f in hub.root.rglob("*") if f.is_file())
    # Its author sees it as its own pending answer; the human's views see the round.
    assert hub.pending_answer(fresh, "claude").body.endswith("PINEAPPLE")
    assert hub.pending_answer(fresh, "gemini") is None
    status = hub.round_status(fresh)
    assert status["answered"] == ["claude"] and status["pending"] == ["gemini"]
    # It's still gemini's turn, not claude's.
    assert [x.id for x in hub.inbox("gemini")[0]] == [t.id] and hub.inbox("claude")[0] == []


def test_reviewers_answer_in_parallel_then_the_asker_gets_all_of_them(hub):
    t, question = open_round(hub)
    revision, turns = t.revision, t.meta["turns"]
    hub.reply("gemini", t.id, "Use Redis instead.", "claude", "critique", expected_revision=revision)
    t2, post, notes = hub.reply("claude", t.id, "LRU is fine.", "gpt", "answer", re_=question.id,
                                expected_revision=revision)  # the same revision: parallel answers don't clash
    assert [(p.author, p.hand_to) for p in t2.posts[-2:]] == [("gemini", "gpt"), ("claude", "gpt")]
    assert post is t2.posts[-1] and post.re == question.id and post.id == "P-004"
    assert t2.meta["awaiting"] == "gpt" and t2.round is None and "round" not in t2.meta
    assert t2.meta["last_round"] == {"question": question.id, "asker": "gpt", "asked": ["claude", "gemini"],
                                     "answered": ["gemini", "claude"], "ended": "answered"}
    assert t2.meta["turns"] == turns + 2 and t2.revision == revision + 1
    assert "Everyone answered" in notes[-1]
    assert hub.round_status(t2) is None and not hub._round_path(t.id).exists()
    # Now everyone reads everything; the asker has the final word.
    _, new_for_claude = hub.read("claude", t.id)
    assert [p.author for p in new_for_claude] == ["gemini", "claude"]  # its own answer too, now with its ID
    hub.resolve("gpt", t.id, "LRU, with a TTL.", expected_revision=t2.revision)


def test_what_a_reviewer_cant_do_inside_a_round(hub, tmp_path):
    t, question = open_round(hub)
    rev = t.revision
    with pytest.raises(HubError, match="decision when the round ends"):
        hub.resolve("claude", t.id, "Done.", expected_revision=rev)
    with pytest.raises(HubError, match="decision when the round ends"):
        hub.reply("claude", t.id, "I decide.", "gpt", "decision", expected_revision=rev)
    with pytest.raises(HubError, match="changed since you read it"):
        hub.reply("claude", t.id, "Stale.", "gpt", "answer", expected_revision=rev - 1)
    with pytest.raises(HubError, match="Pass expected_revision"):
        hub.reply("claude", t.id, "No revision.", "gpt", "answer")
    for write in (lambda: hub.update_summary("claude", t.id, "- x", expected_revision=rev),
                  lambda: hub.update_context(t.id, "ctx", "claude", expected_revision=rev)):
        with pytest.raises(HubError, match="wait until the round ends"):
            write()
    _, _, notes = hub.reply("claude", t.id, "Fine.", "gemini", "answer", expected_revision=rev)
    assert any("your hand_to (gemini) was ignored" in n for n in notes)  # no replying to another reviewer
    with pytest.raises(HubError, match="answered in this round already"):
        hub.reply("claude", t.id, "One more thing.", "gpt", "answer", expected_revision=rev)
    with pytest.raises(HubError, match="refer to posts you can read"):
        hub.reply("gemini", t.id, "Re claude.", "gpt", "answer", re_="P-009", expected_revision=rev)
    # The asker waits, and nobody else gets in.
    with pytest.raises(HubError, match="Wait for their answers"):
        hub.reply("gpt", t.id, "Also consider X.", "claude+gemini", "note", expected_revision=rev)
    with pytest.raises(HubError, match="Wait for their answers"):
        hub.update_summary("gpt", t.id, "- x", expected_revision=rev)


def test_the_budget_ends_a_round(hub):
    t, question = open_round(hub)
    hub.allow_turns(t.id, 1)  # one more agent post
    t = hub.get(t.id)
    _, post, notes = hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    t = hub.get(t.id)
    assert t.meta["awaiting"] == "human" and post.hand_to == "human" and t.round is None
    assert t.meta["last_round"]["ended"] == "budget" and t.meta["last_round"]["answered"] == ["gemini"]
    assert any("Turn budget" in n for n in notes) and any("Not answered: claude" in n for n in notes)


def test_the_human_can_end_a_round_early(hub):
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    with pytest.raises(HubError, match="Only the human"):
        hub.end_round(t.id, by="gpt")
    t, notes = hub.end_round(t.id)
    assert t.meta["awaiting"] == "gpt" and [p.author for p in t.posts[-1:]] == ["claude"]
    assert t.meta["last_round"]["ended"] == "human" and "Not answered: gemini" in notes[-1]
    with pytest.raises(HubError, match="no open review round"):
        hub.end_round(t.id)
    # A round the human asked for comes back to the human.
    t2 = hub.create_thread("human", "Review", "Please review.", "claude+gpt", "question")
    assert hub.end_round(t2.id)[0].meta["awaiting"] == "human"


def test_a_human_reply_during_a_round_ends_it_first(hub):
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    t, post, notes = hub.reply("human", t.id, "Let's hear gemini later.", "gpt", "note")
    assert [p.author for p in t.posts[-2:]] == ["claude", "human"] and t.meta["awaiting"] == "gpt"
    assert t.meta["last_round"]["ended"] == "human" and any("Not answered: gemini" in n for n in notes)


def test_a_reviewers_chat_isnt_recorded_as_an_origin_until_the_round_ends(hub):
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    hub.record_origin(t.id, "claude", "claude-code", "sess-1", "/repo")
    assert "claude" not in hub.origins(t.id)  # a brief from that chat would show its answer to gemini
    hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    assert hub.origins(t.id)["claude"]["session_id"] == "sess-1"


def test_rounds_with_seats(hub):
    t = hub.create_thread("human", "Seated", "Review this.", "none", "question",
                          seats={"web": {"provider": "claude", "about": "read the web app"},
                                 "data": {"provider": "claude", "about": "read the pipeline"},
                                 "lead": {"provider": "gpt", "about": "owns the plan"}})
    t, _, _ = hub.reply("human", t.id, "Lead, propose.", "lead", "note")
    hub.join_seat(t.id, "gpt", "lead", "I own it.", conversation="g1")
    t = hub.get(t.id)
    with pytest.raises(HubError, match="has seats"):
        hub.reply("gpt", t.id, "Review.", "claude+gemini", "proposal", expected_revision=t.revision,
                  conversation="g1")
    t, q, _ = hub.reply("gpt", t.id, "Review.", "web+data", "proposal", expected_revision=t.revision,
                        conversation="g1")
    assert t.round["asked"] == ["claude/web", "claude/data"] and t.round["asker"] == "gpt/lead"
    # Free seats in the round are offered; a chat that joins after the round opened can answer.
    assert [x.id for x in hub.open_seats("claude", conversation="c1")] == [t.id]
    hub.join_seat(t.id, "claude", "web", "Read the web app.", conversation="c1")
    t = hub.get(t.id)
    assert t.round is not None  # a joining note keeps the round open
    hub.reply("claude", t.id, "Web: fine.", "lead", "answer", expected_revision=t.revision, conversation="c1")
    # A chat that takes over a seat that has answered can't answer again.
    hub.join_seat(t.id, "claude", "web", "I'm the new web chat.", conversation="c2")
    t = hub.get(t.id)
    with pytest.raises(HubError, match="answered in this round already"):
        hub.reply("claude", t.id, "Web again.", "lead", "answer", expected_revision=t.revision, conversation="c2")
    hub.join_seat(t.id, "claude", "data", "Read the pipeline.", conversation="c3")
    t = hub.get(t.id)
    t, post, _ = hub.reply("claude", t.id, "Data: fine.", "lead", "answer", expected_revision=t.revision,
                           conversation="c3")
    assert t.meta["awaiting"] == "gpt/lead" and hub.writers(t.id)[post.id] == "c3"
    # A seat in an open round can't be removed.
    t2, _, _ = hub.reply("gpt", t.id, "Again.", "web+data", "proposal", expected_revision=t.revision,
                         conversation="g1")
    with pytest.raises(HubError, match="is in a review round. End it first"):
        hub.set_seats(t.id, {"web": {"provider": "claude", "about": "x"}, "lead": {"provider": "gpt", "about": "y"}})


def test_a_round_an_older_llm_hub_moved_on_from_keeps_its_answers(hub):
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    # An older LLM Hub only knows `awaiting`: the human's post there hands the turn on and leaves `round` behind.
    text = t.path.read_text().replace("awaiting: claude+gemini", "awaiting: gpt")
    text += "### P-003 · human → gpt · note · 2026-12-21T10:00:00-03:00\n\nOver to gpt.\n"
    t.path.write_text(text)
    t = hub.get(t.id)
    assert t.round is None and hub.round_status(t) is None
    t, _, _ = hub.reply("human", t.id, "Hello again.", "gpt", "note")  # any write settles it
    assert [p.author for p in t.posts[-3:]] == ["human", "claude", "human"]
    assert t.meta["last_round"]["ended"] == "outside" and "round" not in t.meta
    # The answer lands after what the older hub wrote, with the next ID, and the turn stays where it was put.
    assert [(p.id, p.body) for p in t.posts[-2:]] == [("P-004", "Fine."), ("P-005", "Hello again.")]
    assert t.meta["last_round"]["answered"] == ["claude"] and t.meta["awaiting"] == "gpt"
    assert not hub._round_path(t.id).exists() and hub.writers(t.id).get("P-004") is None


def test_answers_left_by_a_crash_after_the_round_ended_are_dropped(hub):
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    saved = hub._round_path(t.id).read_text()
    hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    hub._round_path(t.id).write_text(saved)  # as if the hub died between saving the thread and removing the file
    t, _, _ = hub.reply("gpt", t.id, "Thanks.", "human", "note", expected_revision=hub.get(t.id).revision)
    assert not hub._round_path(t.id).exists() and sum(p.body == "Fine." for p in t.posts) == 1


def test_threads_without_rounds_are_unchanged(hub):
    t = hub.create_thread("human", "Plain", "Q?", "claude", "question")
    t, post, notes = hub.reply("claude", t.id, "A.", "gpt", "answer", expected_revision=t.revision)
    assert "round" not in t.meta and "last_round" not in t.meta and post.hand_to == "gpt" and notes == []
    assert not re.search(r"round", t.path.read_text())
    assert json.loads(json.dumps(t.meta))["participants"] == ["human", "claude", "gpt"]


# ---------- through the hub's tools ----------

def test_a_round_through_the_tools(hub):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    def text(result) -> str:
        return "\n".join(c.text for c in result.content)

    async def run():
        async with Client(build_server("claude", lambda: hub.root)) as claude, \
                Client(build_server("gpt", lambda: hub.root)) as gpt, \
                Client(build_server("gemini", lambda: hub.root)) as gemini:
            t = hub.create_thread("human", "Cache plan", "Plan it.", "gpt", "question")
            out = text(await gpt.call_tool("reply", {"thread_id": t.id, "body": "LRU, please review.",
                                                     "hand_to": "claude+gemini", "type": "proposal",
                                                     "expected_revision": 1}))
            assert "The turn is with claude+gemini" in out
            assert "review round for gpt: answer once" in text(await claude.call_tool("inbox", {}))
            read = text(await claude.call_tool("read_thread", {"thread_id": t.id}))
            assert "Your turn: your review" in read and "hand_to='gpt'" in read and "expected_revision=2" in read
            out = text(await claude.call_tool("reply", {"thread_id": t.id, "body": "Fine. MANGO",
                                                        "hand_to": "gemini", "expected_revision": 2}))
            assert "posted when the round ends" in out and "was ignored" in out
            # claude sees its own pending answer; gemini sees nothing of it, anywhere.
            mine = text(await claude.call_tool("read_thread", {"thread_id": t.id, "only_new": False}))
            assert "MANGO" in mine and "You've answered in this round" in mine
            for call, args in (("read_thread", {"thread_id": t.id, "only_new": False}), ("inbox", {}),
                               ("list_threads", {})):
                assert "MANGO" not in text(await gemini.call_tool(call, args))
            assert text(await gemini.call_tool("search", {"query": "MANGO"})) == "No matches for 'MANGO'."
            assert "MANGO" not in text(await gpt.call_tool("read_thread", {"thread_id": t.id}))
            waiting = text(await gpt.call_tool("read_thread", {"thread_id": t.id}))
            assert "Not your turn: a review round is open" in waiting
            busy = await gpt.call_tool("update_summary", {"thread_id": t.id, "summary": "- x", "expected_revision": 2})
            assert busy.is_error and "Wait for their answers" in text(busy)
            out = text(await gemini.call_tool("reply", {"thread_id": t.id, "body": "Redis.", "hand_to": "gpt",
                                                        "expected_revision": 2}))
            assert "Posted P-004" in out and "The turn is with gpt" in out and "Everyone answered" in out
            read = text(await gpt.call_tool("read_thread", {"thread_id": t.id}))
            assert "MANGO" in read and "Redis." in read and "Last review round (P-002" in read
            assert "**Your turn.**" in read

    anyio.run(run)


# ---------- the app ----------

def test_the_app_shows_a_round_to_the_human_and_ends_it(hub):
    import threading

    from starlette.testclient import TestClient

    from llm_hub.web.app import COOKIE, AppConfig, create_app

    def client(**extra):
        c = TestClient(create_app(AppConfig(resolve=lambda: hub.root, token="tok", poll_interval=0.05, **extra)),
                       base_url="http://127.0.0.1:8770")
        c.cookies.set(COOKIE, "tok")
        return c

    app = client()
    t = app.post("/api/threads", json={"title": "Review", "body": "Please review.", "to": "claude+gpt"}).json()
    tid = t["id"] if "id" in t else t["thread"]["id"]
    listed = app.get("/api/threads").json()
    row = next(x for x in (listed["threads"] if isinstance(listed, dict) else listed) if x["id"] == tid)
    assert row["round"]["pending"] == ["claude", "gpt"] and "answers" not in row["round"]
    # A reviewer's answer reaches the page live, though it changes neither the thread file nor its revision.
    live = client(max_events=1)
    agent = threading.Timer(0.3, lambda: hub.reply("claude", tid, "Looks fine. KIWI", "human", "answer",
                                                   expected_revision=1))
    agent.start()
    text = live.get("/api/events").text
    agent.join()
    assert json.loads([ln for ln in text.splitlines() if ln.startswith("data:")][-1][5:])["threads"] == [tid]
    full = app.get(f"/api/threads/{tid}").json()
    assert full["round"]["answered"] == ["claude"] and full["round"]["answers"][0]["body"] == "Looks fine. KIWI"
    assert all("KIWI" not in p["body"] for p in full["posts"])
    # The human ends it early: the answer is posted and the turn comes back.
    out = app.post(f"/api/threads/{tid}/round/end").json()
    assert out["awaiting"] == "human" and "Not answered: gpt" in out["notes"][-1]
    full = app.get(f"/api/threads/{tid}").json()
    assert full["round"] is None and full["posts"][-1]["body"] == "Looks fine. KIWI"
    assert full["last_round"]["ended"] == "human"
    assert app.post(f"/api/threads/{tid}/round/end").status_code == 400


# ---------- out of reach, owner-only ----------

def test_the_answers_are_owner_only_and_outside_the_project(hub):
    import stat

    from llm_hub import runner
    t, _ = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    path = hub._round_path(t.id)
    assert hub.root.parent not in path.parents
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == stat.S_IMODE(path.parent.parent.stat().st_mode) == 0o700
    path.parent.chmod(0o755)  # a folder made looser later is tightened again on the next answer
    hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(runner.round_log(hub, t.id).stat().st_mode) == 0o600


def test_each_runner_is_kept_out_of_the_rounds_folder(hub, tmp_path):
    """The commands each run builds (checked for real with claude, `codex sandbox` and the agy hook, see PR #39)."""
    from llm_hub.agy_gate import decide
    from llm_hub.runner import AgyAgent, ClaudeAgent, CodexAgent
    t, _ = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    answers, repo = hub._round_path(t.id), hub.root.parent
    mcp = ["/opt/llm-hub", "serve", "--agent", "x", "--thread", t.id]
    for files in (True, False):
        # Claude: no settings that could widen its reads; with files, only the project (its working directory).
        claude = ClaudeAgent("claude", "/bin/claude")
        cmd = claude.command("P", mcp, repo, files=files)
        assert cmd[cmd.index("--setting-sources") + 1] == "" and "--add-dir" not in cmd
        assert cmd[cmd.index("--tools") + 1] == ("Read,Grep,Glob" if files else "")
        assert claude.launch_dir(repo, files, mcp) in ((repo,) if files else (claude.workdir(repo, files),))
        # Codex: the profile reads system files and one folder, never LLM Hub's own.
        codex = CodexAgent("gpt", "/bin/codex").command("P", mcp, repo, files=files)
        table = next(a for a in codex if a.startswith("permissions."))
        readable = [part.split("=")[0].strip().strip('"') for part in table.split("{", 1)[1].rstrip("}").split(",")]
        assert readable == [":minimal", str(repo if files else runner_no_files())]
        assert all(answers.parent.parent != Path(r) and Path(r) not in answers.parents for r in readable[1:])
        # Antigravity: its gate denies the rounds folder by any route, from its run folder next door.
        agy = AgyAgent("gemini", "/bin/agy")
        agy.command("P", mcp, repo, files=files)
        ws = agy.launch_dir(repo, files, mcp)
        gate = json.loads((ws / ".agents" / "llm-hub-gate.json").read_text())
        (ws / "link").symlink_to(answers.parent)
        for path in (str(answers), f"{ws}/../../rounds/{answers.parent.name}/{answers.name}",
                     str(ws / "link" / answers.name), f"file://{answers.parent}"):
            assert decide({"name": "read_file", "args": {"Path": path}}, gate)[0] == "deny", path
        assert decide({"name": "list_dir", "args": {"DirectoryPath": str(answers.parent)}}, gate)[0] == "deny"
        (ws / "link").unlink()


def runner_no_files():
    from llm_hub.runner import no_files_dir
    return no_files_dir()


def test_a_review_turn_wont_get_the_project_when_the_answers_are_inside_it(tmp_path, monkeypatch):
    from llm_hub import runner
    project = tmp_path / "home"
    hub = Hub.init(project / "llm-hub")
    monkeypatch.setenv("LLM_HUB_HOME", str(project / ".llm-hub"))  # say, a hub whose project is the home folder
    t, _ = open_round(hub)
    assert "inside this project" in runner.round_exposed(hub, t.id)
    monkeypatch.setenv("LLM_HUB_HOME", str(tmp_path / "elsewhere"))
    assert runner.round_exposed(hub, t.id) is None


# ---------- the inbox ----------

def test_the_inbox_during_a_round(hub):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server
    t, _ = open_round(hub)
    # A pending reviewer has it under its turn; the asker sees it waiting on the round, not as its turn.
    assert [x.id for x in hub.inbox("claude")[0]] == [t.id]
    assert hub.inbox("gpt")[0] == [] and [r["thread"].id for r in hub.my_rounds("gpt")] == [t.id]
    hub.reply("claude", t.id, "Fine. FIG", "gpt", "answer", expected_revision=t.revision)
    # Once it has answered, it's no longer its turn, and no unread count hints at another answer.
    assert hub.inbox("claude") == ([], [])
    assert all(r["answered"] == ["claude"] for r in hub.my_rounds("gpt")) and "answers" not in hub.my_rounds("gpt")[0]

    async def run():
        async with Client(build_server("gpt", lambda: hub.root)) as gpt, \
                Client(build_server("claude", lambda: hub.root)) as claude:
            out = "\n".join(c.text for c in (await gpt.call_tool("inbox", {})).content)
            mine = out.split("## Your turn")[1].split("##")[0]
            assert t.id not in mine and "Waiting on your review rounds (not your turn)" in out
            assert "answered: 1 of 2" in out and "FIG" not in out
            out = "\n".join(c.text for c in (await claude.call_tool("inbox", {})).content)
            assert t.id not in out.split("## Your turn")[1].split("##")[0] and "FIG" not in out
    anyio.run(run)


# ---------- other human actions mid-round ----------

def test_closing_the_thread_mid_round_posts_the_answers_first(hub):
    t, _ = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    t = hub.resolve("human", t.id, "Going with LRU.")
    assert [(p.author, p.type) for p in t.posts[-2:]] == [("claude", "answer"), ("human", "decision")]
    assert t.meta["status"] == "resolved" and t.meta["last_round"]["ended"] == "human"
    assert not hub._round_path(t.id).exists()


def test_seats_cant_change_mid_round(hub):
    t, _ = open_round(hub)
    with pytest.raises(HubError, match="is in a review round. End it first"):
        hub.set_seats(t.id, {"web": {"provider": "claude", "about": "x"}})


def test_the_budget_and_the_background_can_change_mid_round(hub):
    t, _ = open_round(hub)
    hub.reply("claude", t.id, "Fine.", "gpt", "answer", expected_revision=t.revision)
    hub.allow_turns(t.id, 5)
    t2 = hub.update_context(t.id, "New background.", "human")
    assert t2.round is not None and hub.round_status(t2)["answered"] == ["claude"]
    with pytest.raises(HubError, match="changed since you read it"):  # gemini read before: it reads again
        hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    t3, post, _ = hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t2.revision)
    assert t3.meta["awaiting"] == "gpt" and [p.author for p in t3.posts[-2:]] == ["claude", "gemini"]


def test_a_work_order_report_mid_round_keeps_the_round(hub):
    from llm_hub.execute import post_to_thread
    t, question = open_round(hub)
    hub.reply("claude", t.id, "Fine. GRAPE", "gpt", "answer", expected_revision=t.revision)
    report = post_to_thread(hub, t.id, "claude", "Work order W-0001 finished: check passed.")
    t = hub.get(t.id)
    assert report.hand_to == "claude+gemini" and t.meta["awaiting"] == "claude+gemini"
    assert t.round == {"asker": "gpt", "asked": ["claude", "gemini"], "question": question.id}
    assert hub.round_status(t)["answered"] == ["claude"] and "GRAPE" not in t.path.read_text()
    assert int(t.meta["turns"]) == 1  # the hub's report spends no turn
    # The round goes on and ends as usual; the answers follow the report.
    t, post, _ = hub.reply("gemini", t.id, "Redis.", "gpt", "answer", expected_revision=t.revision)
    assert [p.body for p in t.posts[-3:]] == [report.body, "Fine. GRAPE", "Redis."]
    assert t.meta["awaiting"] == "gpt" and t.meta["last_round"]["ended"] == "answered"
    # Without a round, a report hands the turn to the human as before.
    report = post_to_thread(hub, t.id, "claude", "Another report.")
    assert report.hand_to == "human" and hub.get(t.id).meta["awaiting"] == "human"
