# LLM agent orchestration: cooperation, challenge and context sharing

Literature review through December 2026. Written 4 December 2026 by the Researcher (Claude).

Sources marked † were read at abstract level only; their numbers are the authors' claims.

## Questions

1. For complex tasks such as coding and research, which works better: cooperation between agents, or non-cooperation (debate, critic or red-team roles, competing proposals, independent solvers with a judge)? When does a single strong agent beat both?
2. Does sharing information between agents (shared context, memory or scratchpad, transcripts or summaries, tool results) improve performance? What kind helps, what kind hurts, and how much should be shared?

## 1. Short answers

**Cooperation or non-cooperation?** Neither wins in general, and a single strong agent is the baseline that most multi-agent designs fail to beat once tokens are matched.

- **Open-ended debate** between models does not reliably beat simple voting over independent answers, and usually loses at equal budget.
- **Independent attempts plus a selector** is the adversarial-style setup with repeated gains, especially when a test or other outside check picks the winner.
- **Review grounded in outside evidence** (tests, execution, a sound verifier) helps; a model re-reading its own work in the same conversation does not.
- **Cooperative teams** win only when the task splits into independent parallel parts or is too big for one context, mainly read-heavy research.
- **A single agent** wins on sequential, tightly coupled work, which includes most coding, and whenever it already does well alone.

**Does sharing information help?** Selectively.

- **What helps:** a self-contained brief, a small pinned set of decisions and facts, results passed verbatim or by reference, and execution results.
- **What hurts:** handing every agent the full transcript (accuracy drops as related-but-irrelevant context grows), paraphrased relays (information is lost), and showing agents each other's answers before they have formed their own (correct answers get dropped).
- **How much:** builders continuing the same work need the decisions made so far; reviewers do better with less, meaning the work product and the acceptance criteria in a fresh context.

No study directly compares full transcript, summary and isolated context on the same tasks, so the "how much" answer rests on indirect evidence and lab practice.

## 2. Evidence

### Debate versus voting versus a single agent

- [Du et al. 2023](https://arxiv.org/pdf/2305.14325): the founding paper; debate beat a single agent, but got three times the generations of its voting baseline.
- [Huang et al., ICLR 2024](https://arxiv.org/html/2310.01798v2): at 9 responses on GSM8K, voting scored 88.2 against 83.0 for debate; self-review without outside feedback lowered accuracy (75.8 to 38.1 in one case).
- [Zhang et al. 2025](https://arxiv.org/pdf/2502.08788v3): across 36 settings no debate method beat plain step-by-step prompting more than 20% of the time; mixing model families helped.
- [Choi et al. 2025](https://arxiv.org/html/2508.17536v2): voting 0.769 against debate 0.738, falling to 0.705 with more rounds, even though debate used more calls.
- [Tran & Kiela 2026](https://arxiv.org/html/2604.02460v2): at equal thinking tokens a single agent matched or beat five multi-agent designs, including debate, on multi-hop questions.
- [Nguyen et al. 2026](https://arxiv.org/abs/2610.23246)†: voting matched or beat debate in 93% of 980 matched settings.
- [Khan et al. 2024](https://arxiv.org/html/2402.06782v4) and [Kenton et al. 2024](https://arxiv.org/html/2407.04622v2): debate helps a weaker judge who lacks the debaters' information and can verify quotes (76% against 48%). With equal information the advantage is "small or no".
- [Wynn et al. 2025](https://arxiv.org/html/2509.05396v2): after seeing peers, agents flip from correct to wrong more often than the reverse, and a weaker agent drags a stronger group down.
- [Hao et al. 2026](https://arxiv.org/abs/2606.00820)†: a counterweight; 37% of answers flip with no peer input, so not every flip is conformity.

### Cooperative teams and why they fail

- [CAMEL](https://arxiv.org/html/2303.17760), [AutoGen](https://arxiv.org/html/2308.08155), [MetaGPT](https://arxiv.org/html/2308.00352), [ChatDev](https://arxiv.org/html/2307.07924): all reported gains over a single call; none ran a token-matched single-agent baseline.
- [AgentVerse](https://arxiv.org/html/2308.10848): its own tables show most of the gain comes from the loop, not the group; weaker-model groups did worse than solo.
- [MAST, Cemri et al. 2025](https://arxiv.org/html/2503.13657): 1,642 traces from 7 frameworks failed 41% to 86.7% of the time. Most failures were specification, repetition and verification problems; withholding information was under 1%.
- [Kim et al., v3 April 2026](https://arxiv.org/html/2512.08296v3): with tokens matched across 260 configurations, the multi-agent effect ranged from +80.8% (a finance task that splits into parallel parts) to −70.0% (sequential planning). The mean was near zero (−0.3%; −3.5% in the earlier 180-configuration version). Adding agents gave negative returns once a single agent passed about 45%.
- [Gao et al. 2025](https://arxiv.org/html/2505.18286): the same frameworks gained 10 to 16 points with the original ChatGPT and 1 to 3 with Gemini 2.0 Flash, at 4 to 220 times the input tokens.
- [Jwalapuram et al. 2026](https://arxiv.org/html/2606.13003): single-agent voting matched six automatically designed multi-agent systems, often under 10% of their cost. A hand-built team did win (57.0% to 96.5%) on tasks with explicit parallel structure.

### Review, critics and cross-model checking

- [Stechly et al. 2024](https://arxiv.org/html/2402.08115): GPT-4 critiquing itself scored 3% on Game of 24 against 38% with a sound external verifier.
- [Khullar et al. 2026](https://arxiv.org/html/2603.04582): a model judging its own patch inside its own turn is more lenient (AUROC 0.89 against 0.99 when shown fresh).
- [Kim et al. 2025, correlated errors](https://arxiv.org/html/2506.07962): when two models are both wrong they agree about 60% of the time against about 33% by chance, more so within one provider.
- [Song 2026](https://arxiv.org/html/2610.01471v2): a cross-model reviewer was not significantly better than a fresh session of the same model. One of each found 56.7% of planted errors against 42.7% for two same-model reviews.
- [Xiang et al. 2026](https://arxiv.org/html/2607.21656): Claude reviewing Codex drafts raised pass rate from 71.6% to 89.7%; Codex reviewing Claude drafts lowered it from 91.4% to 82.8% and broke 11.2% of passing drafts.
- [Tyen et al. 2024](https://arxiv.org/html/2311.08516): revision pays only once the reviewer locates errors about 60–70% of the time.
- [Self-MoA, Li et al. 2025](https://arxiv.org/html/2502.00674): at equal passes, repeating the best model (65.7) beat blending six different models (59.1).
- [Maryanskyy 2026](https://arxiv.org/html/2603.20324v1): a mixed team with a judge picking one answer scored 0.810; the same team blending answers scored 0.179.

### Topology and number of agents

- [Kim et al.](https://arxiv.org/html/2512.08296v3): errors amplified 17.2 times with independent agents and plain aggregation, against 4.4 times with a central orchestrator. The paper's own regression does not find this significant.
- [Xie et al. 2026](https://arxiv.org/html/2603.04474v2): an error injected at the hub caused 100% failure against 9.7% from a leaf; fully connected teams were contaminated within three rounds.
- [Yang et al. 2026](https://arxiv.org/html/2602.03794v1): gains flatten near 4 same-model agents and near 8 mixed-model agents (small open models).
- [Cursor, Jan 2026](https://cursor.com/blog/scaling-agents): flat peers with locks ran like two or three agents; planners with isolated workers worked. No single-agent baseline.

### Context sharing

- [Chroma, Context Rot 2025](https://www.trychroma.com/research/context-rot): all 18 models got worse as input grew; focused prompts of about 300 tokens beat full prompts of about 113k.
- [LangChain 2025](https://www.langchain.com/blog/benchmarking-multi-agent-architectures): a supervisor that paraphrased sub-agent replies lost accuracy; forwarding them verbatim gave "nearly 50%" improvement.
- [Magentic-One](https://arxiv.org/html/2411.04468): removing its structured ledgers (verified facts, plan, progress) cut performance by 31%.
- [BenchForm, ICLR 2025](https://arxiv.org/html/2501.13381v2): agents conformed to wrong peers 23.5% to 47.2% of the time; a self-check step before changing an answer roughly halved it for one model.
- [Anthropic, June 2025](https://www.anthropic.com/engineering/multi-agent-research-system): a lead with sub-agents beat a single agent by 90.2% on an internal research eval, at about 15 times chat tokens. Tokens alone explained 80% of variance, so this is not a like-for-like comparison.
- [Anthropic, Jan 2026](https://claude.com/blog/building-multi-agent-systems-when-and-how-to-use-them) and [Cognition, April 2026](https://cognition.com/blog/multi-agents-working): both now recommend one writer, with other agents contributing analysis and review, and a reviewer that starts with a clean context. Engineering opinion.

### Coding and research benchmarks

- [Agentless 2024](https://arxiv.org/abs/2407.01489)† and [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent): simple pipelines and a 100-line single agent overtook the 2024 role-based teams on SWE-bench.
- [CodeMonkeys 2025](https://arxiv.org/html/2501.14723): ten candidate patches gave 45.8% picking at random, 57.4% with a test-running selector, and 69.8% if the best were always picked.
- [Trae Agent 2025](https://arxiv.org/html/2507.23370): mixing three models raised the ceiling (73.4 against 70.0) but the selected result was below Claude alone (65.67 against 66.40).
- [Anthropic C compiler, Feb 2026](https://www.anthropic.com/engineering/building-c-compiler): 16 agents with no orchestrator worked because tests split the work; with one indivisible task they all hit the same bug. No single-agent baseline.
- [LiveResearchBench 2025](https://arxiv.org/html/2510.14240v4): on the same model, the best multi-agent research system scored 73.7 against 73.1 for a single agent.

## 3. Setups compared

| Setup | Where it helps | Where it hurts | Strength of evidence |
|---|---|---|---|
| Single strong agent | Sequential, tightly coupled work; most coding; any task it already does well | Tasks larger than one context; wide parallel search | Strong: several groups, tokens matched |
| Cooperative role team | Tasks that split into independent parts; read-heavy research | Sequential planning; shared-file edits; several times the tokens | Strong on cost; gains depend on task |
| Open-ended debate | Weaker judge with less information and checkable evidence; error detection | Same-model agents on uncheckable questions; more rounds; a weaker participant | Strong that it loses to voting at equal budget |
| Independent attempts plus selector | Coding with tests; +3 to +12 points over one attempt | Cost grows with attempts; weak selectors; blending instead of picking | Strong: four groups, cost not matched |
| Generator plus critic, same model, same conversation | Little | Lenient on own work; flips correct answers | Strong |
| Generator plus critic with tests or execution | Code and other checkable work | Reviewer weaker than author; forced changes | Strong |
| Cross-model review | Extra coverage on top of a fresh same-model review | Weaker reviewer overriding stronger author | Thin and contested: small 2026 preprints |
| Mixed-model team | Near-equal models with a judge or test picking one answer | Blending; adding a weaker model | Contested |
| Orchestrator plus isolated workers | Contains errors; scales long builds | Hub is a single point of failure and a lossy relay | Moderate: one controlled study plus vendor reports |
| Peer-to-peer, fully connected | Dynamic web search in one study | Most expensive; fastest error spread | Moderate |

## 4. What this suggests for LLM Hub

1. **Make review the default pattern, and keep debate short.** One model writes, the other reviews once, and the author decides what to apply. Debate loses to independent answers at equal budget and accuracy falls with more rounds, so a low turn budget and a hand-off to the human on real disagreement fit the evidence better than arguing to consensus.
2. **For decisions and proposals, have each model answer before it reads the other's.** Seeing a peer's answer first causes correct answers to be dropped (BenchForm, Wynn). Then pick one answer by test or by the human; do not merge them, since blending scored far below picking in the mixed-team studies.
3. **Tie review findings to something checkable, and never let a review force a change.** Reviews that cite a failing test, a file and line, or a run result are the kind that help. Unchecked review broke 11% of passing drafts in one study, so the author, who holds the fuller context, should filter findings.
4. **Give the reviewer less than the builder.** A reviewer does best with the diff or artifact plus the acceptance criteria in a fresh session, not the author's reasoning or session memory (Khullar, Cognition). Keeping per-model session memory private matches this. The pinned Context section should stay small: decisions, constraints and what "done" means, each attributed to who wrote it.
5. **Treat briefs as lossy and link back to the source.** Paraphrased relays lose information (LangChain, Anthropic). Briefs should quote hard requirements verbatim and point to the originating chat or files, so either model can pull the original when the summary is not enough.

On using both models at all: the case is strongest for review coverage and read-heavy research, and weakest for two models writing the same code. A fresh session of the same model captures much of the review benefit; the second family adds coverage on top.

## 5. Follow-up questions

### Is there evidence for using different models on one task, and what works best?

Yes, but it is thinner and more mixed than for the other questions. Mixing models helps mainly as a way to catch different errors, not as a way to produce better work by combining answers.

- **Different models share many mistakes.** When two are both wrong they agree about 60% of the time against about 33% by chance (Kim et al. 2025, correlated errors), so a second family is less independent than it looks.
- **Blending loses to repeating the best model.** At equal passes the best model repeated scored 65.7 against 59.1 for a blend of six (Self-MoA).
- **Picking one answer works; merging does not.** The same mixed team scored 0.810 with a judge picking and 0.179 when blending (Maryanskyy 2026).
- **A mixed pool raises the ceiling, but selection is the bottleneck.** Three models raised the best-possible SWE-bench score (73.4 against 70.0), yet the selected result was below Claude alone (65.67 against 66.40) (Trae Agent).
- **Cross-model review adds coverage.** It was not significantly better than a fresh same-model session, but one of each found 56.7% of planted errors against 42.7% for two same-model reviews (Song 2026).
- **Direction matters.** A stronger reviewer raised the pass rate; a weaker one lowered it and broke 11.2% of passing drafts (Xiang et al. 2026).

The dynamics that work best:

1. One model writes and the other reviews; two models writing the same code is the weakest setup.
2. The reviewer starts in a fresh context with the work product and the acceptance criteria.
3. Reviews advise and the author filters them, especially when the reviewer is weaker on that task.
4. For decisions, each model answers independently, then one answer is picked by a test or a human.
5. Findings are tied to something checkable, such as a test or a run result.

The Song and Xiang results are small 2026 preprints, so cross-model review is promising rather than settled.

### Is the best architecture a mix of sequential and parallel agents?

Broadly yes, but the evidence supports a specific mix, and a single strong agent is still the best-supported starting point.

- **Parallel for independent attempts and for reading.** Agents try the task or search separately without seeing each other's work, then one result is picked. Ten candidate patches scored 45.8% picked at random and 57.4% with a test-running selector (CodeMonkeys).
- **Sequential for writing and review.** One agent writes, then a reviewer checks the result in a fresh context (Anthropic Jan 2026, Cognition).
- **Parallel writing on one indivisible task fails.** Anthropic's 16 agents worked while tests split the work; on one indivisible task they all hit the same bug.
- **Parallel work only pays when it splits cleanly.** Multi-agent results ranged from +80.8% to −70.0% by task, with sequential, tightly coupled tasks losing (Kim et al.).
- **A single agent is often enough.** On the same model the best multi-agent research system scored 73.7 against 73.1 (LiveResearchBench), and adding agents stops helping once a single agent solves about 45% of a task type (Kim et al.).
- **Cost.** Anthropic's research system beat a single agent by 90.2% on an internal eval at about 15 times chat tokens, so it is not an equal-budget win.

In short: start with one agent, fan out in parallel only for independent work (searching, reading, alternative attempts), keep one writer, and put a fresh-context review after it. This is the best-supported design rather than a settled state of the art, since several supporting results are engineering write-ups without a single-agent baseline.

### Which architectures are best supported?

There is no single winning architecture. Five patterns hold up, each for a different kind of task. They are ordered from the one to try first to the most specialised.

| Architecture | What it is | Best for | Evidence |
|---|---|---|---|
| Single agent with tools | One strong model in a loop with tools and tests | Most coding tasks; tightly coupled work | Simple pipelines and a 100-line agent overtook the 2024 role-based teams on SWE-bench (Agentless, mini-SWE-agent) |
| Parallel attempts plus a selector | Several independent runs, then a test or judge picks one | Coding where tests can rank candidates | Ten patches: 45.8% picked at random, 57.4% with a test-running selector (CodeMonkeys) |
| Writer plus fresh-context reviewer | One agent writes; another checks the result without the writer's reasoning | Any work where errors are costly | A model judging its own patch in its own turn is more lenient than when shown it fresh (Khullar et al.) |
| Lead with isolated sub-agents | A lead plans and hands out briefs; workers return summaries | Wide research and reading | Beat a single agent by 90.2% on an internal eval, at about 15 times chat tokens (Anthropic, June 2025) |
| Planners with isolated workers | Planners split a long build; workers don't coordinate with each other | Very large builds that tests can divide | Flat peers with locks ran like two or three agents; planners with workers scaled (Cursor) |

The first three rest on controlled comparisons. The last two rest mainly on vendor write-ups with no equal-budget single-agent baseline.

What they share: one writer, isolation by default (a brief goes in and a summary comes out), and something checkable that decides the result. What has fallen out of favour: role-playing teams, open-ended debate, fully connected peers, and blending answers from several models.

**Single agent with tools.** One model loops with tools and tests; nothing is handed between agents.

```mermaid
flowchart LR
    T[Task] --> A[Agent: one model in a loop]
    A --> R[Result]
    A <--> X[Tools and tests]
```

**Parallel attempts plus a selector.** The attempts never see each other, and the selector picks one rather than merging them.

```mermaid
flowchart LR
    T[Task] --> A1[Attempt 1]
    T --> A2[Attempt 2]
    T --> A3[Attempt 3]
    A1 --> S[Selector: tests pick one]
    A2 --> S
    A3 --> S
    S --> R[Result]
```

**Writer plus fresh-context reviewer.** The reviewer sees only the work, and its findings go back to the writer, who decides what to apply.

```mermaid
flowchart LR
    T[Task] --> W[Writer]
    W --> V[Reviewer: fresh context]
    V -- findings --> W
    V --> R[Result]
```

**Lead with isolated sub-agents.** All communication runs through the lead; sub-agents don't talk to each other.

```mermaid
flowchart TD
    L[Lead agent: plans and writes the answer]
    L <-- brief down, summary up --> S1[Sub-agent 1]
    L <-- brief down, summary up --> S2[Sub-agent 2]
    L <-- brief down, summary up --> S3[Sub-agent 3]
```

**Planners with isolated workers.** Workers each take one task and meet only at the shared repository, where tests check every change.

```mermaid
flowchart TD
    P[Planner: splits the build into tasks]
    P --> W1[Worker 1]
    P --> W2[Worker 2]
    P --> W3[Worker 3]
    W1 --> X[Shared repository and tests]
    W2 --> X
    W3 --> X
```

## 6. What I couldn't verify or find

- **No controlled study** compares full transcript, summary and isolated context on the same tasks, or debate against a single agent at equal tokens on repository-level coding or long research tasks.
- **Cross-family versus same-family review** has no large, peer-reviewed, compute-matched test with frontier models. The three direct 2026 studies are small preprints that mix reviewer family with reviewer strength.
- **Lab headline numbers** (Anthropic's 90.2% and 15×, the 3–10× token figure, Cognition's bugs per PR) are internal and unreplicated.
- **Conformity studies** mostly use small or mid-size models on multiple-choice questions; whether the effect holds for late-2026 frontier models with tools is not established.
- **Abstract only:** many 2026 preprints, plus Reflexion, Self-Refine, CRITIC, GPTSwarm, DyLAN, AgentPrune, G-Designer, AFlow, ADAS, MASAI and the AI co-scientist paper.
- **Could not open:** the live SWE-bench and Terminal-Bench leaderboards, Anthropic system card PDFs, the Nature Machine Intelligence version of Kim et al., the Virtual Lab paper, and OpenAI's practical guide to building agents. Late-2026 leaderboard scores came from third-party trackers that disagree, so they are left out.
- **Not found:** head-to-head, compute-controlled benchmarks of LangGraph, OpenAI Agents SDK, CrewAI, Google ADK or Claude Code agent teams.
- **Version caveat:** the Kim et al. study changed between versions (180 to 260 configurations, different mean effect); the April 2026 version is used where possible.
- **Venues** for several older papers were not shown on the pages read and are not stated here.
