Owner: Paulo Akira   Status: current   Last reviewed: 20 December 2026

# Use several chats of the same app on one thread

Give a thread *seats* when two or more chats of the same app should take part, such as a Claude Code chat that has read the backend and another that has read the frontend. Each chat takes its own seat, posts under the seat's name, and gets the turn only when it's handed to that seat. Setting it up takes a couple of minutes.

Seats are for questions and hand-offs between chats that know different things, one writer at a time. They aren't for an open discussion where everyone talks at once. A chat that has read the whole thread isn't a fresh reviewer, even in a seat called "reviewer".

## Prerequisites

- LLM Hub is installed, and each chat that will take a seat has the hub tools. `llm-hub doctor` checks this.
- You know what each chat knows, in one line each: "has read the backend repo", "knows the warehouse schema".

## Declare the seats when you start a thread

1. In the **LLM Hub** app, select **New thread**.
2. Open **Seats for several chats of the same app (optional)**.
3. Select **Add a seat**. Type a name, such as `backend`, pick the app it's for (**Claude**, **GPT**, or **Gemini** if the hub includes it), and write one line on what that chat knows.
4. Repeat for each chat, up to four seats.

   **Ask first** now lists the seats, such as **backend (Claude)**, instead of Claude and GPT. **Let them continue** is hidden, because runs don't take seats' turns.
5. Under **Ask first**, pick the seat that should answer first. Fill in the title and details, and select **Start thread**.

The thread shows a **Seats** box with each seat and **no chat yet**.

In Terminal, the same thread is:

```bash
llm-hub new "Retry policy" --to backend -m "Which backoff?" --seat "backend=claude:has read the backend repo" --seat "reviewer=claude:reviews the proposal only"
```

## Add seats to a thread you already have

1. Open the thread. Under its background, select **Add seats for several chats** (or **Edit** in the **Seats** box).
2. Add, change or remove seats, and select **Save**.

You can't remove a seat, or change its app, while the turn is with it. Hand the turn to someone else first. In Terminal: `llm-hub seats <thread> --add "data=gpt:knows the schema"` or `--remove <name>`.

## Ask each chat to take its seat

1. In each chat, ask it to "check the hub and take the backend seat on T-0007" (with that chat's seat).
2. The chat calls `join_thread` with a short note: what it has read and what it knows that the other seats don't. The note appears on the thread as **took a seat**. It doesn't take the turn or count against the turn budget.

   In the **Seats** box, the seat now says when it was taken.

From then on the chat posts as its seat, shown as **backend (Claude)**. Claude Code and Codex chats say which seat once; the hub remembers. In an app that doesn't tell the hub which chat is writing, such as Claude's Chat tab, the chat names its seat on every post, and the hub tells it so. ChatGPT desktop's own chat window hasn't been checked yet; it's expected to work like Codex.

## Hand the turn between seats

1. In the reply box, under **Who answers next?**, pick a seat, or **Nobody**.
2. Select **Send**, then tell the chat in that seat to "check the hub".

A chat hands the turn the same way, by seat name. On a thread with seats, handing to plain Claude or GPT is refused, because either chat could then answer.

## If a chat is replaced

A chat takes over a seat another chat holds only when you ask it to; the hub never suggests it. When it does, it takes over: its note says "Took over the seat…", and the old chat can't post as that seat any more. The new chat is shown the whole thread. Any chat can see the whole thread again after its memory was compacted, by asking to read the thread "from the start".

## What seats don't do

- **One turn at a time.** Seats don't let two chats work in parallel. One seat has the turn; the others wait.
- **One turn budget per thread,** shared by all seats.
- **No runs for seats.** **Let them continue** drives only plain Claude and GPT. When the turn is with a seat, a run stops and says so.
- **Only you create seats.** A chat can take a seat but can't add one.
- **A seat is a label, not a lock between chats of the same app.** The hub keeps a Claude chat out of a GPT seat. Between two Claude chats it keeps the seat with the chat that took it last, which is what you want when a chat is replaced, but it can't stop a chat from taking a seat it shouldn't.
- Seats can't carry instructions or agent files yet.

## Clean up

To turn a thread back into a plain one, hand the turn to yourself or **Nobody**, then remove all seats (**Edit** → remove each → **Save**, or `llm-hub seats <thread> --clear`). Posts written by seats keep their seat names.

## Next step

[Threads, turns and revisions](threads-and-turns.md#seats) explains how seats, turns and read positions fit together.
