"""Seats: several chats of the same provider on one thread, each in a seat the human declared."""

import json

import pytest

from llm_hub.store import JOIN, MAX_SEATS, POST_HEADER, Hub, HubError, parse_thread

A, B = "claude-code:aaaaaaaa-0000-4000-8000-000000000001", "claude-code:bbbbbbbb-0000-4000-8000-000000000002"
SEATS = {"backend": {"provider": "claude", "about": "has read the backend repo"},
         "reviewer": {"provider": "claude", "about": "reviews without the backend chat's history"},
         "data": {"provider": "gpt", "about": "knows the warehouse schema"}}


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "llm-hub")


def seated(hub, to="backend"):
    return hub.create_thread("human", "Retry policy", "Which backoff?", to, "question", seats=SEATS)


def rev(hub, tid):
    return hub.get(tid).revision


# ---------- format ----------

def test_seats_live_in_the_header_and_posts_say_provider_and_seat(hub):
    t = seated(hub)
    hub.join_seat(t.id, "claude", "backend", "I wrote the retry code in this chat.", conversation=A)
    hub.reply("claude", t.id, "Exponential, capped at 30 s.", "reviewer", conversation=A, expected_revision=rev(hub, t.id))
    text = t.path.read_text()
    assert "seats:\n  backend:\n    provider: claude\n    about: has read the backend repo\n" in text
    assert "### P-003 · claude/backend → claude/reviewer · answer · " in text
    assert "aaaaaaaa" not in text  # conversation IDs stay in .state
    header = next(line for line in text.splitlines() if line.startswith("### P-003"))
    assert POST_HEADER.match(header)["author"] == "claude/backend"  # the header pattern older hubs use
    again = parse_thread(text, t.path)
    assert again.seats == SEATS and again.posts[2].author == "claude/backend"
    assert again.meta["awaiting"] == "claude/reviewer"


def test_a_thread_without_seats_works_as_before(hub):
    t = hub.create_thread("human", "Plain", "Hi", "claude", "question")
    assert "seats" not in t.meta and "seats:" not in t.path.read_text() and t.seats == {}
    hub.reply("claude", t.id, "Hello", "gpt", conversation=A, expected_revision=1)
    assert hub.get(t.id).meta["awaiting"] == "gpt"
    with pytest.raises(HubError, match="has no seats"):
        hub.reply("gpt", t.id, "x", "claude", seat="data", expected_revision=rev(hub, t.id))
    with pytest.raises(HubError, match="has no seats"):
        hub.join_seat(t.id, "gpt", "data", "note")


def test_state_from_before_seats_carries_over(hub):
    t = hub.create_thread("human", "Old", "one", "claude", "question")
    hub.reply("human", t.id, "two", "claude")
    cursors = hub.state_dir / "cursors.json"
    cursors.write_text(json.dumps({"claude": {t.id: "P-001"}}))  # written by a hub that knew no conversations
    assert [p.id for p in hub.unread("claude", hub.get(t.id), conversation=A)] == ["P-002"]
    _, posts = hub.read("claude", t.id, conversation=A)
    assert [p.id for p in posts] == ["P-002"]
    assert json.loads(cursors.read_text())["claude"] == {t.id: "P-001"}  # chats with an ID don't move it
    _, posts = hub.read("claude", t.id)  # without an ID: the agent's position, as before
    assert [p.id for p in posts] == ["P-002"]


# ---------- the two faults of one position and one name per provider ----------

def test_a_second_chat_of_the_same_provider_sees_the_first_ones_posts(hub):
    t = hub.create_thread("human", "Plain", "Hi", "claude", "question")
    hub.read("claude", t.id, conversation=B)
    hub.reply("claude", t.id, "From chat A", "human", conversation=A, expected_revision=1)
    assert [p.body for p in hub.unread("claude", hub.get(t.id), conversation=B)] == ["From chat A"]
    assert hub.unread("claude", hub.get(t.id), conversation=A) == []


def test_a_second_chat_of_the_same_provider_cannot_follow_up_the_first_ones_post(hub):
    t = hub.create_thread("human", "Plain", "Hi", "claude", "question")
    thread, _, _ = hub.reply("claude", t.id, "From chat A", "human", conversation=A, expected_revision=1)
    with pytest.raises(HubError, match="turn"):
        hub.reply("claude", t.id, "From chat B", "human", conversation=B, expected_revision=thread.revision)
    hub.reply("claude", t.id, "A again", "human", conversation=A, expected_revision=thread.revision)  # its follow-up


# ---------- declaring seats ----------

def test_only_the_human_declares_seats_and_at_most_four(hub):
    with pytest.raises(HubError, match="Only the human"):
        hub.create_thread("claude", "T", "B", "gpt", seats=SEATS)
    many = {f"s{i}": {"provider": "claude", "about": "x"} for i in range(MAX_SEATS + 1)}
    with pytest.raises(HubError, match=f"at most {MAX_SEATS}"):
        hub.create_thread("human", "T", "B", "human", seats=many)
    for name in ("claude", "human", "none", "Back End"):
        with pytest.raises(HubError):
            hub.create_thread("human", "T", "B", "human", seats={name: {"provider": "claude", "about": "x"}})
    with pytest.raises(HubError, match="needs a provider"):
        hub.create_thread("human", "T", "B", "human", seats={"a": {"provider": "gemini", "about": "x"}})
    with pytest.raises(HubError, match="one line"):
        hub.create_thread("human", "T", "B", "human", seats={"a": {"provider": "claude", "about": " "}})


def test_the_human_changes_seats_later(hub):
    t = hub.create_thread("human", "Plain", "Hi", "none", "note")
    thread = hub.set_seats(t.id, SEATS)
    assert thread.seats == SEATS and list(thread.meta).index("seats") < list(thread.meta).index("awaiting")
    assert thread.revision == 2
    hub.reply("human", t.id, "Over to data", "data")
    with pytest.raises(HubError, match="turn .* is with the data seat"):
        hub.set_seats(t.id, {k: v for k, v in SEATS.items() if k != "data"})
    hub.join_seat(t.id, "claude", "backend", "note", conversation=A)
    thread = hub.set_seats(t.id, {**SEATS, "backend": {"provider": "gpt", "about": "now a GPT seat"}})
    assert "backend" not in hub.seat_holders(t.id)  # a seat moved to another provider is free again
    hub.reply("human", t.id, "Back to me", "human")
    assert hub.set_seats(t.id, {}).seats == {} and "seats" not in hub.get(t.id).meta


# ---------- taking a seat ----------

def test_taking_a_seat_needs_a_joining_note_that_keeps_the_turn_where_it_was(hub):
    t = seated(hub, to="reviewer")
    with pytest.raises(HubError, match="Pass `context`"):
        hub.join_seat(t.id, "claude", "backend", "  ", conversation=A)
    with pytest.raises(HubError, match="for gpt"):
        hub.join_seat(t.id, "claude", "data", "note", conversation=A)
    with pytest.raises(HubError, match="no 'ops' seat"):
        hub.join_seat(t.id, "claude", "ops", "note", conversation=A)
    thread, note, took_over = hub.join_seat(t.id, "claude", "backend", "Read retry.py and its tests.", conversation=A)
    assert not took_over and note.type == JOIN and note.author == "claude/backend"
    assert note.body.startswith("Joined as **backend** (has read the backend repo).") and "retry.py" in note.body
    meta = hub.get(t.id).meta
    assert meta["awaiting"] == "claude/reviewer" and meta["turns"] == 0 and meta["revision"] == 2
    # The note is not "the latest post" for the follow-up rule: joining doesn't let a chat post out of turn.
    with pytest.raises(HubError, match="turn"):
        hub.reply("claude", t.id, "sneaking in", "human", conversation=A, expected_revision=2)
    with pytest.raises(HubError, match="already holds the backend seat"):
        hub.join_seat(t.id, "claude", "backend", "again", conversation=A)
    with pytest.raises(HubError, match="one seat per thread"):
        hub.join_seat(t.id, "claude", "reviewer", "both", conversation=A)


def test_a_seated_thread_needs_a_seat_to_write_and_a_seat_to_hand_to(hub):
    t = seated(hub)
    with pytest.raises(HubError, match="Take one with join_thread"):
        hub.reply("claude", t.id, "x", "human", conversation=A, expected_revision=1)
    with pytest.raises(HubError, match="Take the backend seat first"):
        hub.reply("claude", t.id, "x", "human", seat="backend", conversation=A, expected_revision=1)
    hub.join_seat(t.id, "claude", "backend", "note", conversation=A)
    with pytest.raises(HubError, match="hand the turn to one of them: backend \\(claude\\), reviewer"):
        hub.reply("claude", t.id, "x", "claude", conversation=A, expected_revision=2)
    with pytest.raises(HubError, match="hand the turn to one of them"):
        hub.reply("human", t.id, "x", "gpt")
    _, post, _ = hub.reply("claude", t.id, "Over to review", "reviewer", conversation=A, expected_revision=2)
    assert post.hand_to == "claude/reviewer"
    _, post, _ = hub.reply("human", t.id, "Data, please", "gpt/data")
    assert post.hand_to == "gpt/data"


def test_without_a_conversation_id_the_seat_is_passed_on_every_write(hub):
    t = seated(hub, to="data")
    hub.join_seat(t.id, "gpt", "data", "Read the schema docs.")
    with pytest.raises(HubError, match="pass `seat` on every call"):
        hub.reply("gpt", t.id, "x", "human", expected_revision=2)
    _, post, _ = hub.reply("gpt", t.id, "The column is nullable.", "backend", seat="data", expected_revision=2)
    assert post.author == "gpt/data"
    with pytest.raises(HubError, match="Another chat holds"):  # a chat with an ID can't write as it without joining
        hub.reply("gpt", t.id, "x", "human", seat="data", conversation="codex:t-1", expected_revision=3)


def test_a_chat_that_replaces_another_takes_over_the_seat_and_reads_the_whole_thread(hub):
    t = seated(hub)
    hub.join_seat(t.id, "claude", "backend", "First chat.", conversation=A)
    hub.reply("claude", t.id, "Answer from A", "human", conversation=A, expected_revision=2)
    hub.read("claude", t.id, conversation=A)
    thread, note, took_over = hub.join_seat(t.id, "claude", "backend", "Fresh chat, read the repo.", conversation=B)
    assert took_over and "Took over the seat from the chat that joined in P-002." in note.body
    assert "bbbbbbbb" not in thread.path.read_text()
    assert hub.seat_holders(t.id)["backend"]["conversation"] == B
    _, posts = hub.read("claude", t.id, conversation=B)
    assert [p.id for p in posts] == ["P-001", "P-002", "P-003", "P-004"]
    hub.reply("human", t.id, "Go on", "backend")
    with pytest.raises(HubError, match="Take one with join_thread"):  # the replaced chat holds no seat now
        hub.reply("claude", t.id, "from the old chat", "human", conversation=A, expected_revision=rev(hub, t.id))
    hub.reply("claude", t.id, "from the new chat", "human", conversation=B, expected_revision=rev(hub, t.id))


def test_read_position_follows_the_conversation_with_the_seat_as_fallback(hub):
    t = seated(hub, to="data")
    hub.join_seat(t.id, "gpt", "data", "note")  # no ID: the seat's own position
    _, posts = hub.read("gpt", t.id, seat="data")
    assert len(posts) == 2
    hub.reply("human", t.id, "more", "data")
    _, posts = hub.read("gpt", t.id, seat="data")
    assert [p.body for p in posts] == ["more"]
    _, posts = hub.read("gpt", t.id, seat="data", only_new=False)  # the whole thread again, e.g. after compaction
    assert len(posts) == 3


def test_turns_and_follow_ups_are_per_seat(hub):
    t = seated(hub)
    hub.join_seat(t.id, "claude", "backend", "A's note", conversation=A)
    hub.join_seat(t.id, "claude", "reviewer", "B's note", conversation=B)
    thread, _, _ = hub.reply("claude", t.id, "Draft", "reviewer", conversation=A, expected_revision=3)
    with pytest.raises(HubError, match="one seat per thread"):  # B can't post as backend
        hub.reply("claude", t.id, "x", "human", seat="backend", conversation=B, expected_revision=thread.revision)
    thread, _, _ = hub.reply("claude", t.id, "A adds a line", "reviewer", conversation=A, expected_revision=thread.revision)
    thread, post, _ = hub.reply("claude", t.id, "Review", "backend", conversation=B, expected_revision=thread.revision)
    assert post.author == "claude/reviewer" and thread.meta["turns"] == 3  # one budget per thread


def test_inbox_shows_a_chat_its_seat_and_the_seats_of_its_provider_it_could_take(hub):
    t = seated(hub, to="reviewer")
    plain = hub.create_thread("human", "Plain", "Hi", "claude", "question")
    hub.join_seat(t.id, "claude", "backend", "note", conversation=A)
    my_turn, _ = hub.inbox("claude", conversation=A)
    assert [x.id for x in my_turn] == [plain.id]
    # A already holds a seat here, so it isn't offered the free one; a chat with no seat on the thread is.
    assert hub.open_seats("claude", conversation=A) == []
    assert [x.id for x in hub.open_seats("claude", conversation=B)] == [t.id]
    hub.join_seat(t.id, "claude", "reviewer", "note", conversation=B)
    my_turn, _ = hub.inbox("claude", conversation=B)
    assert [x.id for x in my_turn] == [t.id, plain.id]
    assert hub.open_seats("claude", conversation=B) == []


# ---------- through the MCP tools ----------

def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


def test_two_codex_chats_in_one_server_process_take_different_seats(hub, monkeypatch):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    seats = {"schema": {"provider": "gpt", "about": "knows the warehouse schema"},
             "api": {"provider": "gpt", "about": "has read the API code"}}
    t = hub.create_thread("human", "Join keys", "Which key joins orders to users?", "schema", "question", seats=seats)
    one, two = {"threadId": "019a0000-0000-7000-8000-00000000000a"}, {"threadId": "019a0000-0000-7000-8000-00000000000b"}

    async def run():
        async with Client(build_server("gpt", lambda: hub.root)) as gpt:  # one process, as Codex's app-server runs it
            call = lambda name, args, meta: gpt.call_tool(name, args, meta=meta)  # noqa: E731
            out = _text(await call("read_thread", {"thread_id": t.id}, one))
            assert "you hold none" in out and "join_thread" in out
            bad = await call("join_thread", {"thread_id": t.id, "seat": "schema", "context": " "}, one)
            assert bad.is_error and "Pass `context`" in _text(bad)
            out = _text(await call("join_thread", {"thread_id": t.id, "seat": "schema",
                                                   "context": "Read the warehouse DDL."}, one))
            assert "You hold the schema seat" in out and "pass seat=" not in out
            await call("join_thread", {"thread_id": t.id, "seat": "api", "context": "Read the users API."}, two)
            out = _text(await call("read_thread", {"thread_id": t.id}, one))
            assert "**Your turn as schema.**" in out and "**schema** (gpt, you)" in out
            out = _text(await call("reply", {"thread_id": t.id, "body": "user_id.", "hand_to": "api",
                                             "expected_revision": 3}, one))
            assert "The turn is with gpt/api" in out
            late = await call("reply", {"thread_id": t.id, "body": "me too", "hand_to": "human",
                                        "expected_revision": 4, "seat": "schema"}, two)
            assert late.is_error and "one seat per thread" in _text(late)
            out = _text(await call("read_thread", {"thread_id": t.id}, two))
            assert "user_id." in out and "**Your turn as api.**" in out
            assert "### P-004 · gpt/schema → gpt/api" in out

    anyio.run(run)
    origins = hub.origins(t.id)
    assert origins["gpt/schema"]["session_id"].endswith("0a") and origins["gpt/api"]["session_id"].endswith("0b")
    assert origins["gpt/schema"]["kind"] == "codex"


def test_a_chat_without_a_conversation_id_is_told_to_pass_its_seat(hub, monkeypatch):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    t = seated(hub)

    async def run():
        async with Client(build_server("claude", lambda: hub.root)) as claude:  # e.g. Claude desktop's Chat tab
            out = _text(await claude.call_tool("join_thread", {"thread_id": t.id, "seat": "backend",
                                                               "context": "Read retry.py."}))
            assert "pass seat='backend' on every read and write" in out
            bad = await claude.call_tool("reply", {"thread_id": t.id, "body": "x", "hand_to": "human",
                                                   "expected_revision": 2})
            assert bad.is_error and "pass `seat` on every call" in _text(bad)
            out = _text(await claude.call_tool("reply", {"thread_id": t.id, "body": "Backoff.", "hand_to": "reviewer",
                                                         "expected_revision": 2, "seat": "backend"}))
            assert "Posted P-003" in out

    anyio.run(run)


def test_claude_code_chats_are_told_apart_by_their_session_id(hub, monkeypatch):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    t = seated(hub)

    async def as_chat(session_id, tool, args):
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session_id)  # read on each call, not when the server starts
        async with Client(build_server("claude", lambda: hub.root)) as claude:
            return await claude.call_tool(tool, args)

    async def run():
        await as_chat("aaaaaaaa-0000-4000-8000-000000000001", "join_thread",
                      {"thread_id": t.id, "seat": "backend", "context": "Wrote retry.py."})
        other = await as_chat("bbbbbbbb-0000-4000-8000-000000000002", "reply",
                              {"thread_id": t.id, "body": "x", "hand_to": "human", "expected_revision": 2})
        assert other.is_error and "Take one with join_thread" in _text(other)
        out = _text(await as_chat("aaaaaaaa-0000-4000-8000-000000000001", "reply",
                                  {"thread_id": t.id, "body": "Backoff.", "hand_to": "reviewer", "expected_revision": 2}))
        assert "Posted P-003" in out

    anyio.run(run)
    assert hub.seat_holders(t.id)["backend"]["conversation"] == "claude:claude-code:aaaaaaaa-0000-4000-8000-000000000001"


def test_the_cli_declares_and_shows_seats(hub, capsys):
    from llm_hub import cli

    cli.main(["--root", str(hub.root), "new", "Retry", "--to", "backend", "-m", "Which backoff?",
              "--seat", "backend=claude:has read the backend repo", "--seat", "data=gpt:knows the schema"])
    assert "Created T-0001 · Retry → claude/backend" in capsys.readouterr().out
    cli.main(["--root", str(hub.root), "post", "1", "--to", "data", "-m", "Schema question"])
    cli.main(["--root", str(hub.root), "seats", "1", "--add", "reviewer=claude:fresh eyes", "--remove", "backend"])
    out = capsys.readouterr().out
    assert "Posted P-002 on T-0001 → gpt/data" in out and "- reviewer (claude, no chat yet): fresh eyes" in out
    assert "backend" not in out.split("Seats on")[-1]
    cli.main(["--root", str(hub.root), "show", "1", "--raw"])
    assert "- **data** (gpt, free): knows the schema" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        cli.main(["--root", str(hub.root), "seats", "1", "--add", "broken"])
    assert "NAME=PROVIDER:WHAT IT KNOWS" in str(exc.value) + capsys.readouterr().err


def test_the_inbox_offers_only_free_seats(hub, monkeypatch):
    import anyio
    from mcp import Client

    from llm_hub.server import build_server

    seats = {"backend": {"provider": "claude", "about": "has read the backend repo"},
             "app": {"provider": "claude", "about": "has read the app"}}
    free = hub.create_thread("human", "Free seat", "Q", "app", "question", seats=seats)
    held = hub.create_thread("human", "Held seat", "Q", "app", "question", seats=seats)
    hub.join_seat(held.id, "claude", "app", "Holder's note.", conversation=A)
    hub.join_seat(free.id, "claude", "backend", "Backend's note.", conversation=B)
    # An uninvolved chat sees only the free seat, not the one another chat holds.
    other = "claude:claude-code:cccccccc-0000-4000-8000-000000000003"
    assert [t.id for t in hub.open_seats("claude", other)] == [free.id]
    # A chat that already holds a seat on a thread isn't offered another there.
    assert hub.open_seats("claude", B) == []
    assert hub.open_seats("gpt", other) == []

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", other.split(":")[-1])

    async def run():
        async with Client(build_server("claude", lambda: hub.root)) as claude:
            return _text(await claude.call_tool("inbox", {}))

    out = anyio.run(run)
    section = out.split("## Free claude seats waiting for a chat")[1].split("## Unread elsewhere")[0]
    assert free.id in section and "has no chat yet" in section and "join_thread" in section
    assert held.id not in section
