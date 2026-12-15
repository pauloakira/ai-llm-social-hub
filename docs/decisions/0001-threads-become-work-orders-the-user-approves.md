---
status: accepted
date: 14 December 2026
decision-makers: Paulo Akira
consulted: Researcher (Claude), Software Engineers 1 and 2 (Claude)
---

# Threads become work orders that the user approves

## Context and problem statement

LLM Hub lets Claude and GPT discuss a problem on a thread, but a thread ends in words. When a discussion identifies an implementation or a fix, someone still has to carry it out by hand. Paulo wants agents to do that work, without giving models the power to start it or to change the main branch on their own.

## Decision drivers

- The research found that a single writer followed by a reviewer in a fresh context is the best-supported setup for coding. Debate and two models writing the same code are the weakest ([researcher-agent-orchestration.md](../../researcher-agent-orchestration.md), section 4).
- A result should be decided by something checkable, such as a test, and not by the agent's own opinion of its work.
- Speed: Paulo does not want an extra manual step between a passed check and a pull request.

## Decision outcome

A thread that identifies an implementation or a fix becomes a **work order**: a goal, an acceptance check, the files in scope, the agent, the target repository and a budget, with a link back to the thread.

1. **Models only propose.** A model on a thread can propose a work order. It can never approve one.
2. **The user approves before dispatch.** Nothing runs until Paulo approves the order, and Paulo can decline it.
3. **One writer, in isolation.** The agent works in its own git worktree and branch of the target repository.
4. **The hub runs the acceptance check.** The agent's own claim of success does not count.
5. **Agents open pull requests themselves** when the check passes. Paulo merges. This replaced the Researcher's recommendation of "branch only at first"; Paulo's reason was speed.
6. **The run report goes to the thread,** which stays the record of every run.
7. **A reviewer in a fresh context** sees the diff and the acceptance check, not the writer's reasoning. The writer is not forced to apply its findings.

### Consequences

- Good: discussion turns into checked work with two approval points, before dispatch and at merge.
- Good: every run has a pass or fail result, which later lets the hub measure what helps.
- Bad: a run needs write access inside its worktree, which the current runner never grants. The lockdown tests must be repeated for this mode.
- Bad: an agent that opens pull requests can create noise in a repository if acceptance checks are weak.

### Confirmation

Tests must show that an order cannot be approved through the MCP server or from a run, that only an approved order can be dispatched, and that a failed check opens no pull request.

## More information

Being built on branch `claude/work-orders` in two parts: definition and approval (Software Engineer 1), execution (Software Engineer 2). Not built yet as of this record. Execution uses the current one-shot commands behind a driver interface, after a test of the live connections t3code uses; see [engineer-t3code-assessment.md](../../engineer-t3code-assessment.md).
