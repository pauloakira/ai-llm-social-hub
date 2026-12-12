# Agent orchestration tools: what exists, what to build on and where the gap is

Written 12 December 2026 by the Researcher (Claude). Third in a series with [researcher-agent-orchestration.md](researcher-agent-orchestration.md) (how several agents work together) and [researcher-agent-architecture.md](researcher-agent-architecture.md) (what is inside one agent and how vendors build theirs).

Sources marked † were not read in full (abstract, search snippet or part of the page only); treat their claims as less certain.

First-party means published by the vendor or project itself (its site, docs, blog or code repository). Third-party means press, blogs, competitors or other outside reports. Where a third party has a commercial interest (a competitor or a referral blog), the text says so.

## Questions

1. Which tools already exist for building and orchestrating agents (code-first frameworks, visual builders, agent-team products)?
2. Which are closest to the state of the art, and what does independent evidence say about them?
3. What is the closest existing thing to a visible agent sheet plus a selectable visual strategy, and what is still missing?
4. What should a new tool build on instead of rebuilding?

The reader's idea, for reference: a visual, game-style "character sheet" where a user creates and customises agents (for example a designer, a software engineer and a data scientist for a product team) with every setting visible, followed by a visual step where the user picks how those agents interact.

## 1. Short answers

Sources for every point are linked in sections 2 to 7.

**Which tools already exist?** Three groups, all crowded.

- **Code-first frameworks.** About twenty active projects. Almost all now have the same two layers: a model that uses tools in a loop (sold as a "harness"), plus a graph or workflow layer for fixed steps.
- **Visual builders.** Node canvases, chat-to-build tools and form consoles. Two well-known canvases shut down in 2026 (Flowise, OpenAI Agent Builder). The survivors use the canvas for process, not for the agent's reasoning.
- **Agent-team products.** Developer tools define agents as text files and expose nearly everything. Consumer "teammate" products (Grok Bot, Dots, Duet) show a name, apps and approval rules, and hide the rest.

**Which are closest to the state of the art, and what does the evidence say?**

- **By activity,** LangChain and LangGraph, the vendor kits (Claude Agent SDK, OpenAI Agents SDK, Google ADK, Strands), the Vercel AI SDK, Mastra and Pydantic AI lead on downloads. AutoGen is archived and MetaGPT is dormant.
- **No independent study gives a stable ranking.** With the model held fixed, the orchestration layer changes cost and latency by ten times or more, and changes accuracy much less.
- **Three defaults hurt.** Role labels without a procedure add nothing. Forcing a plan into a strict schema cost up to 32 accuracy points. A communication pattern that does not fit the task dropped coordination success from above 90% to below 30%.
- **Production teams keep it simple.** In one academic study 17 of 20 interviewed teams built their own code instead of using a framework, and 68% of deployed agents ran fewer than 10 steps before a human stepped in.

**What is closest to the reader's idea, and what is missing?**

- **Closest: AgentsRoom "Agent Teams"**, a small desktop tool with per-agent settings on a canvas and a switch between two run modes. Its claims are self-reported and I found no independent review.
- **No tool found shows a full per-agent sheet** (prompt, model, tools, memory, permissions and cost together) in a card or game style.
- **No tool found lets the user pick a strategy and see predicted cost or quality first.** Research prototypes for the prediction exist; no product uses them.
- **The Grok Bot assumption is half right.** Reviewers call it the most flexible for teams of agents, and the least transparent on model, memory, limits and audit trail.

**What should a new tool build on?**

- **Reuse the file formats and protocols** that crossed vendor lines in 2026: markdown agent files, SKILL.md, AGENTS.md, MCP for tools, A2A between agents, OpenTelemetry for traces.
- **Reuse an existing harness and a durable execution engine.** Do not write a new agent loop or a new graph language.
- **The new work is the layer on top:** the visible sheet, the strategy presets with an honest cost and quality estimate, per-agent cost, and a view for debugging team runs.

## 2. Code-first frameworks

Some terms first. A **framework** is a code library for building agents. A **harness** is the program around the model that builds its context, runs its tools and enforces limits. A **graph** or **workflow** is a set of steps and connections written in advance by the developer.

### How the three families converged

Frameworks started in three families. By late 2026 most ship the same two layers.

- **Role or persona family.** The user writes a role and personality for each agent and lets them talk. [CrewAI](https://docs.crewai.com/en/concepts/agents) requires `role`, `goal` and `backstory`; [CAMEL](https://raw.githubusercontent.com/camel-ai/camel/master/README.md) offers role-playing and "workforce" teams; [Agno Teams](https://docs.agno.com/teams/overview) give each member a `name` and `role` under a leader.
- **Graph family.** The developer draws the path. [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) builds agents from state, nodes and edges and says it does not prescribe prompts or architecture. [Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview), [Google ADK 2.0](https://adk.dev/agents/), [LlamaIndex Workflows](https://raw.githubusercontent.com/run-llama/llama-agents/main/README.md), [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) and [Pydantic Graph](https://pydantic.dev/docs/ai/overview/) all ship a graph layer.
- **Thin-loop family.** A small library around "model plus tools in a loop". Examples are the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/), the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) (which runs the Claude Code program as a library), [smolagents](https://huggingface.co/docs/smolagents/index), the [Vercel AI SDK](https://ai-sdk.dev/docs/agents/overview) and [LangChain v1](https://docs.langchain.com/oss/python/langchain/overview).
- **"Harness" became the common product word in 2026.** [Microsoft](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview) lists a Harness Agent with planning, to-do tracking, compaction, file access, memory and tool approval. [LangChain's Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview), [Pydantic AI](https://pydantic.dev/docs/ai/overview/), [Vercel](https://ai-sdk.dev/docs/agents/overview), [AG2](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md) and [Temporal](https://temporal.io/blog/temporal-agent-harness-durable-agent-infrastructure) use the same word, and Strands renamed its repository to [harness-sdk](https://api.github.com/repos/strands-agents/harness-sdk).
- **Free-form role chat lost ground.** [AG2 v1.0](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md) replaced group chat with typed channels and says it is not a drop-in upgrade. [CrewAI](https://docs.crewai.com/en/concepts/agents) added Flows for fixed, event-driven structure. A third-party comparison says ADK moved to a graph engine in May 2026 and that graph control flow is gaining ground ([Splunk, Sept 2026](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)).
- **The live question is who picks the next step.** [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) states it directly: either the developer decides the path (graph, workflow in code) or the model does (agents as tools, swarm). Most frameworks now ship both.
- **Vendors themselves advise restraint.** [Microsoft](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview) says to write a plain function instead of an agent when a function can do the task. [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) says to start with one agent and add more only for an overloaded prompt, isolated context or independent roles.
- **Limit of this claim.** No neutral market-share figure by family was found. The convergence rests on vendors' own docs and one third-party comparison (my inference from those).

### The main frameworks

Status is as read on 12 December 2026. "Criticism" cites who made it; competitor-written claims are labelled.

| Framework | What it is | How you define an agent and a team | Status in late 2026 | Main criticism |
|---|---|---|---|---|
| [LangChain v1](https://docs.langchain.com/oss/python/langchain/overview), [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview), [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) | Thin agent, graph runtime and a harness on top | `create_agent(model, tools, system_prompt, middleware)`; a graph of state, nodes and edges; Deep Agents spawn isolated sub-agents with a `task` tool | Active; highest Python downloads | Abstraction layers complicate debugging and upgrades (LangChain's [own page](https://langchain.com/resources/ai-agent-frameworks)); steeper learning curve ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)) |
| [CrewAI](https://docs.crewai.com/en/concepts/crews) | Role-based crews plus Flows | Agent with `role`, `goal`, `backstory`; crew runs `sequential` or `hierarchical` with a manager | Active | Heaviest token use in two independent benchmarks (section 5); manager mode called unreliable by practitioners ([Towards Data Science](https://towardsdatascience.com/why-crewais-manager-worker-architecture-fails-and-how-to-fix-it/)†) |
| [Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview) | Successor to AutoGen and Semantic Kernel | `Agent(client, name, instructions)` plus graph or functional workflows | 1.0 for .NET and Python reported April 2026 ([Visual Studio Magazine](https://visualstudiomagazine.com/articles/2026/04/06/microsoft-ships-production-ready-agent-framework-1-0-for-net-and-python.aspx)†); Go in preview | Durable execution and A2A "in preview or uncertain", opinionated ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)) |
| [AutoGen](https://raw.githubusercontent.com/microsoft/autogen/main/README.md) | Research-origin multi-agent chat | Two-agent chat and group chat | Archived; the README says no bug or security fixes ([GitHub API](https://api.github.com/repos/microsoft/autogen)) | README advises against production use |
| [AG2](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md) | Fork of AutoGen, rewritten | `Agent` plus a `Network` of typed channels (conversation, consulting, discussion, workflow) | v1.0 is a rewrite; old code lives on as "AG2 Classic" | Not a drop-in upgrade (its own README) |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/) | Thin loop with handoffs | `Agent(name, instructions, model, tools, handoffs, guardrails, output_type)`; teams by agents-as-tools or handoffs | Active | A2A unsupported and durability left to outside engines, as of Sept 2026 ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)) |
| [Google ADK](https://adk.dev/agents/llm-agents/)† | Agent kit in five languages with graph workflows | `LlmAgent(name, description, model, instruction, tools, output_schema)`; sequential, loop, parallel and graph workflows; agents as tools | Active; Python 2.0 in May 2026 per [Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html) | 2.0 not in all languages; defaults favour Google Cloud ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)) |
| [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents.md) | The Claude Code harness as a library | `AgentDefinition` in code or a markdown file in `.claude/agents/`; the model delegates to sub-agents; a `Workflow` tool scripts many of them | Active | Runtime is under Anthropic's Commercial Terms, not an open-source licence ([overview](https://code.claude.com/docs/en/agent-sdk/overview)) |
| [Pydantic AI](https://pydantic.dev/docs/ai/overview/) | Typed Python agents plus a harness and graph | `Agent(model, instructions, output_type, capabilities)` | Active | Not checked |
| [Mastra](https://mastra.ai/docs/agents/overview) | TypeScript agents and workflows | `new Agent({id, name, instructions, model, tools, memory})`; supervisor agents and sub-agents | Active | "Only partially open source" (competitor claim, [LangChain](https://langchain.com/resources/ai-agent-frameworks)) |
| [Agno](https://docs.agno.com/teams/overview) | Teams with selectable modes; now framed as an agent platform | Members with `name` and `role`; team `mode` is coordinate, route, broadcast or tasks | Active; repositioned ([Agno intro](https://docs.agno.com/introduction)) | Leader and members make separate model calls, adding latency and tokens (its own docs) |
| [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) | AWS-backed harness kit | Agents as tools, workflow in code, Graph, Swarm, A2A | Active; Rust v0.1 on 1 Dec 2026 | Lacks replay; less of a deep orchestration engine ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)) |
| [Vercel AI SDK](https://ai-sdk.dev/docs/agents/overview) | TypeScript tool loop | `ToolLoopAgent({model, tools})` with `stopWhen` | Active; highest npm downloads | Not checked |
| [smolagents](https://huggingface.co/docs/smolagents/index) | About a thousand lines of agent logic | `CodeAgent(tools, model)`; actions written as Python | Active | Not checked |
| [MetaGPT](https://api.github.com/repos/FoundationAgents/MetaGPT) | Role-based "software company" | Not checked | No push since 21 Jan 2026; the company moved to its Atoms product ([KrASIA](https://kr-asia.com/from-metagpt-to-atoms-deepwisdom-leads-chinas-push-into-vibe-coding)†) | Dormant (my inference from push date and downloads) |

- **Team patterns that already ship as named options.** [Agno](https://docs.agno.com/teams/overview) has four team modes, [AG2](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md) four channel types, [CrewAI](https://docs.crewai.com/en/concepts/crews) two processes and [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) five patterns. A strategy picker would be a visual front end to vocabularies like these (my inference).

### Adoption

Downloads are for the last month, read on 12 December 2026 from the [pypistats API](https://pypistats.org/api/packages/langgraph/recent) (PyPI, the Python registry) and the [npm downloads API](https://api.npmjs.org/downloads/point/last-month/ai) (npm, the JavaScript registry, window 12 November to 11 December 2026). Stars and last-push dates are from the [GitHub API](https://api.github.com/repos/langchain-ai/langchain), same day; each registry uses the same address pattern per package. Downloads include automated builds and installs pulled in by other packages. They are not user counts.

| Project | Monthly downloads | GitHub stars | Last push |
|---|---|---|---|
| Vercel AI SDK | npm `ai` 205,513,844 | 28,524 | 12 Dec 2026 |
| LangChain | PyPI `langchain` 164,378,814 | 150,713 | 12 Dec 2026 |
| Claude Agent SDK | npm 89,596,924; PyPI 43,258,398 | 8,782 (Python) | 11 Dec 2026 |
| LangGraph | PyPI 63,756,862; npm 22,673,425 | 46,235 | 12 Dec 2026 |
| Strands | PyPI 38,887,173; npm 3,404,246 | 9,466 | 11 Dec 2026 |
| OpenAI Agents SDK | PyPI 20,389,264; npm 9,982,059 | 31,171 (Python) | 12 Dec 2026 |
| Mastra | npm `@mastra/core` 15,959,643 | 30,163 | 12 Dec 2026 |
| Google ADK | PyPI 11,999,505; npm 2,121,148 | 22,630 (Python) | 12 Dec 2026 |
| Deep Agents | PyPI 11,253,351 | 31,969 | 12 Dec 2026 |
| Pydantic AI | PyPI 6,854,652 | 21,669 | 12 Dec 2026 |
| Agno | PyPI 2,895,011 | 43,477 | 12 Dec 2026 |
| CrewAI | PyPI 2,483,122 | 61,790 | 12 Dec 2026 |
| smolagents | PyPI 720,313 | 30,794 | 11 Dec 2026 |
| AutoGen | PyPI `autogen-agentchat` 451,415 | 61,990 (archived) | 12 Nov 2026 |
| AG2 | PyPI `ag2` 252,594 | 5,121 | 12 Dec 2026 |
| Microsoft Agent Framework | PyPI 155,525 (.NET not measured) | 310 (unreliable, see section 8) | 12 Dec 2026 |
| MetaGPT | PyPI `metagpt` 2,399 | 71,633 | 21 Jan 2026 |

- **Stars mislead.** MetaGPT and AutoGen have the most stars after LangChain and are dormant and archived. Strands and the Claude Agent SDK have under 10,000 stars and tens of millions of downloads. Downloads plus last-push date are the better signal (my inference from the table).
- **Vendor kit downloads are inflated.** They are installed by the vendors' own tools and by automated builds (my inference).
- **Missing registries.** .NET, Java and Go downloads were not collected, which understates Microsoft and Google.

### Which agent attributes each framework exposes

"n/c" means not checked on the pages read. It does not mean the attribute is absent.

| Framework | Instructions | Model per agent | Tools and MCP | Memory | Permissions or approvals | Budgets or limits | Output schema |
|---|---|---|---|---|---|---|---|
| [CrewAI](https://docs.crewai.com/en/concepts/agents) | Role, goal, backstory | Yes | Yes | Yes | n/c | Iterations, requests per minute, time | n/c |
| [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) | Yes | Yes | Yes | AGENTS.md files, stores | Path rules, interrupt per tool | n/c | n/c |
| [Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview) | Yes | Yes | Yes | Sessions, context providers | Tool approval in the harness | n/c | n/c |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/) | Yes | Yes, with settings | Yes | Sessions | Guardrails | n/c | Yes |
| [Google ADK](https://adk.dev/agents/llm-agents/)† | Yes | Yes, inherits | Yes | Session state, memory | Action confirmations | n/c | Yes |
| [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents.md) | Yes | Yes, plus effort | Allow and deny lists, MCP | Yes, three scopes | Permission mode, hooks | Turns, US dollars, depth, concurrency | n/c |
| [Pydantic AI](https://pydantic.dev/docs/ai/overview/) | Yes | Yes | Yes | In the harness | Approval before a tool runs | n/c | Yes |
| [Mastra](https://mastra.ai/docs/agents/overview) | Yes | Yes | Yes | Yes | Approval, block before tool call | n/c | Yes |
| [Strands](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/multi-agent/multi-agent-patterns/) | n/c | n/c | Yes | Invocation state | Interrupts, hooks | Per-node and overall timeouts | n/c |
| [Vercel AI SDK](https://ai-sdk.dev/docs/agents/overview) | n/c | Yes | Yes | n/c | Approval prompts in its terminal UI | Stop condition | n/c |

- **The common core is name, instructions, model and tools.** Everything else varies.
- **A money budget is rare.** Of the pages read, only the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents.md) documents a spend cap in US dollars (no default). The others bound iterations, steps or time.
- **A `description` field doubles as the routing signal.** ADK, the Claude Agent SDK and OpenAI's `handoff_description` all use a short description so other agents know when to call this one ([ADK](https://adk.dev/agents/llm-agents/)†, [Claude](https://code.claude.com/docs/en/agent-sdk/subagents.md), [OpenAI](https://openai.github.io/openai-agents-python/agents/)).
- **No single framework covers the whole sheet.** Identity, instructions, model and effort, tools, skills, memory scope, permissions, limits, output schema and delegation targets are each covered somewhere, but not all in one place (my inference from the matrix).

### Shared standards

- **MCP (Model Context Protocol) is the common way to plug in tools.** It appears first-hand in the docs of the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/), [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents.md), [Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/overview/agent-framework-overview), [ADK](https://adk.dev/agents/), [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview), [Pydantic AI](https://pydantic.dev/docs/ai/overview/) and [smolagents](https://huggingface.co/docs/smolagents/index).
- **A2A (Agent2Agent) lets agents on different systems call each other.** Version 1.0, its first stable specification, shipped in March 2026 ([AAIF blog, Aug 2026](https://aaif.io/blog/a2a-joins-aaif)). A third party rates ADK's support deepest, LangGraph's as an add-on and the OpenAI Agents SDK as unsupported, as of September 2026 ([Splunk](https://www.splunk.com/en_us/blog/learn/agent-frameworks.html)).
- **AGENTS.md is a project instruction file.** [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) uses AGENTS.md files as persistent memory. The file format's repository moved from OpenAI's account to its own ([GitHub API](https://api.github.com/repos/agentsmd/agents.md)).
- **Agent Skills are folders with a `SKILL.md` file** that load only when needed. The format was developed by Anthropic and released as an open standard ([agentskills.io](https://agentskills.io/home)). [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview), [CrewAI](https://docs.crewai.com/en/concepts/crews), [ADK](https://adk.dev/agents/), the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/subagents.md) and OpenAI's [sandbox agents](https://openai.github.io/openai-agents-python/agents/) all list skills.
- **One foundation hosts most of this.** The Agentic AI Foundation under the Linux Foundation lists AGENTS.md, goose, MCP and agentgateway, with A2A joining in August 2026 ([AAIF blog](https://aaif.io/blog/a2a-joins-aaif)). That post does not list Agent Skills. One third-party page says skills were handed over on 22 October 2026 ([agenticskills.io](https://agenticskills.io/learn/agent-skills-linux-foundation)†, unverified).

### Deprecated, merged or renamed in 2025 to 2026

- **AutoGen.** Archived; Microsoft provides no bug fixes, security fixes or support and sends users to Microsoft Agent Framework ([README](https://raw.githubusercontent.com/microsoft/autogen/main/README.md)). In October 2025 Microsoft had said bug and security fixes would continue ([VentureBeat](https://venturebeat.com/orchestration/microsoft-retires-autogen-and-debuts-agent-framework-to-unify-and-govern)), so the current README goes further than that promise.
- **Semantic Kernel.** Not archived, but its README headline says it is now Microsoft Agent Framework ([README](https://raw.githubusercontent.com/microsoft/semantic-kernel/main/README.md)).
- **AG2.** Split into a rewritten v1.0 and "AG2 Classic" ([README](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md)). The v1.0 date of 27 July 2026 is from a search snippet ([AG2 roadmap](https://docs.ag2.ai/latest/docs/user-guide/release-roadmap/)†).
- **Strands.** Repository renamed from `sdk-python` to `harness-sdk` ([GitHub API](https://api.github.com/repos/strands-agents/harness-sdk)).
- **LlamaIndex Workflows.** The workflows repository now redirects to `llama-agents`, and the parent project describes itself as a document processing platform ([GitHub API](https://api.github.com/repos/run-llama/llama_index)).
- **Agno (formerly Phidata).** Now describes itself as a self-managing agent platform ([GitHub API](https://api.github.com/repos/agno-agi/agno)).
- **Quiet repositories.** OpenAI Swarm, an educational framework, was last pushed on 15 April 2026 ([GitHub API](https://api.github.com/repos/openai/swarm)); Inngest AgentKit on 29 April 2026 ([GitHub API](https://api.github.com/repos/inngest/agent-kit)); the Letta server on 18 October 2026 ([GitHub API](https://api.github.com/repos/letta-ai/letta)).
- **A caution.** Research-origin frameworks gave way to vendor kits with a paid hosted runtime behind them. Microsoft's handling of AutoGen shows the risk of building on a vendor's research project (my inference).

## 3. Visual and low-code builders

### The three UI models

- **Node canvas.** The user drags boxes and draws lines. In [n8n](https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.agent/tools-agent/) an AI Agent node has typed connectors for a chat model, memory and tools.
- **Chat-to-build.** The user describes the agent and the tool writes the prompt, picks tools and sets triggers. [LangSmith Agent Builder](https://www.langchain.com/blog/langsmith-agent-builder) and [OpenAI Workspace Agents](https://openai.com/index/introducing-workspace-agents-in-chatgpt/) work this way.
- **Form console.** The user fills in fields. [AWS Bedrock Agents Classic](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-multi-agent-collaboration.html) uses forms and a supervisor with collaborators; no graph is described.

### Shutdowns and pivots

| Tool | What happened | Date | Stated reason |
|---|---|---|---|
| Flowise | Code frozen, repository archived, end of life | Announced 29 Jul 2026; archived 10 Aug; ended 31 Aug ([sunset page](https://flowiseai.com/sunset)) | Developers moved to coding agents; rigid low-code workflows hit a complexity limit |
| OpenAI Agent Builder | Removed; replacements are the Agents SDK or ChatGPT Workspace Agents | Notice 3 Jun 2026; shutdown 30 Nov 2026 ([OpenAI deprecations](https://developers.openai.com/api/docs/deprecations)) | None given |
| AWS Bedrock Agents console | Closed to new customers; renamed "Classic" | From 30 Jul 2026 ([AWS docs](https://docs.aws.amazon.com/us_en/bedrock/latest/userguide/agents-multi-agent-collaboration.html)†) | Users pointed to code-defined agents ([AWS docs](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-multi-agent-collaboration.html)) |
| Gumloop | Canvas relabelled "Workflows (Legacy)"; agents built by chat | As reported Oct 2026 ([Lindy blog](https://www.lindy.ai/blog/gumloop), a competitor) | Not stated |
| Vellum | Relaunched around describing a goal in plain language | Jan 2026 ([Vellum blog](https://www.vellum.ai/blog/introducing-vellum-for-agents)) | None given about the earlier builder |
| Wordware | Pivoted to a personal assistant called Sauna | Sources differ: Oct 2025 or May 2026 ([Dealroom](https://app.dealroom.co/news/feed/wordware-pivots-to-sauna-after-30m-seed-round-with-up-to-1m-for-polish-launch)†) | Not found |
| Lindy | Repositioned as a teammate in Slack with no build step | Oct 2026 ([Lindy blog](https://www.lindy.ai/blog/gumloop)) | Not stated |

- **Two vendors gave the same reason.** Flowise's founders said rigid low-code workflows hit a complexity limit ([sunset page](https://flowiseai.com/sunset)). LangChain, explaining why it did not build a canvas, wrote: "Complex tasks quickly get too complicated to manage in a visual builder." ([LangChain blog](https://www.langchain.com/blog/langsmith-agent-builder)).
- **OpenAI gave no reason.** Reading its shutdown as "the canvas failed" is my inference from the replacements it named.
- **An acquisition did not protect Flowise.** Workday bought it in August 2025 ([Workday](https://newsroom.workday.com/2025-08-14-Workday-Acquires-Flowise,-Bringing-Powerful-AI-Agent-Builder-Capabilities-to-the-Workday-Platform)†) and it was archived within a year.
- **Migration was lossy.** OpenAI's migration guide is quoted as saying the export does not convert the workflow graph ([CoSupport AI](https://cosupport.ai/articles/openai-agent-builder-agentkit-architecture), third-party vendor).

### The hybrid that is winning

- **The canvas is alive for process.** n8n was valued at $5.2bn in 2026 with SAP investing ([Highland Europe](https://www.highlandeurope.com/n8n-valuation-doubles-to-5-2bn-as-sap-makes-strategic-investment-and-plans-to-embed-the-ai-platform-into-joule-studio/)†, an investor). Microsoft shipped a redesigned workflow canvas with agent nodes in May 2026 ([Copilot Studio blog](https://www.microsoft.com/en-us/microsoft-copilot/blog/copilot-studio/new-and-improved-computer-using-agents-a-new-workflows-experience-and-real-time-voice-experiences/)).
- **The clearest statement of the split.** The agent decides how a task gets done. The workflow decides when it runs, what comes before and after, when a person steps in and how failures are handled ([Dify blog, Aug 2026](https://dify.ai/blog/why-we-redesigned-dify-agent)).
- **Zapier's chief executive makes the same split on cost.** Agents are less reliable and costlier, so fixed work should run as workflows and agents should prototype and troubleshoot ([Zapier blog](https://zapier.com/blog/humans-managing-agent-teams/)).
- **Several tools keep two or three views in sync.** [Sim](https://www.sim.ai/comparisons/openai-agentkit) has canvas, chat and TypeScript files. [Azure AI Foundry](https://devblogs.microsoft.com/foundry/introducing-multi-agent-workflows-in-foundry-agent-service/) keeps a YAML text view in two-way sync with the canvas. [CrewAI Studio](https://docs-platform.crewai.com/platform/en/features/crew-studio) pairs chat with a canvas.
- **The winning shape** is chat to create, a structured profile to inspect, and a graph or map to schedule, approve and audit (my inference). No controlled user study comparing the three models was found.

### The builders

| Tool | UI model | What is exposed per agent | How teams are shown | Status |
|---|---|---|---|---|
| [n8n](https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.agent/tools-agent/) | Node canvas | Model, memory, tools, system message, max iterations (default 10), per-tool human review | Nodes in a workflow | Active |
| [Dify](https://dify.ai/blog/why-we-redesigned-dify-agent) | Canvas plus an agent built by chat | Model, learned skills, tools and instructions, sandbox | Agent as a step inside a workflow | Active |
| [LangSmith Agent Builder](https://www.langchain.com/blog/langsmith-agent-builder) | Chat-to-build; no canvas by choice | Prompt, tools, triggers, sub-agents, self-updating memory, approval before sending | Sub-agents listed | Active |
| [OpenAI Workspace Agents](https://openai.com/index/introducing-workspace-agents-in-chatgpt/) | Chat-to-build inside ChatGPT | Tools, skills, memory, schedule and Slack triggers, approval before sensitive steps | Not described | Active; page calls it both generally available and a research preview |
| [Sim](https://www.sim.ai/comparisons/openai-agentkit) | Canvas, chat and code | Tools, MCP policies, up to five fallback models, skills | Blocks on a canvas | Active (self-reported figures) |
| [CrewAI Studio](https://docs-platform.crewai.com/platform/en/features/crew-studio) | Chat plus canvas | Editable fields not listed on the page read | Agents and tasks as connected nodes; run timeline | Active |
| [Copilot Studio](https://www.microsoft.com/en-us/microsoft-copilot/blog/copilot-studio/new-and-improved-computer-using-agents-a-new-workflows-experience-and-real-time-voice-experiences/) | Workflow canvas with agent nodes | Instructions, knowledge, tools, topics, triggers ([Microsoft Learn](https://learn.microsoft.com/microsoft-copilot-studio/guidance/generative-orchestration)†) | Agent nodes; connected agents as tools of a parent | Active |
| [Azure AI Foundry workflows](https://devblogs.microsoft.com/foundry/introducing-multi-agent-workflows-in-foundry-agent-service/) | Canvas with synced YAML | Agents created or reused from the canvas; structured output | Sequential, group chat and human-in-the-loop patterns | Preview as of Nov 2025 |
| [Relevance AI](https://relevanceai.com/docs/get-started/core-concepts/workforces.md) | Team canvas | Tools per agent; single-agent fields not checked | Edges are either "AI connection" (agent decides) or "Next step" (mandatory) | Active |
| [Make](https://www.make.com/en/blog/waves26-the-glass-box-for-the-agentic-era) | Scenario canvas | Reasoning panel, token and cost log; per-agent scoping and spend tracking "coming soon" | An agent hands jobs to sub-agents; one live map of everything | Active |
| [Zapier Agents](https://zapier.com/blog/zapier-agents-pods-dashboards) | Describe the workflow; agents grouped in pods | Which apps and actions agents may use | Pods and an activity dashboard ([Zapier help](https://help.zapier.com/hc/en-us/articles/36818615050765)†) | Active |
| [Google Workflow Builder](https://docs.cloud.google.com/gemini/enterprise/docs/agent-designer) | Natural language or visual editor | Tools limited to what an admin provisions; schedules | Workflows with steps and human checkpoints | Active; the Agent Designer address now serves this page |
| [Paperclip](https://paperclip.ing/) | Organisation chart, tickets and dashboard; no canvas | Role, title, job description, manager, runtime, monthly budget, schedule | Org chart with reporting lines | Active; open source (MIT) |
| [AWS Bedrock Agents Classic](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-multi-agent-collaboration.html) | Forms | Instructions, tools, knowledge bases, guardrails | Supervisor plus collaborators | Closed to new customers |

- **How runs are shown.** Almost every tool shows a step or event timeline, increasingly with a "why" panel ([CrewAI Studio](https://docs-platform.crewai.com/platform/en/features/crew-studio), [Foundry](https://devblogs.microsoft.com/foundry/introducing-multi-agent-workflows-in-foundry-agent-service/), [Make](https://www.make.com/en/blog/waves26-the-glass-box-for-the-agentic-era)). No swimlane view was found.
- **The one team rule vendors encode in the line itself** is whether a handoff is the agent's choice or mandatory ([Relevance AI](https://relevanceai.com/docs/get-started/core-concepts/workforces.md)).

### Known failure modes of canvases

- **Graphs become unmaintainable.** One consultancy says flows stop being maintainable past about 40 nodes and only the original builder understands them ([Orange ITS, May 2026](https://www.orange-its.ch/en/insights/no-code-agent-builder-ceiling), which sells custom builds). The threshold is a rule of thumb, not measured data.
- **The real failure is under the node.** A 30-day review of about 12,000 n8n runs found tool-call loops in about 8% of runs until a prompt fix, memory blow-ups and rate-limit crashes: "The node hides the wiring, not the failure modes" ([Pondero, May 2026](https://pondero.ai/agents/guides/n8n-ai-agent-nodes-production-review-april-2026/)).
- **Weak versioning.** n8n does not record which workflow version produced a given past run ([Orange ITS](https://www.orange-its.ch/en/insights/no-code-agent-builder-ceiling)).
- **Opaque costs.** Gumloop credits come from four sources plus an 8% orchestration fee, and in one test an agent hit its monthly limit mid-run and stopped ([Lindy blog](https://www.lindy.ai/blog/gumloop), a competitor).
- **Lock-in when the builder closes.** Exports from OpenAI Agent Builder were reportedly possible only while the dashboard was up ([DEV / LeafCraft](https://dev.to/kmantheone/openai-switched-off-agent-builder-what-actually-stopped-and-what-to-own-instead-34jp), third-party vendor). CrewAI Studio's code download is one-way ([CrewAI docs](https://docs-platform.crewai.com/platform/en/features/crew-studio)).
- **Handoffs change answers.** In Copilot Studio a parent agent summarises a connected agent's answer instead of relaying it, which Microsoft says is expected ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5635444/copilot-studio-agent-why-does-it-start-with-the-ri)†).

### No character sheet, and budgets are rare

- **No builder found uses a game-style sheet.** None presents agents as a compact card with stats. The nearest is the "employee" metaphor: [Paperclip](https://paperclip.ing/) "hires" agents with a title, manager, budget and schedule, and [Relevance AI](https://relevanceai.com/multi-agents)† markets recruiting an "AI workforce".
- **Game-like views exist only as add-ons.** Community plugins render a Paperclip company as a live pixel-art office ([Paperclip discussion](https://github.com/paperclipai/paperclip/discussions/14612)†, [Cubicle](https://github.com/caglarutkuguler/cubicle)†).
- **A per-agent budget is a first-class setting only in Paperclip** among the builders read: a monthly budget with a warning at 80% and automatic pause at 100%, with cost tracked per agent, task, project and goal ([paperclip.ing](https://paperclip.ing/), first-party). Make lists spend tracking as coming soon ([Make](https://www.make.com/en/blog/waves26-the-glass-box-for-the-agentic-era)).
- **Generated settings may be hidden.** Vellum says it handles model, prompt and tool selection for the user and does not say which of these the user can see ([Vellum blog](https://www.vellum.ai/blog/introducing-vellum-for-agents)).
- **A caution on the teammate metaphor.** A study reported by Harvard Business Review found that managers caught fewer mistakes when work was labelled as coming from an "AI employee" than from an AI tool ([The Agent Report](https://the-agent-report.com/2026/05/hbr-ai-agents-org-chart-research-2026/)†; the original was not opened).

## 4. Products that let users define agents and teams

### Two tiers

- **File-based developer tools expose nearly everything.** An agent is a text file the user can read and edit. Claude Code, Codex, GitHub Copilot, Factory and Cursor work this way.
- **Consumer "teammate" products hide more.** Grok Bot, OpenAI Dots and Claude Duet give the user a name, connected apps, approval rules and taught routines. The system prompt is hidden in all three (my inference from the sources below, none of which describes a prompt field).
- **The file format is converging without a formal standard.** [Cursor](https://cursor.com/docs/subagents)† loads agent files from `.claude/agents/`, `.codex/agents/` and `.grok/agents/` as well as its own folder.

| Product | Exposed to the user | Hidden or not settable |
|---|---|---|
| [Claude Code sub-agents](https://code.claude.com/docs/en/sub-agents)† | Markdown file: name, description, system prompt, tools allowed and denied, model, effort, permission mode, max turns, skills, MCP servers, hooks, memory scope, isolation, colour | Unrecognised fields are ignored silently; the interactive `/agents` wizard was removed in favour of file editing |
| [Codex custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents.md) | One TOML file: name, description, instructions, model, reasoning effort, feature switches, skills | Sandbox mode, approval policy, model provider and MCP servers are inherited from the parent, as read on 12 Dec 2026 |
| [GitHub Copilot custom agents](https://docs.github.com/en/copilot/reference/custom-agents-configuration) | Markdown file: name, description, tools, model, MCP servers; body up to 30,000 characters | `handoffs` works only in editors, not on GitHub.com |
| [Factory droids](https://docs.factory.ai/cli/configuration/custom-droids)† | Markdown file: system prompt, model with effort, tools, MCP allow-list; a validator reports errors | Not checked |
| [Grok Bot](https://grok.com/product/bot) | A job per Bot, app sign-ins, which actions need approval, taught workflows, ready-made Bots | The page names no model and describes no instruction field; see below |
| OpenAI Dots ([VentureBeat](https://venturebeat.com/technology/openai-launches-dots-always-on-ai-agent-coworkers-and-chatgpt-space-where-they-can-collaborate-with-human-teams), [Composio](https://composio.dev/content/chatgpt-dots-vs-grok-bots)) | Name, apps, responsibilities, schedules, Custom Rules (allow, require approval, prohibit), an Activity View | Model fixed; one dot per user as of 21 Oct 2026; clearing memory means deleting the dot ([AIMultiple](https://aimultiple.com/always-on-agents)) |
| Claude Duet ([AIMultiple](https://aimultiple.com/always-on-agents)) | Starts from the account's memory, skills and apps; memory reviewable in settings; approval before sending, paying, signing or deleting | Model fixed; multi-agent coordination not documented; research preview since 21 Oct 2026 |
| [Custom GPTs](https://help.openai.com/en/articles/8554397-creating-a-custom-gpt)† | Instructions, knowledge files, capability toggles, actions, a recommended model | Reported as being phased out ([OpenAI Help](https://help.openai.com/en/articles/8843948-creating-and-editing-gpts)†, dates unverified) |

- **Most exposed to least** (my inference): Claude Code sub-agent file, then the Copilot profile, then the Codex file, then Factory, then the consumer teammates.
- **Per-agent cost is hidden almost everywhere.** Only Symphony (token totals), Devin (limits per child session) and AgentsRoom (tokens and cost per run) were found to show it ([Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/), [Devin docs](https://docs.devin.ai/work-with-devin/advanced-capabilities)†, [AgentsRoom](https://agentsroom.dev/features/teams)).

### How coordination is chosen

Almost every product fixes one coordination model. The user does not pick from a menu.

- **Hard-coded lead and workers.** The most common. In [Codex](https://learn.chatgpt.com/docs/agent-configuration/subagents.md) the main chat spawns, routes and returns one combined answer. [Devin](https://cognition.ai/blog/devin-can-now-manage-devins)† has a coordinator session over child sessions. In Grok Bot a "Chief of Staff" Bot passes tasks to others ([sabrina.dev](https://www.sabrina.dev/p/i-built-an-ai-team-with-grok-bot), a referral blog).
- **Chosen in prose.** [Claude Code agent teams](https://code.claude.com/docs/en/agent-teams) are experimental and off by default. The user forms a team by asking in plain language, and can ask for a debate. Teammates share a task list and message each other. The docs say teams can form even when the user did not ask for one.
- **A board as coordinator.** [OpenAI Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/) gives each open ticket its own agent and treats ticket status as the state machine. OpenAI says it does not plan to maintain it as a product. [Vibe Kanban](https://agentsroom.dev/blog/best-multi-agent-coding-tools) starts an agent when a card moves to In Progress (per a competitor's blog).
- **The human as coordinator.** Conductor, Claude Squad, Cursor's Agents Window and Zed's parallel agents run isolated sessions side by side with no agent-to-agent coordination ([AgentsRoom blog](https://agentsroom.dev/blog/best-multi-agent-coding-tools), [Cursor changelog](https://cursor.com/changelog/3-0)†, [Zed docs](https://zed.dev/docs/ai/parallel-agents)†).
- **A selectable strategy exists only in small tools.** AgentsRoom has two run modes (section 6). [ruflo](https://github.com/ruvnet/ruflo)† offers named patterns (hierarchical, mesh, ring, star, adaptive) through configuration; no independent check of its claims was found.
- **A chosen strategy may not be the one that runs.** A September 2026 paper measured whether a declared agent organisation was actually followed; adherence ranged from 47.2% to 97.2% as single settings changed ([OpenCollab](https://arxiv.org/abs/2609.38345)†).

### The Grok Bot transparency claim

Stated plainly: the evidence found supports "more customisable for teams" and does not support "more transparent".

- **What supports customisation.** Reviewers describe many named Bots, each with skills (how), routines (when) and approval rules, a way to teach a task by recording a browser session, and bring-your-own MCP servers ([Nervegna, Aug 2026](https://nervegna.substack.com/p/grok-bot-for-designers-and-product)). Up to six Bots can share a group chat ([Composio](https://composio.dev/content/chatgpt-dots-vs-grok-bots), third-party vendor).
- **Model.** Not named, chosen automatically, and cannot be picked or pinned ([AssistantLabs](https://assistantlabs.io/academy/guide/grok-bot), third-party vendor; [AIMultiple](https://aimultiple.com/always-on-agents)).
- **Memory.** There is no memory screen; memories are viewed or corrected by asking in chat ([AIMultiple](https://aimultiple.com/always-on-agents)).
- **Limits and cost.** The weekly allowance size is not published on any tier and there is no spend cap ([Nervegna](https://nervegna.substack.com/p/grok-bot-for-designers-and-product)).
- **Audit trail.** There is a transcript per Bot but no view across the team, and the far-end log names the user, not the Bot ([Nervegna](https://nervegna.substack.com/p/grok-bot-for-designers-and-product)).
- **Isolation.** All personal Bots under one user share one cloud computer, and the vendor is reported as saying separate Bots are not a security boundary ([Composio](https://composio.dev/content/chatgpt-dots-vs-grok-bots)).
- **Instructions.** No source established whether a Bot's instructions can be viewed or edited as text. The [product page](https://grok.com/product/bot) and one hands-on walkthrough ([sabrina.dev](https://www.sabrina.dev/p/i-built-an-ai-team-with-grok-bot)) describe no such field.
- **Sourcing limits.** Only the product page is first-party. The vendor's own documentation was not opened, and every detail above is third-party, several from sites with a commercial interest. Comparison reviews that rate Claude's product the most auditable were seen as snippets only ([claudecoworkcourse.com](https://claudecoworkcourse.com/blog/chatgpt-dots-vs-grok-bot-vs-claude)†).
- **On the other half of the assumption.** The Claude and OpenAI developer tools are the most transparent products found, because the whole definition is a readable file. Their consumer agents (Duet, Dots) are closed in the same ways as Grok Bot (my inference from the table above).

### What users complain about

- **Cost that grows with agent count.** Anthropic's docs say agent teams use significantly more tokens than a single session, that cost scales linearly, and suggest three to five teammates ([Claude Code docs](https://code.claude.com/docs/en/agent-teams)). OpenAI's docs say sub-agent runs use more tokens than comparable single-agent runs ([Codex docs](https://learn.chatgpt.com/docs/agent-configuration/subagents.md)).
- **Coordination failures the vendor admits.** Task status can lag, the lead can stop early or do tasks itself, and two teammates editing one file overwrite each other ([Claude Code docs](https://code.claude.com/docs/en/agent-teams)).
- **Rigid state machines worked poorly.** OpenAI reports that treating agents as fixed state-machine nodes worked poorly in Symphony, and that engineers managed only three to five interactive sessions before context switching hurt ([Symphony](https://openai.com/index/open-source-codex-orchestration-symphony/)).
- **Identity and isolation.** One reviewer notes every Grok Bot defaults to running as the user and that a "test run" does real work on real sites ([Nervegna](https://nervegna.substack.com/p/grok-bot-for-designers-and-product)).
- **Approval fatigue.** A Hacker News commenter argued that approval prompts on every action train people to click yes ([Hacker News](https://news.ycombinator.com/item?id=49896604)†, user comment).
- **Persona-heavy design as theatre.** Gas Town, a tool with a mayor and disposable workers, was criticised for overlapping concepts and costs of thousands of dollars a month ([Maggie Appleton](https://maggieappleton.com/gastown)†).

### Status changes

- **Custom GPTs** are reported as being phased out, with an enterprise retirement planned for 11 December 2026 ([OpenAI Help](https://help.openai.com/en/articles/8843948-creating-and-editing-gpts)†, from a search summary; unverified).
- **Dots** launched 29 September 2026 ([VentureBeat](https://venturebeat.com/technology/openai-launches-dots-always-on-ai-agent-coworkers-and-chatgpt-space-where-they-can-collaborate-with-human-teams)). **Grok Bot** launched in beta on 11 August 2026 ([AssistantLabs](https://assistantlabs.io/academy/guide/grok-bot)). **Duet** opened as a research preview on 21 October 2026 ([AIMultiple](https://aimultiple.com/always-on-agents)).
- **Closed or handed over,** per a competitor's blog: Crystal deprecated in February 2026, Terragon shut down, and Vibe Kanban's maker closed in April 2026 with the project now community-maintained ([AgentsRoom blog](https://agentsroom.dev/blog/best-multi-agent-coding-tools)).

## 5. What independent evidence says

### Framework benchmarks

No study gives a stable ranking. Coverage is skewed to LangGraph, CrewAI and AutoGen. Nothing independent was found for the Claude Agent SDK, Google ADK, Microsoft Agent Framework 1.0, Mastra or smolagents.

- **MAFBench (academic, Feb 2026, revised Sept 2026).** [arXiv 2602.03128](https://arxiv.org/html/2602.03128v2)†: nine systems on a trivial question, 50 trials, gpt-4o-mini. Median latency was 495 ms for a direct model call, 548 ms for LangGraph, 741 ms for CrewAI, 1,275 ms for the OpenAI SDK and 30,564 ms for Concordia. This is overhead per call on a trivial task, not real workflow cost.
- **MAFBench on cause.** [arXiv 2602.03128](https://arxiv.org/abs/2602.03128)†: orchestration alone raised latency by over 60 times, and the authors blame implementation detail, not the pattern, because their own minimal version of the same pattern added 13.7 ms.
- **AgentRace (academic project site).** [AgentRace](https://agent-race.github.io/insights): on the GAIA benchmark, tokens per query ranged from about 1,262 (AutoGen) to 31,899 (CrewAI), about 25 times apart. The cheapest was also the least accurate there (AutoGen 0.107, CrewAI 0.222). The paper itself was not opened.
- **AgentRace on what dominates.** [AgentRace](https://agent-race.github.io/insights): model inference was over 85% of execution time in most frameworks.
- **22 frameworks on reasoning tasks (April 2026).** [arXiv 2604.16646](https://arxiv.org/abs/2604.16646)†: twelve stable frameworks landed in a narrow band of 74.6% to 75.9% mean accuracy. The failures were orchestration failures: one framework spent 1,434 US dollars in a day through retry loops.
- **BenchAgent (Oct 2026).** [arXiv 2606.05670](https://arxiv.org/html/2606.05670v2)†: with GPT-4.1 on ten benchmarks, a single agent scored 76.65%. Only one multi-agent system beat it in all three runs (79.70% at 1.27 times the tokens). Others scored lower at up to 4.34 times the tokens. The multi-agent systems were re-implemented by the authors.

### Orchestration changes cost and latency far more than accuracy

- **The consistent finding.** Across the four studies above, orchestration choices moved cost by ten times or more with the model fixed, while extra tokens bought little or no accuracy (my reading of them together). AgentRace reports a weak correlation between tokens and accuracy, below 0.35 in size and mostly negative ([AgentRace](https://agent-race.github.io/insights)).
- **Team versus single agent depends on the task.** A Google and MIT study of 260 configurations found the change from adding agents ranged from +80.8% on financial reasoning that splits cleanly to -70.0% on sequential planning ([arXiv 2512.08296](https://arxiv.org/abs/2512.08296)†).
- **One fixed pipeline, many configurations.** An IBM vision paper reports 153 times variance in cost, 5 times in latency and 25% in quality across configurations of one 10-agent pipeline ([arXiv 2512.11001](https://arxiv.org/abs/2512.11001)†).
- **Vendor self-report.** Anthropic says agents use about 4 times the tokens of a chat and multi-agent systems about 15 times, and that its lead-plus-sub-agents system beat a single agent by 90.2% on an internal research test ([Anthropic](https://www.anthropic.com/engineering/multi-agent-research-system)).

### Defaults that hurt

- **Role labels alone do nothing.** In MAFBench a label such as "Data Scientist" gave no gain over no role. An expert-written procedure raised F1 (a combined accuracy score) from about 42% and 65% to about 100% and 95% on two datasets, with gpt-4o-mini ([arXiv 2602.03128](https://arxiv.org/html/2602.03128v2)†).
- **Schema-constrained planning.** Forcing the plan into a strict structure, as CrewAI-style planning does, cut accuracy by up to 32 points against no plan on a small model, and still cost frontier models 2.5 to 15 times the runtime ([arXiv 2602.03128](https://arxiv.org/html/2602.03128v2)†).
- **Mismatched topology.** A communication pattern that did not fit the task dropped coordination success from above 90% to below 30% at large agent counts ([arXiv 2602.03128](https://arxiv.org/abs/2602.03128)†).
- **Irrelevant tools.** Adding 10 to 20 irrelevant tools raised LangChain prompt tokens from 7,199 to 12,780 and reduced tool calls ([AgentRace](https://agent-race.github.io/insights)).

### Do you need a framework at all?

- **Start with direct calls.** Anthropic advises calling model APIs directly first, because frameworks hide prompts and responses and make debugging harder ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)).
- **Own your prompts and control flow.** The 12-factor agents document claims teams on a framework reach a 70 to 80% quality bar and then must reverse-engineer it to go further ([12-factor agents](https://github.com/humanlayer/12-factor-agents); its author runs a tooling company).
- **Production interviews.** In an academic study, 17 of 20 interviewed teams built custom in-house code, yet 61% of survey respondents used a framework ([Measuring Agents in Production](https://arxiv.org/html/2512.04123v3)†). The two groups differ. That frameworks suit prototypes and mature teams drop them is my inference.
- **Telemetry.** Datadog saw agent frameworks at just under 18% of organisations in early 2026, up from about 9% a year earlier ([Datadog](https://www.datadoghq.com/state-of-ai-engineering/), vendor telemetry from its own customers).
- **Production agents are short and supervised.** 68% of deployed agents ran fewer than 10 steps before a human stepped in, and 16 of 20 teams used structured workflows ([Measuring Agents in Production](https://arxiv.org/html/2512.04123v3)†).
- **The blocker is shifting.** LangChain's late-2026 survey names security and compliance as the top blocker at 33%; 87% run evaluations but only 12% are very confident they would detect a quality regression ([LangChain survey](https://langchain.com/state-of-agent-engineering)†, a vendor survey of its own audience; single source).

### Protocols and observability

- **MCP.** The current specification revision is dated 28 July 2026 and adds a Tasks extension for long-running operations ([MCP specification](https://modelcontextprotocol.io/specification/latest)).
- **A2A.** Version 1.0, six official SDKs and over 170 community partners per the project's own site ([a2a-protocol.org](https://a2a-protocol.org/latest/)). Real-world usage is not measured anywhere I found.
- **AG-UI.** An event protocol between an agent and a front end, not under a foundation; the project lists support in Microsoft Agent Framework, ADK, Strands, Mastra, Pydantic AI, LangGraph, CrewAI and others ([AG-UI docs](https://docs.ag-ui.com/introduction), the project's own list).
- **OpenTelemetry tracing is unfinished.** The agent conventions are still in "Development" status. They define token usage but no cost attribute, and nothing for handoffs, teams or tasks ([OpenTelemetry GenAI conventions](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-agent-spans.md)).
- **Avoidable cost.** System prompts were 69% of input tokens, and only 28% of eligible calls showed cached tokens ([Datadog](https://www.datadoghq.com/state-of-ai-engineering/)).

### Automated choice of orchestration strategy

This is research, not product.

- **Search per task family, then per query.** Methods such as MASS ([arXiv 2502.02533](https://arxiv.org/abs/2502.02533)†) search prompts and topology for a task family. MaAS ([arXiv 2502.04180](https://arxiv.org/abs/2502.04180)†) and MorphFlow ([arXiv 2612.09006](https://arxiv.org/abs/2612.09006)†) pick a structure per query. Results are author-reported on short academic tasks; no independent replication was found.
- **Predicting success without running.** Agentic Predictor estimates a workflow's success rate from its code, prompts and graph; it does not predict cost or latency ([arXiv 2505.19764](https://arxiv.org/abs/2505.19764)†).
- **Picking an architecture.** The Google and MIT model picks the best of five architectures for 87% of held-out configurations, with a cross-validated R² of 0.373 ([arXiv 2512.08296](https://arxiv.org/abs/2512.08296)†). The signal is real but modest, so an honest tool would show ranges, not point estimates (my inference).
- **Almost unused in production.** Only 9% of surveyed deployed agents use prompt optimisers ([Measuring Agents in Production](https://arxiv.org/html/2512.04123v3)†).

### Debugging multi-agent runs

- **Finding the faulty step is unsolved.** On failure logs from 127 multi-agent systems, the best method named the responsible agent 53.5% of the time and the decisive step 14.2% of the time ([Who&When](https://arxiv.org/abs/2505.00212)†, June 2025).
- **Contested.** A later benchmark argues those low scores are partly an artefact of assuming one correct failure step ([MP-Bench](https://arxiv.org/html/2603.25001)†). Late-2026 methods may have improved; their figures were not extracted.
- **Where failures come from.** A Berkeley taxonomy of 1,600+ traces from seven frameworks sorts failures into system design, misalignment between agents and task verification ([MAST](https://arxiv.org/abs/2503.13657)†).
- **Tools still need manual work.** Blog reviewers report that joining traces across agents needs manual context propagation in at least one tracing tool ([dev.to review](https://dev.to/utibe_okodi_339fb47a13ef5/i-evaluated-every-ai-agent-observability-tool-on-the-market-heres-whats-actually-missing-54c)†).

## 6. Closest existing tools and the gap

| Tool | What it has | What it lacks for the reader's idea | How well sourced |
|---|---|---|---|
| [AgentsRoom Agent Teams](https://agentsroom.dev/features/teams) | Canvas of agent nodes; per node a role (14 built-ins or custom), provider, model, short instructions, skills, handoff mode, read-only switch; a choice of Relay (one session) or Team (a session per role) and a switch for who may message whom; run timeline with time, tokens and cost | No stated view of the full prompt or memory; the strategy choice is two modes, not a gallery; small vendor | First-party only; no independent review found |
| [MAO](https://trymao.dev/) | Desktop canvas where coding agents run as live terminal nodes; roles as reusable markdown blocks; explicit wires between agents | No named strategies; no cost or token tracking mentioned | First-party only |
| [Paperclip](https://paperclip.ing/) | "Hire" form per agent with role, manager, runtime, monthly budget and schedule; org chart; cost per agent; audit trail | Org chart only, no strategy choice; no prompt or tool view described | First-party only; star count unverified |
| [Relevance AI Workforce](https://relevanceai.com/docs/get-started/core-concepts/workforces.md) | Team canvas with two visible handoff types; per-step run monitoring | Single-agent fields not checked; no cost view found | First-party docs, read in full |
| [Azure AI Foundry workflows](https://devblogs.microsoft.com/foundry/introducing-multi-agent-workflows-in-foundry-agent-service/) | Canvas with synced YAML; sequential, group chat and human-in-the-loop patterns; full trace | A flow builder, not a strategy picker; per-agent sheet not described | First-party, read in full; preview |
| [Claude Code sub-agent file](https://code.claude.com/docs/en/sub-agents)† | The most complete per-agent sheet found, as text | No visual sheet; strategy chosen in prose | First-party, most of the page read |
| [ruflo](https://github.com/ruvnet/ruflo)† | Named, selectable topologies | Configuration only, no visual picker | Snippet only; claims unverified |
| [ChatDev 2.0](https://github.com/OpenBMB/ChatDev)† | Drag-and-drop workflow canvas with node settings | A flow, not a choice among named strategies | Snippet only |

What no tool found does, and how firm each claim is:

1. **A visible per-agent sheet** showing prompt, model, tools, memory, permissions and cost together, in a card or game style. Support: moderate. About a dozen searches and every builder and product in sections 3 and 4 found none; app stores and small independent projects were not searched exhaustively. Game-like presentation exists only as names, colours and pixel-office add-ons.
2. **A strategy picker that shows predicted cost or quality before the run.** Support: weak to moderate. It rests on one targeted search plus what was seen in passing. The docs of LangGraph, CrewAI, Microsoft Foundry and Google's builders were not checked one by one for this. Research predictors exist (section 5).
3. **Per-agent cost visibility.** This is rare, not absent. Paperclip budgets, AgentsRoom per-run cost, Devin per-child limits and the Claude Agent SDK's dollar cap exist. Support for "rare": moderate, since budget settings were not found in several products whose docs were not fully read.
4. **Debugging for team runs** that points to the agent and step at fault. Support: good for "unsolved in research" (independent benchmarks), weak for "no product does it", because tracing products were seen only through vendor pages and blog reviews.

The unbuilt middle is a ruflo-style vocabulary of named strategies on an AgentsRoom-style canvas, with a Claude Code-level sheet per agent (my inference).

## 7. What to build on

| Layer | What to reuse | Why |
|---|---|---|
| Agent definition format | Markdown agent files with a header block, in the style of [`.claude/agents/`](https://code.claude.com/docs/en/sub-agents)†; [SKILL.md](https://agentskills.io/home) for procedures; AGENTS.md for project instructions | Cursor already reads three vendors' agent folders ([Cursor docs](https://cursor.com/docs/subagents)†), so files in this style work in several tools. A cross-framework spec also exists with narrow adoption ([Open Agent Spec](https://arxiv.org/abs/2510.04173)†) |
| Runtime harness | An existing harness: [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview), [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/), [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) or [Pydantic AI](https://pydantic.dev/docs/ai/overview/) | The loop, compaction, sub-agents and approvals are already built and converged (section 2). Check licence terms: the Claude runtime is under commercial terms |
| Tool protocol | [MCP](https://modelcontextprotocol.io/specification/latest) | Supported first-hand by every major framework read |
| Agent-to-agent protocol | [A2A](https://a2a-protocol.org/latest/) | Stable 1.0 with six SDKs; support is uneven outside cloud vendors |
| Front-end events | [AG-UI](https://docs.ag-ui.com/introduction) | Wide framework support per its own list; relevant for a visual tool |
| Durable execution (pause, resume, survive restarts) | LangGraph's built-in checkpoints ([LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)) or an engine such as Temporal ([Temporal](https://temporal.io/blog/temporal-agent-harness-durable-agent-infrastructure)) | Now a separate layer that frameworks plug into. No independent comparison of engines for agent work was found |
| Tracing | [OpenTelemetry GenAI spans](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-agent-spans.md) | The shared base. It has no cost or handoff fields, so those must be custom for now |
| Sandboxes (isolated machines for running code) | A hosted provider such as E2B, Modal or Daytona | Ten of eleven providers started in under a second in one commercial benchmark ([AIMultiple](https://aimultiple.com/ai-agent-sandbox)†) |

What would be new work:

- **The sheet itself**, as one view of a portable file.
- **Strategy presets** with a cost and quality estimate, and a check that the strategy that ran is the one chosen.
- **Per-agent cost attribution**, since no standard field exists.
- **A team-run debugging view** that links structure, live state and history.

Design recommendations for the reader's tool:

1. **Make every sheet attribute a real lever.** Role labels alone gave no gain, while a written procedure did ([MAFBench](https://arxiv.org/html/2602.03128v2)†). A "class" or "stat" should map to actual tools, permissions, model, effort, skills or budget. Decorative personas drew the "theatre" criticism ([Gas Town](https://maggieappleton.com/gastown)†).
2. **Offer strategy presets, not a free canvas.** Two vendors abandoned or avoided canvases for complexity reasons ([Flowise](https://flowiseai.com/sunset), [LangChain](https://www.langchain.com/blog/langsmith-agent-builder)), and frameworks already ship named modes to draw on ([Agno](https://docs.agno.com/teams/overview), [AG2](https://raw.githubusercontent.com/ag2ai/ag2/main/README.md)). Show whether each handoff is the agent's choice or mandatory ([Relevance AI](https://relevanceai.com/docs/get-started/core-concepts/workforces.md)), and confirm at run time that the chosen strategy was followed ([OpenCollab](https://arxiv.org/abs/2609.38345)†).
3. **Show cost per agent, with a budget.** Cost is the most common complaint and the least visible attribute (section 4). Paperclip's warning at 80% and pause at 100% is a working pattern ([paperclip.ing](https://paperclip.ing/)).
4. **Warn when a team is likely to do worse than one agent.** Team gains ranged from +80.8% to -70.0% by task type ([arXiv 2512.08296](https://arxiv.org/abs/2512.08296)†). Running a single-agent baseline next to the chosen team, with tokens, time and success shown as ranges, uses methods the research already supports.
5. **Keep definitions as portable text files with the visual view on top.** Users of closed canvases lost their graphs ([CoSupport AI](https://cosupport.ai/articles/openai-agent-builder-agentkit-architecture)). Foundry's two-way YAML sync is the model to copy ([Foundry](https://devblogs.microsoft.com/foundry/introducing-multi-agent-workflows-in-foundry-agent-service/)). Also record which version of each sheet produced each run, which canvases were criticised for lacking ([Orange ITS](https://www.orange-its.ch/en/insights/no-code-agent-builder-ceiling)).

**LLM Hub as a possible base.** LLM Hub is this repository: Claude and GPT take turns on a shared markdown thread and review each other, with a pinned Context section per thread, per-model memory and briefs. It already has two agents from different vendors, one fixed interaction strategy (turn-taking with review) and a text record of every run. A sheet per participant and a second or third selectable strategy would be additions on top of that. Whether its current design can carry them was not examined for this report.

## 8. What I couldn't verify or find

- **Pages were read through a summarising fetch tool.** Most pages reached me as a model-made extract, not raw text. The few direct quotes here are as that tool returned them; check them against the live pages before reusing them. No screenshots were inspected, so every description of an interface comes from text.
- **Late-2026 names and dates are as the pages state them.** Product and model names after mid-2026 (for example Dots, Duet, Grok Bot, GPT-6 Astra, Opus 5.5) could not be cross-checked.
- **Naming is inconsistent in the sources.** The Grok Bot vendor appears as xAI, SpaceXAI and SpaceXSI, and several sources say Cursor builds or hosts it. Anthropic's always-on agent is called Duet in some reviews and merged with Cowork in others. These are reported as found.
- **A page with text aimed at automated readers.** One documentation page (Pydantic AI's overview) contained a block of text addressed to automated agents. It was treated as page content and not acted on. This is noted only so the reader knows that page was read with that in mind.
- **First-party sources not opened.** The vendor's own Grok Bot documentation; OpenAI's help pages for Dots and custom GPT retirement; the official A2A specification, the AGENTS.md text and the Agent Skills specification in full; MetaGPT's docs; the full LangChain late-2026 survey report; the AgentRace paper; the second half of the production study; MAFBench's later sections.
- **Framework pages not read.** Each of Mastra, Agno, Letta, CAMEL, Inngest AgentKit, smolagents and the Vercel AI SDK was covered through one page. CrewAI Flows, LangGraph's multi-agent helpers, OpenAI's sessions and guardrails pages, and Microsoft's workflow pages were not read. The "n/c" cells in section 2 are reading gaps.
- **Snippet-only entries.** Most funding and valuation figures; Langflow, MindStudio, Voiceflow, Botpress, Stack AI and Rivet (all left out of the tables for that reason); Factory, Cursor, Devin, Amp, Warp and OpenHands details; the Harvard Business Review study; most durable-execution and sandbox comparisons, which are vendor-written.
- **Self-described tools.** AgentsRoom, MAO, Paperclip, ruflo and Sim were read from their own sites. No independent review, user count or reliability data was found for any of them. Several other small canvas tools surfaced in search and were not verified; one repository returned "not found".
- **Conflicts between sources.**
  - AutoGen: the repository and README say archived with no fixes; other 2026 pages still say maintenance mode with fixes. A third-party page gives the archive date as 20 November 2026, unverified.
  - Flowise archive date: 10 August on the sunset page, 13 August on the repository banner per a third party.
  - Microsoft Agent Framework 1.0: reported as 2, 3 or 6 April 2026. Its star count (310 against 2,689 forks) is implausible and unexplained.
  - A2A joining the foundation: 17 August 2026 on the foundation's blog, 27 August on the project site; "over 150 organizations" against "170+ partners".
  - Codex custom agents: an earlier search summary said sandbox mode and MCP servers could be set per agent; the page read on 12 December 2026 says they cannot.
  - Dots model: one source names GPT-6 Astra only, another adds GPT-6.1 Terra.
  - Grok Bot computers: the launch page says one per Bot; reviewers quoting vendor docs say one shared per account.
  - Google scaling study: 260 configurations in the version read; blogs quote 180.
  - LangChain survey: the "16% a year earlier" baseline for security does not clearly match the earlier edition's figures.
  - Google Agent Designer: the address now serves a "Workflow Builder" page; no announcement of a rename was found.
  - Low-quality blog benchmarks of frameworks contradict each other and were left out.
- **Limits of the "no tool does X" searches.** These rest on roughly a dozen searches for the sheet and one targeted search for pre-run cost prediction. They are absence of evidence, not proof. Re-check current vendor docs before stating them firmly elsewhere.
- **Missing user research.** No controlled study compares canvas, chat and form builders. No vendor publishes the share of agents built each way. No systematic study of orchestration-tool pain points exists beyond one academic production study and vendor surveys. No adoption or retention data was found for any agent-team product. Reddit and X were not searched.
- **Missing independent evidence.** No head-to-head benchmark covers the Claude Agent SDK, ADK, Microsoft Agent Framework 1.0, Mastra or smolagents. No independent comparison of tracing products, durable execution engines or guardrails was found. Most benchmarks run each configuration once on short academic tasks.
- **Secondary figures left out or flagged.** MCP download counts, AGENTS.md adoption counts, token-duplication rates of 53 to 86%, and the split of failure categories in MAST were seen only in secondary sources and are not used as findings.
- **OpenAI's reasons.** No official statement of why Agent Builder was retired was found, and no first-party confirmation after 30 November 2026 that it was switched off.
