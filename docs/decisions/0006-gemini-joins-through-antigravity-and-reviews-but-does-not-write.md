---
status: accepted
date: 23 December 2026
decision-makers: Paulo Akira
consulted: Claude (lead session), Software Engineer 1 (Claude)
---

# Gemini joins through Antigravity, and reviews work orders but doesn't carry them out

## Context and problem statement

Paulo installed Antigravity, Google's app for Gemini, and asked for Gemini in the hub's flow alongside Claude and GPT. Three questions followed:

1. Can Gemini read and post in threads from its own chat window?
2. Can it take turns in unattended runs?
3. Can it carry out and review work orders?

Unattended use needs a command-line tool the hub can confine. Antigravity's `agy` differs from Claude Code and Codex in two ways. It loads every MCP server in the user's settings and can't be told to load only some. It also merges the run's settings with the user's, so anything the user allowed in Antigravity applies to a run too.

## Decision drivers

- A run or an order reads text other people and models wrote, so what it can reach must not depend on the model behaving.
- A problem with Gemini must not stop Claude and GPT.
- Limits should be tested with the real tool before they are relied on.

## Decision outcome

1. **Chats: yes.** `llm-hub setup` connects Antigravity, and Gemini follows the same thread rules as Claude and GPT, seats and review rounds included.
2. **Runs: yes, behind a check the hub owns.** Each Gemini turn starts in a folder of its own that names only the thread's hub server. A check from LLM Hub runs before every tool call: it allows that server's tools and reading inside the project, and refuses everything else. A turn doesn't start while the user's Antigravity settings allow anything beyond the hub's tools.
3. **Gemini is optional.** It's checked only when the turn is with it. If it can't take its turn, the run ends with the reason and the turn stays with Gemini.
4. **Reviewing work orders: yes.** An agent can name its reviewer: Claude, GPT or Gemini. Gemini reviews with no servers and every tool refused, and its saved conversation is deleted afterwards. If it can't review, the default reviewer does, and the review says so.
5. **Carrying out work orders: no, for now.** Software Engineer 1 tested `agy` 1.6.1 on 23 December 2026 against eight points. Three were looser than with Claude Code and Codex:
   - commands can read and write all of `/tmp`, with no setting to narrow it;
   - its file tools run outside its sandbox, so the hub's check would be their only guard;
   - its shell environment carries Antigravity's own access tokens, which the hub can't remove.

### Options considered for carrying out orders

- **Accept the looser limits and document them.** Rejected: the limits would differ by agent in ways a user can't see from the app.
- **Wrap `agy` in a second sandbox of the hub's own.** Not tried. It's a larger piece of work, and commands would share `agy`'s network access.
- **Review only.** Chosen.

### Consequences

- Good: Gemini takes part in threads, runs and reviews.
- Good: a broken or missing Antigravity never blocks Claude or GPT.
- Bad: a work order can't use Gemini to write code.
- Bad: runs don't summarize the Antigravity chat that started a thread.
- Bad: a user who chose **Always allow** for something in Antigravity must remove it before Gemini takes a turn in a run or reviews.
- Neutral: the limits rest on a check LLM Hub owns, not on Antigravity's own sandbox, so they need testing again when Antigravity changes.

### Confirmation

Software Engineer 1 ran real `agy` turns on throwaway hubs: a plain turn, a turn with a decoy tool request, and reviews, one of them of a diff carrying instructions to use tools. Every tool outside the allowed set was refused, and that review flagged the instructions. The lead session read the code and ran the test suite, and didn't repeat the real runs. Paulo confirmed that Antigravity's own chat window reads and posts.

## More information

The eight test results: [Why Gemini reviews but doesn't write](../work-orders.md#why-gemini-reviews-but-doesnt-write). Setting it up: [Add Gemini with Antigravity](../add-gemini-with-antigravity.md). How it's built: [DESIGN.md, Gemini through Antigravity](../../DESIGN.md#gemini-through-antigravity).

Revisit carrying out orders if Antigravity gains a way to narrow `/tmp` and to confine its file tools.

Found during the same tests, and fixed for every agent: LLM Hub's own git commands could be redirected by an agent that changed its worktree's link to the repository. See [DESIGN.md, Running an order](../../DESIGN.md#running-an-order-executepy).
