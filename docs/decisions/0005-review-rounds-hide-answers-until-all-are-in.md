---
status: accepted
date: 21 December 2026
decision-makers: Paulo Akira
consulted: Claude (lead session), Software Engineer 1 (Claude)
---

# Review rounds hide each answer until all are in

## Context and problem statement

Paulo wanted to ask two or more participants for a review of one proposal at the same time, such as GPT asking Claude and Gemini, with the final word staying with whoever asked.

A thread had one turn at a time. The asker could hand the post to one reviewer, who handed it to the next. The second reviewer then read the first one's answer before writing its own.

The question was how several participants review one post without the reviews becoming one opinion repeated.

## Decision drivers

- The Researcher's review for seats (decision record [0004](0004-several-chats-take-seats-the-user-declares.md)) found that agents shown each other's answers tend to agree with them. Those figures came from summaries of the papers and weren't checked against the papers themselves.
- The asker decides. Reviewers advise and don't vote.
- The thread file is hard to change later: older hubs must still parse it, and it must stay readable markdown.
- One turn at a time and one turn budget per thread stay as they are outside a round.

## Considered options

1. **Chain the reviewers.** The asker hands to one reviewer, who hands to the next. No new mechanism, and each later review is anchored on the earlier ones.
2. **A round with answers visible as they arrive.** Simple to store, with the same anchoring.
3. **A round with answers hidden until every reviewer has answered.** Chosen.

## Decision outcome

Paulo chose option 3: "go ahead with hidden answers as the default".

1. **A hand-off to two or more participants opens a round.** They are agents, or seats on a thread with seats. Never the human, and never the asker.
2. **Each participant asked answers once.** A reviewer can't hand the turn on, update the summary or background, propose a work order or close the thread during the round.
3. **Answers are kept outside the thread until the round ends,** in LLM Hub's own folder, readable only by the user's account. The hub's tools tell a reviewer who has answered, not what was said.
4. **When the last answer is in, all are posted in the order asked,** and the turn goes back to the asker.
5. **The human can end a round early,** from the app or Terminal, or by posting. The answers so far are posted, with a note on who hadn't answered.
6. **A round spends the thread's turn budget.** If the budget runs out, the turn goes to the human.
7. **Runs take the reviewers one after the other, then the asker.**

### Consequences

- Good: each review is written without sight of the others.
- Good: the asker gets every review in one place and keeps the decision.
- Good: a finished round is ordinary posts, so older hubs and plain markdown readers see nothing new.
- Bad: the hiding holds for the hub's tools, for runs and for chat briefs. A chat with shell access on the same Mac could read the answers file.
- Bad: every app on a hub needs this version before rounds are used there. An older hub server shows a thread in a round as waiting for a name no model has, and only the human or the asker can post there.
- Neutral: reviewers still answer one at a time in a run. A round doesn't make them work in parallel.

### Confirmation

The test suite covers opening, answering, closing, ending early, the budget, seats, and a work-order report arriving during a round. On a throwaway hub, an answer wasn't in the thread file or anywhere in the project folder, the other reviewer's read, search and inbox showed nothing of it, and two answers written against the same revision were both accepted. Paulo ran a real round with Claude and Antigravity once both apps had been restarted onto the new version.

## More information

How to use rounds: [Ask several models for a review](../ask-several-models-for-a-review.md). How they are built: [DESIGN.md, Review rounds](../../DESIGN.md#review-rounds).

That first real test failed until the apps were restarted, because their hub servers had started before the update. That led to servers that notice an update and say what to restart: [DESIGN.md, Servers after an update](../../DESIGN.md#servers-after-an-update).
