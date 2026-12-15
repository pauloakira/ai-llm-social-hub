# t3code is worth copying ideas from, not adopting

Assessment of https://github.com/pingdotgg/t3code. Written 4 December 2026 by Software Engineer 2 (Claude), with a follow-up on its connection layer added 14 December 2026 by the lead session (Claude). Status: final.

The engineer read the code in a temporary clone and checked activity with `gh`. Nothing was installed or run: no tests, builds or security audits. Anything that could not be confirmed is marked **unverified**. File paths are relative to the t3code repository as it was on 4 December 2026, and that project changes daily.

## Summary

t3code ("T3 Code") is a large, very active, MIT-licensed app for controlling coding agents (Claude Code, Codex and about ten others) from desktop, web and phone. Its engineering is serious, but it changes very fast and is still before version 1.0.

It does a different job from LLM Hub. It is a control panel for agents working on code, not a place where models take turns discussing a topic. It is not worth adopting or building on. Five of its ideas are worth copying, and one of its defaults is worth avoiding: new threads give agents full access.

## What was reviewed, and what was not

- **Reviewed:** the source code and docs, repository activity, the security policy, and how it starts and controls agents.
- **Not reviewed:** whether tests and CI pass, dependency vulnerabilities, the running app, and the vendored `.repos/` folder.

## What it is and how mature it is

- **What it is:** a server on your machine that starts and controls the coding agents you are already signed in to. Desktop, web and phone apps show the same threads, so you can approve the next step from your phone. It does not resell model access.
- **Who makes it:** T3 Tools, Inc. Julius Marminge (about 6,200 contributions) and Theo Browne (about 1,200) lead it. GitHub lists 481 contributors.
- **Licence:** MIT for the code. The name and logos are trademarked, and forks must rebrand.
- **Age and size:** created February 2026. About 89,000 stars, 15,000 forks and 16,374 commits. About 1.4 million lines of TypeScript plus about 1 million lines of tests, across 31 packages.
- **Activity in the 30 days before the review:** about 7,000 commits and 7,100 merged pull requests, several nightly builds a day, latest stable release v0.1.13 (26 November 2026), with 1,594 open issues and 2,743 open pull requests.
- **Much of it is written by AI:** in that month 947 commits listed Claude Opus 5.5 as co-author, 155 listed Claude Fable 5.2 and 43 listed Grok.
- **Outside contributions:** the maintainers state that they want only bug fixes from outsiders, not features.
- **Users:** its agent guide claims 500,000 users (**unverified**).

## Architecture

- **Server (`apps/server`):** a Node WebSocket server built with the Effect library. It owns the agent processes, terminals, Git, checkpoints and a SQLite database. Changes are recorded as events first; side effects such as starting an agent run afterwards (`apps/server/src/orchestration-v2/Orchestrator.ts`, `EventSink.ts`, `EffectWorker.ts`).
- **Clients:** a React web app (`apps/web`, also hosted at app.t3.codes), an Electron desktop app (`apps/desktop`) that bundles the server, and a React Native phone app (`apps/mobile`). All share one connection layer (`packages/client-runtime`) and typed message formats (`packages/contracts`).
- **Agent adapters:** each agent's quirks sit behind an adapter (`packages/provider-*` and `apps/server/src/orchestration-v2/Adapters/`).
- **Remote access:** over the local network, Tailscale, or "T3 Connect", their relay on Cloudflare (`infra/relay`).

## How it drives coding agents

This table shows how t3code connects to each agent.

| Agent | Connection | What that gives |
|---|---|---|
| Claude | The Claude Agent SDK, not `claude -p` (`ClaudeAdapterV2.ts`). T3 appends its own instructions to the system prompt and adds its MCP server | Streaming events, approvals, resume |
| Codex | A long-running `codex app-server` process spoken to in JSON-RPC (`apps/server/src/provider/codexLaunchArgs.ts`, `packages/effect-codex-app-server`) | Calls to start, resume, fork, steer, interrupt and compact a session |
| Others | Mostly ACP, an open protocol for agents (`packages/effect-acp`) | One adapter for many agents |

- **Sessions:** each thread is tied to the agent's own session and resumed natively. If a resume fails, it starts a fresh session and records why, for example `resume_failed`, `handoff_budget_exhausted` or `rejected_native_history`. It refuses to start fresh when the outcome is uncertain, so a conversation does not split in two (`ProviderTurnStartService.ts:2166-2200`).
- **Switching model or agent mid-thread:** it hands over a limited slice of the history (16,000 tokens by default): the original request, recent turns and command results. The agent can fetch the rest with a `t3_thread_read` tool (`ContextHandoffService.ts`, `docs/user/portable-handoffs.md`). No long-term memory beyond the threads was found (**unverified**).
- **Permissions:** four modes, from Supervised to Full access, mapped onto each agent's own settings. T3 adds no sandbox of its own. **New threads default to Full access** (`packages/contracts/src/providerPolicy.ts:32`): for Claude that means `bypassPermissions`, for Codex `dangerFullAccess`.
- **Working together:** every session gets T3's MCP server. Through it agents can hand tasks to another agent or model (`delegate_task`), message other threads, and run scheduled tasks. There is no dedicated tool for one agent to review another.
- **Checkpoints:** it snapshots the workspace in hidden Git refs and refuses to roll back files if the agent cannot roll back its conversation too. The exact Git mechanism is **unverified**.

## Code quality

- **Structure:** strong, with ownership lines written down (`docs/internals/01_architecture.md`).
- **Tests:** about 2,400 test files, a strict testing guide, and custom lint rules that ban sleeps, polling and quietly skipped tests (`docs/internals/15_testing.md`).
- **Evals:** model-facing text (agent instructions, MCP tool descriptions) is tested against real models in `evals/`.
- **Dependencies:** up-to-date core libraries, but 43 patched dependencies and 16 beta or release-candidate pins. No dependency audit was run (**unverified**).
- **Pace:** behaviour changes daily, and the open issues show fallout: session leaks, CPU waste, and a failed turn on a large Claude session dropping the conversation.

## Security and privacy findings

This table lists the findings that matter to someone deciding whether to run t3code.

| Finding | Severity | Evidence |
|---|---|---|
| New threads give agents full access by default | High | `packages/contracts/src/providerPolicy.ts:32` |
| A paired phone or browser with the default scope can open a shell as you, start full-access agents and read any file your account can read | High | `SECURITY.md`, which says this openly |
| It reads Claude's sign-in token on Linux and Windows and calls Anthropic's API presenting itself as the Claude CLI, for a "reset credits" feature | Medium | `apps/server/src/provider/claudeResetCredits.ts:197-207` |
| Product usage events are sent to `ingest.t3.codes` unless you opt out (`T3CODE_TELEMETRY_ENABLED=false` or `DO_NOT_TRACK=1`). Documented to exclude prompts, code and paths | Medium | `apps/server/src/telemetry/AnalyticsService.ts` |
| T3 Connect traffic goes through Cloudflare with encryption per hop, not end to end. That Cloudflare could read content is an inference, **unverified** in code | Medium | `docs/internals/06_t3-connect.md` |
| The hosted web app holds your session tokens when you use it | Medium | Observation, not stated in `SECURITY.md` |
| Secrets are owner-only files, not encrypted. The desktop app uses the system keychain | Low | `auth/ServerSecretStore.ts` |
| The installer checks a checksum but not a signature | Low | `scripts/install.sh:243-255` |

Its hardening is otherwise good: the server listens only on your own machine by default (port 3773), pairing uses one-time links that expire in 5 minutes, permissions are checked on every request, Electron windows are sandboxed, and file access guards against path escapes.

## Compared with LLM Hub

**Where they overlap:** both drive Claude and Codex through the agents' own tools with your own sign-ins, resume each model's session per thread, carry context from earlier chats into a new session, give agents an MCP server, and have a web app.

**What t3code does better:** deeper agent control (steering a running turn, fork, rollback, file checkpoints), starting fresh with a limited history when a session runs out of room, many more agents, phone and remote access, a Git and pull request workflow, and a much larger test suite with evals.

**What LLM Hub does that t3code does not:** structured turn-taking between models (typed posts, "who goes next", a running summary, resolving a thread with a decision), plain markdown threads, unattended runs where both models answer each other, a locked-down runner with no file writes, briefs written from the chat that started a thread, and a codebase one person can understand.

## Five things to borrow or avoid

1. **Borrow a size limit on the text we feed models.** t3code measures its agent instructions and MCP tool list and fails CI if they grow without a label (`apps/server/src/provider/agentContextBudget.json`). The hub could do the same for its rules, tool descriptions and runner prompt.
2. **Borrow evals for model-facing wording.** The hub had a real bug where Claude ignored the chat briefs until the prompt made reading them step 1. A small eval of "does each model read the briefs and post with the right `hand_to`" would guard the prompt.
3. **Borrow named reasons for starting a fresh session.** The hub's runner silently retires a session and retries. Logging the reason would make memory problems visible.
4. **Borrow "start fresh when out of room" plus a pointer to fetch the rest.** That is more precise than the hub's fixed `memory_turns = 6`. The hub's briefs could say that older posts can be read with `read_thread`.
5. **Avoid their defaults:** full access, tracking on unless you opt out, and reusing the user's sign-in token. The hub's locked-down runner and lack of tracking are worth keeping as deliberate choices.

None of the five has been built as of 14 December 2026.

## Follow-up, 14 December 2026: does its connection layer fit LLM Hub?

Paulo asked whether LLM Hub can connect to Claude and GPT with the same structure and tools as t3code. The lead session's answer, before any test:

- **The code does not transfer.** t3code is TypeScript built on the Effect library and LLM Hub is about 3,700 lines of Python. The MIT licence allows copying the design, so the connection layer would be rewritten in Python.
- **The tools are available on this Mac.** Verified by running it: the Codex bundled with ChatGPT desktop (`codex-cli 0.173.0-alpha.4.1`, the copy the hub uses) has the `app-server` command, which the tool itself marks experimental. The Python Claude Agent SDK was not tried.
- **Where it would pay off:** carrying out a work order ([decision 0001](docs/decisions/0001-threads-become-work-orders-the-user-approves.md)). A live connection gives progress while the agent works, approval requests shown in the app, interrupting a run, and cost per run. For discussion turns on a thread the current one-shot `claude -p` and `codex exec` are enough.
- **Tested on 14 December 2026:** Software Engineer 2 ran all four connections on a scratch repository. The result is below.

### Result of the test: keep the one-shot commands, behind an interface

Execution of work orders will use `claude -p` and `codex exec`, behind a small driver interface that a live connection can replace later. This table shows what was run.

| Connection | What worked | What counts against it |
|---|---|---|
| Claude Agent SDK (Python `claude-agent-sdk` 0.2.194) | Uses the existing Claude Code sign-in. Streams events, reports cost and turns, lets our code answer every permission request, interrupts in about 4 seconds, resumes | The package is 324 MB because it bundles its own Claude Code. It passes the whole parent environment to the tool, so the hub's stripped-down environment would need a wrapper |
| `codex app-server` (0.173.0-alpha) | Start, turn, streamed events, interrupt and resume all worked. The permission profile refused reads and writes outside the worktree | **It has no way to ignore the user's Codex configuration,** so the user's other MCP servers load into every thread. Disabling them one by one still left three tools. That breaks the rule "only the hub's MCP server". Reports tokens, not cost. Answering an approval request was not exercised (**unverified**) |
| One-shot `claude -p` with the OS sandbox | Fixed the test bug and ran the check. Reads and writes outside the worktree were refused, through tools and through the shell. Reports cost, turns and denied permissions | No approvals or steering during a run |
| One-shot `codex exec --ignore-user-config` with a write profile on the worktree | Fixed the test bug and ran the check. Event stream with token usage | Skills in `~/.codex/skills` still load (they are instructions, not tools). Reports tokens, not cost |

The reasons for the choice:

- The one-shot commands already give what execution needs: live progress, stop, resume, and the strongest lockdown available for both models.
- The live connections add approvals during a run, steering and a graceful interrupt. Approval happens before dispatch ([decision 0001](docs/decisions/0001-threads-become-work-orders-the-user-approves.md)), so a run needs none of those now.
- `codex app-server` currently fails the hub's isolation rule, and its protocol is marked experimental on an alpha build.

So the structure of t3code fits as a later option, not as the starting point. Revisit it if runs need approvals or steering while they work, or when `codex app-server` can ignore the user's configuration.

## What is not confirmed

- Whether t3code's tests and CI currently pass.
- Dependency vulnerabilities.
- The exact Git mechanism behind checkpoints.
- How ACP agents are launched exactly.
- Whether update signatures are enforced at run time.
- Whether any secrets reach logs.
- Whether Cloudflare can read relay traffic.
- The 500,000-user claim.
- In the follow-up: answering an approval request through `codex app-server`, and how much its protocol changes between versions (only one version was available).
