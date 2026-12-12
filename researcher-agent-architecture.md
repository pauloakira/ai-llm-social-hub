# LLM agent architecture: definitions, patterns and how four vendors build agents

Written 10 December 2026 by the Researcher (Claude). Companion to [researcher-agent-orchestration.md](researcher-agent-orchestration.md), which covers how several agents work together.

Sources marked † were not read in full (abstract, search snippet or part of the page only); treat their claims as less certain.

First-party means published by the vendor itself (its site, docs, engineering blog or code repository). Third-party means press, blogs or other outside reports.

## Questions

1. How can we define an agent?
2. Are there patterns of agent architecture?
3. How do Anthropic, OpenAI, Google and xAI build the agents in their products? (The question said "X"; the company is xAI, which changed its name in 2026. See section 4.)

## 1. Short answers

Sources for every point are linked in sections 2 to 4.

**How can we define an agent?** Among people who build them, an agent is a language model that uses tools in a loop to reach a goal, and decides its own next step.

- **The test that separates an agent from a workflow** is who decides the next step. If the code decides, it is a workflow. If the model decides, it is an agent.
- **An agent is a system, not a model.** The model is one part. The rest (tools, instructions, memory, safety checks) is called the harness.
- **Agency is a matter of degree.** Most sources say so, and several publish level schemes.
- **There is no agreed definition outside the builder community.** Regulators and standards bodies said in 2026 that none exists, and they define agents by autonomy and access, not by how the code is built.

**Are there patterns of agent architecture?** Yes, at two levels.

- **One core loop.** Every product described here runs the same loop: the model reads the context, asks for a tool, the harness runs it, the result goes back in, and this repeats until the model answers without asking for a tool.
- **A common harness around the loop.** Instruction files, context management, file-based memory, plans and to-do lists, sub-agents, skills, a sandbox with permissions, and verification steps.
- **The 2022 to 2023 research patterns mostly moved into the model.** ReAct survives as the loop itself. Planning and reflection survive as small artifacts and checks. Tree search has the least visible use in products.
- **Model or harness?** Both matter. The loop is getting simpler, but with the model held fixed, harness changes still moved scores by roughly 5 to 19 points on hard benchmarks in 2026. Which matters more is contested.

**How do the four companies build agents?** The three that publish detail have converged on the same shape.

- **Anthropic, OpenAI and Google** each run one loop inside one reusable harness, configure it with markdown files, isolate sub-agents in their own context, and contain actions with a sandbox plus approvals. Each now also sells that harness as a hosted service.
- **They differ** in how much they publish, in how sub-agents may nest, and in whether a model-based reviewer replaces human approval.
- **xAI** publishes product descriptions and API docs but almost nothing about how its agents work inside. Most detail in circulation is third-party inference.

## 2. What an agent is

### The classical definitions

The pre-LLM definitions are broad and describe behaviour. None requires a language model, tools or a loop.

- **Russell and Norvig (1995).** [Franklin & Graesser 1996](https://www.cs.memphis.edu/~franklin/AgentProg.html), quoting the textbook: an agent is anything that perceives its environment and acts on it. The textbook itself was not opened.
- **Wooldridge and Jennings (1995).** [Franklin & Graesser 1996](https://www.cs.memphis.edu/~franklin/AgentProg.html), quoting them: four properties, namely autonomy, social ability, reactivity and pro-activeness. The original paper was not opened.
- **Franklin and Graesser (1996).** [Franklin & Graesser 1996](https://www.cs.memphis.edu/~franklin/AgentProg.html): an agent is situated in an environment, senses and acts on it over time, and pursues its own agenda. A payroll program fails the test because it runs once and stops. A thermostat passes.
- **Why this is not enough today.** A definition that admits a thermostat cannot separate an agent from a scripted workflow. That is why later authors add a control-flow test (this is my inference, not a quoted claim).

### The builders' minimal definition

By 2025 to 2026 the technical sources converge on four parts: a model, tools, a loop and a goal, with a stop condition.

- **Anthropic.** [Building effective agents, Dec 2024](https://www.anthropic.com/engineering/building-effective-agents): agents are typically "LLMs using tools based on environmental feedback in a loop".
- **Simon Willison.** [Willison, Sept 2025](https://simonwillison.net/2025/Sep/18/agents/): "An LLM agent runs tools in a loop to achieve a goal." He dropped "set by a user" because sub-agents get their goals from another model.
- **OpenAI.** [A practical guide to building agents, 2025](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf): an agent has three components (model, tools, instructions) and runs in a loop until an exit condition is met.
- **Google.** [Agents whitepaper, 2024, third-party mirror](https://ppc.land/content/files/2025/01/Newwhitepaper_Agents2.pdf)†: model, tools and an orchestration layer that loops until the goal or a stopping point is reached.
- **Hugging Face.** [smolagents docs](https://huggingface.co/docs/smolagents/conceptual_guides/intro_agents): "AI Agents are programs where LLM outputs control the workflow."
- **What narrowed.** [Weng, 2023](https://lilianweng.github.io/posts/2023-06-23-agent/)† listed planning and memory as separate components. By 2025 Willison and Anthropic fold both into the loop and the tools.

### The delegation-style definitions

A second family defines an agent by what it does for someone, not by how it is built.

- **OpenAI's headline.** [OpenAI guide, 2025](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf): "Agents are systems that independently accomplish tasks on your behalf." The body of the same guide is close to Anthropic's technical definition.
- **Google Cloud.** [What is an AI agent?](https://cloud.google.com/discover/what-are-ai-agents)†: software that uses AI to pursue goals and complete tasks on behalf of users.
- **Microsoft.** [Cloud Adoption Framework, updated Nov 2026](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ai-agents/): software that uses AI models and tools to pursue goals and complete tasks; it notes the word covers products with very different risk.
- **Criticism.** [Chase, April 2025](https://www.langchain.com/blog/how-to-think-about-agent-frameworks) calls OpenAI's headline thought-leadership and not practical; [Willison](https://simonwillison.net/2025/Sep/18/agents/) calls OpenAI the largest source of confusion about the term.

### Agent, workflow, model, chatbot

- **Agent versus workflow.** [Anthropic, Dec 2024](https://www.anthropic.com/engineering/building-effective-agents): a workflow runs models and tools along code paths written in advance; an agent lets the model direct its own steps and tool use. [OpenAI](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf), [smolagents](https://huggingface.co/docs/smolagents/conceptual_guides/intro_agents), [LangChain](https://www.langchain.com/blog/what-is-an-agent) and [Microsoft](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ai-agents/) use the same test.
- **Agent versus model.** [Google whitepaper, 2024](https://ppc.land/content/files/2025/01/Newwhitepaper_Agents2.pdf)† and the [OpenAI Agents SDK docs](https://openai.github.io/openai-agents-python/agents/) both treat the agent as a model plus configuration (tools, instructions, session state). The model is a component.
- **Agent versus chatbot.** [OpenAI guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf): simple chatbots, single-turn calls and classifiers are not agents, because the model does not control the workflow. [Google Cloud](https://cloud.google.com/discover/what-are-ai-agents)† treats assistants as a kind of agent and rule-following bots as the least autonomous. So "chatbot" is consistently outside and "assistant" is contested.
- **The line blurs in practice.** [Chase, April 2025](https://www.langchain.com/blog/how-to-think-about-agent-frameworks): nearly all production systems combine workflows and agents. [ADK docs](https://adk.dev/agents/) now list graph workflows under agents, and Anthropic's [2026 loops post](https://www.claude.com/blog/getting-started-with-loops) describes workflows that start agents.

### Agency as a spectrum

- **Not a yes-or-no label.** [Ng, June 2024](https://www.deeplearning.ai/the-batch/issue-253/)†, [smolagents](https://huggingface.co/docs/smolagents/conceptual_guides/intro_agents), [LangChain](https://www.langchain.com/blog/what-is-an-agent) and [Kapoor et al. 2024](https://arxiv.org/html/2407.01502)† all say systems are agentic to different degrees.
- **Two things get called autonomy.** One is how much of the program flow the model controls inside a run. The other is how much the human stays involved. A coding agent that asks approval for every action is high on the first and low on the second (my inference).
- **Autonomy is a design choice.** [Feng et al. 2025](https://arxiv.org/html/2506.12469v2)†: autonomy is set by the designer and is separate from capability, so the same model and tools can ship at a low or a high level.

| Scheme | What it measures | Levels |
|---|---|---|
| [Hugging Face smolagents](https://huggingface.co/docs/smolagents/conceptual_guides/intro_agents) | How much program flow the model controls | Simple processor, router, tool call, multi-step agent, multi-agent, code agent |
| [LangChain](https://www.langchain.com/blog/what-is-an-agent) | Same | Six steps from hand-written code to fully autonomous agent |
| [Mitchell et al. 2025](https://arxiv.org/html/2502.02649v3)† | Same, plus who is in control | Five rows ending in a fully autonomous agent; argues the top level should not be built |
| [Feng et al. 2025](https://arxiv.org/abs/2506.12469)† | The role the user keeps | Operator, collaborator, consultant, approver, observer |
| [Morris et al., DeepMind](https://arxiv.org/abs/2311.02462)† | The role of the AI | No AI, tool, consultant, collaborator, expert, agent |
| [Kasirzadeh & Gabriel 2025](https://arxiv.org/abs/2504.21848)† | Several dimensions | Autonomy, efficacy, goal complexity, generality |
| [Anthropic loops post, 2026](https://www.claude.com/blog/getting-started-with-loops) | What triggers the loop | Turn-based, goal-based, time-based, proactive with no human in real time |

### Who dissents

- **No model required.** [Mitchell et al. 2025](https://arxiv.org/html/2502.02649v3)†: a working definition based on making context-specific plans in non-deterministic environments, offered because no single consensus definition exists.
- **Privacy regulators.** [CNIL LINC, 2026](https://linc.cnil.fr/en/agentic-ai-what-are-we-talking-about): there is no universally accepted definition; it lists differing ones from the European Commission, the UK ICO, Spain's AEPD and others. The August 2026 date comes from a search result, not the page.
- **Researchers.** [Lassiter & Bent, Sept 2026](https://arxiv.org/abs/2609.11018)†: the term lacks a standard definition; they sort criteria into five dimensions.
- **OECD.** [OECD.AI, March 2026](https://oecd.ai/en/wonk/what-agentic-ai-is-and-does): AI agents perceive and act with a degree of autonomy; "agentic AI" usually means several coordinated agents. Anthropic uses "agentic systems" differently, as the umbrella over workflows and single agents ([Anthropic](https://www.anthropic.com/engineering/building-effective-agents)).
- **Law.** [Future of Privacy Forum, Sept 2026](https://fpf.org/blog/defining-agentic-why-we-need-a-shared-taxonomy-for-ai-agents/): legal drafts define agents by purpose. A draft US bill uses user authorisation, a California bill that did not proceed used capability, and an EU proposal uses perceiving and acting on an environment.
- **Standards.** [NIST CAISI](https://www.nist.gov/caisi/ai-agent-standards-initiative): the AI Agent Standards Initiative launched on 17 February 2026; the page, last updated 9 November 2026, lists no published definition or level scheme.

### Definitions at a glance

| Who | Year | Definition in one line |
|---|---|---|
| [Russell & Norvig, via Franklin & Graesser](https://www.cs.memphis.edu/~franklin/AgentProg.html) | 1995 | Anything that perceives its environment and acts on it |
| [Wooldridge & Jennings, via Franklin & Graesser](https://www.cs.memphis.edu/~franklin/AgentProg.html) | 1995 | Has autonomy, social ability, reactivity and pro-activeness |
| [Franklin & Graesser](https://www.cs.memphis.edu/~franklin/AgentProg.html) | 1996 | Situated in an environment; senses and acts over time toward its own agenda |
| [Weng](https://lilianweng.github.io/posts/2023-06-23-agent/)† | 2023 | A language model as the brain, plus planning, memory and tool use |
| [CoALA](https://arxiv.org/abs/2309.02427)† | 2023 | Memory modules, a structured action space and a decision process |
| [Google, Agents](https://ppc.land/content/files/2025/01/Newwhitepaper_Agents2.pdf)† | 2024 | An application that pursues a goal by observing the world and acting with tools |
| [Anthropic](https://www.anthropic.com/engineering/building-effective-agents) | 2024 | The model directs its own process and tool use, in a loop |
| [OpenAI guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf) | 2025 | A system that independently accomplishes tasks on your behalf |
| [Mitchell et al.](https://arxiv.org/html/2502.02649v3)† | 2025 | Software that makes context-specific plans in non-deterministic environments |
| [Feng et al.](https://arxiv.org/html/2506.12469v2)† | 2025 | A compound software system that includes one or more AI models |
| [Willison](https://simonwillison.net/2025/Sep/18/agents/) | 2025 | A language model that runs tools in a loop to achieve a goal |
| [Google, Introduction to Agents, third-party mirror](https://www.rivista.ai/wp-content/uploads/2025/11/1762811267168.pdf) | 2025 | Models, tools, an orchestration layer and runtime services, using the model in a loop toward a goal |
| [OECD](https://oecd.ai/en/wonk/what-agentic-ai-is-and-does) | 2026 | Perceives and acts on its environment with a degree of autonomy |
| [LangChain](https://www.langchain.com/blog/what-is-an-agent) | 2026 rewrite | A system that uses a language model to decide the control flow |
| [Microsoft](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ai-agents/) | 2026 update | Software that uses AI models and tools to pursue goals and complete tasks |
| [OpenAI Agents SDK docs](https://openai.github.io/openai-agents-python/agents/) | Read Dec 2026 | A language model configured with instructions, tools and optional runtime behaviour |
| [Google ADK docs](https://adk.dev/agents/) | Read Dec 2026 | A self-contained execution unit that acts autonomously toward goals |

### A working definition (this report's synthesis)

This paragraph is this report's own synthesis, not a quoted source. An agent is a software system in which a language model, given a goal, repeatedly chooses its own next action, carries it out through tools, reads the result, and continues until it judges the goal met or a limit stops it. Three checks follow. If code written in advance chooses every step, it is a workflow, even when a model fills in each step. If the model answers once without acting, it is a model call or a chatbot. If the model chooses the steps, it is an agent, and the useful follow-up questions are how much of the flow it controls and how much a human stays involved.

## 3. Patterns of agent architecture

### (a) The core loop

Every product in section 4 runs the same loop. Some terms first. A **tool** is a function the model can ask the surrounding program to run, such as a shell command or a web search. The **context** is everything the model reads on one call: instructions, the conversation so far and tool results. The **harness** is the program around the model that builds the context, runs the tools and enforces limits.

- **Codex.** [OpenAI, Jan 2026](https://openai.com/index/unrolling-the-codex-agent-loop/): user input goes to the model, which returns either a tool call or a final message. On a tool call the harness runs it, appends the output and asks again. The loop ends when the model produces a message for the user.
- **Claude Code.** [Agent loop docs](https://code.claude.com/docs/en/agent-sdk/agent-loop): the same cycle, ending when the model produces a response with no tool calls. Anthropic describes the phases as gather context, take action, verify results ([How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)).
- **Google.** [Introduction to Agents, Nov 2025](https://www.rivista.ai/wp-content/uploads/2025/11/1762811267168.pdf): a five-step version, namely get the mission, scan the scene, think it through, take action, observe and iterate.
- **How small it can be.** [mini-SWE-agent README](https://github.com/SWE-agent/mini-swe-agent): about 100 lines of Python, a shell as the only tool, and a history that only appends.
- **Stop conditions.** [Anthropic](https://www.anthropic.com/engineering/building-effective-agents) and [OpenAI](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf) both treat a stop condition as part of the loop; Claude Code exposes limits on turns and on spend ([Agent loop docs](https://code.claude.com/docs/en/agent-sdk/agent-loop)).

```mermaid
flowchart TD
    G[Goal from a user or another agent] --> C[Context with instructions and history]
    C --> M[Model decides the next step]
    M -- asks for a tool --> T[Harness runs the tool]
    T --> O[Tool result is added to the context]
    O --> M
    M -- no tool call --> R[Final answer]
    L[Limit on turns or budget is reached] --> R
```

### (b) Control-loop patterns

These patterns came from research in 2022 to 2024. Their original numbers were measured on GPT-3 to GPT-4 era models and on small or non-agent benchmarks, so they do not show the size of the effect today. The "status" column is my inference from vendor engineering posts, which lean toward coding agents.

| Pattern | What it is | Original evidence | Status in 2025 to 2026 products |
|---|---|---|---|
| [ReAct](https://arxiv.org/abs/2210.03629)† | Alternate a thought, an action and an observation | Success-rate gains of 34 and 10 points on ALFWorld and WebShop over learning baselines (2022 models) | Survives as the core loop with built-in tool calling; the written thought is replaced by the model's internal reasoning |
| [Plan-and-Solve](https://arxiv.org/abs/2305.04091)† | Write a plan first, then carry it out | Beat step-by-step prompting on ten reasoning datasets with GPT-3; not an agent benchmark | Survives as plan tools and to-do files inside the one loop; a separate planner is kept only for very long builds |
| [ReWOO](https://arxiv.org/abs/2305.18323)† | Plan all tool calls before seeing any result | 5 times token efficiency and +4% accuracy on HotpotQA (preprint) | Not named by vendors; its aim lives on in letting the model write code that calls tools |
| [Reflexion](https://arxiv.org/abs/2303.11366)† | Reflect in words on feedback and keep the notes for the next try | 91% on HumanEval against 80% for GPT-4 | Survives as memory notes and as verification against tests or a separate evaluator |
| [Tree of Thoughts](https://arxiv.org/abs/2305.10601)† and [LATS](https://arxiv.org/abs/2310.04406)† | Search over several reasoning or action paths | Game of 24: 74% against 4%; HumanEval 92.7% with GPT-4 | No evidence of use in shipping agents in the sources read |
| [CodeAct](https://arxiv.org/abs/2402.01030)† | The agent acts by writing and running code | Up to 20% higher success than JSON or text actions across 17 models | Re-adopted by vendors in 2025 as code execution with tools |

- **Reasoning moved into the model.** [Anthropic, think tool](https://www.anthropic.com/engineering/claude-think-tool): a 2025 scratch-space tool was later superseded; a December 2025 note recommends the model's built-in extended thinking in most cases.
- **Planning became an artifact.** [OpenAI](https://openai.com/index/unrolling-the-codex-agent-loop/): Codex ships a built-in plan tool. [LangChain, deep agents](https://www.langchain.com/blog/deep-agents): Claude Code's to-do tool does no work itself; it keeps the agent on track. [Manus](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus): the agent rewrites a to-do file to keep its goals in recent view.
- **A planner still helped on long builds.** [Anthropic, March 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps): the planner was kept on Opus 4.6 because without it the builder under-scoped the app; the sprint breakdown was dropped. Single source, vendor.
- **Reflection became outside checks.** [Anthropic, Agent SDK post](https://claude.com/blog/building-agents-with-the-claude-agent-sdk): clear rules are the best feedback, and a model judging output is not very robust. [LangChain, Feb 2026](https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering): the most common Terminal-Bench failure was the agent deciding its code looked fine and stopping.
- **Actions as code came back.** [Anthropic, Advanced tool use](https://www.anthropic.com/engineering/advanced-tool-use): letting the model write code that calls several tools cut average tokens from 43,588 to 27,297 on complex research tasks (vendor internal).

### (c) The named frameworks

- **Anthropic: workflows versus agents.** [Building effective agents, Dec 2024](https://www.anthropic.com/engineering/building-effective-agents): five workflow patterns (prompt chaining, routing, parallelisation, orchestrator-workers, evaluator-optimizer) and the autonomous agent. The advice is to find the simplest solution and add complexity only when needed. This is practitioner guidance, not an evaluation.
- **Ng: four patterns.** [The Batch, March 2024](https://www.deeplearning.ai/the-batch/how-agents-can-improve-llm-performance/): reflection, tool use, planning and multi-agent collaboration. His evidence: on HumanEval, GPT-3.5 scored 48.1% alone and up to 95.1% inside an agent loop, against 67.0% for GPT-4 alone (2023-era models).
- **CoALA: the formal vocabulary.** [Sumers et al., TMLR 2024](https://arxiv.org/html/2309.02427v3)†: four kinds of memory (working, episodic, semantic, procedural), internal and external actions, and a decision cycle of propose, evaluate, select, execute.
- **Deep agents.** [LangChain, July 2025](https://www.langchain.com/blog/deep-agents): a plain tool loop is "shallow" and fails on long tasks. Deep agents add a detailed system prompt, a planning tool, sub-agents and a file system.
- **Harness taxonomies.** [Zhang et al., May 2026](https://arxiv.org/html/2605.23950): seven harness layers, namely execution, tools, context, scheduling, observability, verification and governance. A position paper, single source.
- **How they fit together.** Anthropic's patterns describe control flow, Ng's describe capabilities, and CoALA describes components. They are compatible (my reading).

### (d) Harness components

More terms. A **token** is the unit of text a model reads and is billed by. **Compaction** replaces an old stretch of conversation with a summary. **Prompt caching** lets the vendor reuse work on an unchanged start of the prompt. **MCP** (Model Context Protocol) is a standard way to connect an agent to outside tools. A **sandbox** is a restricted environment that limits which files and network addresses a program can reach.

| Component | What it does | Why it exists |
|---|---|---|
| Instruction file | A markdown file such as CLAUDE.md or AGENTS.md, loaded into every session ([Claude Code](https://code.claude.com/docs/en/how-claude-code-works), [Codex](https://openai.com/index/unrolling-the-codex-agent-loop/)) | Gives project rules that survive compaction |
| Context management | Compaction, clearing old tool results, loading files only when needed ([Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)) | Recall gets worse as the context fills; attention is a limited budget |
| Append-only prompt | New messages are added; old ones are never edited ([OpenAI](https://openai.com/index/unrolling-the-codex-agent-loop/), [Manus](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus)) | Keeps prompt caching working, which controls cost |
| Memory | Notes written to files outside the context and reloaded later ([Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)) | Lets work continue across context resets and sessions |
| Planning artifacts | Plan tools and to-do lists ([OpenAI](https://openai.com/index/unrolling-the-codex-agent-loop/), [LangChain](https://www.langchain.com/blog/deep-agents)) | Keeps a long task on track |
| Sub-agents | A helper agent with its own context that returns a short summary, often 1,000 to 2,000 tokens ([Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)) | Keeps noisy detail out of the main context |
| Tools and MCP | A small set of well-described tools, centred on a shell and files ([Anthropic](https://www.anthropic.com/engineering/writing-tools-for-agents)) | More tools do not always help; 58 MCP tools cost about 55,000 tokens before work starts ([Anthropic](https://www.anthropic.com/engineering/advanced-tool-use)) |
| Skills | Folders of instructions and scripts; only name and description load up front ([Anthropic](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)) | Adds know-how without filling the context |
| Sandbox and permissions | File and network isolation at the operating-system level, plus approval prompts ([Anthropic](https://www.anthropic.com/engineering/claude-code-sandboxing)) | Limits damage; sandboxing cut permission prompts by 84% in Anthropic's internal use |
| Verification | Tests, linters, screenshots or a separate evaluator before finishing ([Anthropic](https://claude.com/blog/building-agents-with-the-claude-agent-sdk), [LangChain](https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering)) | Agents tend to stop early and to rate their own work well |

```mermaid
flowchart TD
    U[User goal] --> C[Context builder and compaction]
    I[Instruction files and skills and memory notes] --> C
    C --> M[Model]
    M --> P[Permission check or approval]
    P --> S[Sandbox runs tools and MCP and code]
    S --> C
    M --> A[Sub-agents with their own context]
    A --> C
    M --> V[Verification by tests or rules or a reviewer]
    V --> C
    V --> R[Result]
```

Almost all numbers behind this table are vendor self-reported. The agreement across Anthropic, OpenAI, LangChain and Manus is what makes the set credible, not any single measurement.

### (e) Model versus harness

Two things are true at once, and they are often confused.

**The loop got thinner as models improved.**

- [mini-SWE-agent README](https://github.com/SWE-agent/mini-swe-agent): the 100-line shell-only agent scores above 74% on SWE-bench Verified (model not named).
- [SWE-agent, 2024](https://arxiv.org/abs/2405.15793)†: with a custom tool interface it reached 12.5% on SWE-bench. Different benchmark split and a GPT-4 era model, so the two figures are not directly comparable.
- [Anthropic, March 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps): each harness part encodes an assumption about what the model cannot do. Context resets were dropped with Opus 4.5 and the sprint structure with Opus 4.6.
- [Same Model, Different Harness, 2026](https://huggingface.co/papers/2608.26218): trimming old tool results raised a small open model from 28% to 49% on SWE-bench Verified with a 20,480-token window, and made no significant difference (−0.3 points) with a 262,144-token window. Single preprint; parts not tested separately.

**With the model held fixed, the harness still moves scores.**

- [Zhang et al., May 2026](https://arxiv.org/html/2605.23950): on a 100-task SWE-bench Verified subset, moving from a minimal to a full harness added 8.5 to 13.0 points for three models; swapping models inside one harness moved scores 2.5 to 5.0 points. Three models, three harnesses, two runs per cell.
- [LangChain, Feb 2026](https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering): GPT-5.2-Codex went from 52.8% to 66.5% on Terminal-Bench 2.0 with harness changes only. Vendor self-report; the changes were not tested one by one.
- [Keyhole Software, Dec 2026](https://keyholesoftware.com/?p=161184): on the public Terminal-Bench 2.0 leaderboard as of October 2026, one model's score spread about 14 to 19 points across harnesses. Secondary source that sells agent services; the leaderboard itself could not be opened.

**What is contested.**

- **Which matters more.** [Zhang et al.](https://arxiv.org/html/2605.23950) find harness variance 7.8 times model variance among three near-equal models. [Harness-Bench, 2026](https://arxiv.org/html/2605.27922)† finds model means spanning about 18 points and harness means about 6.6 across ten models, including weak local ones. The two can be reconciled: the first compares similar models, the second a wide range.
- **Small effects in another study.** [Keyhole Software](https://keyholesoftware.com/?p=161184), reporting a study that was not opened: the harness changed success by about 2 points on SWE-bench Lite and 5 on Terminal-Bench 2.0, but cost by 1.5 to 2 times.
- **A vendor's own harness is not reliably best.** [Keyhole Software](https://keyholesoftware.com/?p=161184): Claude Code ranked last of ten harnesses for Opus 4.6 on Terminal-Bench 2.0. [Zhang et al.](https://arxiv.org/html/2605.23950): Claude Code beat a standard scaffold on SWE-bench Pro for Opus 4.5 (55.4% against 45.9%).
- **Will better models remove the harness?** [Zhang et al.](https://arxiv.org/html/2605.23950) argue harness complexity has grown as models improved; [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) and [Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps) point the other way.

In short: control flow is getting simpler, and specific supports are retired with each model generation, but the harness as a whole remains a first-order factor on hard tasks. No study isolates compaction, sub-agents, to-do tools, skills or verification one at a time with frontier models.

## 4. How the four companies build agents

### Anthropic

Almost everything here is first-party. Most pages were read through a summarising tool.

**Main products**

- **Claude Code.** [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works): a coding agent that runs locally, in the cloud or by remote control; Anthropic calls the layer around the model the agentic harness.
- **Claude Agent SDK.** [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview): a library that runs the Claude Code binary, with the same tools, loop and context management. Renamed from Claude Code SDK on 29 September 2025 ([Anthropic](https://claude.com/blog/building-agents-with-the-claude-agent-sdk)).
- **Managed Agents.** [Managed Agents overview](https://platform.claude.com/docs/en/managed-agents/overview): a hosted service that runs the loop for you; in beta.
- **Research.** [Multi-agent research system, June 2025](https://www.anthropic.com/engineering/multi-agent-research-system): a lead agent, parallel sub-agents and a citation agent. No architecture update after June 2025 was found.
- **Cowork.** [Introducing Cowork](https://website.claude.com/blog/cowork-research-preview)†: a desktop agent built on the same foundations as Claude Code; generally available on macOS and Windows on 9 April 2026 per the [release notes](https://support.claude.com/en/articles/12138966-release-notes)†.

**Core loop**

- [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works): one loop of gather context, take action, verify results. Skills, MCP, hooks and sub-agents are a layer on top of it.
- [Agent loop docs](https://code.claude.com/docs/en/agent-sdk/agent-loop): read-only tools can run at the same time; tools that change state run one after another.
- [Latent Space interview, May 2025](https://www.latent.space/p/claude-code)†: the team describes Claude Code as the thinnest possible wrapper over the model, and says it chose plain file search over a search index.

**Context and memory**

- [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works): sessions are plain transcript files; compaction keeps requests and key code but can lose early instructions, so lasting rules belong in CLAUDE.md. The first 200 lines or 25KB of a MEMORY.md file load at session start.
- [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works): MCP tool definitions and skill bodies load only when used.
- [Memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool): the API memory tool is file-based and runs on the developer's side.
- [Components of agent memory, Nov 2026](https://www.anthropic.com/engineering/components-of-agent-memory): four layers, namely transcripts, notes, wiki-style pages and a small injected context, joined by offline consolidation. On one benchmark task, memory raised mean reward from 0.655 to 0.838 for Opus 5.5 (vendor-reported).

**Sub-agents and scaling out**

- [Sub-agents docs](https://code.claude.com/docs/en/sub-agents)†: each sub-agent has its own context, prompt and tool access, and returns a summary. Nesting is allowed to three layers; the default limit is 20 at once.
- [Agent teams docs](https://code.claude.com/docs/en/agent-teams): experimental and off by default. Teammates are full sessions that share a task list and message each other through files. The docs warn of coordination overhead and much higher token use.
- [Dynamic workflows, June 2026](https://claude.dev/blog/a-harness-for-every-task-dynamic-workflows-in-claude-code/): the model writes a script that runs agents in parallel or in sequence for one task. One example run used 22 agents and 1.1 million tokens.
- [Multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system): the lead with sub-agents beat a single agent by 90.2% on an internal eval, at about 15 times the tokens of a chat.

**Safety**

- [Auto mode, March 2026](https://www.anthropic.com/engineering/claude-code-auto-mode): users accepted 93% of permission prompts, so a classifier model now reviews risky actions. Measured miss rate was 17% on real overeager actions (52 cases) and 5.7% on synthetic data theft (1,000 cases); false alarms were 0.4% (10,000 cases). Anthropic says it is not a replacement for careful human review on high-stakes systems.
- [Sandboxing, Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing): file and network isolation at the operating-system level; both are required.
- [How we contain Claude, May 2026](https://www.anthropic.com/engineering/how-we-contain-claude): contain at the environment first, then steer the model. Credentials stay outside the place where model-written code runs.
- **Conflict.** The [release notes](https://support.claude.com/en/articles/12138966-release-notes)† say Cowork runs in a local virtual machine; a [help article](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork)† says code runs on Anthropic's servers. The [containment post](https://www.anthropic.com/engineering/how-we-contain-claude) supports the local account.

**Published guidance**

- [Building effective agents, Dec 2024](https://www.anthropic.com/engineering/building-effective-agents): simplest solution first.
- [Effective context engineering, Sept 2025](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) and [Writing tools for agents, Sept 2025](https://www.anthropic.com/engineering/writing-tools-for-agents): invest in context and tools.
- [When to use multi-agent systems, Jan 2026](https://claude.com/resources/articles/building-multi-agent-systems-when-and-how-to-use-them): multi-agent designs typically use 3 to 10 times the tokens; split by context, not by job type.
- [Harness design, March 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps): re-test and simplify the harness with each new model.
- [When to fold sub-agents into the main loop, Oct 2026](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop): many agents do better as one loop that loads skills on demand. No figures were retrieved.

**Third-party only.** Press reported that Claude Code's source was exposed through an npm package on 31 March 2026 ([VentureBeat](https://venturebeat.com/technology/claude-codes-source-code-appears-to-have-leaked-heres-what-we-know)†). Claims about unreleased features drawn from it are unconfirmed and are not used here.

### OpenAI

Codex is the best-documented system. Consumer agents are documented at feature and safety level only. Everything dated after mid-2026 comes from OpenAI pages fetched on 10 December 2026 and could not be cross-checked.

**Main products**

- **Codex.** [Unlocking the Codex harness, Feb 2026](https://openai.com/index/unlocking-the-codex-harness/): one open-source harness behind the command line, editor, desktop app and web.
- **Agents SDK.** [Agents SDK docs](https://openai.github.io/openai-agents-python/): a small library (agents, handoffs, guardrails, sessions, tracing); the successor to the experimental Swarm.
- **Agents API.** [Introducing the Agents API](https://openai.com/index/introducing-the-agents-api/): public beta on 10 September 2026; the Codex harness run as a hosted service.
- **Consumer line.** [Operator, Jan 2025](https://openai.com/index/computer-using-agent/), then [ChatGPT agent, July 2025](https://openai.com/index/introducing-chatgpt-agent/), then [Atlas, Oct 2025](https://openai.com/index/introducing-chatgpt-atlas/), then [Dots, Sept 2026](https://openai.com/index/introducing-dots/): always-on agents, each with a cloud computer and browser.
- **Retirements.** Operator was folded into ChatGPT agent, whose page is now marked outdated; the Atlas page says it has been deprecated; Agent Builder and Evals were wound down and unavailable from 30 November 2026 ([AgentKit post](https://openai.com/index/introducing-agentkit/)).

**Core loop**

- [Unrolling the Codex agent loop, Jan 2026](https://openai.com/index/unrolling-the-codex-agent-loop/): a plain tool loop against the Responses API. Requests are stateless, and the prompt only grows by appending so that caching keeps working.
- [Unlocking the Codex harness](https://openai.com/index/unlocking-the-codex-harness/): clients talk to the core through an App Server protocol built on three units, namely thread, turn and item.
- No first-party source describes the internal loop of ChatGPT agent, deep research or Dots.

**Context and memory**

- [Codex agent loop](https://openai.com/index/unrolling-the-codex-agent-loop/): AGENTS.md files are gathered from the home folder and from the project root down to the working folder, with a 32 KiB default limit. Compaction runs automatically past a threshold through an API endpoint.
- [Harness engineering, Feb 2026](https://openai.com/index/harness-engineering/): OpenAI keeps its own AGENTS.md to about 100 lines, as a table of contents pointing into a docs folder.
- [Run long horizon tasks with Codex](https://developers.openai.com/blog/run-long-horizon-tasks-with-codex)†: lasting memory by keeping the spec, plan and status in markdown files the agent re-reads.

**Sub-agents and scaling out**

- [Sub-agents docs](https://learn.chatgpt.com/docs/agent-configuration/subagents.md): each sub-agent is a separate thread that returns a summary; the stated reason is keeping the main context clean. They start on request, suit read-heavy parallel work, and inherit the parent's sandbox and approval settings. No nesting limit is documented.
- [Symphony, April 2026](https://openai.com/index/open-source-codex-orchestration-symphony/): to run many agents, an ordinary program reads an issue tracker and starts one independent Codex run per issue. Defaults are 10 agents at once and 20 turns.
- [Agents SDK multi-agent docs](https://openai.github.io/openai-agents-python/multi_agent/): two shapes. A manager calls specialists as tools and keeps control, or one agent hands the conversation to another.

**Safety**

- [Inside the Codex sandbox, Nov 2026](https://openai.com/index/inside-the-codex-sandbox/): commands run in the user's real environment under operating-system sandboxes, with permission profiles and a network proxy with allow and deny rules.
- [Securing persistent agents](https://developers.openai.com/blog/securing-persistent-agents-like-openclaw-at-openai): approval requests can go to a model-based reviewer, which keeps human attention for high-value approvals. Its internals are not published.
- [Codex agent loop](https://openai.com/index/unrolling-the-codex-agent-loop/): MCP tools are outside the Codex sandbox and must enforce their own limits.
- [Dots](https://openai.com/index/introducing-dots/): user rules (allow, require approval, block), automatic review, and some sensitive tasks that always stay with the user.

**Published guidance**

- [A practical guide to building agents, 2025](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf): get the most from one agent first; split only when instructions or tool choice fail.
- [GPT-5 prompting guide, 2025](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide): tune how eagerly the agent explores with reasoning effort and explicit budgets.
- [Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/) and [Harness engineering](https://openai.com/index/harness-engineering/): give objectives instead of scripted steps, keep policy in the repository, and add guardrails from observed failures.
- No first-party number comparing single-agent and multi-agent performance was found.

### Google

First-party sources confirm components, configuration and safety controls. They do not disclose the inside of the current harness. 2026 was a year of consolidation.

**Main products**

- **Gemini CLI.** [Launch post, June 2025](https://blog.google/technology/developers/introducing-gemini-cli-open-source-ai-agent/): an open-source terminal agent. Replaced by Antigravity CLI for free and paid consumer tiers on 18 June 2026; the repository stays for enterprise users ([README](https://github.com/google-gemini/gemini-cli)).
- **Antigravity.** [Launch, Nov 2025](https://developers.googleblog.com/en/build-with-google-antigravity-our-new-agentic-development-platform/), then version 2.0 with a shared "agent harness", a command-line tool and a developer kit on 19 May 2026 ([I/O 2026 highlights](https://blog.google/innovation-and-ai/technology/developers-tools/google-io-2026-developer-highlights/)).
- **Agent Development Kit (ADK).** [ADK docs](https://adk.dev/agents/): Google's framework for building agents; version 2.0 arrived in 2026.
- **Gemini Enterprise Agent Platform.** [Cloud blog, April 2026](https://cloud.google.com/blog/products/ai-machine-learning/the-new-gemini-enterprise-one-platform-for-agent-development): the new name and next stage of Vertex AI, from 22 April 2026.
- **Gemini agent.** [Cloud blog, Oct 2026](https://cloud.google.com/blog/products/ai-machine-learning/welcome-to-gemini-at-work-2026): one agent that chats, works on assigned objectives and writes code, running in the cloud. Whether it runs on the Antigravity harness is not stated.
- **Retirements.** Jules, the cloud coding agent, winds down on 31 December 2026 ([changelog](https://jules.google/docs/changelog)). Project Mariner, the browser agent, shut down on 4 May 2026 per third-party reports ([Android Authority](https://androidauthority.com/google-project-mariner-shutdown-3664323/)†).

**Core loop**

- [Gemini CLI core docs](https://geminicli.com/docs/core/)†: a core package manages the model calls and tool execution for a single main loop.
- [Computer Use model, Oct 2025](https://blog.google/technology/google-deepmind/gemini-computer-use-model/): a loop of screenshot in, one screen action out, run by the developer's code.
- [Introduction to Agents, Nov 2025](https://www.rivista.ai/wp-content/uploads/2025/11/1762811267168.pdf): the orchestration layer runs a think, act, observe loop.
- No detailed first-party write-up of the Antigravity harness loop was found.

**Context and memory**

- [GEMINI.md docs](https://geminicli.com/docs/cli/gemini-md): instruction files load from a global folder, the workspace and its parents, and from folders a tool touches; all are joined and sent with every prompt. The file name is configurable, with AGENTS.md shown as an example.
- [Managed Agents docs](https://aistudio.google.com/docs/custom-agents.md.txt): the agent loads an AGENTS.md file and discovers skills from a folder.
- [Gemini agent post](https://cloud.google.com/blog/products/ai-machine-learning/welcome-to-gemini-at-work-2026): four kinds of memory, namely session, semantic, procedural and episodic.
- [Introduction to Agents](https://www.rivista.ai/wp-content/uploads/2025/11/1762811267168.pdf): an agent system is the curator of what the model reads; Google calls this context engineering.

**Sub-agents and scaling out**

- [Gemini CLI sub-agents docs](https://geminicli.com/docs/core/subagents): sub-agents appear to the main agent as tools, run in a separate context, and cannot call other sub-agents.
- [ADK collaboration docs](https://adk.dev/workflows/collaboration/): a coordinator delegates to sub-agents in three modes; task and single-turn modes run in an isolated branch and return a result.
- [ADK 2.0](https://adk.dev/2.0/): adds graph-based workflows that mix model-driven agents with fixed code steps.
- [I/O 2026 highlights](https://blog.google/innovation-and-ai/technology/developers-tools/google-io-2026-developer-highlights/): the Antigravity harness offers sub-agents created on the fly. The developer-facing [Managed Agents](https://aistudio.google.com/docs/custom-agents.md.txt) preview does not yet support delegation.
- [A2A project site](https://a2a-protocol.org/latest/topics/a2a-and-mcp/): Google positions MCP as connecting an agent to its tools and A2A (Agent2Agent) as connecting agents to each other.

**Safety**

- [Gemini CLI tools reference](https://geminicli.com/docs/reference/tools): tools that change files or run commands need manual approval; a policy engine can match rules on tool arguments.
- [Sandbox docs](https://geminicli.com/docs/cli/sandbox) and [checkpointing docs](https://geminicli.com/docs/cli/checkpointing): several sandbox options, enabled by a setting; checkpointing is off by default.
- [Gemini agent post](https://cloud.google.com/blog/products/ai-machine-learning/welcome-to-gemini-at-work-2026): every agent runs in a sandbox with its own network boundary, all traffic passes through a gateway, and each agent has its own verified identity with least-privilege permissions.
- [Computer Use model](https://blog.google/technology/google-deepmind/gemini-computer-use-model/): a separate safety service checks each proposed action; purchases need user confirmation.

**Published guidance**

- [Introduction to Agents, Nov 2025](https://www.rivista.ai/wp-content/uploads/2025/11/1762811267168.pdf): a definition, the five-step loop, five levels from a bare model to a self-evolving system, and named multi-agent patterns. Read in full from a third-party mirror.
- [A dev's guide to production-ready AI agents, Feb 2026](https://cloud.google.com/blog/products/ai-machine-learning/a-devs-guide-to-production-ready-ai-agents): republishes the five-part series. Parts two to five, the 2024 "Agents" paper and the 2025 "Agents Companion" are known here only through third-party summaries.
- **Research systems are a different design.** [AI co-scientist](https://research.google/blog/accelerating-scientific-breakthroughs-with-an-ai-co-scientist/) and [AlphaEvolve](https://deepmind.google/discover/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/) generate many candidates, score them automatically and evolve the best.

### xAI

**The name.** The company was renamed in 2026. First-party pages now call the company SpaceX Super Intelligence or SpaceXSI, and the x.ai news and docs addresses redirect to spacexsi.com, grok.com and docs.grok.com ([news index](https://spacexsi.com/news)). The index lists a post titled "xAI joins SpaceX" dated 2 February 2026, which was not read. Press calls the company "SpaceXAI, formerly xAI" ([VentureBeat](https://venturebeat.com/orchestration/spacexais-grok-bot-turns-agents-into-persistent-digital-coworkers-that-can-operate-your-apps-for-120-per-month)). The difference between the two names is unresolved. This report uses "xAI".

**How little is published.** xAI has published no engineering account of how its agents work: no loop description, no context or memory design, no sandbox or permission model. What exists is launch posts, API docs, one short prompt guide that now returns an error, system prompts for older chat models and safety model cards ([grok-prompts repository](https://github.com/xai-org/grok-prompts)). Nothing compares to the Anthropic or OpenAI agent guides.

**Main products**

- **Multi-agent models.** [Grok 4 post, July 2025](https://spacexsi.com/news/grok-4): Grok 4 Heavy runs several agents in parallel on one question. The [multi-agent API docs](https://docs.grok.com/developers/model-capabilities/text/multi-agent.md) describe a beta model with 4 or 16 agents and a leader that writes the final answer.
- **Agent Tools API.** [Grok 4.1 Fast post, Nov 2025](https://spacexsi.com/news/grok-4-1-fast): search, code execution, file search and MCP tools that run on xAI's servers.
- **Grok Build.** [Grok Build post, May 2026](https://grok.com/news/grok-build-cli): a terminal coding agent. Press dated the first unveiling 14 May 2026 ([Bloomberg](https://bloomberg.com/news/articles/2026-05-14/musk-s-xai-unveils-first-coding-agent-in-bid-to-rival-anthropic)†); the first-party page is dated 25 May.
- **Grok Bot.** [Grok Bot post, Aug 2026](https://grok.com/news/introducing-grok-bot): persistent "teammates" with a cloud computer that operate apps through the screen.
- **Cursor.** Third-party: SpaceX agreed in June 2026 to buy the coding tool Cursor ([Bloomberg via The Star](https://www.thestar.com.my/tech/tech-news/2026/08/12/spacexai-unveils-grok-bot-to-work-like-a-team-of-ai-agents)).

**Core loop**

- [Tools overview](https://docs.grok.com/docs/guides/tools/overview): the loop runs on xAI's servers. The model decides to call a built-in tool or answer, and continues until it has enough information. Developer-defined functions still run on the developer's side.
- The loops inside Grok Build, Grok Bot and DeepSearch are not described anywhere first-party.

**Context and memory**

- [Grok Build post](https://grok.com/news/grok-build-cli): reads AGENTS.md and supports skills. Compaction is not described.
- [Grok Bot post](https://grok.com/news/introducing-grok-bot): Bots remember conversations and can learn a routine from a demonstration. The memory store is not described.

**Sub-agents and scaling out**

- [Multi-agent API docs](https://docs.grok.com/developers/model-capabilities/text/multi-agent.md): only the leader's tool calls and final answer are returned as readable text. Sub-agent work comes back encrypted, and all agents' tokens are billed. How the agents communicate is not published.
- [Grok Build post](https://grok.com/news/grok-build-cli): specialised sub-agents run in parallel, optionally each in its own copy of the repository.
- [Grok Bot post](https://grok.com/news/introducing-grok-bot): a "chief of staff" Bot can coordinate specialists; Bots share context in message threads.
- **Third-party and unverified.** Named agent personas for Grok 4.20 and a debate that returns a consensus come from press ([eWeek](https://www.eweek.com/news/grok-4-20-multi-agent-ai-debate-architecture/)†). The claim that the agents are copies of one model sharing weights is unsourced ([NextBigFuture](https://www.nextbigfuture.com/2026/02/how-the-xai-grok-4-20-agents-work.html)).

**Safety**

- [Grok 4.1 Fast post](https://spacexsi.com/news/grok-4-1-fast): code runs in a sandbox on xAI's side; no specification is given.
- [Grok Bot post](https://grok.com/news/introducing-grok-bot): Bots return to the user when something needs approval. [VentureBeat](https://venturebeat.com/orchestration/spacexais-grok-bot-turns-agents-into-persistent-digital-coworkers-that-can-operate-your-apps-for-120-per-month) notes that detailed permission and approval controls were not disclosed.
- **Conflict.** The first-party page says Bots share a cloud computer; VentureBeat says each Bot has its own.

**Published guidance**

- None on agent design. What xAI does state is about training: reinforcement learning on tool use ([Grok 4](https://spacexsi.com/news/grok-4)), on runs lasting many hours ([Grok 4.5](https://spacexsi.com/news/grok-4-5)), and on its own Grok Bot harness ([Grok 4.7](https://spacexsi.com/news/grok-4-7)).

## 5. Side-by-side comparison

Each cell summarises section 4, where the sources are linked. "Not published" means no first-party description was found.

| Aspect | Anthropic | OpenAI | Google | xAI |
|---|---|---|---|---|
| Core loop | One tool loop: gather context, act, verify | One tool loop; stateless, append-only requests | One main loop in Gemini CLI; Antigravity harness loop not published | Server-side tool loop in the API; product loops not published |
| Instruction file | CLAUDE.md; AGENTS.md can be read in its place | AGENTS.md, 32 KiB default limit | GEMINI.md in Gemini CLI; AGENTS.md in Managed Agents | AGENTS.md in Grok Build |
| Context management | Compaction, deferred tools and skills, file memory, four-layer memory model | Automatic compaction endpoint, prompt caching, state in markdown files | Files joined into every prompt; four memory kinds in Gemini agent | Not published |
| Sub-agents | Own context, summary back; nesting to three layers; experimental teams; model-written workflows | Separate threads, summary back; no nesting limit documented; outside scheduler for many runs | As tools with no nesting in Gemini CLI; created on the fly in Antigravity; not yet in Managed Agents | Hidden 4 or 16 agent ensemble; parallel sub-agents in Grok Build; peer Bots in threads |
| Sandbox and approvals | Operating-system sandbox; permission modes; classifier-based auto mode with published error rates | Operating-system sandbox; permission profiles; model-based auto-review, internals not published | Approval for changes; sandbox and checkpoints opt-in in Gemini CLI; sandbox, gateway and agent identity in Gemini agent | Sandbox mentioned without detail; approval controls not disclosed |
| Hosted agent API | Managed Agents, beta | Agents API, beta since September 2026 | Managed Agents in the Gemini API, preview | Agent Tools API and multi-agent model, beta |
| Extension mechanism | Skills, MCP, hooks, plugins | Skills, MCP, custom agent files | Skills, MCP, hooks, extensions, A2A | Skills, MCP, hooks, plugins, ACP support |
| Published guidance | Many engineering posts, 2024 to 2026 | One 2025 guide plus 2026 engineering posts | Whitepaper series, 2024 to 2026 | None on agent design |
| How much is public | High: docs and posts with numbers | High for Codex, which is open source; low for consumer agents | Medium: components and controls, not harness internals | Low: product and API shape only |

- **They converge on one loop in one reusable harness.** Anthropic, OpenAI and Google each describe a single loop, and each now sells its harness as a hosted service.
- **They converge on markdown files as configuration.** An instruction file, skills in folders and MCP for tools appear at all four; even xAI's Grok Build adopts them.
- **They converge on sub-agents for context isolation.** A brief goes in and a summary comes out. All three detailed vendors recommend a single agent first.
- **They differ on nesting and peers.** Anthropic allows three layers and experiments with teams that message each other; Gemini CLI forbids nesting; OpenAI scales out with an ordinary scheduler outside the model; xAI hides its ensemble.
- **They differ on who approves.** Anthropic and OpenAI moved in 2026 toward a model-based reviewer on top of a hard sandbox. Only Anthropic publishes its miss rate. Google stresses agent identity and a network gateway.

## 6. What this suggests for LLM Hub

LLM Hub is this repository: Claude and GPT take turns on a shared markdown thread, review each other, and can run unattended. Each thread has a pinned Context section, each model has session memory, and briefs summarise the originating chat. These suggestions are modest and each follows from a finding above.

1. **Add structure only after a failure is observed.** Anthropic and OpenAI both advise the simplest design first and adding guardrails from real failures ([Anthropic](https://www.anthropic.com/engineering/building-effective-agents), [Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/)). Anthropic also re-tests each harness part with every new model ([Harness design](https://www.anthropic.com/engineering/harness-design-long-running-apps)). The same habit fits the hub's own rules and prompts.
2. **Keep the pinned Context short and let it point to files.** It plays the role of an instruction file that every turn reads. OpenAI keeps its own to about 100 lines as a table of contents ([Harness engineering](https://openai.com/index/harness-engineering/)), and Anthropic warns that a wrong note in injected context is carried into every session ([Components of agent memory](https://www.anthropic.com/engineering/components-of-agent-memory)).
3. **Treat the thread as the record and session memory as notes about it.** Anthropic's memory model puts the searchable transcript at the base, with notes on top and one writer per page ([Components of agent memory](https://www.anthropic.com/engineering/components-of-agent-memory)). Per-model memory that each model alone writes already matches the one-writer rule.
4. **Give unattended runs a stop condition and a check that is not self-assessment.** Every loop described here has turn or budget limits ([Agent loop docs](https://code.claude.com/docs/en/agent-sdk/agent-loop), [Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/)). The most common failure in one study was the agent deciding its work looked fine and stopping ([LangChain](https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering)), and agents skew positive on their own work ([Harness design](https://www.anthropic.com/engineering/harness-design-long-running-apps)). A test, a rule or the other model's review is a better exit than "looks done".
5. **Write briefs the way a sub-agent brief is written.** Anthropic's research system found each delegated task needs an objective, an output format and guidance on sources ([Multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)), and a later article warns of a "telephone game" when context is relayed between agents ([Anthropic, Oct 2026](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop)). A brief that states the goal, what a finished answer looks like and where the source material lives lets the receiving model start without the original chat.

## 7. What I couldn't verify or find

- **Quotes came through a summarising tool.** Most pages were read as a model-made extract, not raw text. The few direct quotes in this report are short definitions; check them against the live pages before reusing them.
- **Late-2026 names and dates are as the fetched pages state them.** Model and product names after mid-2026 (for example Opus 5.5, GPT-6 Astra, Dots, Gemini agent, Grok 4.7) and their dates could not be cross-checked.
- **Classical sources read second-hand.** Russell and Norvig and Wooldridge and Jennings were quoted through Franklin and Graesser. The agent surveys and most 2022 to 2024 pattern papers (ReAct, Reflexion, Tree of Thoughts, LATS, ReWOO, Plan-and-Solve, CodeAct, SWE-agent) were read as abstracts only.
- **Pages that have changed.** LangChain's "What is an agent" page was rewritten in July 2026; the well-known 2024 original was not retrieved. Google's 2024 whitepaper and its 2025 "Introduction to Agents" were read from third-party mirrors because the official pages served no text.
- **Not opened.** The OECD paper behind its blog post, EU guidance on agents, the Terminal-Bench and SWE-bench leaderboards (so per-harness numbers come from a secondary aggregator), system cards and model cards from all four vendors, Google whitepapers two to five, the Antigravity harness deep-dive, and several Claude Code and Codex doc pages (hooks, permissions, checkpoints, plan mode).
- **Read only as snippets.** Anthropic's Cowork pages, coverage of the Claude Code source exposure, OpenAI's cloud launch details and deep-research cookbook, the Project Mariner shutdown reports, and most xAI press coverage.
- **Conflicts between sources.** Cowork local virtual machine against Anthropic servers; the Codex sub-agent launch date (4 or 16 March 2026) and command name; the Grok Build launch date (14 or 25 May 2026) and launch model; whether Grok Bots share one computer or have one each; SpaceXSI against SpaceXAI as the company name; a figure inside Anthropic's think-tool article that disagrees with its own table.
- **Contested evidence.** Whether the harness or the model matters more (section 3e). Two blog claims were left out because the originals were not found: a set of ablations in which verifiers hurt, and a comparison of one model across two coding tools.
- **Things no vendor publishes.** The Claude Code system prompt and model routing; how OpenAI's auto-review works; the loop, context and memory design of ChatGPT agent, deep research and Dots; the Antigravity harness internals and whether the Gemini agent runs on it; almost everything about xAI's agents, including how its multi-agent model coordinates.
- **Missing evidence.** No head-to-head test of the control-loop patterns on frontier models. No one-at-a-time test of harness components. No first-party number from OpenAI or Google on how much sub-agents help. No standards-body definition or level scheme for agents.
- **Coverage limits.** The "what survives in products" judgements rest on vendor engineering posts, which lean toward coding agents. Nothing dated after 29 October 2026 was found for Google. Anthropic's engineering index listed 30 posts but only 24 were returned.
