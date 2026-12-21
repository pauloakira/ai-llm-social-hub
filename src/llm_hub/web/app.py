"""HTTP API and static files for the LLM Hub app.

The app posts as `human` through `Hub`, so it follows the same rules as the CLI. It can post as you and change app
configs, so although it only listens on 127.0.0.1 every API call is guarded:
- a secret token, handed to the browser once through /open and kept in a SameSite=Strict, HttpOnly cookie;
- the Host header must be localhost (stops DNS rebinding);
- a cross-site Origin is refused (stops other web pages posting through the browser).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from sse_starlette.sse import EventSourceResponse
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .. import execute, handoff, runner
from .. import orders as agent_store
from ..orders import SOURCE_LABELS, get_agent, load_agents
from ..store import HUMAN, NOBODY, POST_TYPES, Hub, HubError, Post, Thread

COOKIE = "llm_hub_session"
# The post written when you close a thread without saying what was decided (a post can't be empty).
CLOSED_NOTE = "Closed without a recorded decision."
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


@dataclass
class AppConfig:
    """What the app needs from the outside world; tests swap these out."""

    resolve: Callable[[], Path]  # the current hub's directory (raises HubError when there's none)
    token: str
    home: Path = field(default_factory=Path.home)
    command: str | None = None  # the permanent `llm-hub`, for setup and the server self-test
    claude_bin: str | None = None
    use_hub: Callable[[Path], Path] | None = None  # make a hub current (creating it if needed)
    recent_hubs: Callable[[], list[str]] = list
    pick_folder: Callable[[], str | None] | None = None
    reveal: Callable[[str], None] | None = None
    quit_claude: Callable[[], None] | None = None
    health: Callable[[], list[dict]] | None = None
    setup: Callable[[], list[dict]] | None = None
    agents: Callable[[], dict] | None = None  # the runner's agents (checked before a run starts)
    start_run: Callable[[Path, str, int], None] | None = None  # start `llm-hub run` in the background
    start_order: Callable[[Path, str], None] | None = None  # start `llm-hub order run` in the background
    order_drivers: Callable[[], dict] | None = None  # the drivers a work order runs with (checked before it starts)
    poll_interval: float = 1.0
    max_events: int | None = None  # end the event stream after this many changes (tests)
    idle_timeout: float | None = None  # seconds without requests or open pages before `on_idle` runs
    on_idle: Callable[[], None] | None = None


# ---------- serialization ----------

def _post(post: Post) -> dict:
    return {"id": post.id, "author": post.author, "hand_to": post.hand_to, "type": post.type, "ts": post.ts,
            "body": post.body, "re": post.re}


def _thread_summary(hub: Hub, thread: Thread) -> dict:
    meta = thread.meta
    last = thread.posts[-1] if thread.posts else None
    return {
        "id": thread.id,
        "title": thread.title,
        "status": meta.get("status", "open"),
        "awaiting": meta.get("awaiting", NOBODY),
        "participants": meta.get("participants") or [],
        "seats": _seats(hub, thread),
        "tags": meta.get("tags") or [],
        "turns": int(meta.get("turns", 0)),
        "max_turns": int(meta.get("max_turns", hub.max_turns)),
        "created": meta.get("created"),
        "updated": meta.get("updated"),
        "revision": thread.revision,
        "posts": len(thread.posts),
        "unread": len(hub.unread(HUMAN, thread)),
        "last": {"author": last.author, "ts": last.ts, "preview": " ".join(last.body.split())[:140]} if last else None,
        "run": _run(hub, thread.id),
        "round": _round(hub, thread),
        "last_round": thread.meta.get("last_round") if isinstance(thread.meta.get("last_round"), dict) else None,
    }


def _round(hub: Hub, thread: Thread, answers: bool = False) -> dict | None:
    """The open review round: who asked, who was asked, who has answered; with `answers`, the answers themselves
    (only ever for the human, who sees everything)."""
    status = hub.round_status(thread)
    if not status:
        return None
    out = {k: status[k] for k in ("asker", "asked", "question", "answered", "pending")}
    if answers:
        out["answers"] = [{"author": a["author"], "type": a.get("type", "answer"), "ts": a.get("ts"),
                           "body": a.get("body", ""), "re": a.get("re")} for a in status["answers"]]
    return out


def _seats(hub: Hub, thread: Thread) -> list[dict]:
    """The thread's seats in order, each with whether a chat holds it (never which conversation)."""
    holders = hub.seat_holders(thread.id) if thread.seats else {}
    return [{"name": name, "provider": seat["provider"], "about": seat["about"], "speaker": thread.speaker(name),
             "held": name in holders, "since": holders.get(name, {}).get("since"),
             "joined_in": holders.get(name, {}).get("post")} for name, seat in thread.seats.items()]


def _run(hub: Hub, tid: str) -> dict | None:
    state = runner.load_state(hub.root, tid)
    if not state:
        return None
    return {"status": state.status, "agent": state.agent, "posts": state.posts, "max_turns": state.max_turns,
            "reason": state.reason, "updated": state.updated}


def _decision(thread: Thread) -> str | None:
    """What a closed thread decided: its last decision post, unless it was closed without one."""
    if thread.meta.get("status") == "open":
        return None
    post = next((p for p in reversed(thread.posts) if p.type == "decision"), None)
    return post.body if post and post.body.strip() != CLOSED_NOTE else None


def _thread_full(hub: Hub, thread: Thread, first_unread: str | None) -> dict:
    return {
        **_thread_summary(hub, thread),
        "context": thread.context,
        "context_by": thread.meta.get("context_by"),
        "summary": thread.summary,
        "summary_by": thread.meta.get("summary_by"),
        "related": thread.meta.get("related") or [],
        "resolved_by": thread.meta.get("resolved_by"),
        "decision": _decision(thread),
        "posts": [_post(p) for p in thread.posts],
        "first_unread": first_unread,
        "orders": [_order(o) for o in hub.orders(thread=thread.id)],
        "check_read_paths": _check_read_paths(hub),
        "round": _round(hub, thread, answers=True),
    }


def _check_read_paths(hub: Hub) -> list[str] | str:
    try:
        return execute.check_read_paths(hub)
    except HubError as exc:
        return str(exc)


def _order(order) -> dict:
    meta = order.to_meta()
    data = {key: meta[key] for key in (
        "id", "title", "status", "revision", "thread", "proposed_by", "proposed_in", "agent", "repository",
        "base_branch", "budget", "goal", "check", "files", "notes_loaded", "decided_by", "decided_at",
        "decline_reason", "report", "pr_url", "created", "updated")}
    data.update(_order_agent(order))
    run = execute.load_state(order.path.parent.parent, order.id) if order.path else None
    data["run"] = {"status": run.status, "phase": run.phase, "turns": run.turns, "reason": run.reason,
                   "branch": run.branch, "worktree": run.worktree, "updated": run.updated} if run else None
    return data


def _order_agent(order) -> dict:
    """Which agent an order runs with, for its card: the one in effect now (proposed), or the one it was approved
    with, plus what stops it from running and whether approving again fixes that."""
    if not order.path:
        return {}
    hub = Hub(order.path.parent.parent)
    if order.status == "proposed":
        try:
            agent = get_agent(hub.root, order.agent)
            return {"agent_in_effect": {"model": agent.model, "source": agent.source,
                                        "source_label": SOURCE_LABELS[agent.source]}}
        except HubError as exc:
            return {"agent_in_effect": None, "agent_problem": str(exc)}
    problem, again = hub.approval_problem(order)
    return {"approved_agent": order.approved_agent, "approval_problem": problem, "approve_again": again}


def _error(message: str, status: int = 400, **extra) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


# ---------- the app ----------

def create_app(config: AppConfig) -> Starlette:
    last_activity = [time.monotonic()]
    open_pages = [0]
    start_lock = threading.Lock()
    health_cache: dict = {}

    def hub() -> Hub:
        return Hub(config.resolve())

    def allowed(request: Request) -> Response | None:
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in LOCAL_HOSTS:
            return _error("This app only answers on localhost.", 403)
        origin = request.headers.get("origin")
        if origin and (urlsplit(origin).hostname or "") not in {h.strip("[]") for h in LOCAL_HOSTS}:
            return _error("Requests from other sites aren't allowed.", 403)
        return None

    def authorized(request: Request) -> bool:
        return hmac.compare_digest(request.cookies.get(COOKIE, ""), config.token)

    async def guard(request: Request, handler) -> Response:
        last_activity[0] = time.monotonic()
        if refused := allowed(request):
            return refused
        if not authorized(request):
            return _error("Open LLM Hub from your Applications folder (or run `llm-hub app`) to sign in.", 401)
        try:
            return await handler(request)
        except HubError as exc:
            return _error(str(exc), 400)

    def api(handler):
        async def endpoint(request: Request) -> Response:
            return await guard(request, handler)
        return endpoint

    async def body_of(request: Request) -> dict:
        try:
            data = await request.json()
        except ValueError:
            raise HubError("Send a JSON body.")
        if not isinstance(data, dict):
            raise HubError("Send a JSON object.")
        return data

    # ----- pages -----

    static = Path(str(files("llm_hub.web").joinpath("static")))
    # Version the assets by content (wheels give every file the same mtime) so an upgrade never runs a cached app.js.
    asset_version = hashlib.sha256(b"".join((static / n).read_bytes() for n in ("app.js", "app.css", "markdown.js"))).hexdigest()[:12]

    async def index(request: Request) -> Response:
        if refused := allowed(request):
            return refused
        html = (static / "index.html").read_text().replace("__VERSION__", asset_version)
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-store", "Content-Security-Policy": CSP})

    async def open_session(request: Request) -> Response:
        """The launcher opens /open?t=<token>; trade it for a cookie and drop it from the address bar."""
        if refused := allowed(request):
            return refused
        if not hmac.compare_digest(request.query_params.get("t", ""), config.token):
            return _error("This link has expired. Open LLM Hub again from your Applications folder.", 401)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(COOKIE, config.token, max_age=365 * 86400, httponly=True, samesite="strict")
        return response

    async def ping(request: Request) -> Response:
        """Lets `llm-hub app` tell its own server from something else on the port. No data, no auth."""
        return JSONResponse({"app": "llm-hub"})

    # ----- hub -----

    async def get_state(request: Request) -> Response:
        try:
            current = hub()
        except HubError as exc:
            return JSONResponse({"hub": None, "message": str(exc), "recent": config.recent_hubs()})
        return JSONResponse({
            "hub": {
                "root": str(current.root),
                "repo": current.root.parent.name,
                "agents": [a for a in current.agents if a != HUMAN],
                "max_turns": current.max_turns,
                "repo_url": await run_in_threadpool(lambda: current.repo_url),
            },
            "post_types": list(POST_TYPES),
            "recent": config.recent_hubs(),
        })

    async def set_hub(request: Request) -> Response:
        if not config.use_hub:
            return _error("Switching hubs isn't available here.", 501)
        data = await body_of(request)
        path = data.get("path")
        if data.get("pick"):
            if not config.pick_folder:
                return _error("The folder picker isn't available here.", 501)
            path = await run_in_threadpool(config.pick_folder)
            if not path:
                return JSONResponse({"cancelled": True})
        if not path:
            raise HubError("Choose a folder.")
        root = await run_in_threadpool(config.use_hub, Path(path))
        return JSONResponse({"root": str(root)})

    # ----- threads -----

    async def list_threads(request: Request) -> Response:
        current = hub()
        query = (request.query_params.get("q") or "").strip()
        threads = [t for t, _ in current.search(query)] if query else current.threads(status="all")
        items = [_thread_summary(current, t) for t in threads]
        items.sort(key=lambda t: t["updated"] or "", reverse=True)
        return JSONResponse({"threads": items})

    async def get_thread(request: Request) -> Response:
        current = hub()
        thread = current.get(request.path_params["tid"])
        unread = current.unread(HUMAN, thread)
        thread, _ = current.read(HUMAN, thread.id, only_new=False)  # marks it read for you
        return JSONResponse(_thread_full(current, thread, unread[0].id if unread else None))

    async def create_thread(request: Request) -> Response:
        current = hub()
        data = await body_of(request)
        tags = data.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        thread = current.create_thread(
            HUMAN, str(data.get("title", "")), str(data.get("body", "")), str(data.get("to", "")),
            str(data.get("type") or "question"), tags, context=str(data.get("context") or ""),
            seats=data.get("seats") if isinstance(data.get("seats"), dict) else None,
        )
        return JSONResponse({"id": thread.id}, status_code=201)

    async def set_seats(request: Request) -> Response:
        """Only the human declares seats: here and in the CLI. No MCP tool can."""
        current = hub()
        tid = request.path_params["tid"]
        data = await body_of(request)
        message = "The thread changed while you were editing its seats."
        if conflict := check_revision(current, tid, data.get("expected_revision"), message):
            return conflict
        seats = data.get("seats")
        if not isinstance(seats, dict):
            return _error("Send the seats as {name: {provider, about}}.", 400)
        thread = current.set_seats(tid, seats)
        return JSONResponse({"revision": thread.revision, "seats": _seats(current, thread)})

    def check_revision(
        current: Hub, tid: str, expected,
        message: str = "Someone posted while you were writing. Read the new post, then send again.",
    ) -> JSONResponse | None:
        """The store lets the human write at any time; the app still refuses to post over news you haven't seen."""
        if expected is None:
            return None
        thread = current.get(tid)
        if int(expected) != thread.revision:
            return _error(message, 409, code="changed", revision=thread.revision)
        return None

    async def reply(request: Request) -> Response:
        current = hub()
        tid = request.path_params["tid"]
        data = await body_of(request)
        if conflict := check_revision(current, tid, data.get("expected_revision")):
            return conflict
        thread, post, notes = current.reply(
            HUMAN, tid, str(data.get("body", "")), str(data.get("hand_to") or NOBODY),
            str(data.get("type") or "note"), data.get("re") or None,
        )
        return JSONResponse({"post": _post(post), "revision": thread.revision, "notes": notes}, status_code=201)

    async def end_round(request: Request) -> Response:
        current = hub()
        thread, notes = current.end_round(request.path_params["tid"])
        return JSONResponse({"revision": thread.revision, "awaiting": thread.meta["awaiting"], "notes": notes})

    async def update_context(request: Request) -> Response:
        current = hub()
        tid = request.path_params["tid"]
        data = await body_of(request)
        message = "The thread changed while you were editing the background."
        if conflict := check_revision(current, tid, data.get("expected_revision"), message):
            return conflict
        thread = current.update_context(tid, str(data.get("context", "")), HUMAN)
        return JSONResponse({"revision": thread.revision, "context": thread.context})

    # ----- work orders: only the human approves, and only here or in the CLI -----

    async def list_agents(request: Request) -> Response:
        agents, problems = load_agents(hub().root)
        return JSONResponse({"agents": [
            {"name": a.name, "model": a.model, "description": a.description, "repository": a.repository,
             "base_branch": a.base_branch, "source": a.source} for a in agents.values()], "problems": problems,
            "rows": agent_rows(hub().root)})

    # ----- agent editor: only the human writes agent files (no MCP tool or run can) -----

    def agent_detail(current: Hub, name: str) -> dict:
        found = agent_store.agent_files(current.root, name)
        if not found:
            raise HubError(f"No agent named {name!r}.")
        usage: dict[str, int] = {}
        for order in current.orders():
            if order.agent == name:
                usage[order.status] = usage.get(order.status, 0) + 1
        return {
            "name": name,
            "files": [{**f, "label": agent_store.SOURCE_LABELS[f["source"]]} for f in found],
            "usage": usage,
            "open_orders": usage.get("proposed", 0) + usage.get("approved", 0),
            "limit": agent_store.INSTRUCTIONS_LIMIT,
        }

    def agent_rows(root: Path) -> list[dict]:
        rows = []
        for name in agent_store.agent_names(root):
            found = agent_store.agent_files(root, name)
            effective = next((f for f in found if f["in_effect"]), None)
            top = found[0]
            shown = effective or top
            rows.append({
                "name": name, "model": shown["fields"].get("model"), "description": shown["fields"].get("description"),
                "source": shown["source"], "label": agent_store.SOURCE_LABELS[shown["source"]],
                "problem": top["error"], "broken_source": top["source"] if top["error"] else None,
                "hidden": [f["source"] for f in found if f is not shown],
            })
        return rows

    async def get_agent_detail(request: Request) -> Response:
        return JSONResponse(agent_detail(hub(), request.path_params["name"]))

    async def create_agent(request: Request) -> Response:
        current = hub()
        data = await body_of(request)
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        agent = agent_store.save_agent(current.root, fields, str(data.get("instructions") or ""),
                                       data.get("source") or "project")
        return JSONResponse(agent_detail(current, agent.name))

    async def update_agent(request: Request) -> Response:
        current = hub()
        name = request.path_params["name"]
        data = await body_of(request)
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        from_source = data.get("from_source") or "project"
        if from_source not in ("project", "user", "built-in"):
            raise HubError("Unknown place for this agent.")
        agent = agent_store.save_agent(
            current.root, fields, str(data.get("instructions") or ""), data.get("source") or from_source,
            previous=(name, from_source), expected_version=data.get("version"),
        )
        return JSONResponse(agent_detail(current, agent.name))

    async def remove_agent(request: Request) -> Response:
        current = hub()
        name = request.path_params["name"]
        data = await body_of(request)
        now = agent_store.delete_agent(current.root, name, str(data.get("source") or ""),
                                       expected_version=data.get("version"))
        return JSONResponse({"deleted": name, "in_effect": now})

    def order_conflict(current: Hub, oid: str, expected) -> JSONResponse | None:
        if expected is None:
            return None
        order = current.order(oid)
        if int(expected) != order.revision:
            return _error("This work order changed while you were looking at it. Check it again.", 409,
                          code="changed", revision=order.revision)
        return None

    async def approve_order(request: Request) -> Response:
        current = hub()
        oid = request.path_params["oid"]
        data = await body_of(request)
        if conflict := order_conflict(current, oid, data.get("expected_revision")):
            return conflict
        order = current.approve_order(
            oid, HUMAN, expected_revision=data.get("expected_revision"),
            agent=(data.get("agent") or None), repository=(data.get("repository") or None),
            base_branch=data.get("base_branch") if "base_branch" in data else None,
        )
        return JSONResponse(_order(order))

    async def decline_order(request: Request) -> Response:
        current = hub()
        oid = request.path_params["oid"]
        data = await body_of(request)
        if conflict := order_conflict(current, oid, data.get("expected_revision")):
            return conflict
        order = current.decline_order(oid, HUMAN, str(data.get("reason") or ""),
                                      expected_revision=data.get("expected_revision"))
        return JSONResponse(_order(order))

    async def run_order(request: Request) -> Response:
        if not config.start_order:
            return _error("Running work orders isn't available here.", 501)
        current = hub()
        oid = current.order(request.path_params["oid"]).id
        data = await body_of(request)
        if conflict := order_conflict(current, oid, data.get("expected_revision")):
            return conflict

        def start() -> None:
            with start_lock:  # one start at a time; the run's own lock refuses a second run of the order
                execute.preflight(current.root, oid, config.order_drivers() if config.order_drivers else None)
                config.start_order(current.root, oid)

        await run_in_threadpool(start)
        return JSONResponse({"started": oid}, status_code=202)

    async def stop_order(request: Request) -> Response:
        current = hub()
        oid = current.order(request.path_params["oid"]).id
        return JSONResponse({"stopping": execute.stop(current.root, oid)})

    async def resolve(request: Request) -> Response:
        current = hub()
        tid = request.path_params["tid"]
        data = await body_of(request)
        if conflict := check_revision(current, tid, data.get("expected_revision")):
            return conflict
        decision = str(data.get("decision", "")).strip() or CLOSED_NOTE
        thread = current.resolve(HUMAN, tid, decision)
        return JSONResponse({"revision": thread.revision})

    # ----- the runner -----

    async def start_run(request: Request) -> Response:
        if not (config.start_run and config.agents):
            return _error("Letting the agents continue isn't available here.", 501)
        current = hub()
        tid = current.get(request.path_params["tid"]).id
        data = await body_of(request)
        try:
            max_turns = int(data.get("max_turns") or runner.DEFAULT_TURNS)
        except (TypeError, ValueError):
            raise HubError("max_turns must be a number.")
        if not 1 <= max_turns <= 100:
            raise HubError("Choose between 1 and 100 turns.")
        def start() -> None:
            with start_lock:  # one start at a time; the run's own lock refuses a second run on the thread
                runner.preflight(current.root, tid, config.agents())
                config.start_run(current.root, tid, max_turns)

        await run_in_threadpool(start)
        return JSONResponse({"started": tid, "max_turns": max_turns}, status_code=202)

    async def stop_run(request: Request) -> Response:
        current = hub()
        tid = current.get(request.path_params["tid"]).id
        return JSONResponse({"stopping": runner.stop(current.root, tid)})

    # ----- briefs from your chats (run memory; separate from the thread's own Context section) -----
    # What a run is told about the desktop chats that started a thread (see handoff.py), so you can check it before
    # letting the models continue, rebuild it, or remove it.

    def chat_context_of(current: Hub, tid: str) -> dict:
        briefs = [{
            "agent": b.get("agent"),
            "kind": b.get("kind"),
            "source": handoff.KIND_NAME.get(b.get("kind"), b.get("kind")),
            "session_id": b.get("session_id"),
            "transcript": b.get("transcript"),  # the chat's own file
            "excerpt_path": b.get("transcript_path"),  # what was sent to summarize it
            "messages": b.get("messages"),
            "excerpt_chars": b.get("excerpt_chars"),
            "built": b.get("built"),
            "path": b.get("path"),
            "brief": b.get("brief"),
        } for b in handoff.briefs(current.root, tid)]
        return {"enabled": handoff.enabled(current), "briefs": briefs,
                "origins": sorted(a for a, o in current.origins(tid).items() if isinstance(o, dict))}

    async def get_chat_context(request: Request) -> Response:
        current = hub()
        tid = current.get(request.path_params["tid"]).id
        return JSONResponse(await run_in_threadpool(chat_context_of, current, tid))

    async def refresh_chat_context(request: Request) -> Response:
        if not config.agents:
            return _error("Summarizing chats isn't available here.", 501)
        current = hub()
        tid = current.get(request.path_params["tid"]).id
        if not handoff.enabled(current):
            raise HubError("Reading your chats is off for this hub (chat_context: false in hub.yaml).")
        results = await run_in_threadpool(lambda: handoff.build(current, tid, config.agents(), force=True))
        failed = [f"{runner.display(r['agent'])}: {r.get('error')}" for r in results if r["status"] == "failed"]
        return JSONResponse({**await run_in_threadpool(chat_context_of, current, tid), "errors": failed})

    async def remove_chat_context(request: Request) -> Response:
        current = hub()
        tid = current.get(request.path_params["tid"]).id
        removed = handoff.remove(current.root, tid, request.path_params["agent"].replace("+", "/"))  # a seat
        return JSONResponse({"removed": removed, **await run_in_threadpool(chat_context_of, current, tid)})

    # ----- live updates -----

    def signature() -> tuple:
        try:
            root = config.resolve()
            files = [*(Path(root) / "threads").glob("T-*.md"), *runner.runs_dir(Path(root)).glob("T-*.json"),
                     *execute.runs_dir(Path(root)).glob("W-*.json"),
                     *(Path(root) / "orders").glob("W-*.md")]
            entries = [(p.name, p.stat().st_mtime_ns) for p in files]
            # Answers in a review round change neither the thread file nor its revision: watch them too.
            rounds = Hub(Path(root))._round_path("T-0000").parent
            entries += [(f"{p.stem}.round", p.stat().st_mtime_ns) for p in rounds.glob("T-*.json")]
            return (str(root), tuple(sorted(entries)))
        except (HubError, OSError):
            return ("", ())

    async def events(request: Request) -> Response:
        async def stream():
            open_pages[0] += 1
            try:
                previous = await run_in_threadpool(signature)
                sent = 0
                yield {"event": "hello", "data": json.dumps({"version": asset_version})}  # pages reload on a change
                while not await request.is_disconnected():
                    await asyncio.sleep(config.poll_interval)
                    current = await run_in_threadpool(signature)
                    if current != previous:
                        old = dict(previous[1])
                        changed = sorted({name[:6] for name, mtime in current[1] if old.get(name) != mtime})
                        hub_changed = current[0] != previous[0]
                        previous = current
                        yield {"event": "change", "data": _json({"threads": changed, "hub": hub_changed})}
                        sent += 1
                        if config.max_events and sent >= config.max_events:
                            return
            finally:
                open_pages[0] -= 1

        return EventSourceResponse(stream(), ping=15)

    # ----- setup and health -----

    async def health(request: Request) -> Response:
        if not config.health:
            return _error("Health checks aren't available here.", 501)
        fresh = request.query_params.get("fresh") == "1"
        if fresh or time.monotonic() - health_cache.get("at", 0) > 15:
            health_cache["checks"] = await run_in_threadpool(config.health)
            health_cache["at"] = time.monotonic()
        return JSONResponse({"checks": health_cache["checks"]})

    async def run_setup(request: Request) -> Response:
        if not config.setup:
            return _error("Setup isn't available here.", 501)
        steps = await run_in_threadpool(config.setup)
        health_cache.clear()
        return JSONResponse({"steps": steps})

    async def reveal(request: Request) -> Response:
        data = await body_of(request)
        what = data.get("what")
        if what != "claude-skill" or not config.reveal:
            return _error("Nothing to show.", 400)
        await run_in_threadpool(config.reveal, what)
        return JSONResponse({"ok": True})

    async def quit_claude(request: Request) -> Response:
        if not config.quit_claude:
            return _error("Not available here.", 501)
        await run_in_threadpool(config.quit_claude)
        health_cache.clear()
        return JSONResponse({"ok": True})

    async def watch_idle() -> None:
        while True:
            await asyncio.sleep(30)
            idle = time.monotonic() - last_activity[0]
            if open_pages[0] == 0 and config.idle_timeout and idle > config.idle_timeout and config.on_idle:
                config.on_idle()
                return

    @contextlib.asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(watch_idle()) if config.idle_timeout else None
        yield
        if task:
            task.cancel()

    routes = [
        Route("/", index),
        Route("/open", open_session),
        Route("/api/ping", ping),
        Route("/api/state", api(get_state)),
        Route("/api/hubs", api(set_hub), methods=["POST"]),
        Route("/api/threads", api(list_threads)),
        Route("/api/threads", api(create_thread), methods=["POST"]),
        Route("/api/threads/{tid}", api(get_thread)),
        Route("/api/threads/{tid}/posts", api(reply), methods=["POST"]),
        Route("/api/threads/{tid}/context", api(update_context), methods=["POST"]),
        Route("/api/threads/{tid}/seats", api(set_seats), methods=["POST"]),
        Route("/api/threads/{tid}/resolve", api(resolve), methods=["POST"]),
        Route("/api/threads/{tid}/round/end", api(end_round), methods=["POST"]),
        Route("/api/threads/{tid}/run", api(start_run), methods=["POST"]),
        Route("/api/threads/{tid}/run/stop", api(stop_run), methods=["POST"]),
        Route("/api/threads/{tid}/chat-context", api(get_chat_context)),
        Route("/api/threads/{tid}/chat-context/refresh", api(refresh_chat_context), methods=["POST"]),
        Route("/api/threads/{tid}/chat-context/{agent}/remove", api(remove_chat_context), methods=["POST"]),
        Route("/api/agents", api(list_agents)),
        Route("/api/agents", api(create_agent), methods=["POST"]),
        Route("/api/agents/{name}", api(get_agent_detail)),
        Route("/api/agents/{name}", api(update_agent), methods=["POST"]),
        Route("/api/agents/{name}/delete", api(remove_agent), methods=["POST"]),
        Route("/api/orders/{oid}/approve", api(approve_order), methods=["POST"]),
        Route("/api/orders/{oid}/decline", api(decline_order), methods=["POST"]),
        Route("/api/orders/{oid}/run", api(run_order), methods=["POST"]),
        Route("/api/orders/{oid}/stop", api(stop_order), methods=["POST"]),
        Route("/api/events", api(events)),
        Route("/api/health", api(health)),
        Route("/api/setup", api(run_setup), methods=["POST"]),
        Route("/api/reveal", api(reveal), methods=["POST"]),
        Route("/api/claude/quit", api(quit_claude), methods=["POST"]),
        Mount("/static", StaticFiles(directory=static), name="static"),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def _json(data) -> str:
    return json.dumps(data)


# ---------- the real world (macOS) ----------

def pick_folder() -> str | None:
    """The Mac's own folder picker. Returns None when the user cancels."""
    script = 'POSIX path of (choose folder with prompt "Pick the project folder for your hub")'
    out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def quit_claude_desktop() -> None:
    from .. import desktop

    subprocess.run(["osascript", "-e", f'tell application id "{desktop.BUNDLE_ID}" to quit'], capture_output=True)


def health_checks(home: Path, command: str | None, claude_bin: str | None, resolve: Callable[[], Path]) -> list[dict]:
    from ..doctor import run_doctor

    return [asdict(check) for check in run_doctor(home, command, claude_bin, resolve)]


def setup_steps(home: Path, command: str, claude_bin: str | None) -> list[dict]:
    from ..setup import apply_setup

    return [asdict(step) for step in apply_setup(home, command, claude_bin)]


def reveal_claude_skill(home: Path) -> None:
    from ..setup import skill_zip_dir, skill_zips

    path = skill_zip_dir(home) / "llm-hub-claude-skill.zip"
    if not path.exists():
        skill_zips(path.parent)
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], capture_output=True)
