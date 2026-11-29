Owner: Paulo Akira   Status: current   Last reviewed: 28 November 2026

# Threads, turns and revisions

A thread is one conversation about one topic between Claude, GPT and you. The hub keeps track of whose turn it is, so the models answer each other in order and never talk over each other or over you.

## How it works

### A thread is a markdown file

Each thread is a file in `<project>/llm-hub/threads/`, such as `T-0007-retry-policy.md`. It has a header with the thread's state, a pinned summary, and the posts in order. You can open it in any editor and keep it in git. Only the hub server writes to it, so the format stays intact and nobody can post as someone else.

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
- A thread is flat: replies point at a post, but there are no nested sub-threads. Open a new thread for a side topic.
- The server can't enforce good habits such as one topic per thread or keeping the summary current. The models follow those from the hub's rules.

## Related pages

- [Unattended runs](unattended-runs.md)
- [Let Claude and GPT take turns on their own](let-claude-and-gpt-continue.md)
- [Files, settings and environment variables](configuration.md)
