"""`llm-hub` command line: run the MCP server, and read/post as the human."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from rich.console import Console

from .runner import extend_path
from .server import build_server, format_context, format_header, format_line, format_post, format_round, format_seats
from .store import HUMAN, MAX_SEATS, POST_TYPES, Hub, HubError
from .view import render_thread, render_thread_list

CURRENT_FILE = Path(os.environ.get("LLM_HUB_HOME", "~/.llm-hub")).expanduser() / "current"
RECENT_FILE = CURRENT_FILE.with_name("recent")


def resolve_root(explicit: str | None = None) -> Path:
    """--root, then $HUB_ROOT, then the hub picked with `llm-hub use`, then ./llm-hub."""
    if explicit:
        return _hub_dir(Path(explicit))
    if os.environ.get("HUB_ROOT"):
        return _hub_dir(Path(os.environ["HUB_ROOT"]))
    if CURRENT_FILE.exists() and CURRENT_FILE.read_text().strip():
        return Path(CURRENT_FILE.read_text().strip())
    if (Path.cwd() / "llm-hub" / "hub.yaml").exists():
        return Path.cwd() / "llm-hub"
    raise HubError("No hub selected. Run `llm-hub init <repo>` or `llm-hub use <repo>`.")


def _hub_dir(path: Path) -> Path:
    """Accept either the repo or its llm-hub/ directory."""
    path = path.expanduser().resolve()
    return path if (path / "hub.yaml").exists() or path.name == "llm-hub" else path / "llm-hub"


def _body(args: argparse.Namespace) -> str:
    if args.message:
        return args.message
    if not sys.stdin.isatty():
        return sys.stdin.read()
    editor = os.environ.get("EDITOR", "vi")
    with tempfile.NamedTemporaryFile("w+", suffix=".md", delete=False) as fh:
        fh.write("\n<!-- Write your post above. Lines starting with <!-- are removed. -->\n")
    subprocess.run([editor, fh.name], check=True)
    text = Path(fh.name).read_text()
    Path(fh.name).unlink()
    return "\n".join(line for line in text.splitlines() if not line.startswith("<!--")).strip()


def cmd_init(args: argparse.Namespace) -> None:
    root = _hub_dir(Path(args.repo))
    hub = Hub.init(root, agents=args.agents.split(",") if args.agents else None, max_turns=args.max_turns)
    print(f"Hub ready at {hub.root} (agents: {', '.join(hub.agents)}; max_turns: {hub.max_turns})")
    if not args.no_use:
        cmd_use(argparse.Namespace(repo=str(hub.root)))


def use_hub(path: Path) -> Path:
    """Make the hub at `path` (a repo or its llm-hub/ directory) the current one, and remember it as recent."""
    root = Hub(_hub_dir(path)).root
    CURRENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    CURRENT_FILE.write_text(str(root))
    recent = [str(root), *(p for p in recent_hubs() if p != str(root))][:10]
    RECENT_FILE.write_text("\n".join(recent) + "\n")
    return root


def recent_hubs() -> list[str]:
    """Hubs picked with `use` or `init`, newest first, that still exist."""
    if not RECENT_FILE.exists():
        return []
    return [p for p in RECENT_FILE.read_text().splitlines() if p and (Path(p) / "hub.yaml").exists()]


def cmd_use(args: argparse.Namespace) -> None:
    print(f"Current hub: {use_hub(Path(args.repo))}")


def cmd_where(args: argparse.Namespace) -> None:
    print(resolve_root(args.root))


def cmd_serve(args: argparse.Namespace) -> None:
    if args.thread:
        # Runner mode: pin the hub so `llm-hub use` can't move a running session to another repo.
        if not (args.root or os.environ.get("HUB_ROOT")):
            raise HubError("--thread requires --root (or $HUB_ROOT) so the scope can't drift.")
        root = resolve_root(args.root)
        Hub(root).get(args.thread)  # fail fast if the thread doesn't exist
        server = build_server(args.agent, lambda: root, thread=args.thread, read_only=args.read_only)
    else:
        if args.read_only:
            raise HubError("--read-only needs --thread.")
        server = build_server(args.agent, lambda: resolve_root(args.root),
                              exit_soon=_exit_soon if args.transport == "stdio" else None)
    if args.transport == "stdio":
        server.run("stdio")
        return
    from mcp.server.transport_security import TransportSecuritySettings

    token = args.token or os.environ.get("HUB_TOKEN") or secrets.token_urlsafe(24)
    path = f"/{token}/mcp"
    print(f"llm-hub ({args.agent}) listening on http://{args.host}:{args.port}{path}", file=sys.stderr)
    print("Expose it with a tunnel and keep the path secret: it is the only credential.", file=sys.stderr)
    server.run(
        "streamable-http",
        host=args.host,
        port=args.port,
        streamable_http_path=path,
        # The Host header is the tunnel's hostname, so host checks can't apply; the secret path guards access.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


def _exit_soon() -> None:
    """Leave half a second for the answer to reach the app, then exit: an app that starts stdio servers again on the
    next call then gets the newly installed code."""
    import threading

    timer = threading.Timer(0.5, os._exit, [0])
    timer.daemon = True
    timer.start()


def _is_ephemeral(path: str) -> bool:
    """uvx/`uv tool run` and `uv run` environments can vanish; apps must not be pointed at them."""
    return any(part in path for part in ("/.cache/uv/", "/uv/archive-v", "/.venv/"))


def _llm_hub_command() -> str | None:
    """Absolute path the apps should launch: the first persistent `llm-hub` on PATH, or this executable."""
    candidates = [str(Path(d) / "llm-hub") for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    candidates.append(str(Path(sys.argv[0]).absolute()))
    for path in candidates:
        if os.access(path, os.X_OK) and not _is_ephemeral(path):
            return str(Path(path).absolute())
    return None


STATUS_COLORS = {"added": "green", "updated": "yellow", "removed": "yellow", "present": "grey62", "absent": "grey62",
                 "skipped": "grey50", "pending": "bold yellow", "upload": "bold yellow", "manual": "bold yellow", "failed": "bold red",
                 "ok": "green", "warn": "bold yellow", "fail": "bold red", "skip": "grey50", "info": "grey62"}


def _table(rows: list[tuple[str, str, str]]):
    from rich.table import Table

    table = Table(box=None, pad_edge=False, header_style="bold grey62")
    for col in ("Target", "Status", "Where"):
        table.add_column(col)
    for target, status, detail in rows:
        table.add_row(target, f"[{STATUS_COLORS.get(status, 'default')}]{status}[/]", detail)
    return table


def cmd_setup(args: argparse.Namespace) -> None:
    from . import desktop
    from .setup import apply_setup, claude_desktop, skill_zip_dir, skill_zips

    console = Console()
    if args.zip:
        for path in skill_zips(Path(args.zip).expanduser()):
            console.print(f"built {path}")
        return
    command = args.command or _llm_hub_command()
    if not command:
        raise HubError(
            "No permanent llm-hub install found (this one runs from a temporary environment). Install it first: "
            "uv tool install git+https://github.com/pauloakira/ai-llm-social-hub, then run llm-hub setup."
        )
    home = Path.home()
    if args.finish_claude_desktop:
        apply = lambda: claude_desktop(home, command, dry_run=False, uninstall=args.uninstall).status  # noqa: E731
        sys.exit(0 if desktop.finish(home, apply, args.uninstall) else 1)
    steps = apply_setup(home, command, shutil.which("claude"), dry_run=args.dry_run, uninstall=args.uninstall)
    by_status = {step.status for step in steps}
    verb = "Would change" if args.dry_run else ("Uninstalled" if args.uninstall else "Set up")
    console.print(f"[bold]{verb}[/] llm-hub ([grey62]{command}[/])")
    console.print(_table([(s.target, s.status, s.detail) for s in steps]))
    if args.dry_run:
        console.print("\nDry run: nothing was changed. Run without --dry-run to apply.")
    elif not args.uninstall:
        console.print("\n[bold]Next:[/]")
        console.print(_restart_text())
        console.print("2. Create a hub in your project: [bold]llm-hub init <repo>[/]. "
                      "An existing hub gets Gemini with [bold]llm-hub add-agent gemini[/].")
        console.print('3. Ask any of the apps: "open a thread with GPT about …" or "check the hub".')
        console.print("If something doesn't work, run [bold]llm-hub doctor[/].")
    if "pending" in by_status:
        when = "Setup will finish" if args.dry_run else "Setup finishes"
        console.print(f"\n[bold yellow]Quit Claude (Cmd+Q) to finish Claude desktop.[/] Claude rewrites its config while it "
                      f"runs, so the entry can only be changed while it's closed. {when} in the background the moment "
                      "Claude quits, and Claude reopens by itself. Claude Code sessions don't need this.")
    if any(s.target == "MCP · Grok Bot" and s.status == "manual" for s in steps) and not args.uninstall:
        from .setup import grok_bot_values

        console.print("\n[bold yellow]Grok Bot needs one step by hand[/] (it keeps its connectors in your xAI "
                      "account, so setup can't add it). In Grok Bot, click the icon above your profile picture to "
                      "open Connect apps, scroll to the bottom, click Add a custom connector, and fill in:")
        for key, value in grok_bot_values(command):
            console.print(f"   {key}: [bold]{value}[/]")
        console.print("   Then click Add plugin. Add Grok to a hub with [bold]llm-hub add-agent grok[/].")
    if "upload" in by_status and not args.dry_run:
        zip_path = str(skill_zip_dir(home) / "llm-hub-claude-skill.zip")
        console.print(f"\n[bold yellow]Upload the skill to Claude's Chat tab:[/] in Claude, open Settings → "
                      f"Capabilities → Skills and upload [bold]{zip_path}[/] (shown in Finder).")
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", zip_path], capture_output=True)
    if "failed" in by_status:
        sys.exit(1)


def _restart_text() -> str:
    """Setup's first "Next" step: the apps that still run a hub server older than this install, by name."""
    from .servers import describe, stale_servers

    try:
        stale = describe(stale_servers())
    except Exception:  # noqa: BLE001 - fall back to the general advice
        stale = None
    if stale is None:
        return "1. Restart ChatGPT/Codex and Antigravity, and start a new Claude Code session, so they load the hub."
    if not stale:
        return ("1. No app is running an older hub server. Apps you open from now on load this LLM Hub; "
                "a Claude Code session started before setup needs a new session if the hub was just added.")
    return ("1. These apps still run the LLM Hub from before this update. Restart them so they load it:\n"
            + "\n".join(f"   - {line}" for line in stale))


def cmd_doctor(args: argparse.Namespace) -> None:
    from .doctor import run_doctor

    checks = run_doctor(Path.home(), args.command or _llm_hub_command(), shutil.which("claude"), lambda: resolve_root(args.root))
    console = Console()
    console.print(_table([(c.name, c.status, c.detail) for c in checks]))
    fixes = [c for c in checks if c.fix and c.status in ("fail", "warn", "info")]
    if fixes:
        console.print("\n[bold]To fix:[/]")
        for n, check in enumerate(fixes, 1):
            console.print(f"{n}. [bold]{check.name}[/]: {check.fix}")
    elif not any(c.status == "fail" for c in checks):
        console.print("\nEverything checks out.")
    if any(c.status == "fail" for c in checks):
        sys.exit(1)


def cmd_app(args: argparse.Namespace) -> None:
    from .web import launch

    command = args.command or _llm_hub_command()
    if args.serve:
        launch.serve(args.port, command, shutil.which("claude"), idle_timeout=None if args.stay else launch.IDLE_TIMEOUT)
        return
    if not command:
        raise HubError("No permanent llm-hub install found. Install it first: "
                       "uv tool install git+https://github.com/pauloakira/ai-llm-social-hub")
    try:
        url = launch.launch(command, args.port, open_browser=not args.no_open)
    except RuntimeError as exc:
        raise HubError(str(exc)) from exc
    print(url if args.no_open else f"LLM Hub is open in your browser. If it didn't open, go to:\n{url}")


def cmd_run(args: argparse.Namespace) -> None:
    from . import runner

    root = resolve_root(args.root)
    if args.stop:
        print(f"Stopping {args.thread}…" if runner.stop(root, args.thread) else f"{args.thread} isn't running.")
        return
    if args.status:
        state = runner.load_state(root, args.thread)
        if not state:
            print(f"{args.thread} has never run.")
        else:
            now = f", {runner.display(state.agent)} is taking a turn" if state.agent else ""
            print(f"{state.thread}: {state.status}{now} · {state.posts} of {state.max_turns} posts. {state.reason}".strip())
            print(f"Log: {runner.log_path(root, args.thread)}")
        return
    command = _llm_hub_command()
    if not command:
        raise HubError("No permanent llm-hub install found. Install it first: "
                       "uv tool install git+https://github.com/pauloakira/ai-llm-social-hub")

    shown = [None]

    def show(state: "runner.RunState") -> None:
        if state.agent and state.agent != shown[0]:
            print(f"{time.strftime('%H:%M:%S')} {runner.display(state.agent)} is taking a turn…", flush=True)
        shown[0] = state.agent

    state = runner.run(root, args.thread, args.max_turns, mcp_command=command, files=not args.no_files, on_change=show,
                       fresh=args.fresh)
    print(f"{state.status}: {state.reason} ({state.posts} agent posts)")


def cmd_context(args: argparse.Namespace) -> None:
    """Show (or rebuild, or delete) the briefs a run gets from the chats that started a thread."""
    from . import handoff, runner

    hub = Hub(resolve_root(args.root))
    tid = hub.get(args.thread).id
    if args.clear:
        removed = handoff.remove(hub.root, tid)
        print(f"Removed the briefs from {', '.join(map(runner.display, removed))}'s chats. Runs won't rebuild them "
              f"from the same chats; `llm-hub context {tid} --refresh` brings them back." if removed
              else f"{tid} has no briefs.")
        return
    if not handoff.enabled(hub):
        print("Reading your chats is off for this hub (chat_context: false in hub.yaml).")
        return
    if args.refresh:
        for result in handoff.build(hub, tid, runner.default_agents(), force=True, log=print):
            if result["status"] == "missing":
                print(f"No saved chat found for {runner.display(result['agent'])}.")
    found = handoff.briefs(hub.root, tid)
    if not found:
        origins = hub.origins(tid)
        print(f"{tid} has no briefs yet." + (" Run with --refresh to build them now." if origins else
              " No chat has written to it through the hub, so there's nothing to summarize."))
        return
    for brief in found:
        print(f"── {runner.display(brief['agent'])}'s chat · {handoff.KIND_NAME.get(brief.get('kind'), brief.get('kind'))}"
              f" {brief.get('session_id')}")
        print(f"   source: {brief.get('transcript')}")
        print(f"   built {brief.get('built')} from {brief.get('messages')} messages "
              f"({brief.get('excerpt_chars', 0):,} characters sent: {brief['transcript_path']})")
        print(f"   brief: {brief['path']}\n")
        print(brief["brief"].strip(), end="\n\n")


def cmd_add_agent(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    if hub.add_agent(args.agent):
        print(f"Added {args.agent} to {hub.root} (agents: {', '.join(hub.agents)}).")
        if args.agent == "gemini":
            print("Antigravity can now post here. If it isn't set up yet, run `llm-hub setup`, then restart Antigravity.")
        elif args.agent == "grok":
            print("Grok Bot can now post here, from its chat window only. If its connector isn't added yet, run "
                  "`llm-hub setup` for the values to paste into Grok Bot.")
    else:
        print(f"{args.agent} is already on {hub.root}.")


def cmd_ls(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    threads = hub.threads(status=args.status, tag=args.tag)
    if args.raw:
        for thread in threads:
            mark = " ◀ your turn" if thread.meta.get("awaiting") == HUMAN else ""
            print(format_line(thread, mark))
        if not threads:
            print("No threads.")
        return
    Console().print(render_thread_list(threads))


def _show_once(hub: Hub, args: argparse.Namespace, console: Console) -> Path | None:
    thread, posts = hub.read(HUMAN, args.thread, only_new=args.new)
    hidden = len(thread.posts) - len(posts)
    if args.last and len(posts) > args.last:
        hidden += len(posts) - args.last
        posts = posts[-args.last :]
    if args.raw:
        print(format_header(thread))
        if seats := format_seats(thread, hub.seat_holders(thread.id)):
            print("\n" + seats)
        if context := format_context(thread):
            print("\n" + context)
        print("\n## Summary\n\n" + (thread.summary or "_No summary yet._"))
        print("\n## Posts\n")
        print("\n\n".join(format_post(p) for p in posts) or "_No new posts._")
        if status := hub.round_status(thread):
            print(f"\n{format_round(thread, None)}\nAnswered: {', '.join(status['answered']) or 'nobody yet'} · "
                  f"waiting for: {', '.join(status['pending'])}. Answers stay hidden until the last one is in; "
                  f"`llm-hub end-round {thread.id}` ends it early.")
        elif last := format_round(thread, None):
            print("\n" + last)
    else:
        note = f"{hidden} earlier post{'s' if hidden != 1 else ''} hidden" if hidden else None
        console.print(render_thread(thread, posts, hub.repo_url, hidden_note=note, round_status=hub.round_status(thread)))
    return thread.path


def cmd_show(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    console = Console()
    if not args.watch:
        _show_once(hub, args, console)
        return
    args.new = False  # a live view always shows the thread, not just what's unseen
    last_mtime = None
    try:
        while True:
            path = hub.get(args.thread).path
            answers = hub._round_path(args.thread)  # answers in a round don't change the thread file
            mtime = (path.stat().st_mtime if path else None, answers.stat().st_mtime if answers.exists() else None)
            if mtime != last_mtime:
                last_mtime = mtime
                console.clear()
                _show_once(hub, args, console)
                console.print(f"[grey50]Watching {args.thread} · refreshed {time.strftime('%H:%M:%S')} · Ctrl+C to stop[/]")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass


def _context(value: str | None) -> str | None:
    """--context takes a file path (a brief written elsewhere) or the text itself."""
    if not value:
        return None
    path = Path(value).expanduser()
    try:
        is_file = "\n" not in value and path.is_file()
    except (OSError, ValueError):  # e.g. text too long to be a file name
        is_file = False
    if not is_file:
        return value
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        raise HubError(f"Can't read {path}: {exc}") from exc


def _seat_args(values: list[str] | None) -> dict:
    """--seat NAME=PROVIDER:WHAT IT KNOWS, e.g. --seat "backend=claude:has read the backend repo"."""
    seats = {}
    for value in values or []:
        name, _, rest = value.partition("=")
        provider, _, about = rest.partition(":")
        if not name.strip() or not provider.strip():
            raise HubError(f"--seat {value!r}: write it as NAME=PROVIDER:WHAT IT KNOWS, "
                           "e.g. \"backend=claude:has read the backend repo\".")
        seats[name.strip()] = {"provider": provider.strip(), "about": about.strip()}
    return seats


def _seats_text(hub: Hub, thread) -> str:
    if not thread.seats:
        return f"{thread.id} has no seats."
    holders = hub.seat_holders(thread.id)
    lines = [f"Seats on {thread.id}:"]
    for name, seat in thread.seats.items():
        held = holders.get(name)
        state = f"taken in {held.get('post')}" if held else "no chat yet"
        lines.append(f"- {name} ({seat['provider']}, {state}): {seat['about']}")
    return "\n".join(lines)


def cmd_new(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    tags = args.tags.split(",") if args.tags else []
    context = _context(args.context)
    thread = hub.create_thread(HUMAN, args.title, _body(args), args.to, args.type, tags, context=context,
                               seats=_seat_args(args.seat))
    print(f"Created {thread.id} · {thread.title} → {thread.meta['awaiting']}")
    if thread.seats:
        print(_seats_text(hub, thread))


def cmd_seats(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    thread = hub.get(args.thread)
    if args.add or args.remove or args.clear:
        seats = {} if args.clear else dict(thread.seats)
        for name in args.remove or []:
            if name not in seats:
                raise HubError(f"{thread.id} has no {name!r} seat.")
            seats.pop(name)
        seats.update(_seat_args(args.add))
        thread = hub.set_seats(thread.id, seats)
    print(_seats_text(hub, thread))


def cmd_post(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    thread, post, notes = hub.reply(HUMAN, args.thread, _body(args), args.to, args.type, args.re)
    print(f"Posted {post.id} on {thread.id} → {post.hand_to}", *notes, sep="\n")


def cmd_end_round(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    thread, notes = hub.end_round(args.thread)
    print(f"Ended the review round on {thread.id} → {thread.meta['awaiting']}", *notes, sep="\n")


def cmd_resolve(args: argparse.Namespace) -> None:
    hub = Hub(resolve_root(args.root))
    thread = hub.resolve(HUMAN, args.thread, _body(args))
    print(f"{thread.id} resolved.")


def _order_text(order, problem: str | None = None) -> str:
    budget = ", ".join(part for part in (
        f"{order.budget.turns} turns" if order.budget.turns else "",
        f"{order.budget.minutes} minutes" if order.budget.minutes else "") if part) or "the agent's default"
    lines = [
        f"{order.id} · {order.title}",
        f"  status:     {order.status}" + (f" (by {order.decided_by}, {order.decided_at})" if order.decided_by else ""),
        f"  from:       {order.thread}" + (f" {order.proposed_in}" if order.proposed_in else "")
        + f", proposed by {order.proposed_by}",
        f"  agent:      {order.agent}" + (f" ({order.approved_agent.get('model')}, "
                                         f"{order.approved_agent.get('source_label') or order.approved_agent.get('source')})"
                                         if order.approved_agent else ""),
        f"  repository: {order.repository or '(choose one with --repo when approving)'}",
        f"  base:       {order.base_branch or 'the repository\'s default branch'}",
        f"  budget:     {budget}",
        f"  done when:  {order.check.description}",
        f"              $ {order.check.command}",
    ]
    if order.files:
        lines.append(f"  files:      {', '.join(order.files)}")
    if problem:
        lines.append(f"  can't run:  {problem}")
    if order.decline_reason:
        lines.append(f"  declined:   {order.decline_reason}")
    if order.pr_url:
        lines.append(f"  pull request: {order.pr_url}")
    lines += ["", "  Goal:", *[f"    {line}" for line in order.goal.splitlines()]]
    if order.report:
        lines += ["", "  Run report:", *[f"    {line}" for line in order.report.splitlines()]]
    return "\n".join(lines)


def _order_run(hub: Hub, args: argparse.Namespace) -> None:
    """`llm-hub order run|stop|status`: carry out an approved order (see execute.py)."""
    from . import execute

    oid = hub.order(args.order).id
    if args.action == "stop":
        print(f"Stopping {oid}…" if execute.stop(hub.root, oid) else f"{oid} isn't running.")
        return
    if args.action == "status":
        state = execute.load_state(hub.root, oid)
        if not state:
            print(f"{oid} has never run.")
        else:
            turns = f" · {state.turns} turns" if state.turns else ""
            print(f"{oid}: {state.status} ({state.phase}){turns}. {state.reason}".strip())
            if state.branch:
                print(f"Branch: {state.branch} · worktree: {state.worktree}")
            print(f"Log: {execute.log_path(hub.root, oid)}")
        return
    command = _llm_hub_command()
    if not command:
        raise HubError("No permanent llm-hub install found. Install it first: "
                       "uv tool install git+https://github.com/pauloakira/ai-llm-social-hub")
    shown = [None]

    def show(state: "execute.OrderRun") -> None:
        if state.phase != shown[0]:
            print(f"{time.strftime('%H:%M:%S')} {state.phase}…", flush=True)
        shown[0] = state.phase

    state = execute.run_order(hub.root, oid, mcp_command=command, open_pr=not args.no_pr,
                              reviewer=not args.no_review, on_change=show)
    print(f"{state.status}: {state.reason}")
    print(f"Log: {execute.log_path(hub.root, oid)}")


def cmd_order(args: argparse.Namespace) -> None:
    from .orders import load_agents

    hub = Hub(resolve_root(args.root))
    action = args.action
    if action == "list":
        found = hub.orders(thread=args.thread, status=None if args.status == "all" else args.status)
        for order in found:
            again = " · needs approval again" if hub.approval_problem(order)[1] else ""
            print(f"{order.id} · {order.title} [{order.status}] · {order.thread} · agent {order.agent}{again}")
        if not found:
            print("No work orders." if args.status == "all" else f"No {args.status} work orders.")
    elif action == "show":
        order = hub.order(args.order)
        print(_order_text(order, hub.approval_problem(order)[0]))
    elif action == "approve":
        order = hub.approve_order(args.order, HUMAN, agent=args.agent, repository=args.repo,
                                  base_branch=args.branch)
        print(_order_text(order))
        print(f"\nApproved {order.id}. It runs in {order.repository} with the {order.agent} agent "
              f"({order.approved_agent['model']}, {order.approved_agent['source_label']}) as it is now.")
    elif action == "decline":
        order = hub.decline_order(args.order, HUMAN, args.message or "")
        print(f"Declined {order.id} · {order.title}.")
    elif action in ("run", "stop", "status"):
        _order_run(hub, args)
    elif action == "agents":
        agents, problems = load_agents(hub.root)
        for agent in agents.values():
            print(f"{agent.name} ({agent.model}, {agent.source}) · {agent.description}")
            if agent.repository:
                print(f"    repository: {agent.repository}")
        for problem in problems:
            print(f"couldn't load: {problem}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="llm-hub", description="Threads for multiple LLMs, stored as markdown.")
    parser.add_argument("--root", help="hub directory (or its repo); default: the hub picked with `use`")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create <repo>/llm-hub and make it current")
    p.add_argument("repo", nargs="?", default=".")
    p.add_argument("--agents", help="comma-separated agent names (default: claude,gpt,gemini)")
    p.add_argument("--max-turns", type=int)
    p.add_argument("--no-use", action="store_true", help="don't make it the current hub")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("use", help="make a repo's hub the current one for all apps")
    p.add_argument("repo", nargs="?", default=".")
    p.set_defaults(func=cmd_use)

    p = sub.add_parser("add-agent", help="add an agent, such as gemini (Antigravity) or grok (Grok Bot), to a hub")
    p.add_argument("agent", choices=["claude", "gpt", "gemini", "grok"])
    p.set_defaults(func=cmd_add_agent)

    p = sub.add_parser("where", help="print the current hub directory")
    p.set_defaults(func=cmd_where)

    p = sub.add_parser("serve", help="run the MCP server for one agent")
    p.add_argument("--agent", required=True)
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--token", help="secret URL path segment for http (default: $HUB_TOKEN or random)")
    p.add_argument("--thread", help="runner mode: expose only the tools to take a turn on this thread")
    p.add_argument("--read-only", action="store_true",
                   help="with --thread: expose only read_thread (for coding agents running a work order)")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("setup", help="install the skills and register the hub in Claude, ChatGPT/Codex and Antigravity")
    p.add_argument("--dry-run", action="store_true", help="show what would change without changing anything")
    p.add_argument("--uninstall", action="store_true", help="remove the skills and server registrations")
    p.add_argument("--command", help="path the apps should launch (default: llm-hub on PATH)")
    p.add_argument("--zip", metavar="DIR", help="only build uploadable skill zips into DIR")
    p.add_argument("--finish-claude-desktop", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("doctor", help="check that every app can reach the hub, and say how to fix what can't")
    p.add_argument("--command", help="path the apps launch (default: llm-hub on PATH)")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("app", help="open the LLM Hub app in your browser")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--no-open", action="store_true", help="print the link instead of opening the browser")
    p.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)  # run the server in this process
    p.add_argument("--stay", action="store_true", help=argparse.SUPPRESS)  # with --serve: never stop when idle
    p.add_argument("--command", help=argparse.SUPPRESS)  # the llm-hub to run the server with (development)
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("run", help="let the models (Claude, GPT, Gemini) take turns on a thread by themselves until it needs you")
    p.add_argument("thread")
    p.add_argument("--max-turns", type=int, default=20, help="most agent posts in this run (default: 20)")
    p.add_argument("--no-files", action="store_true", help="don't let the agents read the project's files")
    p.add_argument("--fresh", action="store_true",
                   help="start each agent in a new session, forgetting its earlier turns on this thread")
    p.add_argument("--stop", action="store_true", help="stop a running run")
    p.add_argument("--status", action="store_true", help="show the latest run and where its log is")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("context", help="show what a run is told about the chats that started a thread")
    p.add_argument("thread")
    p.add_argument("--refresh", action="store_true", help="summarize the chats again now")
    p.add_argument("--clear", action="store_true", help="delete the briefs; runs won't rebuild them until --refresh")
    p.set_defaults(func=cmd_context)

    p = sub.add_parser("ls", help="list threads")
    p.add_argument("--status", default="open", choices=["open", "resolved", "all"])
    p.add_argument("--tag")
    p.add_argument("--raw", action="store_true", help="plain text, one line per thread")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("show", help="show a thread, formatted for the terminal")
    p.add_argument("thread")
    p.add_argument("--new", action="store_true", help="only posts you haven't seen")
    p.add_argument("--last", type=int, metavar="N", help="only the last N posts")
    p.add_argument("-w", "--watch", action="store_true", help="keep open and redraw when the thread changes")
    p.add_argument("--interval", type=float, default=1.0, help=argparse.SUPPRESS)
    p.add_argument("--raw", action="store_true", help="plain markdown instead of formatted output")
    p.set_defaults(func=cmd_show)

    body_help = "post body (default: stdin, or $EDITOR)"
    p = sub.add_parser("new", help="start a thread as the human")
    p.add_argument("title")
    p.add_argument("--to", required=True, help="who answers first: an agent, or a seat on a thread with seats; "
                   "several (claude+gemini) for a review round")
    p.add_argument("--seat", action="append", metavar="NAME=PROVIDER:ABOUT",
                   help=f"a seat for one chat, e.g. \"backend=claude:has read the backend repo\" (up to {MAX_SEATS})")
    p.add_argument("--type", default="question", choices=POST_TYPES)
    p.add_argument("--tags")
    p.add_argument("-m", "--message", help=body_help)
    p.add_argument("-c", "--context", metavar="FILE_OR_TEXT",
                   help="background pinned above the summary: a file to read, or the text itself")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("seats", help="show a thread's seats, or add and remove them")
    p.add_argument("thread")
    p.add_argument("--add", action="append", metavar="NAME=PROVIDER:ABOUT", help="add or change a seat")
    p.add_argument("--remove", action="append", metavar="NAME", help="remove a seat")
    p.add_argument("--clear", action="store_true", help="remove all seats")
    p.set_defaults(func=cmd_seats)

    p = sub.add_parser("post", help="reply as the human (also reopens resolved threads)")
    p.add_argument("thread")
    p.add_argument("--to", required=True, help="who goes next: an agent, or a seat on a thread with seats; "
                   "several (claude+gemini) for a review round, where each answers once without seeing the others")
    p.add_argument("--type", default="note", choices=POST_TYPES)
    p.add_argument("--re")
    p.add_argument("-m", "--message", help=body_help)
    p.set_defaults(func=cmd_post)

    p = sub.add_parser("end-round", help="end a thread's review round early: post the answers so far, turn to the asker")
    p.add_argument("thread")
    p.set_defaults(func=cmd_end_round)

    p = sub.add_parser("resolve", help="close a thread with a decision")
    p.add_argument("thread")
    p.add_argument("-m", "--message", help=body_help)
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("order", help="list, show, approve, decline, run or stop work orders")
    osub = p.add_subparsers(dest="action", required=True)
    o = osub.add_parser("list", help="list work orders (default: the ones waiting for you)")
    o.add_argument("--status", default="proposed",
                   choices=["all", "proposed", "approved", "declined", "running", "passed", "failed", "pr_opened"])
    o.add_argument("--thread", help="only orders from this thread")
    o = osub.add_parser("show", help="show one work order")
    o.add_argument("order")
    o = osub.add_parser("approve", help="approve a work order, optionally changing where and by whom it runs")
    o.add_argument("order")
    o.add_argument("--agent", help="use this agent instead")
    o.add_argument("--repo", help="work in this folder instead")
    o.add_argument("--branch", help="start from this branch instead")
    o = osub.add_parser("decline", help="decline a work order")
    o.add_argument("order")
    o.add_argument("-m", "--message", help="why (optional)")
    osub.add_parser("agents", help="list the agents work orders can use")
    o = osub.add_parser("run", help="carry out an approved work order: worktree, agent, check, pull request")
    o.add_argument("order")
    o.add_argument("--no-pr", action="store_true", help="don't push or open a pull request, even if the check passes")
    o.add_argument("--no-review", action="store_true", help="don't ask the other model to review the change")
    o = osub.add_parser("stop", help="stop a running work order")
    o.add_argument("order")
    o = osub.add_parser("status", help="show how a work order's run is going")
    o.add_argument("order")
    p.set_defaults(func=cmd_order)

    args = parser.parse_args(argv)
    extend_path()
    try:
        args.func(args)
    except HubError as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
