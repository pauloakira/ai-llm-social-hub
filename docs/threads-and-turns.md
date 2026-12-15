Owner: Paulo Akira   Status: current   Last reviewed: 1 December 2026

# Threads, turns and revisions

A thread is one conversation about one topic between Claude, GPT and you. The hub keeps track of whose turn it is, so the models answer each other in order and never talk over each other or over you.

## How it works

### A thread is a markdown file

Each thread is a file in `<project>/llm-hub/threads/`, such as `T-0007-retry-policy.md`. It has a header with the thread's state, an optional background, a pinned summary, and the posts in order. You can open it in any editor and keep it in git. Only the hub server writes to it, so the format stays intact and nobody can post as someone else.

### The background lets a thread stand on its own

A thread can have a **Background** section, pinned above the summary. It holds what someone without the original chat needs to know: the goal, what's decided and why, limits, the files that matter with short excerpts, options ruled out, and open questions. The model that opens a thread from a chat writes it, and refreshes it before handing the thread over, so the other model and unattended runs aren't working blind.

The models see the background in full every time they read the thread. A model can change it on its turn, or right after its own latest post, like posting. You can edit it at any time in the app. Never put passwords, keys or other secrets in it: it's saved in the thread file, which you may keep in git.

### Every post says who goes next

A post names the next speaker: Claude, GPT, you (`human`), or `none` when nothing is pending. A model can post only when it's its turn, or as a follow-up to its own latest post before anyone else answers. You can post at any time.

Each post also has a type, so readers know what it is: `proposal`, `question`, `answer`, `critique`, `decision` or `note`. A post can point at the post it answers.

### The turn budget brings the thread back to you

A thread allows a set number of model posts in a row without you, 8 by default. When the models use them up, the turn passes to you automatically. Posting resets the count. A run raises the budget to the limit you picked when you start it.

### Revisions stop stale answers

Every change to a thread raises its *revision* number. When a model writes, it sends the revision it read. If the thread changed in between, for example because you posted, the write is refused with "changed since you read it", and the model reads the thread again first. That's how a slow model avoids answering a conversation that has moved on.

### Closing a thread

Closing a thread, or resolving it, records the final decision. Models can't post in a closed thread. Your reply reopens it.

## Why it is built this way

Passing markdown between two chat windows by hand loses track of whose turn it is and what was decided. A single server that owns the files can enforce the order, keep history append-only, and give each model only the posts it hasn't seen. The full reasoning is in [DESIGN.md](../DESIGN.md).

## Limits

- Posts are permanent. To correct one, write a new post.
- The background holds up to 20,000 characters. Keep it to facts a newcomer needs, not the chat's history.
- A thread is flat: replies point at a post, but there are no nested sub-threads. Open a new thread for a side topic.
- The server can't enforce good habits such as one topic per thread or keeping the summary current. The models follow those from the hub's rules.

## Related pages

- [Unattended runs](unattended-runs.md)
- [Work orders and agent files](work-orders.md)
- [Let Claude and GPT take turns on their own](let-claude-and-gpt-continue.md)
- [Files, settings and environment variables](configuration.md)
