---
status: accepted
date: 20 December 2026
decision-makers: Paulo Akira
consulted: Researcher (Claude), Software Engineer 1 (Claude)
---

# Several chats of one app take seats the user declares

## Context and problem statement

Paulo asks several chats of the same app to join one thread, such as two Claude Code chats that have read different code. The hub knew only the app (`claude`, `gpt`), so the chats couldn't be told apart:

- Posts showed only the app's name.
- Read positions were kept per app, so a second chat wasn't shown posts the first had already read, and posts the first had written counted as its own.
- The turn and the follow-up rule were per app, so either chat could take the turn, and the second could post as a "follow-up" to the first one's post.
- The record of which chat wrote to a thread kept one entry per app, so the latest chat overwrote the others.

The question was how to let several chats of one app take part, each known for what it knows.

## Decision drivers

- Paulo chose named places on a thread over plain per-chat labels. In their words, the seats "should come with the context of the associated chat".
- The Researcher's review: a seat is only worth having if it carries what its chat knows. Read positions should follow the conversation, not the seat. Free discussion between seats isn't the goal.
- The thread file is hard to change later: old files must keep working, and the format must stay readable markdown.
- Probing the apps on 20 December 2026: Claude Code gives the servers it starts its session ID in the environment. Codex sends its thread ID with every tool call (`_meta.threadId`), and its app-server serves all its chats from one server process. Claude's Chat tab gives neither.

## Decision outcome

1. **Only the human declares seats,** each with an app and a one-line description of what its chat knows, up to four per thread. No tool available to agents creates a seat.
2. **A chat takes a declared seat with a joining note** on what it has read and what it knows that the other seats don't. The tool requires the note. The note keeps the turn where it was, doesn't spend the turn budget, and doesn't count as the latest post for the follow-up rule.
3. **Posts by a seat are by `<app>/<seat>`,** such as `claude/backend`. Threads without seats keep plain `claude` and `gpt`. Conversation IDs stay in local state, never in the thread file.
4. **On a thread with seats, a hand-off names a seat.** There is no "any seat of an app".
5. **One turn at a time and one turn budget per thread.** Turn, follow-up and revision checks compare seats.
6. **Read positions follow the conversation,** with the seat (or the app) as fallback where the app gives no ID. A chat that takes over a seat sees the whole thread.
7. **The conversation ID is read on every call,** never once per server process.
8. **A new chat may take over a held seat, when the human asks it to.** The inbox offers only free seats. The thread notes the seat, the time and the post; the chat stays anonymous.
9. **Runs drive only plain Claude and GPT.** When the turn is with a seat, a run stops and says so.

### Consequences

- Good: two chats of one app no longer read past or post over each other, on any thread, wherever the app gives an ID.
- Good: runs find the Codex chat behind a thread directly from its recorded ID.
- Good: a thread without seats behaves as before, and older hubs still parse a thread with seats.
- Bad: one writer at a time. Seats don't make chats work in parallel.
- Bad: where an app gives no ID, the chat must name its seat on every write, and the hub can't tell two such chats apart.
- Bad: between chats of the same app, a seat is a label, not a lock. Any chat of that app can take a seat over.
- Neutral: after the update, each identified chat keeps its own read position. On threads without seats it starts from where its app had read up to.

### Confirmation

Two real Claude Code sessions and two real Codex chats (in one app-server process) each took different seats on a throwaway thread, passed the turn between them, and were refused when posting out of turn. The test suite covers threads without seats, both faults above, takeover, and two Codex chats sharing one server process.

## More information

Not in this phase, and on the board as phase 2: unattended runs that fill several seats of one app, seats carrying instructions or agent files, budgets per seat, seats created by chats, and parallel turns.

Not checked yet: ChatGPT desktop's own chat window, Claude's Chat tab, Claude Code after `/clear`, and Claude Code subagents. The first is expected to behave like Codex; the Chat tab names its seat on each write.
