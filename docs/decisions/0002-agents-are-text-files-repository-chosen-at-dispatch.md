---
status: accepted
date: 14 December 2026
decision-makers: Paulo Akira
consulted: Researcher (Claude)
---

# Agents are text files, and the repository is chosen at dispatch

## Context and problem statement

Paulo first imagined "synthetic teams" with job titles: Coder, Data, Product, Design. Work orders need agents to dispatch to, so the hub needs a definition of what an agent is and what ties it to a repository.

## Decision drivers

- Role labels without a written procedure gave no gain in the studies the Researcher found, while real settings (tools, permissions, model, budget) did ([researcher-agent-tools-landscape.md](../../researcher-agent-tools-landscape.md), section 7).
- Markdown agent files with a header block work across several vendors' tools.
- Users lost their work in closed visual builders that did not keep definitions as files.

## Considered options

- Agents defined by job title.
- Agents defined by context, with the repository fixed in each agent.
- Agents defined by context, with the repository chosen at each dispatch.

## Decision outcome

Chosen option: agents defined by context, with the repository chosen at each dispatch.

1. An agent is a **plain text file**: a header (name, which model runs it, default repository, optional budget) and instructions.
2. Agents are **split by context**, meaning the folder or repository they work in, not by job title.
3. A **default agent** ships with the hub. Users can define their own.
4. The **repository is chosen at each dispatch.** The agent file gives a default, and the user can change it when approving the work order.

### Consequences

- Good: one agent definition serves several repositories, and the files can be read, versioned and reused in other tools.
- Bad: the target repository becomes part of every approval, so a wrong choice at dispatch is possible. The approval card must show it clearly.
- Not decided: a team of named roles on one thread (Product, Design and so on). The engineers' advice is a role assignment per thread, added later if needed ([engineer-openclaw-grok-assessment.md](../../engineer-openclaw-grok-assessment.md)).

### Confirmation

The approval screen and `llm-hub order show` must display the repository and agent before approval, and let the user change both.

## More information

The memory report notes one counter-signal: some skills may only make sense for one job. If that shows up in practice, add a per-agent notes file then ([0003](0003-memory-is-plain-files-approved-before-saving.md)).
