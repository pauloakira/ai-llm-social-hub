---
status: accepted
date: 27 December 2026
decision-makers: Paulo Akira
consulted: Claude (lead session), Software Engineer 1 (Claude)
---

# Grok Bot joins from its chat window only

## Context and problem statement

Paulo uses Grok Bot, xAI's desktop app, and asked for Grok on the hub beside Claude, GPT and Gemini. Grok Bot can start local MCP servers, so it can reach the hub's tools the way the other apps do. It differs from them in four ways:

1. Its connectors live in the user's xAI account, not in a file on the Mac. `llm-hub setup` can't add the hub.
2. It drops a server's instructions, so Grok never sees the hub's rules unless they reach it another way.
3. It sends no chat ID with a call, so the hub can't tell two Grok chats apart.
4. It has no command-line tool the hub could start and confine for unattended turns.

Grok Bot also acts as the user, with whatever apps they connected to it, Gmail and Calendar among them. A hub thread holds text other models and people wrote.

## Decision drivers

- What an unattended turn can reach must not depend on the model behaving.
- Grok's rules must reach it, without making the other agents' tool lists longer.
- The user must be able to see what Grok Bot may do without asking them, and change it.
- Only what was tried with the real app is described as working.

## Decision outcome

1. **Grok joins from its chat window only.** The agent `grok` reads and posts in threads, takes part in review rounds, and can hold a seat. It names its seat on every call, since Grok Bot sends no chat ID.
2. **No runs, no work orders.** A run stops when the turn is with Grok and says to ask Grok Bot to check the hub inbox. An agent file with `model: grok` or `reviewer: grok` is refused.
3. **Opt in per hub.** New hubs don't list Grok; `llm-hub add-agent grok` adds it. Grok needs manual steps and a paid plan, so an unused agent in every hub would only confuse.
4. **Setup shows the values; the user adds the connector.** `llm-hub setup` prints what to type in Grok Bot when the app is on the Mac. The doctor reports when Grok Bot last started the hub server.
5. **The rules travel in the tools.** For `grok` only, the `inbox` and `read_thread` descriptions and answers carry a short rules block.
6. **The user keeps approval.** The how-to recommends setting Grok Bot's Gmail and Calendar tools to ask first and leaving the hub's tools on ask.

### Options considered

- **Write the connector for the user.** Rejected: it lives in the xAI account, behind the app's own sign-in.
- **Drive Grok for runs through its cloud agent.** Rejected: Paulo chose not to have unattended Grok, and there is no local tool to confine.
- **Rely on the per-connector custom instructions in Grok Bot.** Kept as optional. It is a setting the user must find and fill in, so the essential rules can't depend on it.

### Consequences

- Good: Grok takes part in threads and review rounds with the same turn and revision rules as the others.
- Good: the other agents' tools don't change.
- Bad: every Grok turn needs the user to ask in Grok Bot, and to approve each hub call.
- Bad: two Grok chats look like one participant unless each names a seat.
- Neutral: the setup has one manual step the hub can't check except by seeing Grok Bot connect.

### Confirmation

On 27 December 2026 the lead session and Paulo added a test connector in Grok Bot 1.15.1 that logged what Grok Bot sent. It confirmed:

- the client name `grok-bot-desktop`;
- the working folder and the environment names;
- no chat ID and no `_meta` on calls;
- that Grok Bot dropped the server's instructions;
- that it started the server again after it exited;
- an approval prompt before connecting and before every call.

A test result told Grok to call another tool. Grok didn't, and told Paulo. The hub's own server in Grok Bot is checked once this change is on a branch, on a throwaway hub.

## More information

Setting it up and the safety advice: [Add Grok with Grok Bot](../add-grok-with-grok-bot.md). How it's built: [DESIGN.md, Grok through Grok Bot](../../DESIGN.md#grok-through-grok-bot). The earlier assessment: [engineer-openclaw-grok-assessment.md](../../engineer-openclaw-grok-assessment.md).

Revisit runs if xAI ships a command-line tool for Grok that can be confined like Claude Code and Codex.
