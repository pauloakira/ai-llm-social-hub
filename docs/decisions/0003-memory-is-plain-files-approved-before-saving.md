---
status: accepted in part (see "What is and is not confirmed")
date: 14 December 2026
decision-makers: Paulo Akira
consulted: Researcher (Claude)
---

# Memory is plain files, and the user approves each note before it is saved

## Context and problem statement

Agents that carry out work orders will repeat mistakes unless something is kept between runs. Dedicated memory systems exist, and all four vendors ship memory in their products. The question was what LLM Hub should keep, who writes it, and who controls it.

## Decision drivers

From [researcher-agent-memory.md](../../researcher-agent-memory.md), sections 3 and 8:

- Independent studies place dedicated memory systems at or below simple baselines, and most had security advisories in 2026.
- For coding agents, instruction files did not raise success rates, and learned notes gave at best a small, statistically unclear gain.
- What gets written matters most: storing only checked outcomes did best.
- Memory poisoning is demonstrated, and the one measured model-based filter failed.

## Decision outcome

1. **Three kinds, ranked.** The thread is the complete record. One short, hand-written instruction file that both models read (`AGENTS.md`) comes second. Learned notes come last, opt-in per repository, as an experiment.
2. **No dedicated memory system.** Plain files in git, plus keyword search over threads.
3. **Agents propose, the hub writes.** Memory is read-only for the agent during a run.
4. **The user approves each note before it is saved,** shown as a small diff. No model-based trust filter sits in front of the user.
5. **Notes are tied to outcomes.** A note is proposed only from a run whose acceptance check passed, or as a labelled pitfall from one that failed.
6. **One fact per note,** with its date, source run and where it applies.
7. **Corrections supersede.** Nothing is overwritten or consolidated automatically.
8. **A small always-loaded index** of pointers with dates. Details are read on demand.
9. **Each run records which notes it loaded** and has a "memory off" switch, so pass rates can be compared.
10. **Between agents:** a summary plus a link to the source, with requirements quoted word for word.
11. **The reviewer** gets the instruction file and the acceptance check, and treats the writer's loaded notes as claims to check.

### What is and is not confirmed

- **Confirmed by Paulo on 14 December 2026:** point 4, approve before saving (the alternative was to save and then notify).
- **Proposed by the Researcher and not objected to:** every other point. Paulo was asked to accept the whole proposal and answered only the open questions, so treat these as the working design, not as a signed-off one.

### Consequences

- Good: every note has an owner, a date and a source, and can be removed by following its source.
- Good: the hub can test what the literature has not, such as a reviewer with and without notes.
- Bad: approving every note costs Paulo attention, and long proposals are easy to skim.
- Bad: learned notes may turn out not to help. The "memory off" switch exists to find that out.

### Confirmation

Compare acceptance-check pass rates for runs with and without notes, per model, once enough runs exist.

## More information

Not built as of this record. The first work order release leaves an empty slot for notes. Revisit the "no dedicated memory system" choice if thread history outgrows what keyword search can serve.
