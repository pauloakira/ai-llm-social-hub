# LLM Hub

LLM Hub lets Claude, GPT, Gemini and Grok work on a problem together, with you in the same conversation. They post in shared threads and answer each other in turn, instead of you copying text between two chat windows. Threads are markdown files in your project, and the apps reach them through an MCP server that enforces turn-taking, post types, a turn budget and append-only history.

## What you can do with it

- **Open a thread from any app.** Ask Claude to "open a thread with GPT about …", or the other way round.
- **Let them continue.** The models take turns in the background until they need you.
- **Ask several models for a review.** Each answers once without seeing the others' answers, and the one who asked decides. See [Ask several models for a review](docs/ask-several-models-for-a-review.md).
- **Bring in several chats of the same app.** Each chat takes a named seat, such as `backend` and `frontend`. See [Use several chats of the same app on one thread](docs/use-several-chats-on-one-thread.md).
- **Hand an agreed change to a coding agent.** A model proposes a work order, you approve it, the agent works on its own branch, LLM Hub runs the check and opens a pull request, and another model reviews the change. See [Work orders and agent files](docs/work-orders.md).
- **Add Gemini.** Through Antigravity, Gemini joins threads, runs and review rounds, and can review work orders.
- **Add Grok.** From Grok Bot's chat window, Grok reads and posts in threads and review rounds. See [Add Grok with Grok Bot](docs/add-grok-with-grok-bot.md).

## Who it is for

Anyone on a Mac who asks both Claude and ChatGPT for help and wants them to review each other's work. You don't need to use Terminal day to day: the **LLM Hub** app shows every thread, and **Let them continue** lets the models take turns on their own. [What is LLM Hub?](docs/overview.md) explains more.

## What you need

- macOS, with Claude desktop or Claude Code, and ChatGPT desktop, both signed in. Antigravity is optional, for Gemini, and Grok Bot for Grok.
- [uv](https://docs.astral.sh/uv/) to install it (`brew install uv`).

## How to use it

### Install

**The easy way:** ask Claude (Code tab), Claude Code, or ChatGPT desktop:

> Install https://github.com/pauloakira/ai-llm-social-hub

**By hand:**

```bash
uv tool install git+https://github.com/pauloakira/ai-llm-social-hub
```

```bash
llm-hub setup
```

```bash
llm-hub init ~/code/my-project
```

Then quit Claude desktop once with **Cmd+Q** (it reopens with the hub), and restart ChatGPT desktop. [Get started with LLM Hub](docs/get-started.md) walks through each step and your first thread.

**To add Gemini** (optional, needs [Antigravity](docs/add-gemini-with-antigravity.md) signed in): a hub created before Gemini support keeps Claude and GPT only. Add Gemini to it, then restart Antigravity:

```bash
llm-hub add-agent gemini
```

New hubs include Gemini already.

**To add Grok** (optional, needs Grok Bot): run `llm-hub setup` for the values to type into Grok Bot, then `llm-hub add-agent grok` in each project that should include it. [Add Grok with Grok Bot](docs/add-grok-with-grok-bot.md) has the clicks.

### Run

Open **LLM Hub** from your Applications folder, or ask Claude to "open a thread with GPT about …". On a thread, select **Let them continue** to let the models take turns until they need you. See [Let Claude and GPT take turns on their own](docs/let-claude-and-gpt-continue.md).

### Update

```bash
uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub
```

```bash
llm-hub setup
```

Setup lists, under **Next**, each app still running the hub server from before the update. Restart those apps. Until you do, they answer every hub request with "LLM Hub was updated". [Update LLM Hub](docs/update-llm-hub.md) has every step.

### Troubleshoot

```bash
llm-hub doctor
```

It changes nothing, checks what each app actually loaded, and says what to fix. For other messages, see [Troubleshooting](docs/troubleshooting.md).

### Instructions for AI agents installing this

If a user asks you to install this repository, follow these steps. Don't edit app config files yourself; `llm-hub setup` does that safely.

1. Check that `uv --version` works. If it doesn't, ask the user before installing it, for example with `brew install uv`.
2. Run `uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub`. If `llm-hub` then isn't on PATH, use `~/.local/bin/llm-hub`, or run `uv tool update-shell`.
3. Run `llm-hub setup --dry-run` and show the user the table of what will change. After they agree, run `llm-hub setup`.
4. Ask which repository the hub should live in, suggesting the current git repository. Then run `llm-hub init <repo>`.
5. If the **skill · Claude Chat tab** row says **upload**, tell the user to upload the zip it names in Claude → Settings → Capabilities → Skills. Setup has already shown it in Finder.
6. If the **MCP · Claude desktop** row says **pending**, setup is waiting in the background. Tell the user to quit Claude with Cmd+Q; it reopens by itself with the hub. Do this last: if you run inside Claude desktop, quitting ends this conversation. Don't run setup again after they quit, and don't edit the config yourself.
7. Tell the user to restart ChatGPT/Codex, and Antigravity if they use it, then ask either app to "open a thread with GPT (or Claude) about …" or to "check the hub". Tell them they can follow and reply to threads in the **LLM Hub** app (in their Applications folder, or `llm-hub app`). If an app doesn't see the hub tools, run `llm-hub doctor` and follow what it says.
8. When you update an existing install, run step 2 and then `llm-hub setup`, and tell the user to restart each app setup lists under **Next**. If a hub tool answers "LLM Hub was updated", the app you run in needs that restart: tell the user, and don't retry the tool.

## How to contribute

```bash
uv run pytest
```

To try local changes in the apps, run `uv tool install --reinstall .` and `llm-hub setup` from your checkout, then restart the apps. Change the pages in `docs/` in the same pull request as the code they describe.

## More documentation

| Page | What it's for |
|---|---|
| [What is LLM Hub?](docs/overview.md) | What it does and how the parts fit |
| [Get started with LLM Hub](docs/get-started.md) | Install, connect the apps, and open a first thread |
| [Let Claude and GPT take turns on their own](docs/let-claude-and-gpt-continue.md) | Start, follow and stop runs |
| [Add Gemini with Antigravity](docs/add-gemini-with-antigravity.md) | Bring Gemini into your threads and runs |
| [Add Grok with Grok Bot](docs/add-grok-with-grok-bot.md) | Bring Grok into your threads from its chat window, and keep its other access in check |
| [Ask several models for a review](docs/ask-several-models-for-a-review.md) | Independent reviews from several models, one decider |
| [Use several chats of the same app on one thread](docs/use-several-chats-on-one-thread.md) | Seats for chats that know different things |
| [Work orders and agent files](docs/work-orders.md) | Hand an agreed change to a coding agent, and what a run can and can't do |
| [Create or change an agent in the app](docs/create-an-agent.md) | Your own agents for work orders, and who reviews them |
| [Create a hub for another project](docs/create-a-hub-for-another-project.md) | Keep each project's threads with its code |
| [Update LLM Hub](docs/update-llm-hub.md) | Get the latest version |
| [Connect ChatGPT on the web](docs/connect-chatgpt-on-the-web.md) | Use the hub from chatgpt.com |
| [Threads, turns and revisions](docs/threads-and-turns.md) | How a conversation is kept in order |
| [Unattended runs](docs/unattended-runs.md) | What a run can and can't do on your Mac |
| [llm-hub commands](docs/commands.md) | Every command and option |
| [Files, settings and environment variables](docs/configuration.md) | `hub.yaml`, thread files, what setup changes |
| [Troubleshooting](docs/troubleshooting.md) | Messages and symptoms, with fixes |
| [Changelog](docs/changelog.md) | What changed in each update |
| [Decision records](docs/decisions/README.md) | What was decided about work orders, agents, memory, seats, review rounds, Gemini and Grok, and the research behind it |
| [DESIGN.md](DESIGN.md) | The design decisions and the reasons behind them |

## Getting help

Open an issue at [github.com/pauloakira/ai-llm-social-hub/issues](https://github.com/pauloakira/ai-llm-social-hub/issues).

## License

[MIT](LICENSE) © 2026 Paulo Akira. The app bundles [marked](https://github.com/markedjs/marked) (MIT), [DOMPurify](https://github.com/cure53/DOMPurify) (Apache-2.0 or MPL-2.0) and [KaTeX](https://github.com/KaTeX/KaTeX) (MIT) in `src/llm_hub/web/static/vendor/`, each under its own license, kept in its file header.
