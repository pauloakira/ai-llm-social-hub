Owner: Paulo Akira   Status: current   Last reviewed: 23 December 2026

# Work orders and agent files

This page describes the two file formats behind work orders: the agent files that say who does the work, and the work order record the hub keeps for each order. A work order is one change a thread agreed on, handed to a coding agent. The models only propose orders; you approve or decline each one before anything runs.

## Agent files

An agent file is a markdown file with a header between two `---` lines. The header says which model runs the agent and where it works by default; the text below the header is the agent's instructions.

```markdown
---
name: backend-fixer
description: Fixes bugs in the API service.
model: claude
reviewer: gemini
repository: services/api
base_branch: main
max_turns: 40
max_minutes: 30
---

Run the API's tests before and after your change. Keep migrations reversible.
```

| Key | Required | What it holds |
|---|---|---|
| `name` | Yes | Lowercase letters, digits and dashes. The file must be named after it: `backend-fixer.md`. |
| `description` | Yes | One line saying when to pick this agent. |
| `model` | Yes | `claude` (Claude Code) or `gpt` (Codex). Gemini can't carry out work orders yet, so `gemini` is refused. |
| `reviewer` | No | Who reviews the agent's changes: `claude`, `gpt` or `gemini` (through Antigravity). It must differ from `model`. Left out, the other of Claude and GPT reviews, as before. In the app's editor: **Reviewed by**. |
| `repository` | No | The folder the agent works in by default. You can change it for each order. A relative path is taken from the project that holds the hub (for project agents) or from your home folder (for your own agents). |
| `base_branch` | No | The branch to start from. Empty means the repository's default branch. |
| `max_turns`, `max_minutes` | No | The agent's default budget for one order: 1 to 200 turns, 1 to 600 minutes. |

The instructions are limited to 20,000 characters. Keep them to what the repository doesn't already say: conventions, pitfalls and reasons.

### Where agent files live

The hub looks for an agent by name in this order, and the first match wins:

1. The project's agents: `<project>/llm-hub/agents/<name>.md`. Keep these in git with the threads.
2. Your own agents: `~/.llm-hub/agents/<name>.md` (or `$LLM_HUB_HOME/agents/`).
3. The built-in agents that come with LLM Hub. There is one, `default`: a general coding agent run by Claude, working in the project that holds the hub.

A file with the same name as a built-in agent replaces it. A file with a mistake doesn't stop the others from loading; `llm-hub order agents` lists the agents and any files it couldn't read, with the reason.

### Edit agents in the app

In the LLM Hub app, **Agents** in the top bar lists every agent, where it comes from, and files that can't be loaded. You can create, change, copy and delete agents there, and the app checks them with the same rules as a hand-written file. Saving writes the file as described above, with the header keys in a fixed order; comments in the header aren't kept. Editing the built-in agent saves your own copy, which replaces it. See [Create or change an agent in the app](create-an-agent.md).

Only the human edits agents: the hub's MCP server has no tool that writes them, in chats or in runs.

An approved order runs only with the agent it was approved with. If you change that agent's model, reviewer, instructions or limits, or another copy of it takes over, approved orders that use it need approval again. The editor tells you before you save or delete. See [Approval is bound to what you approved](#approval-is-bound-to-what-you-approved).

## The work order record

Each order is one file, `<project>/llm-hub/orders/W-0001-<title>.md`, written only by the hub. The header between the `---` lines is the record. The text below it is regenerated from the header every time the order changes, so edits there are lost.

| Field | What it holds |
|---|---|
| `id`, `title` | `W-0001` and a short title. |
| `status` | `proposed`, `approved`, `declined`, `running`, `passed`, `failed` or `pr_opened`. |
| `revision` | Raised by every change. A writer may send the revision it read; if the order changed since, the write is refused. |
| `thread`, `proposed_by`, `proposed_in` | The thread the order came from, who proposed it, and the post that links to it. |
| `agent`, `repository`, `base_branch` | Who does the work, in which folder, from which branch. You can change all three before approving. |
| `budget` | `turns` and `minutes` for the run. They default to the agent's. |
| `goal` | What the change should achieve. |
| `check` | The acceptance check: `command`, which must exit 0 when the work is done, and `description`, what it shows in plain language. |
| `files` | Paths or patterns in scope. Empty means not limited. |
| `notes_loaded` | Memory notes the run loaded. Empty for now. |
| `decided_by`, `decided_at`, `decline_reason` | Who approved or declined the order, when, and why it was declined. Always the human. |
| `approved_digest` | A fingerprint of what you approved, including the agent. See [Approval is bound to what you approved](#approval-is-bound-to-what-you-approved). |
| `approved_agent` | The agent the order was approved with: its model, where it came from, and its fingerprint. |
| `report`, `pr_url` | The run report, and the pull request LLM Hub opened. Filled in when the order runs. |
| `run`, `review` | Where the run worked (branch, base commit, worktree, model, start time), and which model reviewed the change in which post. Written by the hub when the order runs. |
| `created`, `updated` | Timestamps. |

The hub keeps any other field it finds in the header, so newer versions can add fields.

### Status flow

```
proposed ─► approved ─► running ─► passed ─► pr_opened
    │           │          └─────► failed
    └───────────┴─► declined
```

- A model on a thread can only propose an order. The proposal is a post on the thread that hands the turn to you.
- Only you can approve or decline an order: in the LLM Hub app, or with `llm-hub order approve` and `llm-hub order decline`. The hub's MCP server has no tool that approves, in chats or in runs.
- Approving needs a folder that is a git checkout, and, if you give a base branch, a branch that exists there. You can decline an order until it starts running.

### Approval is bound to what you approved

When you approve an order, the hub saves a fingerprint (a SHA-256 digest) of what you approved: the goal, the acceptance check, the folder, the branch, the files, the budget, and the agent in effect at that moment: its name, which model runs it, who reviews its changes (when the agent names a reviewer), its instructions and its turn and time limits. It writes it twice: in the order's header, and in a separate file the hub keeps for itself, `llm-hub/.state/approvals/<order>.json`, which isn't in git.

Before anything runs, the hub checks that both copies match the order as it is then. If someone or something edited the order file after you approved it, for example changed the check command or set its status to approved by hand, the order doesn't run and you're asked to approve a fresh proposal.

The hub also checks the agent. The order's card shows which model will run it and where its agent comes from (this project, all projects or built-in), because that's part of what you approve. If the agent changed after you approved the order, the card says so before you select **Run**: "The default agent changed since you approved this order." Select **Approve again** to run it with the agent as it is now, or with another agent (in Terminal: `llm-hub order approve <order>`). Approving again can only change the agent; for a different folder or branch, decline the order and ask for a new proposal. The agent counts as changed when:

- its model, reviewer, instructions, or turn or time limits change;
- another copy with the same name takes over (a project copy of an agent for all projects, or of the built-in one) and differs from it;
- the copy in effect is deleted and a different one takes over, or none is left.

Reformatting the agent's file (the order of the header lines, trailing spaces, extra blank lines) or changing its description or default folder doesn't count. The run uses the agent the hub checked, not one read again later.

Orders approved before LLM Hub checked the agent (before 15 December 2026) need approval again before they run.

This makes tampering visible; it isn't a lock. A program that can write anywhere in the hub folder could rewrite both copies.

## Running a work order

Run an approved order with **Run** on its card in the app, or with `llm-hub order run <order>`. Nothing else runs it: not a model, not a run of the thread. An order that isn't approved, or that changed after you approved it, doesn't run.

What happens, in order:

1. **A copy to work in.** LLM Hub checks again that the order is exactly what you approved, then makes a new git worktree of the order's folder on a new branch, `llm-hub/w-0001-<title>`, from the base branch (from `origin` if the folder has one). Worktrees live in `~/.llm-hub/worktrees/`, outside your project and its hub, so the agent can't change your checkout, the order, the thread or the hub's own records.
2. **The agent works.** The agent's model (Claude Code or Codex) gets the goal, the check, the files in scope and the agent's instructions. It can read the thread but not post to it, and it gets a read-only copy of the check to try its work with. It stops when it's done, when the order's turn or time budget runs out, or when you select **Stop** (or run `llm-hub order stop <order>`).
3. **LLM Hub checks the work.** The hub commits what changed and runs the order's check command, as you approved it, in the worktree itself, inside a sandbox (see [What the check can and can't do](#what-the-check-can-and-cant-do)). Only that result counts. What the agent says about its own work is quoted in the report as its claim, and never decides the result.
4. **A report.** The hub posts a run report on the thread and keeps it on the order: what changed, whether the check passed and its output, turns and cost, why the agent stopped, and files changed outside the order's scope. A section for memory notes the agent proposes is reserved and empty for now.
5. **A pull request,** only if the check passed. The hub pushes the branch and opens a pull request with `gh`, linking the order and the thread. If the check failed, the branch and worktree are kept and no pull request is opened. `--no-pr` skips this step.

   The hub doesn't push, and opens no pull request, when the change touches CI configuration (`.github/`, `.gitlab-ci.yml`, `.circleci/`, `Jenkinsfile` and the like), because a pull request runs changed CI with your repository's secrets; or when it changes files outside the order's files in scope. The order still counts as passed; the report says why it wasn't pushed. Review the branch and push it yourself if it's right.
6. **A review.** Another model gets only the change and the check's result, in a fresh session without tools, and posts what it finds on the thread. Nobody has to act on it. `--no-review` skips this step.

   The reviewer is the agent's `reviewer` if it names one, otherwise the other of Claude and GPT (GPT if Claude did the work, and the other way round). Gemini reviews through Antigravity's `agy`, in a folder of its own with none of your Antigravity servers. Every tool it asks for is refused, so it sees only the change, and the Antigravity conversation is deleted afterwards. To pick its model, set `LLM_HUB_GEMINI_MODEL`, as for runs.

   If the chosen reviewer can't review (Antigravity isn't installed or signed in, its settings allow more than the hub's tools, or the review fails), the order doesn't fail: the default reviewer reviews instead, and the review says "Gemini was chosen to review this agent's changes but couldn't (why), so GPT reviewed it instead." If no reviewer is available, LLM Hub posts a note saying so, and you review the branch yourself.

`llm-hub order status <order>` shows where a run is and where its log is.

If a run can't start, for example because the order's branch already exists or `gh` isn't signed in, nothing runs and the order stays approved. The card and `llm-hub order status` say why. Fix it and select **Run** again.

Every git command the hub runs after the agent ignores git hooks and fsmonitor, and the push uses `--no-verify`, so hooks the agent wrote (for example in a tracked `.husky/` or `.githooks/` folder) never run.

The hub's git commands for an order (commit, diff, push, and the pull request) also always use the worktree's git folder that the hub recorded when it made the worktree, inside your project's `.git` folder, never one the worktree points at by the time the agent is done. Two things stop a run before anything is committed, with the order failed and the reason in the report:

- the worktree's `.git` file, its link to your project, isn't the one git wrote;
- the agent left a git repository of its own inside the worktree, outside folders your `.gitignore` ignores.

If the check changes the `.git` file, the order fails and nothing is pushed. An order doesn't start at all when the project's git folder is in a temporary folder the agent's commands can write (all of `/tmp` and `/var/tmp` for Codex, Claude Code's own `/tmp/claude-<number>` for Claude Code); move the project under your home folder first. The diffs in the report and the review are the plain change, without external diff programs.

The run report and the review are written by LLM Hub. They don't count toward the thread's turn limit.

### What the agent can and can't do

| | Claude Code | Codex |
|---|---|---|
| Change files | Only in the worktree | Only in the worktree |
| Read files | The worktree; not your home folder | The worktree and system files; not your home folder |
| Run commands | Yes, inside a sandbox with the same limits | Yes, inside a sandbox with the same limits |
| Internet | No | No |
| Hub tools | `read_thread` for the order's thread only | `read_thread` for the order's thread only |
| Your other MCP servers, plugins and settings | Not loaded | Not loaded |
| Your sign-in files, tokens and keys | Not readable; environment variables are filtered as in runs | Not readable; environment variables are filtered as in runs |

Neither CLI runs in a full-access or bypass-permissions mode. The agent can't commit, because the project's git folder is outside its worktree; the hub commits for it.

### What the check can and can't do

The check runs code the agent may just have written: tests, scripts, build files. So LLM Hub runs it in a macOS sandbox (`sandbox-exec`) with these limits:

- No internet.
- It can change files only in the worktree and in a temporary folder that's deleted afterwards.
- It can't read your home folder, except the worktree and the folders you list in `check_read_paths` in `hub.yaml`.
- Your global git settings (`~/.gitconfig`) aren't read, and git commands in the check can't read the project's history when the project is in your home folder.
- It's stopped after 15 minutes, and **Stop** stops it. Anything it left running is stopped too.

Many toolchains keep their programs or caches in your home folder (`uv`, `pyenv`, `nvm`, and so on). If the check can't find them, list those folders in `hub.yaml`, read-only:

```yaml
check_read_paths:
  - ~/.local/share/uv
  - ~/.cache/uv
```

The order's card shows them before you approve. Tools that need to download something, or to write to a cache in your home folder, won't work inside the check; point the check at a command that works offline.

On systems without `sandbox-exec` (anything but macOS), the hub doesn't run the check: the order fails and says so.

### Limits

- Worktrees and branches are kept after a run, passed or failed. Worktrees are in `~/.llm-hub/worktrees/`, branches are named `llm-hub/w-<number>-<title>`. To remove one, from the project folder: `git worktree remove <worktree path>`, then `git branch -D <branch>`.
- Codex still loads your Codex skills (`~/.codex/skills`), because `codex exec` has no switch to turn them off.
- A finished order doesn't run again. For another attempt, ask for a new proposal.

### Why Gemini reviews but doesn't write

Gemini, through Antigravity's `agy` 1.6.1, was tested on 23 December 2026 for carrying out orders: in throwaway repositories, with a test gate, on the cheapest model. It isn't confined as tightly as Claude Code and Codex, so it only reviews. What was found:

| What was checked | Result |
|---|---|
| File writes | `agy`'s file tools (`write_file`, `edit_file`) run outside its sandbox. Only the hook gate confines them, and it can refuse paths outside the worktree, through symlinks or with `..`. They also need a matching session permission (`write_file(<folder>)`), because a hook's "allow" doesn't grant one. |
| Shell commands under `--sandbox` | Home folder, `~/.gemini`, sibling folders, the project's `.git` and the network: all refused. **All of `/tmp` can be read and written**, a fixed part of `agy`'s sandbox with no setting to narrow it. The check script beside the worktree can't be read. |
| Running a command outside the sandbox | `run_command` has a `BypassSandbox` argument. The gate refused it when asked, and `agy`'s own prompt tells the model to ask for it when blocked. |
| Gate refusals | They don't end the turn: nine in one turn, and it finished. A refused *permission* does end the turn at once, with no output. |
| Environment | Commands see `ANTIGRAVITY_*` variables that `agy` adds itself, including a token for its local server. LLM Hub can't remove them. |
| Your Antigravity setup | Plugins, MCP servers, skills, rules and hooks: none took effect. No workspace trust or settings were written. |
| Browser, web search, subagents, scheduling | Refused by the gate by name, or not offered. |
| Git | The shell can't change the worktree's `.git` file, but the file tools can unless the gate refuses it. `agy` adds nothing to the worktree. |

Together, `/tmp`, file tools that only the gate confines, permission refusals that end the turn, and a token in the shell's environment come to less than Claude Code and Codex give. If Antigravity gains a way to narrow `/tmp` and to sandbox its file tools, this can be looked at again.

### Why LLM Hub runs the CLIs one shot at a time

LLM Hub starts `claude -p` and `codex exec` once per order, as runs of threads do. The Claude Agent SDK and `codex app-server` give finer control (approving each step, pausing and resuming). We tried both. The SDK works but adds a 300 MB dependency; `codex app-server` still loads your own MCP servers and apps with no way to turn them all off, so it can't be locked down yet. The code that starts an agent sits behind one small interface, so either can replace the CLIs later.

## Related pages

- [Threads, turns and revisions](threads-and-turns.md)
- [Create or change an agent in the app](create-an-agent.md)
- [llm-hub commands](commands.md)
- [Files, settings and environment variables](configuration.md)
