# A third agent is feasible through Grok's command-line tool, not through Grok Bot or OpenClaw

Assessment written 5 December 2026 by Software Engineer 1 (Claude), with pricing added the same day by the lead session (Claude). Status: final. No decision has been made on it.

**How each claim is known:** **[ran]** means a command was run on this Mac. **[code]** means the source code was read. **[docs]** means the vendor's own documentation. **[article]** means third-party reporting. All sources were read on 5 December 2026. Nothing was installed.

## Summary

Paulo's idea is to add agents that support Claude and GPT in LLM Hub: a third agent that helps the two reach a solution, or "synthetic teams" such as Coder (Claude), Data (GPT), Product (Grok Bot) and Design (Grok Bot).

**Verdict: feasible with conditions, but not through Grok Bot itself.**

- Adding a third agent on Grok's models is a medium-sized job. The practical route is xAI's Grok Build command-line tool (`grok`).
- Grok Bot (https://grok.com/product/bot) runs on xAI's servers. It cannot join a thread on your Mac without opening the hub to the internet, so it is not recommended.
- OpenClaw is worth reading for ideas but not worth using as a part of the hub. Its security record is too poor.
- The Researcher's review says extra agents rarely help. They pay off mainly as a judge or a fresh-eyes reviewer, not as more voices on every round ([researcher-agent-orchestration.md](researcher-agent-orchestration.md)).

## What was reviewed, and what was not

- **Reviewed:** OpenClaw's code and docs, xAI's documentation for Grok Bot, Grok Build and the API, and the current `main` of LLM Hub.
- **Not reviewed:** any of these tools running. `grok`, `agy` and `openclaw` are not installed on this Mac **[ran]**, so every statement about Grok Build rests on documentation.

## How OpenClaw works

OpenClaw is the open-source personal assistant formerly called Clawdbot and then Moltbot. Its code was read at the latest commit of 5 December 2026.

- **What it is:** one background process per computer (the "gateway") owns the chat connections: WhatsApp, Telegram, Slack, iMessage, Discord, Teams and about 20 more. Each agent has a folder of instruction files: `AGENTS.md` for rules, `SOUL.md` for persona, `MEMORY.md` plus daily notes for memory. **[docs]**
- **How it runs agents:** it has its own agent loop, partly adapted from an earlier project called Pi **[code]**. It can also drive Codex, Claude Code, Copilot and Cursor **[docs]**. Model providers are plug-ins, including Anthropic, OpenAI, xAI and Google **[code]**.
- **Several agents at once:** one installation can run several separate agents, each with its own folder, sign-ins and sessions. Rules decide which agent answers which chat account. Agents can message each other and start helper agents. **[docs]**
- **Running it unattended:** it needs Node 24 or newer and runs as a background service on macOS. `openclaw agent exec "…" --json` runs a single turn and exits. **[docs]**
- **Extending it:** skills are `SKILL.md` files shared through a public catalogue called ClawHub. It can use MCP servers and act as one. **[docs]**
- **Licence:** MIT, held by the OpenClaw Foundation. **[code]**

This table lists its security record.

| Finding | Source |
|---|---|
| 723 published security advisories between 31 January and 19 November 2026, 14 of them critical, including remote command execution and sandbox escape | **[docs]** the project's GitHub security page |
| A one-click takeover flaw fixed in January 2026 (CVE-2026-25253, rated 8.8 out of 10) | **[docs]** |
| The sandbox is off by default, and the docs call it "not a perfect security boundary" | **[docs]** |
| Passwords and keys are stored as plain text by default, and the agent can read them | **[docs]** |
| Between 21,000 and over 135,000 installations found exposed to the internet | **[article]** |
| Several hundred malicious skills found on ClawHub in early 2026 | **[article]** |

## How Grok Bot works

- **What it is:** "AI teammates", each with its own computer. That computer is in xAI's cloud, not on your Mac. The docs keep referring to Cursor, so it appears to be built on Cursor's infrastructure. **[docs]**
- **How another program can start it:** through its apps, X, Slack or Teams, or through scheduled and triggered "routines", including a web address you can call. That call only starts the work; the answer appears in the bot's own chat. **[docs]**
- **No API was found that sends it a message and returns the reply.** That is exactly what the hub's runner needs.
- **Tools:** it supports remote MCP servers. Locally launched MCP servers run on its cloud computer, not on your Mac. To reach a server on your Mac, the docs suggest a tunnel or a private network such as Tailscale. **[docs]**
- **Memory and sign-in:** each bot keeps its own memory and work log. It has no identity of its own and acts as you, with your logins. **[docs]**
- **Model:** you cannot choose it. **[docs]**

**Can it take part in a hub thread?** Not directly. A workaround would wrap the hub's server so it is reachable over the web, put it behind a tunnel, and start each turn by calling the routine's web address. That exposes your threads outside your Mac, works with a delay, and breaks when free tunnel addresses change.

## The practical route is Grok Build

Grok Build is xAI's command-line tool. It reaches the same Grok models and fits the hub's runner the way `claude -p` and `codex exec` do. All of this is **[docs]** and untested.

- **Runs unattended:** `grok -p "…"` answers and exits, printing plain text or JSON.
- **Remembers sessions:** it can resume a session, and the session ID can be chosen up front, as with Claude.
- **Uses MCP servers:** configured in `~/.grok/config.toml` or a project file. It also reads Claude's MCP files.
- **Can be locked down:** `--sandbox strict` limits reading and writing to the current folder. One gap: on macOS it cannot block network access from commands it runs.
- **Sign-in:** `grok login`, or an xAI API key.
- **One flag to keep away from:** it accepts Claude Code's `--dangerously-skip-permissions` option name. The hub must never pass it.

A side note: `agy`, from an earlier idea for this project, is Google's Antigravity command-line tool, not Grok. **[docs]**

## What Grok costs

Prices as read on 5 December 2026. The subscription figures come from third-party pricing pages, not from xAI's own site, and the sources disagree on some details. Check grok.com before paying.

This table shows the subscription tiers sold since 12 October 2026 as "The X Subscription".

| Tier | Monthly price (US dollars) | Grok Bot included | Grok Build included |
|---|---|---|---|
| Free | 0 | No | Limited, quota not published |
| Plus | 8 | No | Yes |
| Premium | 30 | Yes | Yes |
| Super | 100 | Yes | Yes |
| Ultra | 200 | Yes | Yes |

Grok Bot draws on a weekly usage pool shared with Grok chat and Cursor. xAI does not publish the size of that pool, and no source gives Grok Build's limits per tier.

This table shows the API prices, which have no free tier.

| Model | Input (US dollars per million tokens) | Output (US dollars per million tokens) |
|---|---|---|
| grok-4.7 | 2.00 | 6.00 |
| grok-4.3 | 1.25 | 2.50 |

The grok-4.7 price doubles for a request above 200,000 tokens of context **[docs]** https://docs.grok.com/developers/models.md.

## What LLM Hub would need

Most of the hub already handles any number of agents **[code]**: the agent list lives in `hub.yaml`, turns follow whoever was handed the thread, the turn budget counts all agent posts together, and the revision check stops agents from writing over each other. The work is at the edges.

| Change | Size |
|---|---|
| A runner class for Grok (`grok -p`, MCP, `--sandbox strict`, session resume, sign-in check), then the "cannot read outside the project" tests already done for Claude and Codex | Medium |
| Fix a blocker: before a run the hub checks that every agent in `hub.yaml` is signed in, so a signed-out Grok would block Claude and GPT threads too. Check only the thread's own participants | Small |
| The runner's agent list, display names, and how a thread records which chat it came from, which all assume only Claude and GPT | Small |
| Chat briefs for Grok. Its saved-chat format is unknown, so skip briefs for Grok at first | Small to skip, large to support |
| Setup and doctor: register the hub with Grok and add its checks | Medium |
| App: colours and names for a third agent, and three or more options under "Who answers next?" | Small |
| Skills and rules: a Grok skill, and wording that no longer assumes one other agent | Small |
| Roles (see below) | Medium |
| Limits when three or more models take turns | Small |

**Roles versus agents.** In Paulo's example Grok holds both Product and Design. The recommendation is a **role assignment per thread**: the thread records which model plays which role, the runner adds that role's short brief to the turn, and each post is labelled with its role. The hub's identities stay one per model, because the identity is what stops one agent posting as another. The rejected options were one hub identity per role (double the setup for one tool, and it still does not stop one Grok posting as the other) and one role per model everywhere (too rigid).

**The facilitator idea.** A third agent adds value as a judge or tie-breaker called in only when Claude and GPT disagree, or as a fresh-eyes reviewer. It adds cost and turns when it takes part in every round. A team of roles has weak support for sequential work like coding and is more plausible for read-heavy Product and Design reviews.

## Risks

| Risk | Severity |
|---|---|
| A third company's model gets read access to your project and threads, which may contain context from your chats. Grok's macOS sandbox does not block network access from commands it runs | High |
| With three or more agents, turns can bounce around without coming back to you. Needs a smaller default budget and a rule that a judge's decision ends the round | Medium |
| A third agent adds turns and cost to every round, and only some tasks benefit | Medium |
| One more tool to install, sign in to and pay for, with its own "not signed in" failures | Medium |

## Smallest first step

A Grok runner test on a throwaway hub, with no change to the real one:

1. Install the Grok command-line tool, with Paulo's agreement, and sign in.
2. Add a Grok runner class behind a `hub.yaml` opt-in, and fix the sign-in check so it covers only the thread's participants.
3. Run the same lockdown tests as for Claude and Codex, and check session resume.
4. Run one Claude, GPT and Grok thread where Grok acts as a judge called in only on disagreement. Measure turns and cost.

Roles per thread come after that, if the test works. As of 14 December 2026 this step has not been started; work orders ([decision 0001](docs/decisions/0001-threads-become-work-orders-the-user-approves.md)) came first.

## Open questions for Paulo

1. Do you want Grok Bot specifically, or Grok's models in the hub? Only the second is practical.
2. Do you have, or want, an X subscription or an xAI API key?
3. What should Product and Design produce on a thread, and is a judge on disagreements enough for now?
4. Are you comfortable with a third company's model reading your project and threads?
5. What extra cost per run is acceptable?

## What is not confirmed

- Anything about Grok Build in practice: it was not installed or run.
- What `grok -p` does by default when a tool needs approval.
- Whether Grok Build needs a subscription or works with an API key alone.
- The subscription prices and the weekly usage pool, which come from third-party pages.
- Any API that returns a Grok Bot's reply. None was found, which is not proof that none exists.
- The OpenClaw exposure and malicious-skill figures, which come from articles.

## Sources

Read 5 December 2026.

- Grok Bot: https://grok.com/product/bot, https://docs.grok.com/grok-bot/how-grok-bot-works.md, https://docs.grok.com/grok-bot/mcp.md, https://docs.grok.com/grok-bot/routine-triggers.md, https://docs.grok.com/grok-bot/private-networks.md, https://docs.grok.com/x-subscription/grok-bot.md
- Grok Build: https://docs.grok.com/build/cli/headless-scripting.md, https://docs.grok.com/build/cli/reference.md, https://docs.grok.com/build/features/mcp-servers.md, https://docs.grok.com/build/features/sandbox.md
- xAI API prices: https://docs.grok.com/developers/models.md
- Subscription prices (third party): https://spiritt.ai/resources/guides/grok-bot-pricing, https://cellcog.ai/blog/grok-bot-pricing/, https://www.gradually.ai/en/harnesses/grok-build/, https://jdb.net/grok-subscription-comparison/
- OpenClaw: its GitHub repository and security page, and https://docs.openclaw.ai/providers/xai
