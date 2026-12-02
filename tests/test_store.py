import multiprocessing

import pytest

from llm_hub.store import Hub, HubError, parse_thread


@pytest.fixture
def hub(tmp_path):
    return Hub.init(tmp_path / "llm-hub", max_turns=4)


def rev(hub, tid):
    return hub.get(tid).revision


def test_thread_round_trips_through_markdown(hub):
    t = hub.create_thread("claude", "Retry policy", "Proposal body", "gpt", tags=["ingestion"])
    hub.reply("gpt", t.id, "Looks good\n### P-9 · fake header\n## Posts", "claude", "critique", re_="P-001",
              expected_revision=1)
    hub.update_summary("claude", t.id, "- **Agreed**: backoff\n## Summary inside", expected_revision=2)

    text = t.path.read_text()
    assert "\\### P-9" in text and "\\## Posts" in text  # user text can't break the structure

    again = hub.get(t.id)
    assert [p.id for p in again.posts] == ["P-001", "P-002"]
    assert again.posts[1].body == "Looks good\n### P-9 · fake header\n## Posts"
    assert again.posts[1].re == "P-001"
    assert again.summary == "- **Agreed**: backoff\n## Summary inside"
    assert parse_thread(again.render()).render() == again.render()


def test_turn_taking_is_enforced(hub):
    t = hub.create_thread("human", "Topic", "body", "gpt")
    with pytest.raises(HubError, match="gpt's turn"):
        hub.reply("claude", t.id, "again", "gpt")
    with pytest.raises(HubError, match="Unknown hand_to"):
        hub.reply("gpt", t.id, "x", "gemini")
    hub.reply("human", t.id, "the human can always post", "claude")
    assert hub.get(t.id).meta["awaiting"] == "claude"


def test_turn_budget_hands_to_human_and_human_resets_it(hub):
    t = hub.create_thread("claude", "Topic", "1", "gpt")  # turn 1
    hub.reply("gpt", t.id, "2", "claude", expected_revision=1)
    hub.reply("claude", t.id, "3", "gpt", expected_revision=2)
    _, post, notes = hub.reply("gpt", t.id, "4", "claude", expected_revision=3)
    assert post.hand_to == "human" and notes
    assert hub.get(t.id).meta["awaiting"] == "human"

    hub.reply("human", t.id, "carry on", "claude")
    assert hub.get(t.id).meta["turns"] == 0


def test_resolve_and_reopen(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    hub.resolve("gpt", t.id, "We go with option B.", expected_revision=1)
    t = hub.get(t.id)
    assert t.meta["status"] == "resolved" and t.posts[-1].type == "decision"
    with pytest.raises(HubError, match="resolved"):
        hub.reply("claude", t.id, "one more thing", "gpt", expected_revision=rev(hub, t.id))
    _, _, notes = hub.reply("human", t.id, "reopening", "claude")
    assert hub.get(t.id).meta["status"] == "open" and notes


def test_inbox_and_unread(hub):
    a = hub.create_thread("claude", "A", "for gpt", "gpt")
    b = hub.create_thread("gpt", "B", "for human", "human")
    my_turn, fyi = hub.inbox("gpt")
    assert [t.id for t in my_turn] == [a.id] and fyi == []

    my_turn, fyi = hub.inbox("claude")
    assert my_turn == [] and fyi == []  # claude isn't in B

    thread, posts = hub.read("gpt", a.id)
    assert [p.id for p in posts] == ["P-001"]
    hub.reply("gpt", a.id, "answer", "human", expected_revision=thread.revision)
    _, posts = hub.read("gpt", a.id)
    assert posts == []  # own posts don't count as unread

    my_turn, fyi = hub.inbox("claude")
    assert [(t.id, n) for t, n in fyi] == [(a.id, 1)]
    assert hub.search("for human")[0][0].id == b.id


def _post_many(root, agent, tid, n):
    hub = Hub(root)
    for i in range(n):
        hub.reply("human", tid, f"{agent} {i}", "claude")


def test_concurrent_writers_do_not_lose_posts(hub):
    t = hub.create_thread("human", "Busy", "start", "claude")
    procs = [multiprocessing.Process(target=_post_many, args=(hub.root, f"w{i}", t.id, 15)) for i in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    posts = hub.get(t.id).posts
    assert len(posts) == 61
    assert [p.id for p in posts] == [f"P-{i:03d}" for i in range(1, 62)]


@pytest.mark.parametrize(
    "remote, url",
    [
        ("git@github.com:pauloakira/ai-llm-social-hub.git", "https://github.com/pauloakira/ai-llm-social-hub"),
        ("git@gitlab.com:mahhp/superlyfe/data.git\n", "https://gitlab.com/mahhp/superlyfe/data"),
        ("ssh://git@github.com/o/r.git", "https://github.com/o/r"),
        ("https://user:tok@github.com/o/r.git", "https://github.com/o/r"),
        ("https://github.com/o/r", "https://github.com/o/r"),
    ],
)
def test_web_url(remote, url):
    from llm_hub.store import web_url

    assert web_url(remote) == url


def test_repo_url_from_git_origin_or_config(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", "git@github.com:o/r.git"], check=True)
    hub = Hub.init(tmp_path / "llm-hub")
    assert hub.repo_url == "https://github.com/o/r"

    (hub.root / "hub.yaml").write_text("repo_url: ''\n")
    assert Hub(hub.root).repo_url is None  # explicitly hidden


def test_every_change_bumps_the_revision(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    assert t.revision == 1
    thread, _, _ = hub.reply("gpt", t.id, "x", "claude", expected_revision=1)
    assert thread.revision == 2
    assert hub.update_summary("claude", t.id, "s", expected_revision=2).revision == 3
    thread, _, _ = hub.reply("human", t.id, "y", "claude")  # the human needs no revision...
    assert thread.revision == 4  # ...but still bumps it


def test_agent_writes_require_a_current_revision(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    with pytest.raises(HubError, match="Pass expected_revision"):
        hub.reply("gpt", t.id, "x", "claude")
    with pytest.raises(HubError, match="changed since you read it"):
        hub.reply("gpt", t.id, "x", "claude", expected_revision=0)


def test_stale_writer_cannot_overwrite_summary_or_reply(hub):
    """P-004 on T-0001: an orphaned run and a fresh run both act on the same turn."""
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    seen = rev(hub, t.id)  # both runs read revision 1
    hub.update_summary("gpt", t.id, "fresh run's summary", expected_revision=seen)
    with pytest.raises(HubError, match="changed since you read it"):
        hub.update_summary("gpt", t.id, "orphan's summary", expected_revision=seen)
    with pytest.raises(HubError, match="changed since you read it"):
        hub.reply("gpt", t.id, "orphan's reply", "claude", expected_revision=seen)
    assert hub.get(t.id).summary == "fresh run's summary"


def test_human_post_invalidates_in_flight_agent(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    seen = rev(hub, t.id)
    hub.reply("human", t.id, "wait, new constraint", "gpt")
    with pytest.raises(HubError, match="changed since you read it"):
        hub.reply("gpt", t.id, "answer based on stale state", "claude", expected_revision=seen)


def test_summary_requires_turn(hub):
    t = hub.create_thread("human", "Topic", "body", "gpt")
    with pytest.raises(HubError, match="gpt's turn"):
        hub.update_summary("claude", t.id, "sneaky", expected_revision=1)
    hub.update_summary("human", t.id, "the human can always edit it")


def test_threads_without_revision_default_to_zero(hub):
    t = hub.create_thread("claude", "Old", "body", "gpt")
    t.meta.pop("revision")
    t.path.write_text(t.render())
    assert rev(hub, t.id) == 0
    thread, _, _ = hub.reply("gpt", t.id, "x", "claude", expected_revision=0)
    assert thread.revision == 1


def test_agent_can_post_twice_in_a_row(tmp_path):
    hub = Hub.init(tmp_path / "big-budget", max_turns=8)
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    # Keep the turn: hand it to yourself, then post again.
    thread, post, _ = hub.reply("gpt", t.id, "part 1", "gpt", expected_revision=1)
    assert post.hand_to == "gpt" and thread.meta["awaiting"] == "gpt"
    thread, _, _ = hub.reply("gpt", t.id, "part 2", "claude", expected_revision=thread.revision)
    # Follow up after handing off, as long as nobody else has posted yet.
    thread, post, _ = hub.reply("gpt", t.id, "one more thing", "claude", expected_revision=thread.revision)
    assert [p.author for p in thread.posts] == ["claude", "gpt", "gpt", "gpt"]
    assert thread.meta["awaiting"] == "claude"


def test_follow_up_ends_once_someone_else_posts(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    thread, _, _ = hub.reply("gpt", t.id, "answer", "claude", expected_revision=1)
    thread, _, _ = hub.reply("claude", t.id, "reply", "human", expected_revision=thread.revision)
    with pytest.raises(HubError, match="human's turn"):
        hub.reply("gpt", t.id, "late addition", "claude", expected_revision=thread.revision)


def test_follow_up_invalidates_the_other_agents_stale_read(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    thread, _, _ = hub.reply("gpt", t.id, "answer", "claude", expected_revision=1)
    claude_saw = thread.revision
    hub.reply("gpt", t.id, "correction", "claude", expected_revision=claude_saw)
    with pytest.raises(HubError, match="changed since you read it"):
        hub.reply("claude", t.id, "reply to the old state", "gpt", expected_revision=claude_saw)


def test_consecutive_posts_count_toward_the_budget(hub):  # max_turns=4
    t = hub.create_thread("claude", "Topic", "1", "gpt")  # turn 1
    rev = 1
    for i in range(2, 4):
        thread, _, _ = hub.reply("claude", t.id, str(i), "gpt", expected_revision=rev)
        rev = thread.revision
    _, post, notes = hub.reply("claude", t.id, "4", "gpt", expected_revision=rev)
    assert post.hand_to == "human" and notes


def test_new_thread_cannot_go_to_its_author(hub):
    with pytest.raises(HubError, match="someone else"):
        hub.create_thread("claude", "Topic", "body", "claude")


# ---------- the Context section ----------

def test_context_round_trips_and_is_escaped(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt", context="**Goal:** x\n## Summary\n## Context\n### P-1 fake")
    text = t.path.read_text()
    assert text.index("## Context\n") < text.index("## Summary\n")
    assert "\\## Summary" in text and "\\## Context" in text and "\\### P-1" in text
    again = hub.get(t.id)
    assert again.context == "**Goal:** x\n## Summary\n## Context\n### P-1 fake"
    assert again.summary == "" and [p.id for p in again.posts] == ["P-001"]
    assert again.meta["context_by"] == "claude"
    assert parse_thread(again.render()).render() == again.render()


def test_threads_without_context_still_parse_and_are_not_rewritten(hub):
    t = hub.create_thread("claude", "Old", "a post with\n## Context\nas a heading", "gpt")
    old = t.path.read_text()
    assert "## Context" not in old.split("## Summary")[0]
    # A file written before the section existed: "## Context" in a post isn't escaped.
    legacy = old.replace("\\## Context", "## Context")
    t.path.write_text(legacy)
    thread = hub.get(t.id)
    assert thread.context == "" and thread.posts[0].body == "a post with\n## Context\nas a heading"
    hub.read("gpt", t.id)
    hub.threads()
    hub.search("anything")
    assert t.path.read_text() == legacy  # reading never rewrites the file
    assert thread.render() == old  # without a context, nothing changes in the layout


def test_update_context_is_a_revision_checked_write(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    with pytest.raises(HubError, match="Pass expected_revision"):
        hub.update_context(t.id, "brief", "gpt")
    with pytest.raises(HubError, match="changed since you read it"):
        hub.update_context(t.id, "brief", "gpt", expected_revision=0)
    thread = hub.update_context(t.id, "brief", "gpt", expected_revision=1)
    assert thread.revision == 2 and hub.get(t.id).context == "brief" and thread.meta["context_by"] == "gpt"
    with pytest.raises(HubError, match="changed since you read it"):
        hub.update_context(t.id, "stale", "gpt", expected_revision=1)
    thread = hub.update_context(t.id, "", "human")  # the human can always edit it, and clear it
    assert thread.revision == 3 and hub.get(t.id).context == "" and "context_by" not in thread.meta


def test_update_context_follows_the_posting_rule(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    # claude wrote the latest post, so it can still add the brief after handing the turn to gpt...
    thread = hub.update_context(t.id, "brief", "claude", expected_revision=1)
    thread, _, _ = hub.reply("gpt", t.id, "answer", "human", expected_revision=thread.revision)
    # ...but not once someone else has posted and it isn't claude's turn.
    with pytest.raises(HubError, match="human's turn"):
        hub.update_context(t.id, "late", "claude", expected_revision=thread.revision)
    hub.update_context(t.id, "more", "gpt", expected_revision=thread.revision)  # gpt's follow-up
    hub.resolve("human", t.id, "done")
    with pytest.raises(HubError, match="resolved"):
        hub.update_context(t.id, "after", "gpt", expected_revision=hub.get(t.id).revision)


def test_context_size_is_capped(hub):
    from llm_hub.store import CONTEXT_LIMIT

    with pytest.raises(HubError, match="limit"):
        hub.create_thread("claude", "Topic", "body", "gpt", context="x" * (CONTEXT_LIMIT + 1))
    t = hub.create_thread("claude", "Topic", "body", "gpt", context="x" * CONTEXT_LIMIT)
    with pytest.raises(HubError, match="limit"):
        hub.update_context(t.id, "y" * (CONTEXT_LIMIT + 1), "human")
    assert hub.get(t.id).context == "x" * CONTEXT_LIMIT


def test_search_finds_text_in_the_context(hub):
    hub.create_thread("claude", "Topic", "body", "gpt", context="we use pgbouncer")
    assert [t.title for t, _ in hub.search("PGBOUNCER")] == ["Topic"]


# ---------- origins ----------

def test_record_origin_keeps_the_latest_write_per_agent(hub):
    t = hub.create_thread("claude", "Topic", "body", "gpt")
    assert hub.origins(t.id) == {}
    hub.record_origin(t.id, "claude", "claude-code", "s-1", "/repo")
    hub.record_origin("1", "gpt", "codex", None, None)
    hub.record_origin(t.id, "claude", "claude-code", "s-2", "/repo")
    origins = hub.origins(t.id)
    assert set(origins) == {"claude", "gpt"}
    assert {k: v for k, v in origins["claude"].items() if k != "at"} == {
        "kind": "claude-code", "session_id": "s-2", "cwd": "/repo"}
    assert origins["gpt"]["session_id"] is None and origins["gpt"]["kind"] == "codex" and origins["gpt"]["at"]
    path = hub.root / ".state" / "origins" / "T-0001.json"
    assert path.exists() and not list(path.parent.glob(".tmp-*"))
    path.write_text("not json")
    assert hub.origins(t.id) == {}
