"""`llm-hub doctor`: check, without changing anything, that each app can actually reach the hub.

Setup only proves the config files are right. Doctor also checks that the server starts and answers, and that
each app has loaded it: Claude Code through `claude mcp get`, Claude desktop through its log, ChatGPT/Codex and
Antigravity through a running `llm-hub serve --agent gpt` or `--agent gemini`.
"""

from __future__ import annotations

import json
import select
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import desktop
from .setup import GROK_BOT_CLIENT, SERVER, antigravity, grok_bot_app, grok_bot_values, claude_desktop, codex, skill_zip_dir, skills
from .store import Hub, HubError

TOOLS = {"inbox", "list_threads", "read_thread", "create_thread", "reply", "update_summary", "update_context", "propose_order",
         "list_agents", "resolve",
         "search"}
SETUP = "Run `llm-hub setup`."


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail | skip | info
    detail: str = ""
    fix: str = ""


def _list_tools(args: list[str], messages: list[dict], timeout: float) -> tuple[set[str], str]:
    """Answer each request before sending the next: a stdio server exits at EOF without finishing pending ones.
    Returns the tool names and, when there are none, the reason (the server's last stderr line if it has one)."""
    with tempfile.TemporaryFile("w+") as stderr:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, text=True)
        deadline = time.monotonic() + timeout
        tools, reason = set(), ""
        try:
            for message in messages:
                proc.stdin.write(json.dumps(message) + "\n")
                proc.stdin.flush()
                while "id" in message:
                    if not select.select([proc.stdout], [], [], max(0.0, deadline - time.monotonic()))[0]:
                        reason = f"no reply within {timeout:.0f}s"
                        break
                    line = proc.stdout.readline()
                    if not line:
                        reason = "server exited without replying"
                        break
                    try:
                        reply = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if reply.get("id") != message["id"]:
                        continue
                    if "error" in reply:
                        reason = str(reply["error"].get("message", reply["error"]))
                    elif message["method"] == "tools/list":
                        tools = {t["name"] for t in reply.get("result", {}).get("tools", [])}
                    break
                if reason:
                    break
        except OSError as exc:  # e.g. BrokenPipeError: the server died before reading
            reason = f"{type(exc).__name__}: {exc}"
        finally:
            proc.kill()
            proc.wait()
        if not tools:
            stderr.seek(0)
            reason = (stderr.read().strip().splitlines() or [reason or "no tools"])[-1]
        return tools, reason


def server_self_test(command: str, agent: str = "claude", timeout: float = 30) -> Check:
    """Start the server the way the apps do and ask it for its tools over stdio."""
    name = "server self-test"
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "llm-hub-doctor", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    try:
        tools, err = _list_tools([command, "serve", "--agent", agent], messages, timeout)
    except OSError as exc:
        return Check(name, "fail", f"{type(exc).__name__}: {exc}"[:200], "Reinstall: uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub")
    if TOOLS <= tools:
        return Check(name, "ok", f"`{command} serve` answers with {len(tools)} tools")
    return Check(name, "fail", f"server gave {len(tools)} tools: {err}"[:200],
                 "Reinstall: uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub")


def current_hub(resolve: Callable[[], Path]) -> Check:
    name = "current hub"
    try:
        hub = Hub(resolve())
        threads = hub.threads(status="open")
    except (HubError, OSError) as exc:
        return Check(name, "fail", str(exc)[:200], "Create one: `llm-hub init <repo>` (or `llm-hub use <repo>`).")
    return Check(name, "ok", f"{hub.root} ({len(threads)} open thread{'s' if len(threads) != 1 else ''})")


def installed_skills(home: Path) -> list[Check]:
    checks = []
    for step in skills(home, dry_run=True, uninstall=False):
        if step.status == "present":
            checks.append(Check(step.target, "ok", step.detail))
        elif step.status == "skipped":
            checks.append(Check(step.target, "skip", step.detail))
        else:
            what = "missing" if step.status == "added" else "out of date"
            checks.append(Check(step.target, "fail", f"{what}: {step.detail}", SETUP))
    return checks


def claude_code_mcp(claude_bin: str | None) -> Check:
    name = "MCP · Claude Code"
    if not claude_bin:
        return Check(name, "skip", "`claude` CLI not found")
    try:
        out = subprocess.run([claude_bin, "mcp", "get", SERVER], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Check(name, "warn", f"`claude mcp get` failed: {exc}"[:200])
    if out.returncode != 0:
        return Check(name, "fail", "not registered", SETUP)
    status = next((line.split(":", 1)[1].strip() for line in out.stdout.splitlines() if line.strip().startswith("Status:")), "")
    if "Connected" in status:
        return Check(name, "ok", "registered and connects (user scope)")
    return Check(name, "fail", f"registered but {status or 'status unknown'}", "Check `claude mcp get llm-hub`; then start a new session.")


def claude_desktop_mcp(home: Path, command: str) -> Check:
    name = "MCP · Claude desktop"
    step = claude_desktop(home, command, dry_run=True, uninstall=False)
    if step.status == "skipped":
        return Check(name, "skip", step.detail)
    finisher = desktop.pending(home)
    if step.status != "present":
        if finisher:
            return Check(name, "warn", "waiting for you to quit Claude (Cmd+Q); it reopens with the hub", "Quit Claude (Cmd+Q).")
        return Check(name, "fail", f"not in {step.detail}", SETUP + " If Claude is open, quit it (Cmd+Q) when setup says so.")
    if not desktop.pids():
        return Check(name, "ok", "in the config; Claude loads it when you open it")
    state, count = desktop.load_state(home)
    if state == "connected":
        return Check(name, "ok", f"connected ({count} tools)")
    if state == "launched":
        return Check(name, "fail", "Claude started the server but it never connected; see ~/Library/Logs/Claude/main.log",
                     "Check the server self-test above, then quit Claude (Cmd+Q) and reopen it.")
    if finisher:
        return Check(name, "warn", "in the config, not loaded yet: waiting for you to quit Claude (Cmd+Q)", "Quit Claude (Cmd+Q).")
    return Check(name, "warn", "in the config, but the running Claude started before it was added",
                 SETUP + " Then quit Claude (Cmd+Q); it reopens with the hub.")


def claude_chat_skill(home: Path) -> Check:
    name = "skill · Claude Chat tab"
    if not (home / "Library" / "Application Support" / "Claude").is_dir():
        return Check(name, "skip", "Claude desktop not found")
    path = skill_zip_dir(home) / "llm-hub-claude-skill.zip"
    if not path.exists():
        return Check(name, "info", "zip not built yet", SETUP + " Then upload the zip it names in Claude → Settings → Capabilities → Skills.")
    return Check(name, "info", f"can't be checked from here: upload {path} in Claude → Settings → Capabilities → Skills")


def codex_mcp(home: Path, command: str) -> Check:
    name = "MCP · ChatGPT/Codex"
    step = codex(home, command, dry_run=True, uninstall=False)
    if step.status == "skipped":
        return Check(name, "skip", step.detail)
    if step.status != "present":
        return Check(name, "fail", f"not in {step.detail}", SETUP + " Then restart ChatGPT/Codex.")
    try:
        ps = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        ps = ""
    if any(f"{SERVER} serve --agent gpt" in line for line in ps.splitlines()):
        return Check(name, "ok", "in the config, and a gpt server is running")
    return Check(name, "ok", "in the config; the server starts when ChatGPT or Codex opens a session")


def _serving(agent: str) -> bool:
    try:
        ps = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        ps = ""
    return any(f"{SERVER} serve --agent {agent}" in line for line in ps.splitlines())


def antigravity_mcp(home: Path, command: str) -> Check:
    name = "MCP · Antigravity"
    step = antigravity(home, command, dry_run=True, uninstall=False)
    if step.status == "skipped":
        return Check(name, "skip", step.detail)
    if step.status != "present":
        return Check(name, "fail", f"not in {step.detail}", SETUP + " Then restart Antigravity.")
    try:
        entry = json.loads(Path(step.detail).read_text())["mcpServers"][SERVER]
    except (OSError, ValueError, KeyError, TypeError):
        entry = {}
    if entry.get("disabled"):
        return Check(name, "fail", "in the config but turned off", "Run `agy mcp enable llm-hub`, then restart Antigravity.")
    if _serving("gemini"):
        return Check(name, "ok", "in the config, and a gemini server is running")
    return Check(name, "ok", "in the config; the server starts when Antigravity opens a conversation")


def grok_bot_mcp(home: Path, resolve: Callable[[], Path], command: str) -> Check:
    """Grok Bot keeps its connectors in the user's xAI account, so the doctor can't read them: it reports what the
    hub server recorded the last time Grok Bot started it."""
    from .server import last_client

    name = "MCP · Grok Bot"
    if grok_bot_app(home) is None:
        return Check(name, "skip", "Grok Bot not found")
    seen = last_client("grok")
    if seen and seen.get("client") == GROK_BOT_CLIENT:
        return Check(name, "ok", f"Grok Bot used the hub server (last seen {seen.get('seen')})")
    try:
        on_hub = "grok" in Hub(resolve()).agents
    except (HubError, OSError):
        on_hub = False
    if not on_hub:
        return Check(name, "skip", "Grok isn't on this hub (llm-hub add-agent grok adds it)")
    values = "; ".join(f"{k}: {v}" for k, v in grok_bot_values(command))
    return Check(name, "warn", "Grok Bot hasn't used the hub server yet",
                 f"In Grok Bot, open Connect apps → Add a custom connector ({values}), then ask Grok Bot to check the "
                 "hub inbox and allow the call.")


def runner_agents(agents: dict | None = None) -> list[Check]:
    """Whether `llm-hub run` (and the app's "Let them continue") can drive each agent headless."""
    from . import runner

    checks = []
    for name, agent in (agents if agents is not None else runner.default_agents()).items():
        label = f"runner · {runner.display(name)}"
        if getattr(agent, "optional", False) and not agent.exe:
            checks.append(Check(label, "skip", f"{runner.display(name)}'s command-line tool isn't installed"))
        elif problem := agent.login_problem():
            checks.append(Check(label, "warn", problem.split(". ")[0] + ".", problem))
        else:
            checks.append(Check(label, "ok", f"can take turns on its own ({agent.exe})"))
    return checks


def pull_requests() -> Check:
    """Whether a work order's run can open its pull request."""
    from . import execute

    if problem := execute.gh_problem():
        return Check("work orders · GitHub", "warn", problem.split(". ")[0] + ".", problem)
    return Check("work orders · GitHub", "ok", f"can open pull requests ({execute.find_gh()})")


def stale_hub_servers(find: Callable | None = None) -> list[Check]:
    """One warning per app still running a hub server older than the installed LLM Hub."""
    from . import servers

    try:
        stale = (find or servers.stale_servers)()
    except Exception as exc:  # noqa: BLE001 - a broken `ps` shouldn't hide the other checks
        return [Check("Hub servers", "skip", f"couldn't list them: {type(exc).__name__}"[:200])]
    if not stale:
        return [Check("Hub servers", "ok", "no app is running an older LLM Hub")]
    checks = []
    for line in servers.describe(stale):
        app, _, todo = line.partition(": ")
        name, _, how = app.partition(" (")
        checks.append(Check(f"Hub server · {name}", "warn",
                            f"still running the LLM Hub from before the update ({how}",
                            todo[0].upper() + todo[1:] + ", so it loads the updated LLM Hub."))
    return checks


def run_doctor(home: Path, command: str | None, claude_bin: str | None, resolve: Callable[[], Path]) -> list[Check]:
    if not command:
        return [Check("llm-hub command", "fail", "no permanent install found",
                      "Install: uv tool install git+https://github.com/pauloakira/ai-llm-social-hub")]
    checks = [Check("llm-hub command", "ok", command), server_self_test(command), current_hub(resolve)]
    checks += installed_skills(home)
    checks.append(claude_chat_skill(home))
    for fn in (lambda: claude_code_mcp(claude_bin), lambda: claude_desktop_mcp(home, command), lambda: codex_mcp(home, command),
               lambda: antigravity_mcp(home, command), lambda: grok_bot_mcp(home, resolve, command)):
        try:
            checks.append(fn())
        except Exception as exc:  # one broken app config shouldn't hide the others
            checks.append(Check("check", "fail", f"{type(exc).__name__}: {exc}"[:200]))
    checks += stale_hub_servers()
    try:
        checks += runner_agents()
    except Exception as exc:
        checks.append(Check("runner", "warn", f"{type(exc).__name__}: {exc}"[:200]))
    checks.append(pull_requests())
    return checks
