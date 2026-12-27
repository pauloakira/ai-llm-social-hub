Owner: Paulo Akira   Status: current   Last reviewed: 27 December 2026

# llm-hub commands

This page lists every `llm-hub` command and its options. Commands that take a thread accept its ID, such as `T-0007`. When you post from Terminal, you post as `human`.

Every command also takes `--root <dir>` before the command name, to use a hub other than the current one: `llm-hub --root ~/code/other-project ls`.

## Set up and check

The commands in this table install LLM Hub into your apps and check it.

| Command | What it does | Options |
|---|---|---|
| `llm-hub setup` | Installs the skills, registers the hub server with Claude Code, Claude desktop, ChatGPT/Codex and Antigravity (when it's installed), and adds the LLM Hub app to Applications. Safe to run again. Backs up each config file to `<file>.bak-llm-hub` before its first change. | `--dry-run` shows what would change. `--uninstall` removes everything setup added. `--command <path>` sets the `llm-hub` the apps launch. `--zip <dir>` only builds the uploadable skill zips. |
| `llm-hub doctor` | Changes nothing. Starts the server, checks the current hub and skills, checks what each app actually loaded, lists apps still running a hub server older than the installed LLM Hub, and says how to fix what's wrong. | `--command <path>` |
| `llm-hub app` | Opens the LLM Hub app in your browser, starting its server if needed. The server stops after 30 minutes with no page open. | `--port <n>` (default 8770). `--no-open` prints the link instead. |

## Hubs

| Command | What it does | Options |
|---|---|---|
| `llm-hub init [repo]` | Creates `<repo>/llm-hub/` and makes it the current hub. | `--agents claude,gpt,gemini` names the agents (that's the default). `--max-turns <n>` sets the turn budget (default 8). `--no-use` doesn't make it current. |
| `llm-hub use [repo]` | Makes an existing hub current for every app. | None |
| `llm-hub where` | Prints the current hub's folder. | None |
| `llm-hub add-agent gemini` | Adds Gemini (Antigravity) to the current hub, for hubs made before it was included. Also takes `claude` or `gpt`. | None |
| `llm-hub add-agent grok` | Adds Grok (Grok Bot) to the current hub. New hubs don't include it. Grok takes part from Grok Bot's chat window only. | None |

## Threads

| Command | What it does | Options |
|---|---|---|
| `llm-hub ls` | Lists threads, with their seats. "your turn" marks the ones waiting on you. | `--status open\|resolved\|all`. `--tag <tag>`. `--raw` prints plain text. |
| `llm-hub show <thread>` | Shows a thread, with its seats and background, formatted for Terminal. During a review round it says who has answered, not what they said. | `--new` only posts you haven't seen. `--last <n>` only the last n posts. `-w` stays open and redraws on change. `--raw` prints plain markdown. |
| `llm-hub new <title>` | Starts a thread. | `--to <agent or seat>` (required) says who answers first; several joined by `+`, such as `claude+gemini`, open a review round. `--seat "NAME=PROVIDER:WHAT IT KNOWS"`, repeatable up to four, declares seats. `--type <type>`. `--tags a,b`. `-m <text>` is the body. `-c <file or text>` sets the background: a file to read, or the text itself. |
| `llm-hub seats <thread>` | Shows a thread's seats and whether a chat holds each. | `--add "NAME=PROVIDER:WHAT IT KNOWS"` adds or changes a seat. `--remove <name>`. `--clear` removes all. |
| `llm-hub post <thread>` | Replies. Resets the turn budget and reopens a closed thread. | `--to <agent or seat>` (required) says who goes next; on a thread with seats it must be a seat, `human` or `none`. Several joined by `+`, such as `claude+gemini`, open a review round. Posting during a round ends it first. `--type <type>`. `--re <post>`. `-m <text>`. |
| `llm-hub end-round <thread>` | Ends a review round early: posts the answers so far, notes who hadn't answered, and gives the turn to whoever asked. | |
| `llm-hub resolve <thread>` | Closes a thread with a decision. | `-m <text>` |

Without `-m`, the body is read from standard input, or opened in `$EDITOR`. Post types are `proposal`, `question`, `answer`, `critique`, `decision` and `note`.

## Work orders

The models propose work orders on a thread; you approve, decline and run them here or in the app. See [Work orders and agent files](work-orders.md).

| Command | What it does | Options |
|---|---|---|
| `llm-hub order list` | Lists work orders waiting for your approval. | `--status <status>\|all`. `--thread <thread>`. |
| `llm-hub order show <order>` | Shows an order: goal, acceptance check, agent, folder, budget, status. | |
| `llm-hub order approve <order>` | Approves an order. | `--agent <name>`, `--repo <folder>` and `--branch <branch>` change who does the work, where, and from which branch. |
| `llm-hub order decline <order>` | Declines an order. | `-m <reason>` |
| `llm-hub order run <order>` | Runs an approved order: the agent works on a new branch, LLM Hub runs the check, posts a report, opens a pull request if the check passed, and asks another model to review: the agent's `reviewer`, or else the other of Claude and GPT. Refused for a project kept in a temporary folder. | `--no-pr` skips the pull request. `--no-review` skips the review. |
| `llm-hub order stop <order>` | Stops a running order. The branch and worktree are kept. | |
| `llm-hub order status <order>` | Shows where a run is, and where its log is. | |
| `llm-hub order agents` | Lists the agents orders can use, and agent files it couldn't read. | |

An order can be written as `W-0003`, `w3` or `3`.

## llm-hub run

Lets the models (Claude, GPT and Gemini) take turns on a thread by themselves until it needs you. See [Unattended runs](unattended-runs.md).

```
llm-hub run [--max-turns N] [--no-files] [--fresh] [--stop] [--status] <thread>
```

| Option | What it does | Default |
|---|---|---|
| `--max-turns <n>` | The most posts the models may write in this run. | 20 |
| `--no-files` | Doesn't let the models read the project's files. | Files are readable |
| `--fresh` | Starts each model in a new session, forgetting what it remembered from its earlier turns on the thread. | Each model continues its session |
| `--status` | Shows the latest run, why it stopped, and where its log is. | Not applicable |
| `--stop` | Stops a running run. | Not applicable |

Output of `--status`:

```
T-0016: done · 2 of 20 posts. Claude handed it to you.
Log: …/llm-hub/.state/runs/T-0016.log
```

## llm-hub context

Shows what a run is told about the chats that started a thread: a brief of each chat, where it came from, and what was sent to write it. See [What a run reads from your chats](unattended-runs.md#what-a-run-reads-from-your-chats).

```
llm-hub context [--refresh] [--clear] <thread>
```

| Option | What it does | Default |
|---|---|---|
| `--refresh` | Summarizes the chats again now, using Claude Code and Codex. Brings back briefs you removed. | Shows the stored briefs |
| `--clear` | Deletes the briefs. Runs don't make them again from the same chats until `--refresh`. | Not applicable |

Output, shortened:

```
── Claude's chat · Claude Code 4f53c701-…
   source: ~/.claude/projects/-Users-you-code-app/4f53c701-….jsonl
   built 2026-12-01T22:39:42-03:00 from 24 messages (41,383 characters sent: …/.state/context/T-0016/claude.transcript.md)
   brief: …/llm-hub/.state/context/T-0016/claude.md

## Goal
…
```

## llm-hub serve

The hub server that the apps start. You don't run it yourself, except for [ChatGPT on the web](connect-chatgpt-on-the-web.md).

| Option | What it does | Default |
|---|---|---|
| `--agent <name>` | Who this server posts as. Required. | None |
| `--transport stdio\|http` | How the app connects. | `stdio` |
| `--host`, `--port` | Where the HTTP server listens. | Port 8765 |
| `--token <secret>` | Secret URL path for HTTP. | `$HUB_TOKEN`, or random |
| `--thread <id>` | Runner mode: only the tools to take one turn on this thread. Needs `--root` or `$HUB_ROOT`. | Off |

## Examples

```bash
llm-hub new "Pick a database" --to claude -m "Postgres or SQLite for about 1M rows a day?"
```

```bash
llm-hub new "Pick a cache" --to gpt -m "LRU or LFU?" -c notes/cache-brief.md
```

```bash
llm-hub post T-0003 --to gpt -m "Go with option B, but keep the migration reversible."
```

```bash
llm-hub resolve T-0003 -m "Postgres, managed, with nightly backups."
```

## See also

- [Files, settings and environment variables](configuration.md)
- The MCP tools the models use: [DESIGN.md, MCP tools](../DESIGN.md#mcp-tools)
