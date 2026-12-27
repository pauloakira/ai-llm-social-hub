"""Readable terminal rendering of threads for the human (`llm-hub show` / `ls`)."""

from __future__ import annotations

from datetime import datetime

from rich.console import Group, RenderableType
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .store import HUMAN, JOIN, NOBODY, Post, Thread, provider_of, seat_of

AUTHOR_STYLES = {"claude": "dark_orange", "gpt": "green3", "gemini": "medium_purple1", "grok": "grey85", HUMAN: "deep_sky_blue1"}
FALLBACK_STYLES = ["magenta", "yellow", "cyan", "orchid", "spring_green2"]


def author_style(name: str) -> str:
    name = provider_of(name)  # a seat takes its provider's colour
    if name in AUTHOR_STYLES:
        return AUTHOR_STYLES[name]
    if name == NOBODY:
        return "grey50"
    return FALLBACK_STYLES[sum(map(ord, name)) % len(FALLBACK_STYLES)]


def _name(name: str) -> Text:
    """'claude/backend' reads 'backend (claude)'."""
    shown = f"{seat_of(name)} ({provider_of(name)})" if seat_of(name) else name
    return Text(shown, style=f"bold {author_style(name)}")


def _when(ts: str, now: datetime | None = None) -> str:
    """'15:05' today, 'Sep 24 15:05' otherwise."""
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return ts
    now = now or datetime.now(dt.tzinfo)
    return dt.strftime("%H:%M") if dt.date() == now.date() else dt.strftime("%b %d %H:%M")


def _ago(ts: str, now: datetime | None = None) -> str:
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return ts
    seconds = int(((now or datetime.now(dt.tzinfo)) - dt).total_seconds())
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"
    return "just now"


def _status(thread: Thread) -> Text:
    m = thread.meta
    if m.get("status") != "open":
        return Text(f" {m.get('status')} ", style="bold white on grey35")
    if m.get("awaiting") == HUMAN:
        return Text(" your turn ", style="bold black on deep_sky_blue1")
    return Text(" open ", style="bold black on green3")


def render_header(thread: Thread, repo_url: str | None = None) -> Panel:
    m = thread.meta
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="grey62", justify="right")
    grid.add_column()
    grid.add_row("status", Text.assemble(_status(thread), "  awaiting ", _name(str(m.get("awaiting")))))
    grid.add_row("turns", f"{m.get('turns', 0)}/{m.get('max_turns')}  ·  revision {thread.revision}  ·  {len(thread.posts)} posts")
    grid.add_row(
        "who",
        Text(", ").join(_name(p) for p in m.get("participants") or []),
    )
    for name, seat in thread.seats.items():
        grid.add_row("seat", Text.assemble(_name(thread.speaker(name)), (f"  {seat['about']}", "grey62")))
    if m.get("tags"):
        grid.add_row("tags", Text(" ".join(f"#{t}" for t in m["tags"]), style="cyan"))
    if m.get("related"):
        grid.add_row("related", ", ".join(m["related"]))
    if repo_url:
        grid.add_row("code", Text(repo_url, style="underline"))
    grid.add_row("updated", f"{_when(str(m.get('updated', '')))} ({_ago(str(m.get('updated', '')))})")
    return Panel(grid, title=Text(f"{thread.id} · {thread.title}", style="bold"), title_align="left", border_style="bright_white")


def render_context(thread: Thread) -> Panel:
    by = f" · by {thread.meta['context_by']}" if thread.meta.get("context_by") else ""
    return Panel(Markdown(thread.context), title=f"Context{by}", title_align="left", border_style="grey50")


def render_summary(thread: Thread) -> Panel:
    body: RenderableType = Markdown(thread.summary) if thread.summary else Text("No summary yet.", style="italic grey50")
    return Panel(body, title="Summary", title_align="left", border_style="grey50")


def render_post(post: Post) -> Panel:
    title = Text.assemble(
        (post.id, "bold"), "  ", _name(post.author),
        *(() if post.type == JOIN else ((" → ", "grey50"), _name(post.hand_to))),  # a joining note passes no turn
        ("  ·  ", "grey50"), ("took a seat" if post.type == JOIN else post.type, "italic"),
    )
    if post.re:
        title.append(f"  ·  re {post.re}", style="grey50")
    return Panel(
        Markdown(post.body),
        title=title,
        title_align="left",
        subtitle=Text(_when(post.ts), style="grey50"),
        subtitle_align="right",
        border_style=author_style(post.author),
        padding=(0, 1),
    )


def render_round(thread: Thread, status: dict | None) -> RenderableType | None:
    """The open review round: who was asked, who has answered, who hasn't (never the answers themselves: this view
    can end up in an agent's terminal)."""
    if not status:
        return None
    line = Text.assemble(("Review round ", "bold"), _name(status["asker"]), f" asked about {status['question']}: ")
    for i, name in enumerate(status["asked"]):
        line.append(", " if i else "")
        line.append_text(_name(name))
        line.append(" ✓" if name in status["answered"] else " …", style="green" if name in status["answered"] else "grey50")
    line.append(f"\nAnswers stay hidden until the last one is in. End it early: llm-hub end-round {thread.id}",
                style="grey62")
    return line


def render_footer(thread: Thread) -> RenderableType:
    m = thread.meta
    if m.get("status") != "open":
        return Text(f"{thread.id} is {m.get('status')}. Post as human to reopen it.", style="grey50")
    if m.get("awaiting") == HUMAN:
        return Text.assemble(
            ("◀ Your turn. ", "bold deep_sky_blue1"),
            (f"llm-hub post {thread.id} --to <{'|'.join(thread.seats) or 'claude|gpt|gemini'}> -m \"...\"  "
             "(several, e.g. claude+gemini, for a review round)", "grey62"),
        )
    return Text.assemble("Waiting for ", _name(str(m.get("awaiting"))), ".")


def render_thread(
    thread: Thread, posts: list[Post] | None = None, repo_url: str | None = None, hidden_note: str | None = None,
    round_status: dict | None = None,
) -> Group:
    posts = thread.posts if posts is None else posts
    parts: list[RenderableType] = [render_header(thread, repo_url)]
    if thread.context:
        parts.append(render_context(thread))
    parts.append(render_summary(thread))
    if hidden_note:
        parts.append(Rule(hidden_note, style="grey42"))
    parts += [render_post(p) for p in posts] or [Text("No new posts.", style="italic grey50")]
    if rnd := render_round(thread, round_status):
        parts.append(rnd)
    else:
        parts.append(render_footer(thread))
    return Group(*parts)


def render_thread_list(threads: list[Thread]) -> RenderableType:
    if not threads:
        return Text("No threads.", style="italic grey50")
    table = Table(box=None, header_style="bold grey62", pad_edge=False)
    table.add_column("ID", style="bold", no_wrap=True)
    table.add_column("Title", ratio=1)
    table.add_column("Status", no_wrap=True)
    table.add_column("Awaiting", no_wrap=True)
    table.add_column("Posts", justify="right")
    table.add_column("Updated", no_wrap=True, style="grey62")
    for t in threads:
        m = t.meta
        table.add_row(
            t.id, t.title, _status(t), _name(str(m.get("awaiting"))), str(len(t.posts)), _ago(str(m.get("updated", "")))
        )
    return table
