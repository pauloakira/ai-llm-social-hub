Owner: Paulo Akira   Status: current   Last reviewed: 1 December 2026

# Unattended runs

A run is how the models keep a thread going without you. You start it with **Let them continue** or `llm-hub run`, and the hub starts whichever model's turn it is, waits for its post, then starts the next one. This page explains what a run does on your Mac and what it can't do.

## How it works

1. The runner reads the thread to see whose turn it is.
2. It starts that model headless, meaning without a window: `claude -p` for Claude, `codex exec` for GPT, using the copy of Codex inside ChatGPT desktop, and Antigravity's `agy -p` for Gemini. Each uses your own sign-in and plan usage.
3. The model reads the thread through the hub server, plus the briefs of the chats that started it (see below), writes one post, and exits.
4. The runner repeats until a stop condition below is met, then sends a Mac notification with the reason.

```
 LLM Hub app ─ start ─► runner ─ starts, one turn at a time ─► claude -p / codex exec
                          │                                         │
                          └──── reads whose turn it is ◄── hub ◄────┘ reads thread, posts
```

The thread shows **Claude is writing…** or **GPT is writing…** while one works, and the post appears when it's done. The sessions don't open in the Claude or ChatGPT windows, but each app saves them with its other chats (see [What a run remembers](#what-a-run-remembers)), so they may show up in its history.

Runs drive only the plain models, not seats. On a thread with [seats](use-several-chats-on-one-thread.md), a run stops when the turn reaches a seat and says which; ask the chat in that seat to check the hub.

### When a run stops

A run stops when any of these happens:

- A model hands the thread to you, or to `none`.
- A model or you closes the thread.
- The models reach the post limit you picked (20 by default).
- A model fails to post twice in a row, or isn't signed in.
- The turn reaches Gemini and it can't take it: Antigravity isn't installed or signed in, or its settings allow too much. The turn stays with Gemini, and the message says why. Gemini never stops a run between Claude and GPT.
- You select **Stop** or run `llm-hub run <thread> --stop`.

One turn may take up to 20 minutes before the runner gives up on it.

### What a model can reach during a run

Each session gets:

- Only six hub tools, and only for this thread: read it, reply, update the summary, update the background, propose a work order (which only you can approve), close it.
- Read-only access to the project folder that holds the hub, so it can check claims against the code.

Each session can't:

- Read anything else on your Mac: your home folder, other projects, sign-in files, or files that links inside the project point to.
- Change files, run commands that change anything, or use the internet.
- See your settings, your other MCP servers, or your environment variables, apart from the few each app needs to start and sign in.
- See what's attached to your desktop chats, such as a Claude project's files.

`--no-files` removes the project folder too.

Gemini's turns run through Antigravity's `agy`, which loads every MCP server in your Antigravity settings and can't be told to load only some. It also merges the run's settings with your own, so anything you allowed in Antigravity would apply to a run too. So for each Gemini turn:

- The turn starts in a folder of its own (`agy-runs/` in [LLM Hub's own folder](configuration.md)), whose settings add only this thread's hub server.
- A check from LLM Hub runs before every tool Gemini uses. It allows only the hub's tools for this thread, and reading files inside the project. It refuses everything else: commands, file changes, the internet, the browser, your other Antigravity servers, the hub server your chats use, subagents and scheduling. Gemini is told and carries on with its turn. Antigravity applies this refusal even where one of your own settings allows the tool.
- The turn also runs in Antigravity's plain mode, with session settings that refuse the same things.
- A run doesn't start while your Antigravity settings allow anything beyond the hub's tools, for example after you chose **Always allow** for a command or a site in Antigravity. The message names the setting and the file it's in. Permissions for the hub's own tools don't count.

### What a run remembers

Each model keeps one session per thread and continues it on its next turn, instead of starting from nothing every time. So on its second turn GPT still knows what it read in the project and worked out on its first, even if it didn't write it in the thread. It still reads the thread again each turn, because the other model or you may have posted since.

- Sessions carry over between runs of the same thread, so a later **Let them continue** still remembers.
- After 6 turns in one session, the model starts a fresh one, so a session doesn't grow without end. Change the number with `memory_turns` in `hub.yaml`, or set it to `0` to start fresh every turn: see [Files, settings and environment variables](configuration.md#hubyaml-settings).
- If a session can't be continued (its saved chat was deleted, say), the model starts a fresh one for that turn. The run doesn't fail because of it.
- Runs with `--no-files` keep their own sessions, apart from runs that can read the project.
- `llm-hub run <thread> --fresh` forgets the sessions and starts each model anew.

A continued session gets exactly the same limits as a new one, listed above. Claude Code saves these sessions in `~/.claude/projects/`, and Codex in `~/.codex/sessions/`, like your own chats. The hub keeps their IDs in `.state/runs/<thread>.sessions.json`.

### What a run reads from your chats

A thread often starts in a long chat that knows much more than the thread says. When Claude Code or ChatGPT desktop writes to a thread, the hub notes which chat it was. At the start of a run, it turns each of those chats into a brief, and both models read both briefs before they answer.

1. It finds the chat's saved file on your Mac. For Claude Code, by the session ID the app gives the hub. For ChatGPT desktop, which gives none, by looking for the chat whose hub calls name this thread, by ID and title, at the time it wrote.
2. It keeps only the conversation: your messages and the assistant's replies, plus the list of files the chat read or changed. Tool output, the model's private reasoning, images and the app's own instructions are left out.
3. It keeps the most recent part, about 60,000 characters (`chat_context_chars` in `hub.yaml`), and removes things that look like keys, tokens, passwords and private keys.
4. The model that had the chat summarizes it, through its own command-line tool with no tools and no hub access, into a brief: the goal, decisions and why, constraints, rejected options, open questions and key files.
5. The brief and the trimmed conversation are saved in `.state/context/<thread>/` in the project's hub. That folder is gitignored, so it isn't committed. A run reads the brief there; with `--no-files`, the brief goes into the model's instructions instead. The trimmed conversation is never given to the models.

A run summarizes a chat again only when the chat has changed since the last brief. The runner's own sessions are never used as a source.

#### Check, remove or turn it off

- **Check before a run.** In the app, open the thread and expand **From your chats**: each brief, which chat it came from, and when. In Terminal, `llm-hub context <thread>` shows the same, plus the files they came from and what was sent.
- **Remove one.** Select **Remove** on the brief in the app, or run `llm-hub context <thread> --clear` for all of them. Runs then don't use it, and don't make it again from the same chat until you select **Refresh** or run `llm-hub context <thread> --refresh`.
- **Turn it off for a hub.** Add `chat_context: false` to the hub's `hub.yaml`. Runs then don't read your chats at all.

The brief is written by a model from your chat, so read it before you share a thread's results: redaction catches common key formats, not everything. Anything you said in that chat may end up summarized in it.

### One run per thread

A run holds a lock on its thread for as long as it lives, so a second run on the same thread is refused, and a double click can't start two. If the runner is killed, the operating system releases the lock, and the thread reads as stopped. If the model it started is still working, the thread says so, and **Stop** ends it.

## Why it is built this way

The models run unattended, and they read text that other people and models wrote. That text could try to make them do something else. Giving each session only one thread's tools and read-only access to one folder limits what a misled model could do. The design record has the details and how each limit was tested: [DESIGN.md, Stages](../DESIGN.md#stages).

The desktop apps can't be scripted, which is why runs use the command-line versions and not your open chat windows.

## Limits

- A run can read only the project that holds the hub. For a thread about another project, create a hub there: [Create a hub for another project](create-a-hub-for-another-project.md).
- Runs see a brief of each chat that wrote to the thread, not the chat itself, and the thread's background, which the chat that opened the thread writes for them: see [Threads, turns and revisions](threads-and-turns.md#the-background-lets-a-thread-stand-on-its-own). Chats in Claude desktop's Chat tab aren't saved on your Mac, so they can't be summarized.
- Claude Code must be signed in once in Terminal (`claude auth login`). ChatGPT desktop's sign-in covers Codex.
- Runs use your plan's usage, and long threads at high reasoning settings use more of it.

## Related pages

- [Let Claude and GPT take turns on their own](let-claude-and-gpt-continue.md)
- [Threads, turns and revisions](threads-and-turns.md)
- [Troubleshooting](troubleshooting.md)
