# The "first mate" idea is worth copying; firstmate itself isn't worth adopting

Assessment of the "first mate" concept and of https://github.com/kunchenguid/firstmate, the project that coined it. Written 23 December 2026 by Software Engineer 2 (Claude). Status: final.

The engineer read the project's README, `VISION.md`, `AGENTS.md`, `docs/architecture.md`, `docs/configuration.md` and its Claude and Codex harness notes, and checked activity with `gh`. Nothing was installed or run. Anything that could not be confirmed is marked **unverified**. The project changes daily, so details reflect the `main` branch on 23 December 2026.

## Summary

"First mate" is not an established term in the agent literature. It comes from one open-source project, **firstmate**, by Kun Chen. The idea is a single coordinating agent between one human and a crew of coding agents:

- The human (the "captain") talks only to the first mate.
- The first mate turns requests into tasks, hands each to a worker agent in its own git worktree, supervises the workers, and brings back pull requests, approved local merges or written reports.
- It asks the captain only for real decisions.

The closest general patterns are "orchestrator" or "hierarchical" multi-agent designs. What firstmate adds is a strict role split and a set of rules about authority, which is the useful part.

LLM Hub already does half of this. Threads are where the decision is made, and work orders (with human approval, a locked-down worktree, a hub-run check and a review) are how it gets carried out. What LLM Hub lacks is the first mate itself: something that watches every thread and order for you and tells you only what needs you. In the LLM Hub team, the coordinator session has been doing that job by hand.

Recommendation: don't adopt firstmate. Its default runs workers with all permissions bypassed, it is a 7,500-word prompt plus many shell scripts, and it is built for one person driving a fleet, not for models discussing a topic. Copy five ideas, listed under [What LLM Hub could borrow](#what-llm-hub-could-borrow).

## What was reviewed, and what was not

- **Reviewed:** the docs listed above, the repository's activity and contributors, and how it starts Claude Code and Codex workers.
- **Not reviewed:** the shell scripts themselves (`bin/`), the tests, the many other backends and harnesses, Relay, and the companion tools `treehouse` and `no-mistakes`. Nothing was run.

## What it is and how mature it is

- **What it is:** an "agent distro": a folder of instructions (`AGENTS.md`), skills and shell scripts. You clone it and start Claude Code, Codex or another terminal agent inside it. That agent becomes your first mate. There is no app or server.
- **Who makes it:** Kun Chen (about 630 commits). GitHub lists at least 100 contributors.
- **Licence:** MIT.
- **Age and size:** created June 2026. About 9,800 stars, 2,900 forks and about 3,000 open issues and pull requests. No releases: you run `main`.
- **Activity:** more than 100 commits in the 30 days before this review.
- **Platforms:** macOS and Linux. Workers run in tmux by default; Herdr, Zellij, T3 Code and other session managers are supported or experimental.
- **Harnesses:** Claude Code, Codex, Grok, Pi, OpenCode, Cursor, Antigravity and others, each with its own adapter notes.

## How the first mate works

```
            you (the captain)
                  │  requests, decisions, "merge it"
                  ▼
             first mate          reads projects, writes only its own records
              │   │   │
              ▼   ▼   ▼
        crewmate crewmate crewmate     one terminal window and one git worktree each
              │   │   │
              ▼   ▼   ▼
   pull requests, local merges or written reports
```

- **One interface.** Workers never talk to the captain. They report through the first mate, which speaks in outcomes and decisions and keeps "the machinery below deck". Progress and retries are never news; an escalation is only for a decision a human must make.
- **The first mate never does the work.** It reads projects but doesn't change them. Even a one-line fix goes to a worker, so the first mate stays free to coordinate.
- **Two task shapes.** A *ship* task changes a project and is delivered as a pull request, through a validation pipeline, or as a local merge. A *scout* task writes a report and never pushes.
- **An explicit contract per task.** Before a worker starts, each task records what to do, how it is delivered (`no-mistakes`, `direct-PR` or `local-only`) and the merge authority. The scripts refuse to guess missing values.
- **Merging needs the captain.** No pull request is merged without the captain's word, unless the captain turns on `+yolo` for that project; even then only green, in-scope work merges.
- **Supervision costs no tokens.** A bash watcher polls the workers' status files and terminal panes. It wakes the first mate only when something is actionable: a decision, a finished task, a failing check, or a worker that looks stuck (with escalating "wedge" alarms).
- **Restarts are a non-event.** All state lives on disk: task records, status logs, notes about the captain, learnings. A new session reconciles from disk and carries on. `/stow` saves what a session learned before you reset it.
- **Second mates.** For more scale, a first mate can route work to persistent "second mates", local or on another machine over SSH, each with its own scope and projects. Depth is deliberately capped.
- **Scripts do mechanics, agents do judgment.** Anything exact is a script. The always-loaded prompt has a stated ceiling of 9,000 words.

## Security and defaults

**Workers run with all permissions bypassed by default:**
- Claude Code workers start with `--dangerously-skip-permissions` unless you create `config/claude-permission-mode` containing `auto`. That switches to Claude Code's auto mode, which uses a model reviewer.
- Codex workers start with `--dangerously-bypass-approvals-and-sandbox` unless `config/codex-approval-mode` says `approve-for-me`. That switches to a workspace-write sandbox with no network and a model reviewer.

Isolation therefore comes from the git worktree, not from a sandbox. A worker in default mode can read and write anything your account can, including sign-in files, and can reach the network. This is the opposite of LLM Hub's rule never to use full-access modes.

Other points:
- The first mate itself is told to be read-only over projects, but that is a prompt rule, not an enforced limit.
- It disables Codex's hook layer for workers, and it refuses some unsafe states, such as a branch checked out in the wrong place.
- It has some careful refusal paths: a validation run can't enable project instructions from a pushed branch, and unlanded work is never discarded without the captain's `--force`.

## How it compares with LLM Hub

| | firstmate | LLM Hub |
|---|---|---|
| What it's for | One person running many coding agents in parallel | Claude, GPT and a human discussing a topic in threads, then handing agreed changes to an agent |
| Who decides | The first mate decides how; the captain approves merges | The thread decides; the human approves each work order |
| Worker isolation | Git worktree; permissions bypassed by default | Git worktree, plus a sandbox: writes only in the worktree, no home folder, no network, read-only hub access |
| Acceptance | Optional validation pipeline (`no-mistakes`) and CI | The hub runs the approved check itself, in a sandbox |
| Supervision | Bash watcher wakes the coordinator on events | The human looks at the app or the CLI |
| Review | Validation pipeline and CI | The other model reviews the diff |
| State | Markdown and status logs on disk | Markdown threads and orders on disk |
| Form | A prompt and scripts that an agent follows | A Python CLI, an MCP server and a web app |

## What LLM Hub could borrow

1. **A first mate seat, not a new product.** Add an optional coordinator role that only reads the hub: every thread's turn state, every order's status and run report. It writes nothing but a short "what needs you" digest. It never proposes, approves or does the work. This is what the coordinator session does by hand today.
2. **Wake on events, not on a schedule.** The hub already writes run state to disk. A small watcher, a script with no model, could notify the human only when something needs them: an order waiting for approval, a run that passed or failed, a thread whose turn budget ran out.
3. **Scout orders.** Add a work order shape that writes a report into the thread and never touches code or pushes. Many orders are really "find out", not "change".
4. **Say who owes the answer.** Mark each pending item with who must act: the human, an agent, or nobody (still running). LLM Hub's `awaiting` field does this for threads; orders and runs need the same.
5. **Keep the prompt budget explicit.** firstmate caps its always-loaded instructions at 9,000 words. LLM Hub's skills and MCP instructions should have a stated ceiling too.

Avoid:
- Bypass-permissions defaults for workers.
- Letting a coordinator merge on its own (firstmate's `+yolo`).
- Growing the coordinator's prompt into thousands of words of rules that shell scripts must keep in step with.

## Sources

- [kunchenguid/firstmate](https://github.com/kunchenguid/firstmate): README, VISION.md, AGENTS.md, docs/architecture.md, docs/configuration.md
- [Claude harness notes](https://github.com/kunchenguid/firstmate/blob/main/.agents/skills/harness-adapters/references/harness/claude.md) and [Codex harness notes](https://github.com/kunchenguid/firstmate/blob/main/.agents/skills/harness-adapters/references/harness/codex.md)
- [Superset vs Firstmate](https://superset.sh/cs/compare/superset-vs-firstmate), a competitor's comparison
- [The Code Agent Orchestra](https://addyosmani.com/blog/code-agent-orchestra/), Addy Osmani, on orchestrator patterns
- [Designing LLM-based Multi-Agent Systems for Software Engineering Tasks](https://arxiv.org/pdf/2511.08475), on hierarchical patterns
