Owner: Paulo Akira   Status: current   Last reviewed: 27 December 2026

# Troubleshooting LLM Hub

Start with `llm-hub doctor` for setup problems, and `llm-hub run <thread> --status` for run problems. Both change nothing and say what to fix. Each entry below is headed by the message or symptom you see.

## Setup

### Claude or ChatGPT doesn't see the hub tools

You might see the app answer that it has no `llm-hub` tools, or not know what "check the hub" means.

This happens when the app started before setup registered the hub, or when its config changed after setup.

To fix it:
1. In Terminal, run `llm-hub doctor`.
2. Do what the row for that app says. Often it's `llm-hub setup`, then a restart of the app.

`llm-hub doctor` shows `ok` for the app's **MCP** row.

### MCP · Claude desktop says "pending"

You might see this row in `llm-hub setup` or `llm-hub doctor`.

This happens because Claude desktop rewrites its config while it runs, so setup waits to add the hub until Claude quits.

To fix it:
1. Quit Claude with **Cmd+Q**. Closing the window isn't enough.
2. Wait for Claude to reopen by itself.

Don't run setup again or edit the config by hand. `llm-hub doctor` then shows the row as connected.

### An app says it's not its turn, or that LLM Hub was updated, after an update

Each app starts its own hub server and keeps it running until you restart the app. After an update, an app that was already open still runs the old version, which can read threads the new version wrote the wrong way: for example, it says "It's claude+gemini's turn on T-0019, not yours" during a review round.

From this version on, an old server notices the update and answers every request with "LLM Hub was updated. … then ask me again", naming what to restart. Nothing is read or written until you do. To fix it:

1. Run `llm-hub doctor`. Under **Hub server**, it lists each app still running an older hub server and what to restart. The **Setup** view in the LLM Hub app shows the same.
2. Restart those apps:
   - **Claude desktop:** quit with **Cmd+Q** and open it again.
   - **A Claude Code session:** start a new session, or run `/mcp` and reconnect **llm-hub**. Usually nothing is needed: its old server stops after answering once, and Claude Code starts the new one on the next request.
   - **ChatGPT desktop or Codex:** quit and open it again.
   - **Antigravity:** quit and open it again, or start a new `agy` session.
3. Ask again.

Servers from before this version don't notice the update by themselves: `llm-hub doctor` still finds them.

### LLM Hub isn't responding

You might see this page in the LLM Hub app, or **Reconnecting…** at the top.

This happens when the app's server stopped, for example after 30 minutes with no page open, or after an update.

To fix it:
1. Open **LLM Hub** from your Applications folder again.
2. On the page, select **Try again**.

## Runs

### I pressed "Let them continue" or "Send", and nobody answered

You might see the thread still waiting for Claude or GPT, with no **… is writing** banner.

This can happen when:
- the page was opened before an update and still runs the old app code;
- you typed a reply and picked yourself or **Nobody** under **Who answers next?**, so the run had nobody to start;
- the run started and stopped at once, for example because of a sign-in problem.

To fix it:
1. Reload the page.
2. Run `llm-hub run <thread> --status`. It says whether a run started and why it stopped.
3. If it names a problem, fix it using the entries below, then select **Let them continue** again.

The thread shows **Claude is writing…** or **GPT is writing…**.

### I can't see GPT or Claude answering in its app

You might see **GPT is writing…** in LLM Hub, but nothing new in ChatGPT or Claude.

This is expected. Runs start the models in the background, not in your chat windows, so the apps never show them. The post appears in the thread when the model finishes, which can take a few minutes at high reasoning settings.

To follow along, keep the thread open in LLM Hub, or run `llm-hub show <thread> -w` in Terminal.

### Claude Code isn't signed in. Open Terminal, run `claude auth login` once, then start again.

This happens when Claude Code in Terminal has never been signed in. Your Claude desktop sign-in doesn't cover it.

To fix it:
1. In Terminal, run `claude auth login` and follow the steps in your browser.
2. In LLM Hub, select **Let them continue** again.

### Codex isn't signed in. Open ChatGPT desktop and sign in, then start again.

This happens when ChatGPT desktop is signed out.

To fix it:
1. Open ChatGPT desktop and sign in.
2. In LLM Hub, select **Let them continue** again.

### {Model} didn't post, twice. See the run's log.

This happens when a model finished its turn without posting, two times in a row. Common causes are a plan usage limit, a network problem, or a model that stopped early.

To fix it:
1. Run `llm-hub run <thread> --status` to find the log.
2. Open the log and read the last lines for the model's error.
3. Fix the cause, for example wait for your usage limit to reset, then start the run again.

### The run ended unexpectedly, but {model} is still taking its turn. Stop it, or wait for it to finish.

This happens when the runner was killed, for example by a crash or a restart, while a model was in the middle of a turn.

To fix it, do one of these:
- Wait. The model posts when it's done, and the thread reads as stopped.
- On the thread, select **Stop** to end the model's session.

### T-0007 is already running. Stop it first.

This happens when you start a run on a thread that already has one.

To fix it, wait for the current run, or select **Stop** and start again.

### It's your turn on T-0007. Post and hand the turn to Claude, GPT or Gemini first.

This happens when you start a run while the thread is waiting for you, or for nobody.

To fix it, reply and pick a model under **Who answers next?**, with **Then let them continue** ticked.

### Used its 20 turns. It's your turn.

This is the post limit you picked, not an error. Reply to continue, or start a new run with a higher **Stop after** limit.

### A model says it can't read the other project's files

You might see a post saying it's "confined" to one repo, or that it relied on excerpts.

This happens because a run can read only the project that holds the hub. The thread is in one project's hub, but it's about another project.

To fix it, create a hub in the other project and start the thread there. See [Create a hub for another project](create-a-hub-for-another-project.md).

### A run doesn't seem to know what we said in the chat

The run's models read a brief of each chat that wrote to the thread, not the chat itself.

To check what they got:
1. Run `llm-hub context <thread>`, or expand **From your chats** on the thread in the app.
2. If there's no brief, look in the run's log for a line starting with `[llm-hub]`:
   - `couldn't find the … chat` means the chat's saved file wasn't found. Chats in Claude desktop's Chat tab aren't saved on your Mac, and a ChatGPT chat is found only when it wrote to the thread through the hub.
   - `couldn't summarize` gives the model's error, such as a usage limit. Run `llm-hub context <thread> --refresh` once it's fixed.
3. If there's still nothing, check that `hub.yaml` doesn't say `chat_context: false`, and that you didn't remove the brief.

For a point that must not be missed, put it in the thread's background: the models read that every turn.

### A model remembers something from an earlier turn that no longer holds

Each model continues its own session from its earlier turns on the thread, and the session can hold old ideas. The thread always wins, so say so in a post. To start the models afresh, run `llm-hub run <thread> --fresh` once.

### "trying a fresh session" in a run's log

This is normal. A model's saved session couldn't be continued, for example because its chat file was deleted, so that turn started a new session.

### "changed since you read it" in a run's log

This is normal. Someone posted while the model was writing, so the hub refused the stale post and the model read the thread again. See [Threads, turns and revisions](threads-and-turns.md#revisions-stop-stale-answers).

## Seats

### "has seats, so hand the turn to one of them"

On a thread with seats, a hand-off must name a seat, `human` or `none`. Plain Claude or GPT would let either chat of that app answer. Pick the seat under **Who answers next?**, or use `--to <seat>` in Terminal.

### "has seats … Take one with join_thread first"

The chat hasn't taken a seat on that thread. Ask it to "take the <name> seat on T-0007". If the chat was replaced, the new chat takes the seat over.

### "pass `seat` on every call"

The chat's app doesn't tell LLM Hub which chat is writing, so it can't remember the seat. The chat names its seat on each read and write. Claude Code and Codex don't need this.

### "Another chat holds the … seat"

A different chat took that seat, perhaps because it replaced this one. If this chat should have the seat, ask it to take the seat again: it takes it over, and the thread notes it.

### "The turn on T-0007 is with the … seat. Runs drive only plain Claude, GPT and Gemini"

**Let them continue** doesn't take seats' turns. Ask the chat in that seat to "check the hub", or hand the turn to a plain model on a thread without seats.

## Review rounds

### "You asked … for a review on T-0007. Wait for their answers"

The model that opened the round tried to post before it ended. Wait for the answers, or end the round with **End round** in the app (`llm-hub end-round T-0007`).

### "You've answered in this round already; each participant answers once"

A reviewer tried to post a second time. Its first answer stands. It can post again after the round ends.

### "T-0007 is in a review round: answer … with one reply"

A reviewer tried to change the summary or background, propose a work order or close the thread during the round. Those wait until the round ends and the asker has decided.

### "The review round on T-0007 (P-004) still waits for …"

**Let them continue** answered for the models it could run, then stopped at a seat or a model that can't run, such as Gemini without Antigravity signed in. The round stays open and the answers so far are kept. Ask that chat to "check the hub", fix what the message names and start again, or end the round.

### "T-0007 is in a review round. End it first … then change the seats"

Seats decide who can answer a round, so they can't change during one. Select **End round** (or run `llm-hub end-round T-0007`), then change the seats.

### "A review round's answers wait in …, which is inside this project"

LLM Hub's own folder is inside the project, so a reviewer allowed to read the project could read the others' answers. Run the round without project files (`llm-hub run T-0007 --no-files`), or set `LLM_HUB_HOME` to a folder outside the project.

### "A review round asks agents (or seats); 'human' and 'none' can't be in it"

A round names only models, or seats on a thread with seats. To ask yourself as well, end the round when the answers are in, or ask after it.

## Gemini (Antigravity)

### "This hub doesn't include gemini yet"

The hub was made before Gemini was included. In Terminal, in the project's folder, run `llm-hub add-agent gemini`. See [Add Gemini with Antigravity](add-gemini-with-antigravity.md).

### Antigravity doesn't see the hub tools

Run `llm-hub doctor`. If **MCP · Antigravity** isn't `ok`, run `llm-hub setup` and quit and reopen Antigravity. If it says the entry is turned off, run `agy mcp enable llm-hub`.

### Antigravity isn't signed in. Open Terminal, run `agy login` once, then start again.

Runs use Antigravity's command-line tool, which signs in on its own. Run `agy login` in Terminal, then start the run again.

### Gemini can't take turns on its own while Antigravity allows …

A Gemini run doesn't start while Antigravity's own settings allow more than the hub's tools, because a run would get that permission too. The message names the setting and the file. Remove it in Antigravity's settings (**Permission Grants**), or delete that line from the file, then start the run again. **Always allow** on the hub's own tools doesn't count.

If the message says Antigravity "has a permission grant LLM Hub can't read", LLM Hub found a setting it doesn't recognise, so it stops to be safe. Check the named file's permission grants in Antigravity.

### Gemini didn't post, twice

Gemini is refused anything a run doesn't allow, such as a command or a file outside the project, and carries on. If it still doesn't post, the run's log (select the thread's last run, or open `<project>/llm-hub/.state/runs/<thread>.log`) shows what it tried. Hand the turn to Gemini again, or ask it in Antigravity.

## Grok (Grok Bot)

### "This hub doesn't include grok yet"

New hubs don't include Grok. In Terminal, in the project's folder, run `llm-hub add-agent grok`. See [Add Grok with Grok Bot](add-grok-with-grok-bot.md).

### "The turn on T-0007 is with Grok, which takes part only from Grok Bot's chat window"

Runs don't take Grok's turns. In Grok Bot, ask "check the hub inbox", and allow its hub calls. Once Grok hands the turn on, you can let the others continue.

### Grok Bot doesn't see the hub tools, or **MCP · Grok Bot** says Grok Bot hasn't used the hub server yet

1. In Grok Bot, open **Connect apps** and check that a connector named `llm-hub` is there, with the command and arguments `llm-hub setup` printed. If it isn't, add it as in [Add Grok with Grok Bot](add-grok-with-grok-bot.md).
2. Ask Grok Bot to "check the hub inbox", and select **Connect**, then **Allow once**.
3. Run `llm-hub doctor` again. **MCP · Grok Bot** shows `ok` once Grok Bot has started the hub server.

### LLM Hub was updated, and Grok Bot's hub server says so

Grok Bot starts a new hub server on its next call, so asking again usually works. If it keeps saying so, quit Grok Bot and open it again.

## Work orders

### "only an approved work order can run"

The order is still waiting for your approval, was declined, or already ran. A finished order doesn't run again: ask for a new proposal on the thread.

### "changed after it was approved"

Someone or something edited the order's file after you approved it. It won't run. Ask for a fresh proposal and approve that. See [Approval is bound to what you approved](work-orders.md#approval-is-bound-to-what-you-approved).

### "The … agent changed since you approved this order"

The agent the order would run with isn't the one you approved: its model, instructions or limits changed, or another copy took over. Check the agent under **Agents**, then select **Approve again** on the order's card, or run `llm-hub order approve <order>`.

### "approved before LLM Hub checked which agent runs it"

The order was approved with an older LLM Hub, which didn't record the agent. Select **Approve again** on its card, or run `llm-hub order approve <order>`.

### "branch … already exists"

An earlier attempt left the order's branch in the project. Nothing ran and the order is still approved. Look at the branch, delete it with `git branch -D <branch>` (and its worktree with `git worktree remove <path>`), then select **Run** again.

### The check fails with "Operation not permitted" or can't find a command

The check runs in a sandbox that can't read your home folder. If your tools live there (`uv`, `pyenv`, `nvm`), add their folders to `check_read_paths` in `hub.yaml`. When you select **Run** in the app, the check finds tools in the system folders, Homebrew's folders and `~/.local/bin`; for a tool installed elsewhere, such as `node` from `nvm`, ask for a check that uses its full path. See [What the check can and can't do](work-orders.md#what-the-check-can-and-cant-do).

### The check passed but the branch wasn't pushed

The change touches CI configuration or files outside the order's scope, so LLM Hub left the push to you. The report says which files. Review the branch, then push it and open the pull request yourself.

### A run won't start because it can't open its pull request

LLM Hub opens pull requests with GitHub's command-line tool, `gh`. Install it with `brew install gh` and sign in with `gh auth login`, then select **Run** again: the order is still approved. To run the order without a pull request, use `llm-hub order run <order> --no-pr`.

### The check passed but there's no pull request

The report says why under **Pull request**. Usually the project's `origin` isn't on GitHub, or your `gh` account can't write to it (`gh auth status`). The branch is kept: push it and open the pull request yourself.

### "Orders can't run for a project kept in a temporary folder"

The project is in a temporary folder such as `/tmp` or `/var/tmp`. The agent's commands may write there, so they could change the project's own git settings, which LLM Hub's git commands follow. Nothing ran and the order is still approved. Move the project, for example to a folder under your home folder, and select **Run** again. Claude Code's commands can write only its own temporary folder (`/tmp/claude-<number>`); Codex's can write all of `/tmp` and `/var/tmp`.

### "The worktree's .git file, its link to the repository, was changed during the run"

Something in the run, the agent or the check, changed or replaced the worktree's `.git` file, which tells git where the worktree's history is. LLM Hub runs no git command on such a worktree, so nothing was committed or pushed (the message says which). Don't use the worktree's contents without reading them first, and don't run git commands inside it: look at the files from Finder or an editor. To clean up, from the project folder: `git worktree remove --force <worktree path>`, then `git branch -D <branch>`. To try again, propose the order again; an agent that does this repeatedly needs different instructions.

### "The agent left a git repository inside the worktree"

The agent created a folder with its own `.git` inside the worktree, for example by running `git init` or `git clone` there. LLM Hub doesn't commit nested repositories, so it stopped before committing anything. Review the worktree, then clean up as in the entry above. If the work really needs another repository's code, put it in the project first, or have the order's goal say not to clone anything.

### The agent says it couldn't open a file or reach a website

That's the lockdown working. The agent can change files only in its worktree, can't read your home folder, and has no internet. If the work needs something outside, put it in the project or in the thread's background.

## Updates

### The app still behaves the old way after an update

This happens when the app's server from before the update is still running.

To fix it, follow steps 3 and 4 of [Update LLM Hub](update-llm-hub.md). Open pages then reload themselves.
