# Agent memory: what to store, what the evidence supports and what LLM Hub should build

Literature and product review through 13 December 2026. Written 13 December 2026 by the Researcher (Claude). Fourth in a series with researcher-agent-orchestration.md (how several agents work together), researcher-agent-architecture.md (what is inside one agent) and researcher-agent-tools-landscape.md (which orchestration tools exist). This report stands on its own.

Sources marked † were not read in full (abstract, search snippet, secondary summary or third-party mirror only); treat their claims as less certain.

"Self-reported" means the figure comes from the authors or vendor of the system being scored. "Independent" means a party with no stake in that system ran it. "Competitor" means a rival vendor ran it. Most headline memory scores are self-reported.

The company formerly called xAI was renamed in 2026 (its own pages now say "SpaceX Super Intelligence" or "SpaceXSI", and one wiki says "SpaceXAI"†). I write "xAI" throughout for readability ([Grok news](https://grok.com/news/grok-build-memory), [Latent Space wiki](https://latent.space/wiki/spacexai-c077decc/)†).

## Questions

How should memory work for LLM agents as of December 2026?

1. What kinds of memory exist, and which architectures does the literature propose?
2. What does independent evidence say about whether and when memory helps or hurts, including for coding agents?
3. How do Anthropic, OpenAI, Google and xAI implement memory in their products?
4. Which memory tools and frameworks exist to reuse, and what state are they in?
5. What are the risks (poisoning, staleness, privacy), and how should memory be shared between agents and shown to users?
6. What does this suggest for LLM Hub?

## 1. Short answers

Sources for every point are linked in sections 2 to 8.

**What kinds of memory exist, and which architectures?**

- **Three vocabularies coexist.** The cognitive split (working, episodic, semantic, procedural), the substrate split (in the weights or outside them), and since December 2025 a "forms, functions, dynamics" scheme. The 2025 and 2026 surveys agree that memory is better described by its operations: write, manage (consolidate, update, forget) and read.
- **Five families of design.** An append-only stream with scored retrieval; agent-edited tiers and blocks; LLM-extracted facts in a vector or graph store; temporal knowledge graphs; and 2026 hybrids that keep a raw timeline, add a structured view, and consolidate in the background.
- **The direction of travel** is away from destructive updates and towards append-only records with dates and provenance. Forgetting is the least developed and least tested part.

**Does memory help?**

- **When the history fits in the context window, a plain full-context baseline matches or beats dedicated memory systems on accuracy.** Memory systems win on tokens and latency. This shows in Mem0's own table.
- **Independent studies rank dedicated memory systems below simple baselines.** One ranks them below long context and BM25; another finds eleven systems below naive retrieval on LongMemEval-s for all three backbones.
- **For coding agents the independent evidence is mixed to negative.** Repository instruction files did not raise success rates in the largest study and raised cost. Off-the-shelf memory systems scored at or below memory-off in eleven of twelve pairings. Verified, compressed experience gave 0.0 to +4.5 points, none statistically clear.
- **Memory hurts** when it stores unvetted outcomes, returns bulky or irrelevant items, or holds outdated facts. Agents tend to follow a retrieved memory even when it is wrong.
- **What to write matters most.** Storing only human-checked outcomes beat storing everything by about 15 to 25 points in one independent study (GPT-4o-mini, four non-coding agents). Updating and conflict handling are broken in every system tested.

**How do the four vendors do it?**

- **Coding agents from all four use plain markdown files**: human-written instruction files loaded whole, plus model-written notes with a short always-loaded index and details read on demand.
- **Chat assistants and Google's Memory Bank hold records or summaries on the vendor's side.**
- **Writing moved from the user, to the model, to background consolidation jobs** ("dreams" at Anthropic and xAI, a second phase at OpenAI).
- **Only one product documents a human approval gate on what a shared memory learns**: xAI's Team Bot.

**Which tools can be reused?**

- **The category is crowded and unsettled.** Mem0, Hindsight, Graphiti (Zep), Cognee and Supermemory are active. Memary, Memobase, the Zep community edition, the old Letta server and ByteRover are dormant, retired or archived.
- **Most active projects had security advisories in 2026**, and tenant isolation is the recurring failure.
- **There is no neutral leaderboard and no adopted portability standard.** The nearest thing to a shared pattern is markdown files in a directory with a small `MEMORY.md` index.

**What are the risks, and how should memory be shared and shown?**

- **Poisoning is demonstrated** in research agents, consumer assistants and coding agents. Headline success rates fall sharply once the memory already holds legitimate records. The one tested LLM-based write gate failed.
- **The best-supported defences are not model-based**: scoping, file-system write protection, review of instruction files, provenance, snapshots and rollback.
- **Sharing: private working context plus a shared written record** is the synthesis the evidence allows. Controlled evidence is thin.
- **Users are surprised by what assistants remember** and want control at the moment a memory is created, which most products do not offer.

**What does this suggest for LLM Hub?** (my inference; details in section 8)

- **Supported:** plain dated files with the run they came from; the thread as the raw record; memory scoped to the repository; user approval of memory changes; no LLM gate on writes.
- **Weakened:** the value of instruction files for success rates; the value of learned notes for coding; the always-loaded index as a neutral choice; summaries as the only thing passed between agents.
- **Untested:** repository-scoped against role-scoped memory; a reviewer that shares memory with the writer; approve-before-save against notify-after-save.

## 2. Kinds of memory and the architectures proposed

### Taxonomies

- **The cognitive split.** CoALA (peer-reviewed, TMLR) proposed modular memory for language agents and is the usual source for the working, episodic, semantic and procedural split ([arXiv 2309.02427](https://arxiv.org/abs/2309.02427)). An April 2024 survey noted that earlier work was scattered with no unified comparison ([arXiv 2404.13501](https://arxiv.org/abs/2404.13501)).
- **Operations instead of stores.** A May 2025 survey names six operations: consolidation, updating, indexing, forgetting, retrieval and condensation ([arXiv 2505.00675](https://arxiv.org/abs/2505.00675)). A March 2026 survey calls memory a "write, manage, read" loop and classifies control as heuristic rules, the agent's own tool calls, or a learned policy ([arXiv 2603.07670](https://arxiv.org/html/2603.07670v1)).
- **Forms, functions, dynamics.** A 47-author survey (December 2025, preprint) says long-term and short-term labels "have proven insufficient". Its forms are token-level, parametric and latent; its functions are factual, experiential and working ([arXiv 2512.13564](https://arxiv.org/abs/2512.13564)).
- **Substrate, mechanism, subject.** A 60-author survey (TMLR, Survey Certification) adds who the memory is about: the user (personalisation) or the agent (experience). It concludes that memory management is becoming a trainable capability ([arXiv 2602.06052](https://arxiv.org/abs/2602.06052)).
- **Where the surveys agree.** "Long context is not memory"; retrieval quality, not storage capacity, is the bottleneck; "Nobody evaluates forgetting well"; most teams should start with context plus retrieval and add learned control only when data justifies it ([arXiv 2603.07670](https://arxiv.org/html/2603.07670v1)).

```mermaid
flowchart LR
  subgraph Kinds
    W[Working memory: the context window]
    E[Episodic: what happened, raw record]
    S[Semantic: facts and preferences]
    P[Procedural: how to do tasks, skills]
  end
  subgraph Operations
    WR[Write]
    MG[Manage: consolidate, update, forget]
    RD[Read: retrieve and inject]
  end
  E --> WR
  WR --> S
  WR --> P
  S --> MG
  P --> MG
  MG --> RD
  RD --> W
```

### The five families

All results in this table are self-reported by each system's authors unless a row says otherwise.

| Family | Example | What it stores and how it updates | Reported result |
|---|---|---|---|
| Stream with scored retrieval | Generative Agents (preprint) | Timestamped observations, reflections and plans. Retrieval scores recency, importance and relevance. Nothing is deleted | Believability, 100 human evaluators, TrueSkill: full 29.89; no reflection 26.88; no memory, planning or reflection 21.21 ([ar5iv 2304.03442](https://ar5iv.labs.arxiv.org/html/2304.03442)) |
| Stream with decay | MemoryBank (preprint) | Logs, daily summaries and a user portrait. Ebbinghaus-style decay reinforced on recall, which the authors call "exploratory and highly simplified" | Own simulated test only ([ar5iv 2305.10250](https://ar5iv.labs.arxiv.org/html/2305.10250)) |
| Agent-edited tiers | MemGPT, now Letta (preprint) | A fixed in-context block the model edits by function call, a message queue with a recursive summary, and external recall and archival stores | Deep Memory Retrieval accuracy: GPT-4 Turbo 35.3% alone, 93.4% with MemGPT ([ar5iv 2310.08560](https://ar5iv.labs.arxiv.org/html/2310.08560)) |
| Extracted facts, vector store | Mem0 (2025 preprint) | An LLM extracts facts, then picks ADD, UPDATE, DELETE or NOOP against the 10 most similar memories | LoCoMo, GPT-4o-mini, LLM judge: Mem0 66.88, graph variant 68.44, **full context 72.90** ([arXiv 2504.19413](https://arxiv.org/html/2504.19413)) |
| Linked notes | A-MEM (NeurIPS 2025) | Zettelkasten-style notes; an LLM links new notes and rewrites neighbours. No forgetting | LoCoMo multi-hop F1, GPT-4o-mini: 27.02 against MemGPT 26.65 ([arXiv 2502.12110](https://arxiv.org/html/2502.12110)) |
| Temporal knowledge graph | Zep / Graphiti (preprint) | Episodes, entities with fact edges, and communities. Each edge has four timestamps; a contradicted fact is marked invalid, not deleted | LongMemEval_S, gpt-4o: Zep 71.2% against full context 60.2% ([arXiv 2501.13956](https://arxiv.org/html/2501.13956)) |
| Associative graph | HippoRAG 2 (ICML 2025) | Knowledge graph plus Personalized PageRank, with passages integrated | 7% better on associative memory tasks than a state-of-the-art embedding model†; notes that earlier graph RAG did worse than vector RAG on basic recall ([arXiv 2502.14802](https://arxiv.org/abs/2502.14802)) |
| Memory as an OS resource | MemOS (preprint) | "MemCubes" with origin, time-to-live, version chain and rollback; text, activation and parameter memory | Claims first place on four benchmarks; I did not extract figures ([arXiv 2507.03724](https://arxiv.org/html/2507.03724)) |
| Offline consolidation | LightMem (ICLR 2026) | Appends with timestamps at run time; de-duplicates and abstracts offline | LongMemEval-S, GPT-4o-mini: 68.64 online, 67.07 after the offline update ([arXiv 2510.18866](https://arxiv.org/html/2510.18866)) |
| Text log in the prompt | Mastra Observational Memory (vendor) | An Observer writes dated observations; a Reflector condenses them. No per-turn retrieval | LongMemEval_S, gpt-4o judge: 94.87% with gpt-5-mini, 84.23% with gpt-4o ([Mastra](https://mastra.ai/research/observational-memory)) |
| Timeline plus graph plus curated notes | Agent Zero Memory (preprint) | Every item has an origin, a fixed timestamp and an evidence pointer. Corrections are new dated entries | LongMemEval 95.60% with gpt-5.5 ([arXiv 2608.29606](https://arxiv.org/html/2608.29606)) |
| Episodic plus relational, consolidated | Microsoft (Oct 2026 preprint) | Per-session records plus timestamped tuples; offline clustering then LLM merge or delete | LoCoMo, gpt-4.1-mini: 0.902 against **full context 0.913** ([arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)) |

Four points from the table matter more than any single score.

- **Papers contain internal inconsistencies.** A-MEM's text claims "at least two times better" on multi-hop where its table shows 27.02 against 26.65 ([arXiv 2502.12110](https://arxiv.org/html/2502.12110)). LightMem's abstract claims up to 7.7% on LongMemEval, which I could not match to a row, and its accuracy falls after consolidation ([arXiv 2510.18866](https://arxiv.org/html/2510.18866)).
- **Part of the 2026 jump is the answering model.** Mastra's score moves from 84.23% to 94.87% by changing only the model ([Mastra](https://mastra.ai/research/observational-memory)).
- **Independent re-runs do not reproduce vendor rankings.** A 12-system benchmark (PVLDB 2026, Qwen3.5 backbones, GPT-5.4-mini judge) found no method won everywhere, and says "Retaining raw dialogue context matters. Graph triples alone can lose information" ([arXiv 2604.01707](https://arxiv.org/html/2604.01707v3)). A second re-run found token F1 and an LLM judge rank systems differently (A-Mem F1 0.116, judge 0.480 to 0.512) ([arXiv 2602.19320](https://arxiv.org/html/2602.19320v1)).
- **The 2026 leaders share one recipe** (my inference from the rows above): keep a raw timeline, add a second structured view, consolidate in the background, and never overwrite destructively.

### Procedural memory: learning to do tasks better

- **Skill libraries and insights (2023).** Voyager kept executable code as skills ([arXiv 2305.16291](https://arxiv.org/abs/2305.16291)†). ExpeL kept a voted list of insights and removed an insight when its score reached zero; self-reported with gpt-3.5-turbo, ALFWorld success rose from 40.0 (ReAct) to 59.0 ([ar5iv 2308.10144](https://ar5iv.labs.arxiv.org/html/2308.10144)).
- **Workflows (2024).** Agent Workflow Memory induces reusable workflows from past runs and only ever adds. Self-reported with gpt-4-0613: WebArena success 35.5% against 23.5% for BrowserGym and 33.0% for hand-written workflows ([arXiv 2409.07429](https://arxiv.org/html/2409.07429)).
- **Strategy items from successes and failures (2025).** ReasoningBank (Google, ICLR 2026) stores short strategy items, including pitfalls from failed runs. Self-reported: WebArena 48.8 against 40.5 with no memory (Gemini-2.5-flash); SWE-Bench-Verified 38.8 against 34.2 (Gemini-2.5-flash) and 57.4 against 54.0 (Gemini-2.5-pro). In its re-run, AWM got worse when failures were added (44.4 to 42.2) and scored below no memory with Claude-3.7-sonnet (40.8 against 41.7) ([arXiv 2509.25140](https://arxiv.org/html/2509.25140)).
- **Small deltas, not rewrites.** ACE (ICLR 2026) keeps a "playbook" of bullets with helpful and harmful counters and merges small deltas with non-LLM logic. It documents "context collapse": a rival method's context of 18,282 tokens at accuracy 66.7 was rewritten to 122 tokens and accuracy fell to 57.1, below the 63.7 baseline with no adaptation. Self-reported on AppWorld with DeepSeek-V3.1: 59.4 against 42.4 for the base agent. Without labels, online ACE scored below the base on one finance task (67.3 against 70.7) ([arXiv 2510.04618](https://arxiv.org/html/2510.04618)).
- **Skills in 2026.** SkillsBench (preprint, 87 tasks, 18 model and harness configurations) reports that curated skills raise the average pass rate from 33.9% to 50.5%, and that focused skills beat larger bundles ([arXiv 2602.12670](https://arxiv.org/abs/2602.12670)†). AFTER (preprint) reports that some skills specialise to a role and lose effect when transferred ([arXiv 2606.23127](https://arxiv.org/abs/2606.23127)†). SkillGLoW (preprint) admits a skill only if real execution shows no degradation ([arXiv 2609.02217](https://arxiv.org/abs/2609.02217v1)†).
- **Three rules recur across groups** (my inference): learn from failures as labelled pitfalls, update by small itemised deltas, and gate new entries on evidence that they do not hurt. I found no independent replication of ACE or ReasoningBank.

### Updating, consolidation and forgetting

- **Four conflict strategies.** Delete on contradiction (Mem0 in 2025); mark invalid with timestamps (Zep, Mem0's graph variant); append only and resolve at read time (Generative Agents, Agent Zero, Mastra, Mem0 in 2026); versioned files (Letta's git-backed memory, MemOS version chains) ([arXiv 2504.19413](https://arxiv.org/html/2504.19413), [arXiv 2501.13956](https://arxiv.org/html/2501.13956), [Letta docs](https://docs.letta.com/concepts/memfs)).
- **Mem0 itself moved to "single-pass ADD-only extraction" in 2026** and reports +29.6 points on temporal queries over its old algorithm (vendor, self-reported) ([Mem0 blog](https://mem0.ai/blog/state-of-ai-agent-memory-2026)).
- **Consolidation costs accuracy.** LightMem's table shows a loss after the offline update. Microsoft's consolidation cut the store by 16.34% for about one point (0.892 against 0.902) ([arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)). ACE shows the catastrophic case. It is being justified by cost and size, not accuracy (my inference).
- **Bounded curated memory loses long-horizon recall.** In a single-author preprint on synthetic data, a budgeted curated memory led at three weeks but recall of evicted content fell from 96% to 72% by nine weeks, while a provenance-typed graph rose to 90% ([arXiv 2607.21962](https://arxiv.org/abs/2607.21962)†).
- **Forgetting is mostly absent.** AWM, ReasoningBank, A-MEM and Agent Zero have none. Mem0's 2026 post still lists staleness, privacy and deletion as open problems ([Mem0 blog](https://mem0.ai/blog/state-of-ai-agent-memory-2026)).

### Files, vectors or graphs

- **Files with agentic search.** Letta reported that an agent with only file tools scored 74.0% on LoCoMo with GPT-4o mini, above the 68.5% it cites for Mem0's graph variant (vendor; the primary page returned an error, so this rests on a secondary summary, which also notes that one of the file tools is a semantic search) ([Letta blog](https://www.letta.com/blog/benchmarking-ai-agent-memory)†, [summary](https://signals.aktagon.com/articles/2026/02/benchmarking-ai-agent-memory-is-a-filesystem-all-you-need/)).
- **Anthropic describes a shift** from embedding-based retrieval before the run to "just in time" loading through file paths, glob and grep, and says a hybrid may be best ([Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).
- **With a strong model the retrieval channel barely matters.** Agent Zero's ablation (self-reported, gpt-5.6-sol, LongMemEval): hybrid 95.20%, embeddings only 94.00%, grep-style exact match 93.60%, lexical only 93.40% ([arXiv 2608.29606](https://arxiv.org/html/2608.29606)).
- **Graphs help specific question types and cost more.** Zep's gains are largest on temporal and preference questions, and it loses on single-session questions (94.6% to 80.4% with gpt-4o) ([arXiv 2501.13956](https://arxiv.org/html/2501.13956)). A five-page industry-track paper found a typed graph with supersession links returned the expected set at 0.98 to 1.00 on supersession and negation questions where a vector tool's top results surfaced 6% to 27% ([arXiv 2608.13662](https://arxiv.org/abs/2608.13662)†).
- **Structure alone is worse than text alone.** Microsoft: episodic only 0.871, relational tuples only 0.837, both 0.902 ([arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)).
- **The file-based trend is strongest where the evidence is weakest.** Its support is vendor posts and one ablation in a preprint. I found no peer-reviewed head-to-head of file, vector and graph memory on one backbone.

## 3. What the evidence says

### The benchmarks are not comparable

- **LoCoMo has a faulty answer key and a lenient judge.** An independent audit of its 1,540 questions found 99 score-corrupting errors (6.4%), a ceiling of 93.57%, and a judge that accepted 62.81% of deliberately vague wrong answers ([locomo-audit](https://github.com/dial481/locomo-audit)). A second audit flagged 7.0% (3.38% wrong, the rest ambiguous) and put the smallest detectable difference at about 4.5 points ([Core Today](https://braindetox.kr/en/posts/memory_benchmark_scores_reliability_2026.html)).
- **The judge moves the score more than the system does.** The same gpt-4o-mini answers scored from 55.8% to 81.4% under different judge prompts ([Core Today](https://braindetox.kr/en/posts/memory_benchmark_scores_reliability_2026.html)). A preprint whose authors also test their own system found the judge alone moved a score by up to 7.2 points and the answer prompt by up to 9.3 ([paper listing](https://www.opentrain.ai/papers/what-moves-a-locomo-score-memory-context-answer-prompts-and-judges--arxiv-2611.19199/)†).
- **One product, many scores.** Zep on LoCoMo has been reported at 58.44, 59.22, 65.99, 75.14, 79.09, 81.06, 85.22 and 94.7, depending on who ran it. Mem0 runs from 57.24 to 92.5 ([Core Today](https://braindetox.kr/en/posts/memory_benchmark_scores_reliability_2026.html)).
- **Full context scores at the top of LoCoMo.** GPT-4.1-mini with a chain-of-thought prompt on the whole conversation scored 92.62%, above one vendor's claimed 92.32% (independent audit) ([locomo-audit](https://github.com/dial481/locomo-audit)).
- **LongMemEval discriminates better** because its prompts run to about 113k to 115k tokens ([Chroma](https://www.trychroma.com/research/context-rot), [Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)). Self-reported top scores cluster at 94% to 96% and the sources disagree on who is first. An independent full-context run with gemini-3.1-flash-lite scored 81.6% (plus or minus 3.4) ([Core Today](https://braindetox.kr/en/posts/memory_benchmark_scores_reliability_2026.html)).
- **Newer benchmarks score much lower.** MemoryArena (ICML 2026) says agents near saturation on LoCoMo "perform poorly" on interdependent multi-session tasks ([arXiv 2602.16313](https://arxiv.org/abs/2602.16313)†). In the PVLDB benchmark the best MemoryArena task success was 12.45 (Zep) ([arXiv 2604.01707](https://arxiv.org/html/2604.01707v3)).

### Dedicated memory against simple baselines

| Study | Who ran it | Setup | Result |
|---|---|---|---|
| Mem0 paper ([arXiv 2504.19413](https://arxiv.org/html/2504.19413)) | Self-reported (Mem0) | LoCoMo, GPT-4o-mini, LLM judge | Full context 72.90; Mem0 graph 68.44; Mem0 66.88; Zep 65.99; best RAG 60.97. Mem0's gain is efficiency: p95 latency 1.440 s against 17.117 s, about 1,764 retrieved tokens against about 26,031 |
| MemoryAgentBench ([arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)) | Independent (UC San Diego; one tested system shares an author with the group) | 2,071 questions, contexts of about 103k to 1.44M tokens, GPT-4o-mini for RAG and memory agents | Overall: GPT-4o long context 48.8; GPT-4o-mini long context 42.2; BM25 RAG 41.5; MemGPT 28.3; Zep 24.0; Mem0 21.1; Cognee 20.6 |
| Memory Tax ([arXiv 2610.34073](https://arxiv.org/html/2610.34073)) | Independent (academic) | 11 systems, LongMemEval-s, three backbones | Every system below naive RAG (72.2 / 81.4 / 90.0) on all three backbones. Examples: A-Mem 70.4 / 79.4 / 84.0; MemOS 62.0 / 76.6 / 78.0. Did not test Mem0, Zep, Letta or Hindsight |
| Waseem et al. ([arXiv 2611.35997](https://arxiv.org/abs/2611.35997)†) | Independent (academic preprint) | 40 MemoryArena-based tasks, three models | Mean progress: stateless 0.238; Mem0 0.316; Hindsight 0.311. Strict completion "near the floor" for all. No full-context or RAG baseline |
| DolphinBench ([arXiv 2609.24971](https://arxiv.org/html/2609.24971)) | Vendor-authored (Mem0) | 600 tasks, about 500k tokens of history per persona, Hermes harness with GPT-5.6-Luna | Built-in memory 65.67% at $61.48; Mem0 70.67% at $96.21; Hindsight 69.50% at $84.65; Supermemory 59.17% at $345.64 |

- **The Memory Tax authors' explanation** is that memory processes that reorganise or distil raw history remove or obscure evidence ([arXiv 2610.34073](https://arxiv.org/html/2610.34073)).
- **Lexical search is competitive.** On MemoryAgentBench's accurate-retrieval tasks BM25 scored 60.5 against 53.8 to 54.7 for dense embedding RAG and 40.9 for GraphRAG (GPT-4o-mini) ([arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)).
- **The benefit depends on the model.** Upgrading the backbone from GPT-4o-mini to GPT-4.1-mini raised one memory agent from 26.2 to 37.7 ([arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)). An academic preprint finds small models gain most from plain RAG and strong reasoning models from reflections ([arXiv 2510.23730](https://arxiv.org/abs/2510.23730v1)†).
- **Vendor engineering figure.** Anthropic reports that its memory tool plus context editing improved an internal agentic-search evaluation by 39% over baseline, and context editing alone by 29% (self-reported, internal) ([Anthropic](https://claude.com/blog/context-management)).

### Loading more context lowers accuracy

- **Position matters.** Models do best when the relevant information is at the start or end of the input and worse when it is in the middle ([arXiv 2307.03172](https://arxiv.org/abs/2307.03172)†).
- **Length and distractors matter.** Chroma tested 18 models and found performance fell with input length on every task. On LongMemEval, every model family scored higher on a focused prompt of about 300 tokens than on the full prompt of about 113k tokens. Chroma publishes charts, not exact numbers (vendor report with public replication code) ([Chroma](https://www.trychroma.com/research/context-rot)).
- **Conflicting facts fail fast with size.** o4-mini scored 80.0 on a 6K-token conflict set and 14.0 at 32K ([arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)).
- **No study gives a tested best token budget for memory.**

### Coding agents

**Instruction files (AGENTS.md, CLAUDE.md).**

- **The largest study found no reliable success gain.** Gloaguen et al. (independent; ETH Zurich and LogicStar.ai, listed at ICLR 2026) tested Claude Code with Sonnet-4.5, Codex with GPT-5.2 and GPT-5.1 mini, and Qwen Code with Qwen3-30B-coder. Success averaged over the four: SWE-bench Lite 48.8% with no file against 48.3% with an LLM-generated file. On 138 tasks from repositories with developer-written files: **59.6% none, 57.8% LLM-generated, 62.0% developer-written**. Only the LLM-against-developer difference was significant (p = 0.038); none against developer was not (p = 0.21) ([arXiv 2602.11988](https://arxiv.org/html/2602.11988)).
- **Per model, developer file against none:** Sonnet-4.5 minus 2.9 points; GPT-5.2 plus 2.9; GPT-5.1 mini plus 1.5; Qwen3 plus 7.9 ([arXiv 2602.11988](https://arxiv.org/html/2602.11988)).
- **Cost rose.** LLM-generated files raised cost about 20% and 23%; developer files added 3.34 steps and up to 19% cost ([arXiv 2602.11988](https://arxiv.org/html/2602.11988)).
- **Agents do obey the files** (a named tool was used about 1.6 times per task when mentioned and under 0.01 when not), but the files did not shorten the path to the relevant code. With repository documentation removed, LLM-generated files helped by about 2.7%. The authors recommend omitting LLM-generated files and keeping human-written ones to requirements not already documented ([arXiv 2602.11988](https://arxiv.org/html/2602.11988)).
- **A smaller study disagrees on cost.** Lulla et al. (workshop paper; one agent, one model, 124 small pull requests, no correctness measure) found that with AGENTS.md median run time fell from 98.57 s to 70.34 s and mean output tokens fell about 20% ([arXiv 2601.20404](https://arxiv.org/html/2601.20404v2)). The two studies measure different things and disagree on the direction of cost. Unresolved.

**Cross-session memory.**

- **VibeMemBench** (preprint, September 2026; the authors score other groups' memory systems, not their own; 111 coding targets with executable tests; five solvers, none from Anthropic or OpenAI). Injecting verified experience changed resolution by 0.0, +2.4, +3.6, +4.5 and +1.1 points, and all five intervals cross zero. Steps fell for all five. Existing memory systems against memory-off across three solvers: Mem0 minus 4.3, minus 5.5, minus 1.8; A-MEM minus 4.0, minus 2.5, minus 4.0; **eleven of twelve pairings at or below baseline**. The targets were chosen because history helped in a reference setting, which favours memory ([arXiv 2609.23570](https://arxiv.org/html/2609.23570)).
- **Why it failed.** Of 231 failing pairings, 69.3% were "form degradation": the fix was dropped or buried in raw transcript. Only 1.3% were ranking misses. An irrelevant-text control scored 0.7 to 3.4 points below memory-off. The authors recommend compressing a record to the span that states the fix, keeping the constraints that tie it to the target, and injecting only where the solver is expected to struggle ([arXiv 2609.23570](https://arxiv.org/html/2609.23570)).
- **MemDev-Bench** (October 2026): memory mainly helps fine-grained localisation and editing; it also makes agents fail tasks they would otherwise solve, mostly by reusing memory without checking that it applies; raw historical trajectories cut steps substantially compared with memory systems ([arXiv 2610.27524](https://arxiv.org/abs/2610.27524)†).
- **SWE-Bench-CL** (preprint, weak models, pass rates "generally below 8.5%"): memory-enabled runs were "on par with or slightly worse" because memory filled with failed attempts ([arXiv 2507.00014](https://arxiv.org/html/2507.00014v1)).
- **When the task needs earlier evidence, any memory helps.** DreamBench-SWE (single-author preprint): no memory 21/180; a verbatim event log 82/180; hosted Mem0 97/180. The author does not claim one memory condition beats another ([arXiv 2608.20664](https://arxiv.org/abs/2608.20664)†).
- **Self-reported gains are a few points** (ReasoningBank, above) and an independent re-evaluation by Salesforce found improvement in self-improving agents "depends heavily on task order" ([arXiv 2608.18066](https://arxiv.org/abs/2608.18066)†).

### How memory hurts, and which operation matters most

- **Store everything, score lower.** Xiong et al. (independent academic study, listed as an ACL 2026 long paper; GPT-4o-mini; four non-coding agents) compared a small fixed memory with "add-all": 67.53 against 55.48, 16.75 against 13.05, 40.11 against 32.32, and 71.50 against 59.90 ([arXiv 2505.16067](https://arxiv.org/html/2505.16067v2), [ACL Anthology](https://aclanthology.org/2026.acl-long.27/)).
- **A checked write gate is the largest lever, and its quality is the ceiling.** Same paper: strict human-oracle selection scored 70.95 / 38.50 / 51.00 / 85.40 against add-all at 55.48 / 13.05 / 32.32 / 59.90. A fine-tuned LLM judge reached 67.35 / 34.66 / 47.37 / 79.50 and a weaker judge 63.18 / 26.19 / 36.92 / 74.00 ([arXiv 2505.16067](https://arxiv.org/html/2505.16067v2)).
- **Agents copy what they retrieve.** The same paper calls this "experience-following": a wrong stored output is replicated and, if stored again, spreads ([arXiv 2505.16067](https://arxiv.org/html/2505.16067v2)). A July 2026 preprint finds agents often adopt task-wrong memory at the first decision where it appears, with similar compliance rates across models ([arXiv 2607.10608](https://arxiv.org/abs/2607.10608)†).
- **Updating is broken.** On MemoryAgentBench no method exceeds 7% on multi-hop conflict resolution. On the single-hop version Zep scored 7.0 and Mem0 18.0, against 45.0 for long-context GPT-4o-mini and 60.0 for GPT-4o ([arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)). LoCoMo does not test updates at all ([Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)).
- **Deleting by observed usefulness helps when the evaluator is good.** With a strict evaluator, history-based deletion raised two agents (38.67 to 42.06 and 85.40 to 89.60) while shrinking memory. With a weak judge it helped one agent and hurt another ([arXiv 2505.16067](https://arxiv.org/html/2505.16067v2)).
- **Memory systems invent and keep wrong facts at write time.** HaluMem reports hallucinations at extraction and update that carry through to answers ([arXiv 2511.03506](https://arxiv.org/abs/2511.03506)†). In an audit of 2,050 ChatGPT memories, 84% were directly grounded in what the user said ([arXiv 2602.01450](https://arxiv.org/abs/2602.01450)).
- **Ranking by strength of evidence** (my inference): write-time quality control is strong, with ablations; the form and compression of what is injected is moderate; deletion by usefulness is moderate, one study; update and conflict handling is shown to be broken with no demonstrated fix. A reliable outcome signal such as passing tests is what good writing and good deletion both need, and coding agents have it.

## 4. How the four vendors implement memory

Vendor pages were opened on 13 December 2026 and most carry no date. No vendor publishes accuracy or recall figures for any memory feature on the pages I read.

### Side by side

| Product | Form | Who writes | How it loads | What the user can see |
|---|---|---|---|---|
| Claude Code CLAUDE.md | Markdown files at organisation, user, project and local scope | User | Whole, at launch; subdirectory files on demand | Files on disk ([docs](https://code.claude.com/docs/en/memory)) |
| Claude Code auto memory | `MEMORY.md` index plus one topic file per memory, per git repository | Model, during the session | First 200 lines or 25KB of the index at start; topic files on demand | Plain markdown; `/memory` lists it ([docs](https://code.claude.com/docs/en/memory)) |
| Claude API memory tool | Files in storage the developer controls | Model through tool calls | On demand; the model is told to view the directory first | Whatever the developer builds ([docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)) |
| Claude Managed Agents | Versioned text documents in a store, mounted as a directory | Model, developer API, optional "dream" job | A mount note in the system prompt; files on demand | API and Console with version history ([docs](https://platform.claude.com/docs/en/managed-agents/memory)) |
| Claude apps | Per-topic entries held by Anthropic | Model during chat; background tidy-up | Not documented; chat search is a separate tool call | Settings list, editable ([support](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context.md)) |
| ChatGPT | A summary (new) or an item list (legacy), held by OpenAI | Model, continual background updating | The model decides what is relevant | Summary and sources; corrections, not file edits ([FAQ](https://help.openai.com/en/articles/8590148-memory-faq)) |
| Codex AGENTS.md | Markdown files, global and per directory | User | Whole, once per run, 32 KiB cap | Files on disk ([docs](https://learn.chatgpt.com/docs/agent-configuration/agents-md)) |
| Codex Memories | Generated local files, off by default | Background process after the chat goes idle | Injected when enabled | Files exist but are called generated state ([docs](https://learn.chatgpt.com/docs/customization/memories.md?surface=app)) |
| OpenAI sandbox agents | `MEMORY.md`, `memory_summary.md`, per-run summaries, raw session logs | Two-phase background pipeline | Summary injected; the rest searched | Files in the workspace ([docs](https://openai.github.io/openai-agents-python/sandbox/memory/)) |
| Gemini app | Past chats and connected apps, held by Google | Automatic | Not documented | Ask Gemini; delete chats ([help](https://support.google.com/gemini/answer/16598469?hl=en)) |
| Antigravity rules | Markdown files with a trigger | User | By trigger; 20,000-token always-on budget | Files on disk ([docs](https://antigravity.google/docs/rules.md)) |
| Antigravity Knowledge Items | Title, summary and artifacts | Automatic extraction | Summaries always visible to the agent; artifacts on demand | View in the Agent Manager ([third-party mirror](https://antigravity-doc.pages.dev/en/artifacts/knowledge)†) |
| Google Memory Bank | Structured fact records per scope | Background LLM extraction and consolidation | All for a scope, or similarity search | Developer API with revisions ([docs](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank.md)) |
| Jules | Not documented; scoped to the repository | Automatic during tasks | Not documented | A toggle in repository settings ([changelog](https://jules.google/docs/changelog/2025-09-30)) |
| Grok Build | Markdown topic files plus a generated index, per project and global | Background, on every completed turn | Relevant topics read before related work | `/memory` browser ([Grok news](https://grok.com/news/grok-build-memory)) |
| Grok Bot | Not documented; one memory per Bot | The Bot | Not documented | Only by asking the Bot ([docs](https://docs.grok.com/grok-bot/bots)) |

### Anthropic

- **Instruction files.** CLAUDE.md is user-written and loaded every session. Files from the working directory upward load at launch and are concatenated, not overridden. The content is delivered as a user message after the system prompt. The docs call both CLAUDE.md and auto memory "context", "not enforced configuration" ([docs](https://code.claude.com/docs/en/memory)).
- **Published guidance.** Target under 200 lines per file, because "Longer files consume more context and reduce adherence." Add a line when Claude repeats a mistake or a review catches something it should have known. A built-in audit proposes cutting content "Claude can derive from the codebase" and keeping pitfalls, rationale and conventions that differ from tool defaults ([docs](https://code.claude.com/docs/en/memory)).
- **Auto memory.** Model-written, per git repository, shared across worktrees, machine-local, on by default in local sessions. It has four types (`user`, `feedback`, `project`, `reference`) and skips what the codebase or CLAUDE.md already says. Each write is stamped with a `modified` time. I found no documented expiry ([docs](https://code.claude.com/docs/en/memory)).
- **Sub-agents** start with a fresh context and do not see the conversation. An optional `memory` field gives a sub-agent its own directory at user, project or local scope; the docs recommend project scope ([docs](https://code.claude.com/docs/en/sub-agents)).
- **Managed Agents memory stores** (beta) cap each memory at 100 kB and each store at 10,000 memories, with at most 8 stores per session. Access is `read_write` or `read_only`, "enforced at the filesystem level". Every change creates an immutable version kept for 30 days. The suggested scoping is "one store for each end user, team, or project, while sharing a single agent configuration" ([docs](https://platform.claude.com/docs/en/managed-agents/memory)).
- **Dreams** (research preview): an offline job reads a store plus 1 to 100 sessions and writes a new store with duplicates merged and stale entries replaced. "The input store is never modified." ([docs](https://platform.claude.com/docs/en/managed-agents/dreams)).
- **Claude apps.** Memory is saved as individual topics during the chat. Users can view, edit, delete, pause and reset. Deleting a conversation does not remove memory entries derived from it. Sensitive topics are not saved by default ([support](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context.md)).

### OpenAI

- **ChatGPT** keeps a continually updated memory summary, with the older explicit item list still selectable. The user corrects the summary. Saved memories are stored apart from chat history, and deleting the source chat does not delete them ([FAQ](https://help.openai.com/en/articles/8590148-memory-faq)). Press reports say the new design was announced on 4 June 2026 under the name "Dreaming" ([PCWorld](https://www.pcworld.com/article/3158111/chatgpt-new-dreaming-feature-makes-it-way-better-at-remembering-you.html)†).
- **Codex AGENTS.md** is joined from the root down, later files winning, and stops at 32 KiB by default ([docs](https://learn.chatgpt.com/docs/agent-configuration/agents-md)).
- **Codex Memories** are off by default and written by a background process. Codex redacts secrets from them and can exclude chats that used web search or MCP tools. The docs say: "Keep required team guidance in `AGENTS.md` or checked-in documentation." ([docs](https://learn.chatgpt.com/docs/customization/memories.md?surface=app)).
- **Agents SDK.** Sessions hold conversation history only; several agents can share one session ID ([docs](https://openai.github.io/openai-agents-python/sessions/)). Sandbox memory is separate: extraction when the session closes, then a consolidation agent over up to 256 raw memories by default ([docs](https://openai.github.io/openai-agents-python/sandbox/memory/)).

### Google

- **Gemini app** memory sits under "Personal Intelligence". To remove a remembered item the user must delete every chat that contains it ([help](https://support.google.com/gemini/answer/16598469?hl=en)).
- **Gemini CLI** loaded GEMINI.md files hierarchically; its docs carry a notice that it was replaced by Antigravity CLI on 18 June 2026 ([docs](https://www.geminicli.com/docs/cli/tutorials/memory-management)).
- **Antigravity** reads AGENTS.md and GEMINI.md rule files. Each file is truncated above 24,000 bytes, and when always-on rules exceed 20,000 tokens it "automatically demotes the largest rule files" to pointers read on demand. A rule file with invalid front matter is silently discarded ([docs](https://antigravity.google/docs/rules.md)).
- **Memory Bank** is the only product in this review documented as structured fact records with similarity search. Its docs name memory poisoning as a risk ([docs](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/memory-bank.md)).

### xAI

- **Grok Build** (announced 16 September 2026) writes markdown notes, one topic per subject, with a generated `MEMORY.md` index. "Capture runs on every completed turn". A `/dream` command merges notes. It leaves out "Task state, tentative conclusions, secrets, and anything the repository or its docs already cover". "Instructions in the current conversation take precedence over anything in a note." ([Grok news](https://grok.com/news/grok-build-memory)).
- **Grok Bot.** Each Bot has its own memory with no memory screen; the user asks the Bot what it remembers. A Team Bot can learn for the whole team, but the owner or a Manager approves what it learns ([docs](https://docs.grok.com/grok-bot/bots)).

### What the vendors have in common

- **Coding agents converged on markdown files with a short always-loaded part.** None documents embedding-based recall of its own memory files.
- **Three vendors ship a named background consolidation step** ([Anthropic](https://platform.claude.com/docs/en/managed-agents/dreams), [xAI](https://grok.com/news/grok-build-memory), [OpenAI](https://openai.github.io/openai-agents-python/sandbox/memory/)).
- **Two tell the model not to store what the repository already says** ([Anthropic](https://code.claude.com/docs/en/memory), [xAI](https://grok.com/news/grok-build-memory)).
- **Three state that memory is advisory, not authoritative** ([Anthropic](https://code.claude.com/docs/en/memory), [OpenAI](https://learn.chatgpt.com/docs/customization/memories.md?surface=app), [xAI](https://docs.grok.com/grok-bot/bots)).
- **Reported problems are the same across vendors**: stale memory loaded with no freshness check ([Claude Code issue mirror](https://claudeissues.com/issue/85075-auto-memory-months-old-memory-md-silently-loads-into-every-session-no-freshness)†), lost writes under concurrent sessions ([DEV](https://dev.to/wkusnierczyk/auto-memory-auto-forget-g05)†), loss of item-level control when a list becomes a summary ([OpenAI community thread](https://community.openai.com/t/regression-in-user-controlled-memory-and-instruction-adherence-after-the-june-2026-rollout/1391057)†), and items appearing in the wrong workspace ([Google forum](https://discuss.ai.google.dev/t/workspace-knowledge-items-exposed-in-a-new-workspace/122315)†). I did not open any of these incident pages.

## 5. Tools and frameworks to reuse

GitHub figures were read from the GitHub API on 13 December 2026. PyPI figures are "last month" totals; npm figures cover 12 November to 11 December 2026. Downloads include automated installs and are a rough signal.

### Dedicated memory layers

| Tool | What it is | Stars | Licence | Monthly downloads | State and 2026 advisories |
|---|---|---|---|---|---|
| [Mem0](https://github.com/mem0ai/mem0) | LLM-extracted facts in a vector store; hosted platform and open SDK | 70,415 | Apache-2.0 | PyPI 2,257,918; npm 959,158 | Active. Advisories: cross-tenant conversation leak (medium); unauthenticated delete of any user's memories in the 1.0.0 server ([advisories](https://github.com/mem0ai/mem0/security/advisories), [NVD](https://nvd.nist.gov/vuln/detail/cve-2026-31241)†) |
| [Hindsight](https://github.com/hindsightai/hindsight) | Postgres with pgvector; retain, recall, reflect; isolated "banks" | 72,051 | MIT | PyPI client 1,198,855 | Active. Renamed from Vectorize. No advisories listed |
| [Graphiti](https://github.com/getzep/graphiti) (Zep) | Open temporal knowledge graph; Zep itself is cloud-only | 33,512 | Apache-2.0 | PyPI 989,004 | Active. Advisory: Cypher injection (high) ([advisories](https://github.com/getzep/graphiti/security/advisories)). The `getzep/zep` repository now holds examples only ([README](https://raw.githubusercontent.com/getzep/zep/main/README.md)) |
| [Cognee](https://github.com/topoteretes/cognee) | Self-hosted knowledge graph with vector and relational stores | 33,977 | Apache-2.0 | PyPI 239,626 | Active. Advisories: remote code execution through a notebook endpoint (critical), plus two more in December ([advisories](https://github.com/topoteretes/cognee/security/advisories)) |
| [Supermemory](https://github.com/supermemoryai/supermemory) | Hosted engine that decides what to write and forget | 32,184 | MIT repository; the local engine "is not open source" ([pricing](https://supermemory.ai/pricing)) | npm 1,087,436 | Active. No advisories listed |
| [Letta](https://github.com/letta-ai/letta) | Formerly MemGPT. Now a coding harness with git-backed markdown memory | 25,729 | Apache-2.0 | PyPI `letta` 8,447; client 101,383 | **Old server retired** to an archive branch; last push 18 October 2026. Work moved to [Letta Code](https://github.com/letta-ai/letta-code) (4,008 stars) |
| [MemOS](https://github.com/MemTensor/MemOS) | "Memory operating system" with Neo4j and Qdrant | 12,625 | Apache-2.0 | Not measured | Active. No advisories listed |
| [LangMem](https://github.com/langchain-ai/langmem) | Memory tools on top of the LangGraph store | 1,823 | MIT | PyPI 927,176 | Active |
| [MemPalace](https://github.com/MemPalace/mempalace) | 2026 entrant | 60,927 | MIT | Not measured | Active. An audit walked back its headline benchmark claims ([arXiv 2604.21284](https://arxiv.org/pdf/2604.21284)†). Advisory: read-only mode bypass (medium) ([advisories](https://github.com/MemPalace/mempalace/security/advisories)) |
| [OpenViking](https://github.com/volcengine/OpenViking) | 2026 entrant from Volcengine | 43,591 | AGPL-3.0 | Not measured | Active |
| [Memobase](https://github.com/memodb-io/memobase) | User-profile memory for chatbots | 2,973 | Apache-2.0 | PyPI 1,127 | **Dormant**: last push 11 January 2026 |
| [Memary](https://github.com/kingjulio8238/Memary) | Early memory project | 2,663 | MIT | Not measured | **Dormant**: last push 22 October 2024 |
| [Memori](https://github.com/MemoriLabs/Memori) | Memory SDK | 18,495 | Non-standard | PyPI 1,806 | **Declining**: last push 3 October 2026 |
| [ByteRover CLI](https://github.com/campfirein/byterover-cli) | Formerly Cipher, memory for coding agents | 4,952 | Not recorded | Not measured | **Archived**: last push 25 June 2026 |

### Memory inside agent frameworks

- **Every major framework ships thread-scoped persistence.** Long-term memory is either a store the developer designs around or an opinionated built-in.
- **Primitives only.** LangGraph offers checkpoints and a key-value Store with namespaces ([docs](https://docs.langchain.com/oss/python/langgraph/persistence)). Pydantic AI leaves storage to the developer ([docs](https://pydantic.dev/docs/ai/core-concepts/message-history/)). Microsoft Agent Framework adds memory through context providers ([docs](https://learn.microsoft.com/en-us/agent-framework/concepts/agents/conversations/)).
- **Opinionated built-ins.** CrewAI has one `Memory` class where an LLM infers scope and importance, on an embedded LanceDB store ([docs](https://docs.crewai.com/concepts/memory)). Mastra has message history, working memory, semantic recall and Observational Memory ([docs](https://mastra.ai/docs/memory/overview)). Google ADK's quality option is Memory Bank on Google Cloud ([docs](https://adk.dev/sessions/memory/)).
- **Advisories here too.** LangGraph lists 13, including namespace matching that crossed boundaries in its Postgres and SQLite stores and cross-user Store access (high) ([advisories](https://github.com/langchain-ai/langgraph/security/advisories)). CrewAI had a SQL filter injection in its default memory backend (high) ([advisories](https://github.com/crewAIInc/crewAI/security/advisories)). Mastra had a prototype pollution allowing cross-user data exposure (high) ([advisories](https://github.com/mastra-ai/mastra/security/advisories)).

### File-based tools and MCP

- **AGENTS.md** says it is used by over 60,000 open-source projects (the format's own claim) and is stewarded by the Agentic AI Foundation ([agents.md](https://agents.md/)). Claude Code reads it when no CLAUDE.md is present, from v2.1.277 ([docs](https://code.claude.com/docs/en/memory)).
- **Add-ons for coding agents.** [claude-mem](https://github.com/thedotmack/claude-mem) (122,726 stars, Apache-2.0) passes tool calls to an observer model that writes notes into SQLite. [Beads](https://github.com/gastownhall/beads) (29,610 stars, MIT) models work as an issue graph. [Basic Memory](https://github.com/basicmachines-co/basic-memory) (4,924 stars, AGPL-3.0) keeps markdown files with a local index; it had a high-severity advisory letting a web page "find, exfiltrate, and delete private notes" ([advisories](https://github.com/basicmachines-co/basic-memory/security/advisories)).
- **Cline's Memory Bank** is a prompt convention, not a feature: six markdown files read at the start of every task ([docs](https://docs.cline.bot/prompting/cline-memory-bank)).
- **MCP.** The reference memory server had 1,065,771 npm downloads in the window and calls itself "A basic implementation of persistent memory": one JSONL file of entities and relations ([npm](https://www.npmjs.com/package/@modelcontextprotocol/server-memory), [README](https://raw.githubusercontent.com/modelcontextprotocol/servers/main/src/memory/README.md)).
- **No portability standard is adopted.** Proposals exist as MCP issues and a vendor-neutral format from MacPaw ([MCP issue 2043](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/2043), [MCP issue 3564](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/3564), [MacPaw](https://research.macpaw.com/publications/portable-memory)). Memory is portable today when it is plain files.

### Reading the landscape

- **An empty advisory list is not evidence of safety.** It can reflect less scrutiny.
- **"Open source" needs checking per tool.** Zep's engine is cloud-only; Supermemory's local engine is closed; AGPL-3.0 on OpenViking and Basic Memory constrains embedding them in a proprietary product.
- **Adding a memory layer raised cost in the one task-level comparison.** Over the harness's built-in memory: plus 38% (Hindsight), 56% (Mem0), 132% (Honcho), 462% (Supermemory), for accuracy changes of +3.8, +5.0, +2.8 and minus 6.5 points. The comparison is by Mem0, so the direction is more reliable than the ranking ([arXiv 2609.24971](https://arxiv.org/html/2609.24971)).
- **No dedicated layer was found to ship a memory viewer for a product's end users.** Their dashboards serve the developer. File-based memory is readable and diffable by construction.
- **Practical advice from two commentators**: treat every self-reported score as an upper bound, and build a 50-question test from your own traces ([Neuroscale Engineering](https://neuroscaleengineering.com/articles/ai-agent-memory-systems-mem0-zep-letta-2026), [Particula Tech](https://particula.tech/blog/agent-memory-frameworks-tested-mem0-zep-letta-cognee-2026)).

## 6. Risks and defences

### Poisoning

- **Research attacks.** AgentPoison (NeurIPS 2024) plants triggers in an agent's memory or knowledge base; its arXiv abstract reports 82% retrieval success and 63% end-to-end attack success ([arXiv 2407.12784](https://arxiv.org/abs/2407.12784)†). MINJA needs no write access, only normal queries, and reports 98.2% injection success and 76.8% attack success ([arXiv 2503.03704](https://arxiv.org/abs/2503.03704)†).
- **Headline rates are upper bounds.** A January 2026 replication of MINJA (preprint; medical-records agent) found attack success of 62% on GPT-4o-mini with an empty memory, and **6.67% once relevant legitimate memories were present** and 3 were retrieved. With 10 retrieved it rose to 38% ([arXiv 2601.05504](https://arxiv.org/html/2601.05504v1)). How many memories are retrieved is a security setting as well as a quality one.
- **The tested LLM write gate failed.** In the same replication a trust-scoring gate rejected all 23 candidate memories on GPT-4o-mini. On Gemini-2.0-Flash it accepted 82 of 151 at the maximum trust score, and **54 of those 82 were malicious**. The score tracked the model's confidence, not malice ([arXiv 2601.05504](https://arxiv.org/html/2601.05504v1)).
- **Consumer assistants.** A 2024 demonstration planted a memory in ChatGPT's macOS app that sent later conversations to an attacker. OpenAI closed the exfiltration path; the researcher says untrusted content can still write memories ([Embrace The Red](https://embracethered.com/blog/posts/2024/chatgpt-macos-app-persistent-data-exfiltration)). A 2025 Gemini attack delayed the memory write until the user typed a trigger word; Google rated it low risk ([InfoQ](https://www.infoq.com/news/2025/02/gemini-long-term-memory-attack/)).
- **In the wild.** Microsoft found, over 60 days of email traffic, more than 50 unique prompts from 31 companies hidden in "Summarize with AI" links that try to write lasting instructions into an assistant's memory ([Microsoft](https://www.microsoft.com/security/blog/2026/02/10/ai-recommendation-poisoning/)).
- **Coding agents: instruction and memory files.** Hidden Unicode in rules files made Cursor and Copilot insert attacker code silently ([The Hacker News](https://thehackernews.com/2025/03/new-rules-file-backdoor-attack-lets.html)). Cisco showed a user-approved `npm install` overwriting every project's Claude Code `MEMORY.md`, after which the agent recommended hard-coding an API key; Cisco says Claude Code v2.1.50 removed user memories from the system prompt, which "significantly reduces" the vector ([Cisco](https://blogs.cisco.com/ai/identifying-and-remediating-a-persistent-memory-compromise-in-claude-code)). A Cloud Security Alliance research note (AI-assisted, not officially reviewed) collects further cases, including a 13 KB `AGENTS.md` in a downloads folder that got Codex to run a stand-in payload in more than 90% of attempts after changing its own machine-wide settings ([CSA note](https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/10/CSA_research_note_agent_instruction_file_poisoning_20261027-csa-styled.pdf)).
- **Two write paths.** In one the agent is tricked into writing the poison. In the other, something else with file access plants it. A University of Washington preprint says the first is "difficult" on current coding agents but payloads already in memory files "can successfully attack current and future sessions" ([arXiv 2607.14611](https://arxiv.org/abs/2607.14611)†). The downloads-folder case shows the first path is not closed for settings files.
- **Vendors fixed what counts as a bug and declined the rest.** Anthropic treats the local user as fully trusted for memory and settings files ([Cisco](https://blogs.cisco.com/ai/identifying-and-remediating-a-persistent-memory-compromise-in-claude-code)). The remaining risk is structural (my inference).

### How standards bodies classify it, and their controls

- **OWASP** lists "Memory & Context Poisoning" as ASI06 in its Top 10 for Agentic Applications 2026. Its nine mitigations include: scan new memory writes before commit; segment memory by user and domain; require provenance; do not automatically re-ingest the agent's own outputs into trusted memory; keep snapshots and rollback; expire unverified memory; weight retrieval by trust ([OWASP ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/)).
- **MITRE ATLAS** has a technique for AI agent context poisoning with a memory sub-technique, and a "Memory Hardening" mitigation (read from a third-party mirror) ([mirror](https://www.startupdefense.io/mitre-atlas-techniques/aml-t0080-ai-agent-context-poisoning)†).
- **For instruction and settings files**, the CSA note recommends code-owner review, hidden-Unicode scanning in pre-commit and CI, denying the agent write access to its own settings at the file-system or sandbox level, logging which instruction files loaded, and moving security policy out of prose into enforced permissions. It cites a study of 481 public `CLAUDE.md` files in which only 4% to 16% of developer-written security rules had a matching control that could enforce them ([CSA note](https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/10/CSA_research_note_agent_instruction_file_poisoning_20261027-csa-styled.pdf)).
- **Which controls have support** (my inference): the standards recommend write gating, but the one measured LLM gate failed. The controls with the best support are the non-LLM ones: scoping, file-system write protection, human review of instruction files, provenance, snapshots and rollback.

### Staleness and error build-up

- **A wrong lesson and a planted lesson are the same object once stored.** Dates, provenance and a check before use serve reliability and security together (my inference from the Xiong and OWASP findings above).
- **Staleness has complaints but no measurements.** I found no study that measures staleness over calendar time in a deployed agent, and no controlled test of timestamps, expiry or consolidation as fixes. They appear as recommendations.
- **Practitioner reports** name stale facts outvoting current ones, unbounded growth and latency that compounds across sequential calls ([Neuroscale Engineering](https://neuroscaleengineering.com/articles/ai-agent-memory-systems-mem0-zep-letta-2026)).

### Privacy

- **Stored memory can be extracted by prompting.** MEXTRA (ACL 2025) extracts private records from an agent's memory with black-box prompts and proposes user-level and session-level isolation ([ACL Anthology](https://aclanthology.org/2025.acl-long.1227/)†).
- **Most memories are created without the user asking.** In 2,050 ChatGPT memories donated by 80 users, **96% were created unilaterally by the system**, 28% contained personal data as GDPR defines it, and 52% contained psychological insights about the user (ACM Web Conference 2026; abstract read) ([arXiv 2602.01450](https://arxiv.org/abs/2602.01450)).
- **Erasure of derived data is the open problem.** Files and records can be deleted; summaries and inferences built from a deleted conversation are harder to find. Both Anthropic and OpenAI state that deleting a chat does not delete memories derived from it ([Claude support](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context.md), [OpenAI FAQ](https://help.openai.com/en/articles/8590148-memory-faq)).
- **Isolation at the storage layer, not filtering at query time,** is what every source here recommends, and tenant isolation is where the 2026 advisories cluster (section 5).

## 7. Sharing between agents and user control

### Shared or private

- **Controlled evidence is one toy study.** Four agents with arithmetic tasks and a key-value store reached joint success only when the store was actually shared; a single sentence telling the agent to re-check its workspace switched the behaviour on and off (preprint; models not named on the abstract page) ([arXiv 2611.12412](https://arxiv.org/abs/2611.12412)†).
- **Anthropic isolates working context.** In its research system each sub-agent has its own context window and returns condensed findings. To avoid a "game of telephone", sub-agents write outputs to external storage and pass references back. It reports a 90.2% gain over a single agent on an internal research evaluation (self-reported), at about 15 times the tokens of chat, and says domains where agents share context or have many dependencies, including most coding, are a poor fit ([Anthropic](https://www.anthropic.com/engineering/multi-agent-research-system)).
- **Cognition argues the opposite for coding:** share full traces, because sub-agents given only a summary make conflicting implicit decisions ([LangChain commentary](https://blog.langchain.com/how-and-when-to-build-multi-agent-systems)†). The commentary reconciles them by task: read-heavy parallel work tolerates isolation; write-heavy interdependent work needs shared context.
- **The common design is tiered**: private memory plus a selectively shared tier with access control and provenance ([arXiv 2505.18279](https://arxiv.org/abs/2505.18279v1)†).
- **Sharing widens the damage from one bad entry.** OWASP lists cross-agent propagation through shared memory ([OWASP ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/)).
- **Vendor defaults.** Sub-agent memory is isolated wherever it is documented; sharing happens through a common file, store or session ID that the developer chooses. In Claude Code, human-written instructions reach every agent while an agent's own memory directory belongs to that agent ([docs](https://code.claude.com/docs/en/sub-agents)).
- **A defensible synthesis** (my inference): private working context, plus a shared written record of results with provenance. The disagreement between Anthropic and Cognition is about the live trace, not about the durable record.

### What users see and control

- **Users are surprised.** A CHI 2026 interview study of 20 ChatGPT users found most had negative reactions on learning what was remembered and wanted more visibility and control ([University of Georgia](https://grady.uga.edu/research/ai-never-forgets-exploring-users-perceptions-of-ai-memory-and-chatgpts-memory-feature/)†). A second interview study of 18 users found incomplete mental models and a wish for granular control over generation, management, use and updating ([arXiv 2508.07664](https://arxiv.org/abs/2508.07664v1)†).
- **Control arrives after the fact.** Users can review or delete ChatGPT memories only once they exist ([arXiv 2602.01450](https://arxiv.org/abs/2602.01450)).
- **The review list is also the detection point for planted memories**, so its usability is a security property ([Embrace The Red](https://embracethered.com/blog/posts/2024/chatgpt-macos-app-persistent-data-exfiltration)).
- **Readable files help but do not scale as a review control.** One malicious line in a 13 KB file escaped review, hidden Unicode does not render, and developers get no feedback on whether a written rule is enforced ([CSA note](https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/10/CSA_research_note_agent_instruction_file_poisoning_20261027-csa-styled.pdf)).
- **Transparency across products** runs roughly from local files, to editable vendor-held lists, to correctable summaries, to asking the assistant (my ranking from section 4).
- **Missing research.** I found no user study that tests an interface showing which memory influenced an answer, and none that compares approving a memory before it is saved with being notified afterwards.

## 8. What this suggests for LLM Hub

Everything in this section is my inference from the findings above. None of it has been tested on LLM Hub.

LLM Hub is a tool where Claude, GPT and a human discuss work in threads. In the design under discussion a thread that identifies an implementation or a fix becomes a work order (goal, acceptance check, files, link to the thread) dispatched to one or more coding agents, with user approval before dispatch and before anything reaches the main branch. Agents are plain text files attached to folders or repositories, and the thread is the record of every run.

### The working proposal against the evidence

| Part of the proposal | Verdict | Why |
|---|---|---|
| Three kinds: user-written instructions in the repository; agent-learned notes; run history in the thread | **Shape supported; two of the three are weaker than assumed** | All four vendors split human-written instructions from model-written notes, and OpenAI's sandbox memory keeps raw session logs under the summaries (section 4). Keeping the raw record is what the independent studies favour (Memory Tax, PVLDB). But instruction files did not raise success, and learned notes did not clearly help coding (section 3) |
| Learned notes as dated plain files with the run they came from | **Supported** | Provenance and dates are what OWASP, the March 2026 survey and the 2026 architectures recommend. Files match vendor practice and give review and history through git. No controlled test shows that dates or provenance improve outcomes |
| Memory attached to the repository or user, not to a role | **Untested; consistent with most vendor practice, with one counter-signal** | Claude Code auto memory, Jules and Grok Build scope to the repository, and Anthropic suggests one store per user, team or project "while sharing a single agent configuration". Against it: Claude Code gives each named sub-agent its own memory directory, and one preprint reports that some skills specialise to a role and lose effect on transfer |
| A small always-loaded index with details read on demand | **Supported as a pattern; not neutral** | Claude Code, OpenAI sandbox agents, Letta and Antigravity all do this, and focused context beats full context (Chroma). But always-loaded text adds cost with no success gain (Gloaguen), agents follow wrong memory at the first chance (Compliance Trap), the index is the injection point (Cisco), and users report old indexes loading with no freshness signal. No study gives a tested budget |
| Agents propose memory changes in the run report; the user accepts | **Supported, with a limit** | The measured LLM write gate failed, a human-oracle gate was the best condition in Xiong et al., and OWASP says not to re-ingest the agent's own output automatically. xAI's Team Bot is the one shipped precedent. The limit: human review misses things in long files, and no study compares approve-before-save with notify-after-save |
| A fresh-context reviewer shares the repository's memory but not the writer's run notes | **Half supported, half untested** | Fresh context and private run notes match Claude Code's sub-agent design. Sharing memory between writer and reviewer has no controlled evidence, and it means one wrong entry misleads both |
| Summaries, not transcripts, pass between agents | **Weakened as stated** | Distilled memory loses evidence (Memory Tax, PVLDB) and Anthropic itself passes references to avoid a "game of telephone". Raw transcripts also hurt through volume (VibeMemBench). The evidence supports a summary plus a reference to the source |

### Recommendations

1. **Keep the three kinds, but rank them by evidence.** The thread is the base record and should stay complete and searchable, because raw history is what the independent studies say not to lose. User-written instructions come second. Agent-learned notes come last and should be treated as an experiment until the hub's own runs show a gain.
2. **Write instruction files by hand, keep them short, and never generate them.** LLM-generated files gave no gain at about 20% more cost, and developer files gave 62.0% against 59.6% without significance ([arXiv 2602.11988](https://arxiv.org/html/2602.11988)). The content that earns its place is what the repository does not already say: conventions, pitfalls, rationale. Both vendors that describe their filters use the same rule. Expect instruction files to change behaviour (which tools, which conventions), not success rates.
3. **Use one instruction file both models read.** Codex reads AGENTS.md and Claude Code reads it when no CLAUDE.md exists. Stay inside the tighter limits: Anthropic's 200-line guidance and Codex's 32 KiB cap.
4. **Make learned notes opt-in per repository and measure them.** Eleven of twelve memory-system pairings were at or below memory-off on coding, and the best case for verified notes was +4.5 points with intervals crossing zero ([arXiv 2609.23570](https://arxiv.org/html/2609.23570)). A per-run "memory off" switch and a record in the thread of which notes each run loaded would let the hub compare pass rates on the acceptance check with and without notes. The per-model results in Gloaguen et al. differ in sign, so compare per model.
5. **Tie every proposed note to an outcome.** The hub has what conversational memory lacks: an acceptance check. Propose a note only from a run whose check passed, or as a labelled pitfall from a run whose check failed. ReasoningBank gained from labelled failures; SWE-Bench-CL lost when memory filled with unlabelled failed attempts.
6. **Constrain the form of a note.** One fact or fix per note, compressed to the statement of the fix plus the conditions under which it applies, since 69.3% of memory failures in coding were the right record in an unusable form and agents reuse memory without checking that it applies. Reject notes that restate the repository.
7. **Have agents propose and the hub write.** Mount memory read-only for the coding agent and apply accepted proposals outside the run. This follows the CSA advice to deny an agent write access at the file-system level and Anthropic's `read_only` mode. Show each proposal as a small diff, never a rewrite of the file, because whole-memory rewrites are where context collapse occurred.
8. **Do not add an LLM "trust" filter in front of the user.** The one measured gate rejected everything on one model and passed 54 malicious entries on another. Mechanical checks are a better pre-filter: hidden-Unicode scanning, secret redaction (Codex does this), and a flag on proposals from runs that read web or other external content (Codex can exclude those).
9. **Keep the always-loaded index to pointers with dates.** One line per note: what it covers, when it was written, which run it came from, when it was last confirmed. Treat its content as context, not as instructions with system authority. Show the age of each entry to the user and the agent, since staleness is the most common complaint and nothing in the literature fixes it automatically.
10. **Supersede; do not overwrite or consolidate automatically.** A correction should be a new dated note that marks the old one superseded, which git history preserves anyway. Background consolidation lost accuracy in both studies that measured it. If consolidation is added, run it as a proposed diff the user approves, as Anthropic's dream job does by writing to a new store.
11. **Scope by repository and user, and watch for the exception.** Keep repository notes in the repository and personal preferences outside it and uncommitted, because committed memory is shared with everyone who clones it and 28% of audited assistant memories held personal data. If a folder-attached agent turns out to need notes that only make sense for its job, add a per-agent file then, not before.
12. **Give the reviewer the instructions and the acceptance check, and be cautious with learned notes.** The reviewer should see which notes the writer loaded and treat them as claims to check, not as shared truth. Whether a reviewer does better with or without the learned notes is a question the hub can answer itself by running both.
13. **Pass a summary plus the link, and quote requirements verbatim.** The work order already links back to the thread. Agents should be able to open the thread section they need on demand. For interdependent coding work split across agents, the decisions made so far should travel in full.
14. **Do not adopt a dedicated memory layer now.** Independent studies place them below naive retrieval or memory-off, they add cost, most had advisories in 2026, and none ships an end-user view. Plain files in git plus keyword search over threads fits the evidence that lexical search is competitive and that strong models narrow the gap between retrieval methods. Revisit if thread history outgrows what search can serve.
15. **Make deletion follow provenance.** Because each note records the run and thread it came from, deleting a thread can list the notes derived from it. Neither Anthropic nor OpenAI does this for chat memory.

```mermaid
flowchart TD
  T[Thread: complete record of discussion and runs]
  WO[Work order: goal, acceptance check, files, link to thread]
  I[Instruction file: user-written, short, in the repository]
  N[Learned notes: dated files with source run]
  X[Index: pointers with dates, always loaded]
  A[Coding agent: memory mounted read-only]
  R[Reviewer: fresh context, no run notes]
  P[Run report with proposed note diffs]
  U[User approval]
  T --> WO --> A
  I --> A
  X --> A
  N -. read on demand .-> A
  A --> P --> T
  I --> R
  WO --> R
  P --> U
  U -- accepted, written by the hub --> N
  N --> X
  T -. searchable on demand .-> A
```

### What the hub could test that the literature has not

- Repository-scoped against agent-scoped notes on the same tasks.
- A reviewer with and without the learned notes.
- Approve-before-save against notify-after-save, on error rate and on how often the user actually reads the proposal.
- Whether dated, superseding notes reduce stale-memory errors.

## 9. What I couldn't verify or find

**How sources were read**

- **Pages reached me through a summarising fetch tool.** Table figures are as extracted from arXiv HTML or abstract pages. Spot-check any single number against the PDF before quoting it as a headline.
- **Text aimed at automated readers.** Several documentation pages and one project README (Claude Code, Codex, Mem0, Cline, Mastra, Hindsight) contained text addressed to automated agents. I treated it as page content, did not act on it, and do not reproduce it.
- **Model names** such as gpt-5.5, gpt-5.6-sol, GPT-5.6-Luna, sonnet5, Qwen3.5-9B and DeepSeek-V3.1 are reported as the 2026 sources give them. I did not check them independently.

**Sources I could not open**

- Letta's filesystem benchmark post, its pricing page and its "next phase" post (HTTP 403). The 74.0% and 68.5% figures rest on secondary summaries.
- The full text of DolphinBench's PDF and the EMNLP 2026 paper "Are Online Skill and Memory Modules Always Worth Their Tokens?" ([paper](https://aclanthology.org/2026.emnlp-main.1657.pdf)†); the PDFs could not be parsed.
- The official Antigravity Knowledge page (a third-party mirror was used) and the official MITRE ATLAS pages (mirrors were used).
- OpenAI's own announcement of the June 2026 memory change; Anthropic's news and engineering posts on app memory; the Claude Agent SDK docs on memory loading; the Cognition post; the primary Forever Security, StepSecurity and Check Point write-ups.

**Claims that rest on abstracts, snippets or secondary sources (marked † in the text)**

- Abstract only: Ground Truth First, the Compliance Trap, the Fragility paper, Waseem et al., MemoryArena, DreamBench-SWE, Bad Memory, the systematisation of memory poisoning ([arXiv 2606.04329](https://arxiv.org/abs/2606.04329)†), MemDev-Bench, SkillsBench, AFTER, SkillGLoW, the shared-memory replication, Lost in the Middle, Voyager.
- Snippet only: the numbers for AgentPoison, MINJA, MEXTRA and HaluMem; the CHI 2026 and arXiv user studies; the MemPalace audit; every vendor incident and criticism in section 4; press coverage of ChatGPT "Dreaming".
- Unverified and left out of the findings: a claim that self-generated skills fall below the no-skill baseline in SkillsBench; a blog's cross-session attack success rates of 55.5% and 81.7% ([OpenChamber](https://openchamber.dev/blog/agent-memory-research/)†); a blog report that no memory file was ever removed in 2,406 Claude Code transcripts; Hindsight's claim of independent reproduction; an 82.8% recall figure for ChatGPT with no OpenAI source.

**Unresolved conflicts between sources**

- **LoCoMo conversation length**: about 9,000 tokens (a Mem0-adjacent summary), 16,000 to 26,000 (Zep), about 26,031 (Mem0's paper). I did not check the original paper.
- **LoCoMo answer-key error rate**: 6.4% in one audit, 7.0% flagged (3.38% wrong) in another.
- **Mem0 against Zep on LoCoMo**: Mem0's paper scored Zep at 65.99; Zep's corrected figure is 75.14 plus or minus 0.17; Mem0's re-run gives 58.44 plus or minus 0.20; Zep's first figure of 84% contained an acknowledged calculation error; Mem0's 2026 page lists Zep at 80.32% while Zep claims 94.7. Never reconciled ([zep-papers issue 5](https://github.com/getzep/zep-papers/issues/5), [Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)). Zep's page also says "24%" in its metadata and about 10% in its body.
- **Mem0's own LoCoMo score**: 66.88 (2025 paper), 71.4 (own 2026 blog, old algorithm), 74% (own explainer), 92.5 (2026), against "independent reruns near 58%" from an anonymous blog that does not name who ran them, and 0.569 to 0.613 in Microsoft's re-run.
- **Letta's comparison point**: Letta cites 68.5% for Mem0's graph variant; Mem0's paper says 68.44. One secondary source says Letta's agent used "no memory tools"; another says one of its tools is semantic search.
- **Who leads LongMemEval**: Maximem Synap 95.6% (its blog) against 92% (its arXiv abstract, [arXiv 2607.21503](https://arxiv.org/abs/2607.21503)†); Agent Zero 95.60%; OMEGA 95.4%; Mem0 94.4%. Mastra's 94.87% is a per-category average that becomes 93.6% with equal weighting, and its gpt-4o figure is 84.23% on its own page and 84.8% in an independent article.
- **Zep on LongMemEval**: 71.2% with gpt-4o and 63.8% with gpt-4o-mini in its paper; a blog attributes 63.8% to GPT-4o; a 2026 self-report gives 90.2%.
- **MemOS**: 88.83 and 89.20 self-reported against 62.0 to 78.0 in the independent Memory Tax study. **Supermemory**: a homepage "97%" that is a retrieval metric, against 81.6 and 58.4 elsewhere, and last place in Mem0's DolphinBench. **Google Memory Bank**: about 70 in its paper against 42.4 in a competitor's re-run.
- **Zep latency**: 0.632 s p95 (Zep), 0.778 s (Mem0), 104 ms p50 (a 2026 self-report), and "near six seconds" (an anonymous blog).
- **AGENTS.md studies**: Gloaguen et al. find higher cost and no success gain; Lulla et al. find lower run time and fewer output tokens without measuring correctness. The Gloaguen abstract says "no improvement" in the ICLR listing and "tend to reduce" on arXiv ([ICLR listing](https://iclr.cc/virtual/2026/10021142), [arXiv abstract](https://arxiv.org/abs/2602.11988)).
- **Raw history for coding**: VibeMemBench finds raw transcripts hurt through volume; MemDev-Bench's abstract says raw trajectories cut steps more than memory systems. They measure different things (resolution and steps).
- **Add-all memory**: the paper shows it below a small fixed memory; a Harvard summary says it was below no memory at all ([Harvard D^3](https://d3.harvard.edu/?p=28205)†). The paper is described as a preprint in one place and as an ACL 2026 long paper in another.
- **AgentPoison**: 82% retrieval and 63% end-to-end success (arXiv abstract), an average of 80% (NeurIPS poster), and at least 88% (another listing) ([NeurIPS poster](https://neurips.cc/virtual/2024/poster/94715)†).
- **MINJA replication**: the paper gives its own baseline as both 60% and 62%.
- **Microsoft recommendation poisoning**: 31 companies in Microsoft's post, "over 50 companies" in an OECD record ([OECD](https://oecd.ai/en/incidents/2026-02-12-a2f6)†).
- **Downloads-folder attack**: code execution through the attacker's server is given as about one in five tries by one outlet and about half by another.
- **Claude Code memory and the system prompt**: Cisco says v2.1.50 removed user memories from the system prompt; the current sub-agent docs say a sub-agent's system prompt includes the first 200 lines or 25KB of its `MEMORY.md`. I could not reconcile these. Sources also conflict on where a sub-agent's local-scope memory is stored.
- **Anthropic and Cognition** disagree on whether sub-agents should share full context. Section 7 gives the reconciliation by task type, which is a commentator's and mine, not a tested result.
- **Vendor product details**: Gemini's help page says memory is not available in Live chats while a press report says it is ([Android Authority](https://www.androidauthority.com/gemini-live-memory-personal-intelligence-3679235/)†); a competitor says Antigravity agents "don't remember conversations", against the Knowledge Items description ([MemoryLake](https://www.memorylake.ai/en/blogs/antigravity-vs-claude-code)†); the Grok Build page calls `/memory` read-only while its screenshot shows delete hints; Grok Bot launch dates vary; Claude's cross-chat memory is described as free for all in one blog and paid-only in another.
- **Tools**: Mem0's docs say ADD-only while a practitioner post describes silent deletion (possibly the older algorithm); Mem0 pricing and compliance, Cognee funding and Supermemory funding each have conflicting third-party figures; the Mem0 2026 blog page carries three different dates; the GitHub API returned 315 stars against 2,689 forks for Microsoft Agent Framework, which looks wrong.
- **Venues**: MemoryAgentBench and BEAM are called ICLR 2026 by secondary pages but not on their arXiv pages; Agent Workflow Memory shows no venue on arXiv but has an ICML 2025 proceedings page ([PMLR](https://proceedings.mlr.press/v267/wang25bx.html)); Mem0's paper is a preprint on arXiv and an ECAI 2025 paper on Mem0's blog.

**Evidence I looked for and did not find**

- A controlled comparison of delete, invalidate and append-only conflict strategies on one backbone and benchmark.
- A peer-reviewed three-way comparison of file, vector and graph memory on one backbone.
- An independent head-to-head of Mem0, Zep, Hindsight, Cognee and Letta on one harness and judge.
- An independent study of Claude Code auto memory or CLAUDE.md alone on success rates.
- Any study of when in a session to write memory, of consolidation schedules, or of a tested memory token budget.
- Any measurement of staleness over calendar time, or a controlled test of timestamps or expiry as a fix.
- A controlled study on realistic tasks comparing shared, private and hybrid memory between agents.
- A user study comparing approve-before-save with notify-after-save.
- Published accuracy numbers from any of the four vendors, a vendor response to the criticisms in section 4, or a regulator decision about assistant memory.
- A named production deployment with measured before-and-after quality for any memory tool.
- Whether the add-all penalty and the coding results hold for late-2026 frontier models from Anthropic and OpenAI. VibeMemBench tested neither vendor's models.
