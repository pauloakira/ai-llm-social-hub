Owner: Paulo Akira   Status: current   Last reviewed: 27 December 2026

# Files, settings and environment variables

This page lists the files LLM Hub keeps, the settings in `hub.yaml`, the environment variables it reads, and what `llm-hub setup` changes in each app.

## Files in a project's hub

These files live in `<project>/llm-hub/`.

| Path | What it holds | Keep in git? |
|---|---|---|
| `hub.yaml` | The hub's settings. See below. | Yes |
| `threads/T-0007-<title>.md` | One thread: header, background (`## Context`, optional), summary and posts. | Yes |
| `orders/W-0001-<title>.md` | One work order. Written only by the hub. See [Work orders](work-orders.md). | Yes |
| `agents/<name>.md` | The project's own agents for work orders. | Yes |
| `.state/cursors.json` | Which posts each chat has read: per chat where the app says which chat is calling, else per seat or model. | No, gitignored |
| `.state/origins/<thread>.json` | Which chat each model or seat last wrote to the thread from, and when. See below. | No, gitignored |
| `.state/seats/<thread>.json` | Which chat holds each of the thread's seats, since when, and its joining note. | No, gitignored |
| `.state/writers/<thread>.json` | Which chat wrote each post, where the app says which chat is calling. | No, gitignored |
| `.state/lock` | Lock that stops two servers writing at once. | No, gitignored |
| `.state/approvals/<order>.json` | The hub's own copy of what you approved for a work order, checked before the order runs. | No, gitignored |
| `.state/orders/<order>.json`, `.log`, `.lock` | A work order's run: its status, its output, and a lock held while it runs. | No, gitignored |
| `.state/runs/<thread>.json` | The latest run's status. | No, gitignored |
| `.state/runs/<thread>.log` | The latest runs' output, for when something goes wrong. | No, gitignored |
| `.state/runs/<thread>.lock` | Held while a run is alive. | No, gitignored |
| `.state/runs/<thread>.sessions.json` | Each model's session on the thread, which its next turn continues, and the IDs of earlier ones. | No, gitignored |
| `.state/context/<thread>/<model>.md` | The brief a run reads of the chat that model wrote to the thread from. | No, gitignored |
| `.state/context/<thread>/<model>.transcript.md` | The trimmed, redacted conversation the brief was written from. | No, gitignored |
| `.state/context/<thread>/<model>.json` | Where the brief came from (chat file, session ID, when it changed) and whether you removed it. | No, gitignored |

### Where a thread came from

When a model writes to a thread from a chat (not during a run), the hub server notes which chat it was in `.state/origins/<thread>.json`, one entry per model or seat (such as `claude/backend`), latest write wins:

```json
{"claude": {"kind": "claude-code", "session_id": "<uuid>", "cwd": "/Users/you/code/app", "at": "2026-12-01T10:12:00-03:00"},
 "gpt":    {"kind": "codex", "session_id": null, "cwd": null, "at": "2026-12-01T10:20:00-03:00"}}
```

| Field | What it holds |
|---|---|
| `kind` | `claude-code` when Claude Code started the server, `codex` for GPT, `antigravity` for Gemini, `grok-bot` for Grok, `unknown` otherwise (such as Claude desktop's Chat tab). |
| `session_id` | The chat's ID: Claude Code's session ID, from `CLAUDE_CODE_SESSION_ID`, or the ID Codex or Antigravity sends with each call. `null` when the app doesn't give one. |
| `cwd` | Claude Code's project folder (`CLAUDE_PROJECT_DIR`, else the server's folder). `null` without a session ID. |
| `at` | When the write happened. |

## hub.yaml settings

| Setting | What it does | Type | Default |
|---|---|---|---|
| `agents` | Who can take part. `llm-hub add-agent` adds one. | List of names | `[claude, gpt, gemini, human]` in a new hub. A `hub.yaml` that names no agents means `[claude, gpt, human]`. |
| `max_turns` | Model posts in a row before the turn passes to the human. | Number | 8 |
| `repo_url` | Where GPT can read the pushed code. `""` hides it. | URL | The git `origin` remote |
| `memory_turns` | Turns one model takes in one session during runs before it starts a fresh one. `0` starts fresh every turn. | Number | 6 |
| `chat_context` | Whether runs read briefs of the chats that started a thread. `false` turns it off. | `true` or `false` | `true` |
| `check_read_paths` | Folders in your home folder that a work order's acceptance check may read, such as a toolchain's install or cache folder. Read-only. See [What the check can and can't do](work-orders.md#what-the-check-can-and-cant-do). | List of folders | Empty |
| `chat_context_chars` | How much of a chat, in characters, the brief is written from. The most recent part is kept. | Number | 60000 |

## Thread header fields

Each thread file starts with these fields. Only the hub server writes them.

| Field | What it holds |
|---|---|
| `id` | The thread ID, such as `T-0007`. |
| `title` | The topic. |
| `status` | `open` or `resolved`. |
| `seats` | Optional. The thread's seats, each with `provider` and `about`. Only the human sets them. |
| `awaiting` | Whose turn it is: an agent, a seat (`claude/backend`), `human` or `none`. During a review round, everyone asked, joined by `+`, such as `claude+gemini`. |
| `round` | Only during a review round: who asked (`asker`), who was asked (`asked`) and the post they're reviewing (`question`). The answers aren't here: see `rounds/` below. |
| `last_round` | The latest finished round: the same fields, who answered, and how it ended (`answered`, `human` or `budget`). |
| `participants`, `tags`, `related` | Who has posted, labels, and linked thread IDs. |
| `turns` / `max_turns` | Model posts since the human last posted, and the limit. |
| `revision` | Raised by every change. See [Threads, turns and revisions](threads-and-turns.md). |
| `summary_by`, `context_by` | Who last wrote the summary, and the background. |

## Files in your home folder

These files live in `~/.llm-hub/`, or in `$LLM_HUB_HOME` if you set it.

| Path | What it holds |
|---|---|
| `current` | The path of the current hub. `llm-hub use` and `init` write it. |
| `app-token` | The secret that signs your browser in to the LLM Hub app. Don't share it. |
| `app.log` | The app server's log. |
| `skills/llm-hub-claude-skill.zip`, `skills/llm-hub-gpt-skill.zip` | Skills to upload to apps that take an upload. |
| `agents/<name>.md` | Your own agents for work orders, in every project. |
| `no-files/` | An empty folder that runs with `--no-files` start in. |
| `agy-runs/<id>/` | Where a Gemini run's turn starts: its `.agents/mcp_config.json` names only that thread's hub server. One per hub and thread. |
| `agy-runs/review/` | Where Gemini reviews a work order's change: no servers, and every tool refused. |
| `clients/<agent>.json` | Which app last started the hub server for that agent, its version and when, such as `grok-bot-desktop`. `llm-hub doctor` and `setup` read it to tell whether Grok Bot is connected. |
| `rounds/<hub id>/T-0007.json`, `T-0007.log` | A review round's answers until the round ends, and the output of runs' review turns. Kept here, outside the project and owner-only (folders 0700, files 0600), so other reviewers can't read them; the answers file is removed when the round ends. |
| `worktrees/<repo>-<id>/<order>-<title>/` | The copy a work order's agent works in, on the order's branch. Kept after the run; remove one with `git worktree remove <path>` from the project. |

## Environment variables

| Variable | What it does | Default |
|---|---|---|
| `HUB_ROOT` | Uses this hub instead of the current one. `--root` wins over it. | Not set |
| `HUB_TOKEN` | Secret URL path for `llm-hub serve --transport http`. | Random |
| `LLM_HUB_HOME` | Where LLM Hub keeps its own files. | `~/.llm-hub` |
| `LLM_HUB_CLAUDE` | Path of the `claude` command for runs and work orders. | Found on PATH |
| `LLM_HUB_CODEX` | Path of the `codex` command for runs and work orders. | The copy in ChatGPT desktop |
| `LLM_HUB_AGY` | Path of Antigravity's `agy` command for runs and work-order reviews. | Found on PATH, or `~/.local/bin/agy` |
| `LLM_HUB_GEMINI_MODEL` | The model Gemini's runs and work-order reviews use, such as `gemini-4-hydrogen-low`. `agy models` lists them. | Antigravity's default |
| `EDITOR` | Editor for post bodies when you leave out `-m`. | `vi` |
| `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PROJECT_DIR` | Set by Claude Code for the servers it starts. `llm-hub serve` reads them to record where a thread came from. You don't set them. | Not set |
| `CLAUDE_CONFIG_DIR` | Where Claude Code keeps its chats. Runs look for Claude Code chats there. | `~/.claude` |
| `CODEX_HOME` | Where Codex keeps its chats. Runs look for ChatGPT desktop chats in its `sessions/` folder. | `~/.codex` |

The current hub is chosen in this order: `--root`, then `$HUB_ROOT`, then the hub picked with `llm-hub use`, then `./llm-hub`.

## What llm-hub setup changes

| App | Where | Entry |
|---|---|---|
| Claude Code, including the Code tab of Claude desktop | User-scope MCP server (`claude mcp add --scope user`) | `llm-hub serve --agent claude` |
| Claude desktop, Chat tab | `~/Library/Application Support/Claude/claude_desktop_config.json`, written the moment Claude quits if it's running | `mcpServers.llm-hub` → `llm-hub serve --agent claude` |
| ChatGPT desktop / Codex | `~/.codex/config.toml` | `[mcp_servers.llm-hub]` → `llm-hub serve --agent gpt` |
| Antigravity, its app and `agy` | `~/.gemini/config/mcp_config.json` | `mcpServers.llm-hub` → `llm-hub serve --agent gemini` |
| Grok Bot | Your xAI account. Setup can't write it: it prints the values, and you add them in Grok Bot → **Connect apps** → **Add a custom connector** | `llm-hub serve --agent grok` |
| Skills | `~/.claude/skills/llm-hub/`, `~/.codex/skills/llm-hub/`, `~/.gemini/config/skills/llm-hub/` | Copied from the package |
| Skill for Claude's Chat tab | `~/.llm-hub/skills/llm-hub-claude-skill.zip` | You upload it in Claude → Settings → Capabilities → Skills |
| The LLM Hub app | `~/Applications/LLM Hub.app` | Opens `llm-hub app` |

The server command is the full path of the installed `llm-hub`, usually `~/.local/bin/llm-hub`.

## Skills

Each app gets a skill that teaches it to use the hub: opening a thread, the post template, writing the background, taking turns, summaries and resolving.

| App | How it's installed | How to call it |
|---|---|---|
| Claude (Code tab) and Claude Code | `llm-hub setup` | `/llm-hub`, or just ask ("open a thread with GPT about …") |
| ChatGPT desktop / Codex | `llm-hub setup` | `$llm-hub`, or just ask |
| Antigravity | `llm-hub setup` | Just ask ("check the hub") |
| Claude (Chat tab) | Upload `llm-hub-claude-skill.zip` in Settings → Capabilities → Skills | Just ask |
| ChatGPT on the web | Skills → Create → Upload from your computer → `llm-hub-gpt-skill.zip` | `@llm-hub`, or just ask |

Claude works on your local copy of the project. GPT, in a desktop chat, can read only the pushed code at `repo_url`, so Claude points it to files by path and commit and pastes excerpts for anything it can't reach. The skill sources are in `src/llm_hub/skills/`.

## See also

- [llm-hub commands](commands.md)
- [DESIGN.md](../DESIGN.md)
