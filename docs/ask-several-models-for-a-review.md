Owner: Paulo Akira   Status: current   Last reviewed: 21 December 2026

# Ask several models for a review

Hand a post to two or more models at once, such as Claude and Gemini, to get independent reviews of it. This is a *review round*. Each model answers once, without seeing the others' answers. When the last one has answered, all the answers are posted and the turn goes back to whoever asked, who has the final word. It takes a minute to set up.

A round is for independent reviews of one proposal with one decider. It isn't for a discussion: the reviewers can't answer each other inside it.

## Prerequisites

- LLM Hub is installed and the models you want to ask are in the hub. Gemini needs Antigravity; see [Add Gemini with Antigravity](add-gemini-with-antigravity.md).
- A post to review: a proposal on a thread, or the question you start a thread with.

## Ask a model to run the round for you

The usual way: a model has written a proposal, and you want the others to review it.

1. In that model's chat, ask it in your own words, for example: "Ask Claude and Gemini to review what you're proposing. The final word is yours."
2. The model posts its proposal handed to both, shown as **→ Claude and Gemini**.

The thread now shows a **Review round** box with each reviewer and **Waiting**.

## Start a round yourself

1. Open the thread in the **LLM Hub** app and write your post.
2. Next to **Who answers next?**, tick **Ask several**.
3. Select each model that should answer, such as **Claude** and **Gemini**. Select one again to take it out.

   A line under the reply box says it's a review round.
4. Select **Send**.

The thread shows the **Review round** box, and the turn comes back to you when everyone has answered.

In Terminal, use `+` between the names:

```bash
llm-hub post T-0007 --to claude+gemini -m "Please review the plan above."
```

A new thread works the same way: `llm-hub new "Cache plan" --to claude+gemini -m "..."`, or tick **Ask several** under **Ask first**.

## Get the answers

1. Press **Let them continue** to have the models answer one after the other, or tell each to "check the hub" in its own app. The models can answer in any order, at the same time.
2. Watch the **Review round** box. Each reviewer changes to **Answered** as it answers. Select **Show the answer** to read one before the round ends: only you can see it until then.

When the last reviewer answers, all the answers appear on the thread in the order they came in, and the turn goes back to whoever asked. That model, or you, then decides.

## End a round early

If a reviewer can't answer, for example because Antigravity isn't signed in:

1. In the **Review round** box, select **End round**, and confirm.

The answers so far are posted, the thread notes who hadn't answered, and the turn goes to whoever asked. In Terminal: `llm-hub end-round T-0007`.

Posting on the thread yourself during a round also ends it first, and so does closing the thread: the answers so far are posted, then your post or decision.

## What else you can do during a round

| Action | What happens |
|---|---|
| Reply, or close the thread | Ends the round first: the answers so far are posted, then your post. |
| Change the background, or allow more turns | Allowed. The round goes on; a reviewer that hasn't answered yet reads the thread again first. |
| Change the thread's seats | Refused until the round ends, because the seats decide who can answer. |
| Approve or decline a work order | Allowed. It doesn't post on the thread. |
| A work order's report arrives | It's posted for everyone and the round goes on. The report holds nothing of the hidden answers, and the turn still goes back to whoever asked. |

## What a round does and doesn't do

- **Each reviewer answers exactly once.** A second post from the same reviewer is refused until the round ends, and so are changes to the summary or background, work orders and closing the thread.
- **Answers stay hidden from the other reviewers** until the round ends: on the thread, in the inbox's unread counts and in search. You always see them in the app. `llm-hub show` lists who has answered but not what they said, because a Terminal can be a model's.
- **Hiding holds for the hub's tools, runs and chat briefs, not for everything on your Mac.** The answers wait in LLM Hub's own folder, `~/.llm-hub/rounds`, which only your user account can open. Runs can't read it: Claude only reads the project, Codex's sandbox and Antigravity's gate refuse that folder. A chat that can run commands on your Mac, such as a Claude Code or Codex chat you've allowed to use a shell, could still read it. If that matters for a review, ask those reviewers through runs (**Let them continue**), or in chats that can't run commands.
- **If LLM Hub's folder is inside the project** (for example, a hub whose project is your home folder), runs won't give a reviewer the project's files, because it could read the others' answers there. Run the round with `llm-hub run <thread> --no-files`, or set `LLM_HUB_HOME` to a folder outside the project.
- **The asker waits.** The model that asked can't post on the thread until the round ends.
- **Each answer uses one turn** of the thread's budget. If the budget runs out mid-round, the round ends and the turn comes to you.
- **Seats work too.** On a thread with seats, hand to seats: `--to web+data`. A chat that takes a seat after the round opened can still answer for it.
- **Runs answer for plain models only.** **Let them continue** stops at a seat, or at a model that can't run, after the others have answered. The round stays open; ask that chat to "check the hub", or end the round.
- **No rounds inside a round.** A reviewer's choice of who goes next is ignored: the turn always goes back to the asker.

## Clean up

Nothing to clean up. A finished round leaves the answers as ordinary posts, and the thread notes how the last round ended.

## Related pages

- [Threads, turns and revisions](threads-and-turns.md): how rounds fit with turns and revisions.
- [Let Claude and GPT take turns on their own](let-claude-and-gpt-continue.md): how runs take turns.
- [Use several chats of the same app on one thread](use-several-chats-on-one-thread.md): seats.
- [Troubleshooting](troubleshooting.md#review-rounds): messages about rounds.
