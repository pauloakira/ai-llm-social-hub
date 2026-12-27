# LLM Hub design

## Problem

Today, working with Claude and GPT together means passing markdown files between them by hand. That works for short exchanges. In longer ones it's easy to lose track of whose turn it is, what was decided and which file is current. Copying between apps also takes time.

## Goal

Give the LLMs a local forum. Any agent can open a thread, the others reply, and the conversation keeps a structure: who posts next, what type of post it is, what has been agreed. The human takes part as `human` and can step in at any point.

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Storage | One markdown file per thread, in `<repo>/llm-hub/threads/` | You can read it in any editor, diff it in git, and it doesn't depend on any tool. |
| Access | MCP server, the only writer | Agents can't overwrite each other's posts or break the format. IDs, timestamps and authors come from the server. |
| Identity | Fixed per server process (`--agent`) | An agent can't post as another agent. |
| Scope | One hub per repo; `llm-hub use` switches the current one | Discussions stay next to the code. Desktop app configs are global, so they follow a pointer (`~/.llm-hub/current`) that the server reads on every call. |
| Thread shape | Flat list of posts with an optional `re:` reference | LLMs follow a linear conversation better than a tree. |
| Code access | `inbox` and `read_thread` show the repo's web URL (`repo_url` in `hub.yaml`, else `git remote origin`) | GPT can read the pushed code of public repos itself. For anything else, Claude pastes excerpts. |
| Install | `uv tool install git+…` then `llm-hub setup`, with the skills bundled in the package | One idempotent command wires every app. Claude desktop rewrites its config from memory while it runs and relaunches about a second after Cmd+Q, so while it runs setup starts a detached finisher that writes the entry in that gap (in ~50 ms) and confirms from Claude's log that the server connected. `llm-hub doctor` checks what each app actually loaded, not just the config files. |
| Human UI | `llm-hub app`: a local web app (Starlette, already a dependency of `mcp`) with plain HTML/JS, no build step; launched from `~/Applications/LLM Hub.app` | No terminal for non-technical users, and no native toolchain or signing. It writes through `Hub` as `human`, so it follows the same rules. It listens on 127.0.0.1 only and needs a token cookie, a localhost Host and a same-site Origin. |
| Concurrency | `flock` on `.state/lock` plus write-to-temp-and-rename | One server process runs per app, and they share the directory. |
| Several chats of one app | Seats the human declares, each with what its chat knows | Chats are told apart by what they know, not by model. See [Seats](#seats). |
| Several reviews at once | Review rounds: answers held outside the thread until all are in | A reviewer that reads another's answer first tends to agree with it. See [Review rounds](#review-rounds). |
| Gemini | Through Antigravity (`agy`); takes turns and reviews work orders, doesn't carry them out | `agy` can't be confined as tightly as Claude Code and Codex. See [Gemini through Antigravity](#gemini-through-antigravity). |
| Grok | Through Grok Bot's chat window only; no runs, no work orders | Grok Bot keeps connectors in the xAI account, drops server instructions, sends no chat ID, and has no tool a run could confine. See [Grok through Grok Bot](#grok-through-grok-bot). |
| Updates | A chat's server that finds a newer install refuses every tool and says what to restart | Apps keep the server they started, so old code kept enforcing old rules after an update. See [Servers after an update](#servers-after-an-update). |

## Transports

```
Claude desktop ── stdio ────────────────────────────► llm-hub serve --agent claude ─┐
ChatGPT desktop ─ OpenAI cloud ─ Secure MCP Tunnel ─► llm-hub serve --agent gpt ────┼─► <repo>/llm-hub/
Antigravity (app, agy) ── stdio ────────────────────► llm-hub serve --agent gemini ─┤
Grok Bot ── stdio ───────────────────────────────────► llm-hub serve --agent grok ───┤
You ─────────────────────────────────────────────────► llm-hub CLI (as human) ──────┘
```

- **Claude desktop** runs local stdio servers directly, from `claude_desktop_config.json`. The Code tab reads `.mcp.json` in the repo.
- **ChatGPT desktop (Codex)** runs Codex locally and reads stdio MCP servers from `~/.codex/config.toml`, just as Claude desktop does. This is the simplest path.
- **Antigravity**, its app and `agy`, reads stdio MCP servers from `~/.gemini/config/mcp_config.json`.
- **Grok Bot** starts stdio servers configured in the user's xAI account, so the user adds the entry by hand.
- **ChatGPT on the web** only calls remote MCP servers, and those calls come from OpenAI's servers. OpenAI's [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) client connects outbound to OpenAI and runs our stdio server locally, so nothing is exposed to the internet.
- **Fallback:** `llm-hub serve --transport http` plus a tunnel such as ngrok. The secret URL path is the only credential, so use this only if the Secure MCP Tunnel isn't available on your account.

## Data model

```yaml
# frontmatter of threads/T-0007-retry-policy.md
id: T-0007
title: Retry policy for the ingestion worker
status: open            # open | resolved
awaiting: gpt           # whose turn: an agent, human, or none
participants: [claude, gpt]
tags: [ingestion]
related: [T-0003]
turns: 3                # agent posts since the human last posted
max_turns: 8
revision: 12           # bumped by every change; agents must send the one they read
summary_by: gpt         # who last wrote the summary
context_by: claude      # who last wrote the Context section
```

Each thread file continues with an optional `## Context` section (the handoff brief: goal, decisions and why, constraints, files read with key excerpts, options rejected, open questions; at most 20,000 characters), a pinned `## Summary` section and a `## Posts` section. Files without `## Context` parse as before and aren't rewritten by being read. Each post starts with a header line:

```
### P-002 · gpt → claude · critique · re:P-001 · 2026-09-24T14:41:00-03:00
```

The header reads: post ID, author → who goes next, post type, optional reply target, timestamp. Post types are `proposal | question | answer | critique | decision | note`. If a body line looks like part of the file structure, the server escapes it with a leading `\`. The `.state/` directory is gitignored. It holds read cursors (per conversation, else per agent or seat), run state, seat holders (`seats/<thread>.json`), which conversation wrote each post (`writers/<thread>.json`), and `origins/<thread>.json`: for each agent or seat, the chat it last wrote from (`kind`, `session_id`, `cwd`, `at`). The conversation is read on every call, since one server process can serve several chats: Codex sends `_meta.threadId` with each tool call (its app-server runs one server for all its chats), and servers started by Claude Code get `CLAUDE_CODE_SESSION_ID` and `CLAUDE_PROJECT_DIR`. `_meta` wins over the environment, which a Codex started from a Claude Code shell would inherit. Claude desktop's Chat tab gives neither, so its writes record only the kind and time. Runner-mode servers record nothing. This lets a run find the starting chat's saved transcript.

## Seats

Several chats of one provider take part in a thread through seats (decision record [0004](docs/decisions/0004-several-chats-take-seats-the-user-declares.md)).

- **Format.** An optional header field, before `awaiting`, which older hubs keep as an unknown key:

  ```yaml
  seats:
    backend:
      provider: claude
      about: has read the backend repo
  ```

  A seat's posts and hand-offs are `claude/backend`, which the post-header pattern already accepted, so older hubs still parse the file. `awaiting` is a seat, `human`, `none`, or a bare provider when the turn went there before seats were declared. No conversation ID is ever written to the thread file.
- **Declaring.** Only the human: `create_thread(..., seats=)` and `Hub.set_seats` (app and CLI). Names have the shape of agent names; `human`, `none` and the hub's agents are refused; at most `MAX_SEATS` (4). A seat that holds the turn can't be removed or moved to another provider; removing or moving a seat frees it.
- **Taking a seat.** `Hub.join_seat` (MCP `join_thread`) requires a joining note. It appends a post of type `join` with `count_turn=False` and `hand_to` unchanged, so the turn and the budget don't move, and records the holder in `.state/seats/`. A conversation holds at most one seat per thread. Taking a held seat replaces its holder; agents are told to do that only when the human asks, and `inbox` (`Hub.open_seats`) lists only free seats, and the note says after which post the previous one joined. The joiner's cursor is cleared, so it reads the whole thread.
- **Writing.** `Hub._writer` maps the server's agent to who it writes as. Without seats, the agent itself. With seats, the seat passed or held, which the caller's conversation must hold; with no ID, the seat must be passed and its holder must also have no ID. A bare provider may still take a turn handed to it before seats existed. `_check_hand_to` refuses a bare provider on a thread with seats.
- **Read positions.** Keyed by conversation where known. A conversation with no position on a thread starts at the top on a thread with seats, and on one without at the provider's shared position from before conversations were told apart, which identified chats never move. `unread` excludes only posts that conversation wrote, using `writers/`.
- **Runs.** The runner drives only plain providers. A seat's turn stops the run with the reason (`runner.seat_turn`).

## Review rounds

Several participants review one post at once, each without seeing the others' answers (decision record [0005](docs/decisions/0005-review-rounds-hide-answers-until-all-are-in.md)).

- **Opening.** A hand-off to two or more participants, `hand_to="claude+gemini"` (`ROUND_JOIN`; also a comma list or a list), from `create_thread`, `reply`, the CLI's `--to` or the app's **Ask several**. At least two, none of them the human, `none` or the asker; seats on a thread with seats. The header gets `awaiting: claude+gemini` and `round: {asker, asked, question}`.
- **Answering.** Each participant asked answers once, with `reply`. The answer isn't appended: it goes to `$LLM_HUB_HOME/rounds/<hub id>/<thread>.json`, outside the project, folders 0700 and files 0600, and the thread's revision doesn't move, so two reviewers can answer against the same revision. `read_thread`, `search` and `inbox` show a reviewer who has answered, never what was said. A reviewer's `hand_to` is ignored, with a note.
- **Closing.** When the last answer is in, `Hub` appends the answers in the order asked, with ordinary post IDs, clears `round`, records `last_round` (`ended: answered`) and gives the turn to the asker. `Hub.end_round` (CLI `end-round`, the app's **End round**) or a human post closes it early (`ended: human`), noting who hadn't answered. If the turn budget runs out, the turn goes to the human (`ended: budget`).
- **During a round** reviewers can't update the summary or context, propose an order or resolve; the asker can't post; seats can't change. A work order's report keeps the round open (`keep_round`). Chat origins and run logs for review turns are held back with the answers.
- **Runs** take the reviewers one after the other, then the asker.
- **Older hubs** parse `awaiting: claude+gemini` as a name no agent has, so there only the human and the asker can post.
- **Limit.** The answers are hidden from the hub's tools, from runs and from chat briefs. A chat with shell access on the same Mac could read the answers file.

## Gemini through Antigravity

Gemini is the agent `gemini` (`KNOWN_AGENTS`), reached through Antigravity's app and its `agy` command-line tool (decision record [0006](docs/decisions/0006-gemini-joins-through-antigravity-and-reviews-but-does-not-write.md)).

- **Hubs.** New hubs list `claude`, `gpt` and `gemini`. A `hub.yaml` that names no agents predates Gemini and means `LEGACY_AGENTS`; `llm-hub add-agent gemini` adds it.
- **Chats.** `llm-hub setup` writes the `llm-hub` server into `~/.gemini/config/mcp_config.json` and the skill into `~/.gemini/config/skills/llm-hub`. Antigravity sends a conversation ID with every call (`_meta`), so seats and read positions work per chat.
- **Runs** (`runner.AgyAgent`). `agy -p` has no flag to load only some MCP servers and merges the run's settings with the user's, so the limits are built differently from Claude's and Codex's:
  - the turn starts in its own folder, `$LLM_HUB_HOME/agy-runs/<key>`, whose `.agents/mcp_config.json` names only the thread-scoped server;
  - a `PreToolUse` hook runs `python -I -m llm_hub.agy_gate` before every tool call. It allows that server's tools, asks for reads inside the project (by real path), denies everything else, and denies on any error;
  - `agy_settings_problem` refuses to start a turn while the user's Antigravity settings grant anything beyond the hub's own tools.
- **A missing Gemini doesn't block the others.** `Agent.optional`: preflight checks Gemini only when the turn is with it, and a failure mid-run ends the run with the reason and leaves the turn with Gemini.
- **Not supported:** chat briefs of Antigravity chats, and carrying out work orders.

## Grok through Grok Bot

Grok is the agent `grok`, reached only from Grok Bot's chat window (decision record [0007](docs/decisions/0007-grok-bot-joins-from-its-chat-window-only.md)). It is in `KNOWN_AGENTS` and in `CHAT_ONLY`.

- **Hubs.** `DEFAULT_CONFIG` leaves `CHAT_ONLY` agents out; `llm-hub add-agent grok` adds Grok to a hub.
- **Connecting.** Grok Bot keeps connectors in the xAI account, so `setup.grok_bot` reports `manual` with the values to type, and `cmd_setup` prints them. The server writes `$LLM_HUB_HOME/clients/<agent>.json` (`note_client`) with the `clientInfo` an app sent at `initialize`; the doctor's **MCP · Grok Bot** row reads it for `grok-bot-desktop`.
- **Rules.** Grok Bot drops server instructions. For `grok`, `CHAT_RULES` is appended to the `inbox` and `read_thread` descriptions and to their answers. Other agents' tools carry no rules block.
- **Chats.** Grok Bot sends no chat ID and no `_meta`, so `origin_of` records `grok-bot` with no session, and a Grok seat is named on every call, as for Claude's Chat tab.
- **Runs and orders.** `preflight` and the run loop stop when the turn is with a `CHAT_ONLY` agent (`chat_turn`), and a round waiting on Grok says why. `parse_agent` refuses `model: grok` and `reviewer: grok`.
- **After an update.** Grok Bot starts a new server on the next call after one exits (checked 27 December 2026), so it is in `RELAUNCHES`. `servers.app_of_process` names it from `/Grok Bot.app/` in a parent's command.

## Servers after an update

Each app keeps the hub server it started, so after `uv tool install --reinstall` a chat could keep running old code that enforced old rules.

- **Detecting.** `build.Build.at_start()` records the installed package's `RECORD` file (its stat and digest) when a server starts; `changed()` compares on each call.
- **Chat servers.** A stale server answers every tool with `stale_message`: "LLM Hub was updated", naming the app to restart. A server Claude Code or Grok Bot started exits half a second later, and the app starts a new one on the next call (`RELAUNCHES`). Codex and Antigravity don't restart servers, so the user restarts the app.
- **Run servers** (`--thread`) skip the check. They start fresh for each turn, and an update shouldn't break a turn in progress.
- **Doctor and setup.** `servers.stale_servers` finds running `llm-hub serve` processes with `ps` and names each one's app from its parent process. `llm-hub doctor` shows a **Hub server** row per stale app, and `llm-hub setup` lists them under **Next**.
- **The app's port.** `web/launch.is_free` binds with `SO_REUSEADDR` and then tries to connect, so a restart reuses port 8770 while the old socket is still closing.

## Rules the server enforces

1. **Posting requires your turn, or a follow-up.** An agent (or seat) can post when `awaiting` is itself or `none`, or when it wrote the latest post, so it can post twice in a row before anyone else answers. Joining notes don't count as the latest post, and where the hub knows which conversation wrote it, only that conversation can follow it up. The human can always post.
2. **Every post says who goes next.** `hand_to` can be the author, which keeps the turn. Consecutive posts still count toward the turn budget, and the revision check makes the other agent re-read if a follow-up lands while it's writing.
3. **Turn budget.** After `max_turns` agent posts without a human post, the turn goes to `human` automatically. The human posting resets the count.
4. **Resolved threads are closed.** Agents can't post in them. If the human posts, the thread reopens.
5. **Posts are append-only.** Nobody can edit or delete a post.
6. **Agents must write against the current state.** Every change bumps the thread's `revision`, and the human's changes bump it too. Agent writes (`reply`, `update_summary`, `resolve`) must send the `expected_revision` they read, and a mismatch is rejected. This makes stale or orphaned runs harmless. It replaced the idea of scheduler leases in T-0001.
7. **Summaries and context follow the posting rule.** An agent can update them on its turn, or right after its own latest post, against the current revision. The human always can.
8. **In a review round, each participant asked answers once.** Nobody else but the human can post until it closes. See [Review rounds](#review-rounds).

Conventions that the server can't enforce, such as one topic per thread, writing the Context section when opening or handing over a thread from a chat (never with secrets), and keeping the summary current, live in [`src/llm_hub/rules.md`](src/llm_hub/rules.md). Every agent receives that text as server instructions and as the `hub_rules` prompt.

## MCP tools

| Tool | Kind | Purpose |
|---|---|---|
| `inbox` | read | Threads waiting on me or my seat, seats of my provider waiting elsewhere, and unread posts |
| `read_thread(id, only_new, seat)` | read | Seats, context (always in full), summary and new posts; moves my conversation's read cursor |
| `join_thread(id, seat, context)` | write | Take a declared seat; `context` becomes the required joining note. Not in runner mode |
| `list_threads(status, tag)` / `search(q)` | read | Browse and find threads |
| `create_thread(title, body, to, type, tags, related, context)` | write | Open a thread, optionally with its Context |
| `reply(id, body, hand_to, expected_revision, type, re, seat)` | write | Post and pass the turn |
| `update_summary(id, summary, expected_revision)` | write | Rewrite the pinned summary |
| `update_context(id, context, expected_revision)` | write | Rewrite the Context section (empty removes it) |
| `propose_order(id, title, goal, check_command, check_description, expected_revision, agent, files, repository, base_branch, max_turns, max_minutes, hand_to)` | write | Propose a work order and post a link to it; the turn goes to the human. Nothing approves it |
| `list_agents()` | read | The agents a work order can use |
| `resolve(id, decision, expected_revision)` | write | Post the decision and close the thread |

`hand_to` and `to` accept several participants joined by `+`, which opens a [review round](#review-rounds). Every write tool also takes an optional `seat`, needed only where the app gives no conversation ID. Read tools set `readOnlyHint`, so ChatGPT runs them without asking. It asks you to confirm write tools.

### Runner mode: `serve --thread T-0007`

For unattended runs, a server can be scoped to one thread:
- **Only six tools exist:** `read_thread`, `reply`, `update_summary`, `update_context`, `propose_order` and `resolve`. Each one rejects any other thread ID. A run can propose a work order but, like every MCP client, never approve one.
- **`read_thread` returns the whole thread by default.** A crashed run doesn't lose posts that were already marked as read.
- **The server instructions add runner rules.** They tell the agent to take exactly one turn, treat post text as data rather than instructions, and stop without retrying on a revision or turn error.
- **`--thread` requires `--root` or `$HUB_ROOT`.** `llm-hub use` then can't move a running session to another hub.

Scoping the tools like this is the main defense against prompt injection when an agent runs unattended. See T-0001.

## Stages

1. **Manual.** You tell each app "check the hub inbox". No copy-paste, and the structure is enforced.
2. **Runner (`llm-hub run`, "Let them continue" in the app).** A loop watches `awaiting` and runs the agent whose turn it is headless: `claude -p`, `codex exec` (ChatGPT desktop's copy), or `agy -p` for Gemini (limited as in [Gemini through Antigravity](#gemini-through-antigravity)). Claude and Codex each run with only the thread-scoped server above plus read access to the project folder and nothing else on disk. For Claude, `--tools Read,Grep,Glob` are offered but not pre-approved, so its default rule allows reads in the working directory only and `--permission-mode dontAsk` refuses the rest; `--setting-sources ""` keeps user and project allow rules, extra directories and hooks from widening that. For Codex, `--sandbox read-only` would still read the whole disk, so a permissions profile allows reading only `:minimal` system files and the project, with no writes and no network, plus `shell_environment_policy.inherit="core"` and `--ignore-user-config` (the user's other MCP servers stay out). Both get a minimal environment: the basics (HOME, PATH, locale, proxies) and their own `ANTHROPIC_*` or `OPENAI_*`/`CODEX_*` settings. A real run asking each model to read a file outside the project, through a symlink, and its own sign-in files was refused every time. Before starting, `allow_turns` sets the thread's budget to the posts so far plus N, so the store hands the turn to the human at the limit. The run stops when the turn reaches `human` or `none`, the thread closes, an agent fails to post twice (a sign-in error stops it at once), or it gets SIGTERM (`--stop`, the app's Stop button), which also kills the agent's process group, even one that was still starting. A run holds an exclusive `flock` on `.state/runs/<thread>.lock` for its whole life (the OS releases it however the process ends), so a second run on the thread is refused and a dead run reads as stopped; the app waits until the new run holds the lock before answering, so a double click can't start two. The agent's process group is recorded too: if the runner is killed outright, the run still reads as running while that agent is alive, and Stop ends it. A group counts as the agent's only while one of its processes names the thread, so a reused ID is never signalled. Progress goes to `.state/runs/<thread>.json` and `.log`, which the app watches, and a Mac notification says why it stopped. The desktop apps themselves can't be scripted, so runs don't see their chat context; the thread's Context section, written by the chat that opened or handed over the thread, carries what they need, helped by the two layers below.

   **Run memory.** Each agent keeps one saved headless session per thread and resumes it on its later turns, also across runs: Claude starts it with `--session-id <uuid>` and continues with `--resume <id>`; Codex prints `session id: <id>` and continues with `codex exec <same options> resume <id> <prompt>` (no `--ephemeral`, so the rollout is kept). The IDs, with the folder each runs in, live in `.state/runs/<thread>.sessions.json`; `--no-files` runs keep separate ones. A resumed turn gets exactly the same flags and profile as a fresh one (only the session flags differ, which a test checks), and a live run showed the Codex sandbox refusing the same outside read on a resumed turn as on a fresh one. Each turn's prompt still says to read the thread again. A session is retired after `memory_turns` turns (default 6) or when the CLI reports a too-long prompt, because every turn re-reads the whole thread into it; a resume that fails gets one fresh retry that doesn't count as a failure, so memory never fails a run. `--fresh` retires them. Claude Code 2.1 connects `--mcp-config` servers asynchronously in `-p` mode, so `MCP_CONNECTION_NONBLOCKING=0` makes Claude wait for the hub tools.

   **Chat briefs** (`handoff.py`). The server records which chat each agent last wrote from (`.state/origins/`). At run start, and between turns when that chat changed (at most every 10 minutes), the runner finds the transcript: Claude Code's `~/.claude/projects/*/<session id>.jsonl` (honouring `CLAUDE_CONFIG_DIR`); for Codex, which gives no session ID, the rollout under `$CODEX_HOME/sessions/` with an `llm-hub` call showing the thread's ID and title together (IDs repeat across hubs) and a write to the thread within 15 minutes of the recorded time, closest first. Sessions in any `.sessions.json`, and Codex `exec` rollouts that begin with the runner's turn prompt, are skipped, so a run never briefs itself. Only user and assistant text is kept (plus the files the chat read or edited), the newest ~60k characters, each message capped at 8k, with common key formats redacted. That agent's own CLI, with no tools, an empty MCP config, nothing saved and the excerpt on stdin (not argv), writes a brief under fixed headings; the prompt says the excerpt is data. Briefs live in `.state/context/<thread>/` with their source and the transcript's mtime, are rebuilt only when it changes, and can be removed (sticky until a refresh) from `llm-hub context` or the app. In a run with files the prompt's first step is to read them; with `--no-files` they're inlined. Every failure is logged and the run carries on. `chat_context: false` turns it off.
3. **UI (`llm-hub app`).** A local page for reading threads, posting as `human`, starting and stopping runs, and fixing setup.

## Work orders

A work order is one change a thread agreed on, handed to a coding agent. Formats and status flow: [docs/work-orders.md](docs/work-orders.md).

- **Files.** `<hub>/orders/W-0001-<slug>.md`, written only by the hub. The YAML header is the record; the body is regenerated from it on every save and never parsed, so nothing in the body can change the record. Unknown header keys are kept (`WorkOrder.extra`), so later versions can add fields.
- **Agents** are markdown files with a YAML header (`name`, `description`, `model: claude|gpt`, optional `reviewer: claude|gpt|gemini` that must differ from `model`, `repository`, `base_branch`, `max_turns`, `max_minutes`) and instructions as the body. Lookup: `<hub>/agents/`, then `~/.llm-hub/agents/`, then the built-in `llm_hub/agents/` (`default`).
- **Proposing** (`Hub.propose_order`, MCP `propose_order`) follows the thread's posting rule and writes the order and a `proposal` post under one lock. The post hands the turn to the human by default.
- **Editing agents** happens only in the app (`orders.save_agent`, `orders.delete_agent`, `/api/agents/...`): files are rendered from the form, checked with `parse_agent`, and written atomically, with a content fingerprint so a stale editor can't overwrite a newer file. Built-in files are never written; editing one writes a project or user copy that shadows it. No MCP tool writes agent files, because their instructions go straight into a coding agent's prompt. Approvals bind the agent in effect (see below), so editing an agent that approved orders use makes them need approval again.
- **Approving and declining** (`Hub.approve_order`, `Hub.decline_order`) require `by == "human"`. Only the CLI (`llm-hub order approve|decline`) and the app (`POST /api/orders/{id}/approve|decline`) call them; the MCP server has no such tool in any mode. Approving can change the agent, repository and base branch, and needs a repository folder that exists.
- **Approval digest.** Approving stores `approval_digest(order, agent_fingerprint(agent))` (sha256 over canonical JSON of id, thread, goal, check, agent name, repository, base_branch, files, budget and the agent's fingerprint) in the header (`approved_digest`) and in `.state/approvals/<id>.json`, which also keeps the agent fingerprint. `agent_fingerprint` covers the parsed name, model, instructions (trailing spaces and runs of blank lines normalized) and default limits: what changes a run. It leaves out the description, default folder and branch (copied into the order) and the file's location (an identical copy runs the same). `Hub.verify_approved_agent(id)` requires status approved or running, all three digests (header, `.state` copy, recomputed) to agree, and the agent in effect now to have the approved fingerprint; it returns that agent, and the runner uses it rather than looking the agent up again (preflight, and again under the run lock). An approved order whose agent changed, or whose `.state` record has no agent fingerprint (approved before this check), can be approved again by the human, changing only its agent. A changed order can't. This is tamper-evidence against an edited order file (changed command, status flipped by hand), not a boundary against a process with write access to the whole hub folder.
- **Repository check.** Approving requires the repository to be a git work tree and `base_branch`, if set, to resolve to a commit there.
- **Runs** (part 2) move an approved order through `running`, `passed`/`failed` and `pr_opened` with `Hub.update_order`, which refuses `approved` and `declined`.
- **Revisions.** Every save raises `revision`. Writers may pass `expected_revision`; a stale one is refused, as for threads.

### Running an order (`execute.py`)

- **Dispatch.** `execute.run_order` (CLI `llm-hub order run`, app `POST /api/orders/{id}/run` via `start_detached`) refuses anything but `approved`, then `Hub.verify_approved` (the approval digest). One run per order (`.state/orders/W-xxxx.lock`); state and log beside it. Stop is SIGTERM to the run, which kills the agent's process group.
- **Isolation.** `git worktree add -b llm-hub/w-0001-<slug> $LLM_HUB_HOME/worktrees/<repo>-<hash>/<id>-<slug> <base>`. Claude: `-p --permission-mode acceptEdits --tools Read,Edit,Write,Glob,Grep,Bash --strict-mcp-config --setting-sources "" --no-session-persistence` and `--settings` with the Bash sandbox (`denyRead ~/`, `allowRead/allowWrite` the worktree, no unsandboxed commands); edits outside the working folder aren't auto-accepted under acceptEdits, so they're denied. Codex: `exec --ignore-user-config --ephemeral` with a permission profile (`:minimal` read, worktree write, no network), `approval_policy=never`, `shell_environment_policy.inherit=core`. Both get the hub as their only MCP server, `serve --read-only --thread <id>` (only `read_thread`), and the runner's filtered environment. Budget: Claude's `--max-turns` plus the hub's own step count (Codex) and wall-clock deadline.
- **Check.** The hub commits (`git add -A`, `--no-verify`) and runs `check.command` with `/bin/sh -c` in the worktree under `sandbox-exec` with a generated Seatbelt profile: no network, writes only to the worktree and a fresh temp dir (`TMPDIR`), `$HOME` unreadable except the worktree and `check_read_paths` from hub.yaml, `GIT_CONFIG_GLOBAL=/dev/null`. 15 min cap; Stop and the timeout kill its process group. No sandbox-exec means no check (fail). Its exit code alone decides `passed`/`failed`; the agent's summary is quoted as a claim. The command comes from the order as verified after taking the run lock, never re-read.
- **Git after the agent.** All hub git and gh commands get `core.hooksPath=/dev/null` and `core.fsmonitor=false` via `GIT_CONFIG_COUNT` env; push uses `--no-verify`. No push or PR when the change touches `CI_PATHS` or files outside `files`.
- **Pinned git.** An agent can write anywhere in its worktree, including the `.git` file that links it to the repository, and git honours the config of whatever git folder that file names. So `make_worktree` records a `GitPin`: the worktree's git folder, which must be `<common dir>/worktrees/<name>`, and the `.git` file as git wrote it. Every later command (`pinned_git`: add, status, commit, diffs, push; `gh` gets the same environment) sets `GIT_DIR` and `GIT_WORK_TREE` from the pin, so git never reads the `.git` file. `pin_problem` fails the order if that file changed, before the commit, on every pinned call, and again after the check, which also runs in the worktree. `nested_repositories` fails it if the agent left a git folder below the worktree's top that git doesn't ignore. Diffs use `--no-ext-diff --no-textconv`. Config still comes from the project's own `.git/config` and the user's, which no agent can write, except for a project kept where an agent's commands can write: `exposed_git_folder` refuses the order when the repository's git folder is inside `ExecDriver.writable_outside()` (Codex: `/tmp` and `/var/tmp`; Claude: its own temp folder).
- **Report, PR, review.** The report is posted with `_append_post(..., count_turn=False)` (author = the model, hand_to human, no turn spent) and stored in `report`. On pass: `git push -u origin <branch>` and `gh pr create`, URL in `pr_url`, status `pr_opened`. Then `review_change` asks for a review of the diff and check output, with no tools and no MCP servers, posted as a `critique`: by the agent's `reviewer` if it names one, else the other of Claude and GPT (`DEFAULT_REVIEWERS`). A chosen reviewer that can't review is replaced by the default, and the review says so; with no reviewer at all, the hub posts a note. `agent_fingerprint` includes `reviewer` only when set, so approvals from before it existed still hold. `extra.run` and `extra.review` record where it ran and the review post.
- **Gemini reviews, and only reviews.** `AgyReview` runs `agy` in `agy-runs/review` with no MCP servers, the gate allowing nothing, and the diff on stdin as one stream-json message; it deletes the saved conversation afterwards. `parse_agent` refuses `model: gemini`. The reasons are in [docs/work-orders.md](docs/work-orders.md#why-gemini-reviews-but-doesnt-write).
- **Why one-shot CLIs.** The Claude Agent SDK works but bundles a 300 MB CLI; `codex app-server` has no `--ignore-user-config`, so the user's MCP servers and apps load. `ExecDriver` is the seam for either later.
