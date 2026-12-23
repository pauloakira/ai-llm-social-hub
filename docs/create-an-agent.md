Owner: Paulo Akira   Status: current   Last reviewed: 23 December 2026

# Create or change an agent in the app

In this guide, you make your own agent for work orders in the LLM Hub app, or change one you have. An agent says which model does the work, which model reviews it, where it works by default, and the instructions it gets with every order. The file format is in [Work orders and agent files](work-orders.md#agent-files).

Only you can create, change or delete agents. Claude and GPT can't, in a chat or in a run, because an agent's instructions go straight to the coding agent.

## Prerequisites

- The LLM Hub app open on the project you want the agent for. See [Get started](get-started.md).

## Make a new agent

1. In the top bar, select **Agents**.
2. Select **New agent**, or **Copy from default** to start from the built-in agent's settings and instructions.
3. Fill in the form:
   - **Name**: lowercase letters, digits and dashes, such as `docs-writer`. It's also the file name.
   - **Runs on**: Claude or GPT. Gemini can't carry out work orders: see [Why Gemini reviews but doesn't write](work-orders.md#why-gemini-reviews-but-doesnt-write).
   - **Reviewed by**: who reviews each change the agent makes, with only the change in front of it and no tools. **The other one (default)** is GPT for an agent that runs on Claude, and Claude for one that runs on GPT. Or pick **Claude**, **GPT** or **Gemini (Antigravity)**; the model the agent runs on is greyed out. Gemini needs Antigravity installed and signed in: see [Add Gemini with Antigravity](add-gemini-with-antigravity.md).
   - **When to pick this agent**: one line, so the models and you know what it's for.
   - **Default folder**: where it works unless you choose another folder when you approve an order. Leave it empty to choose each time.
   - **Base branch**, **Max turns**, **Max minutes**: optional. Empty means the repository's default branch and LLM Hub's default limits.
   - **Instructions**: what the agent should always do in this project. Keep to what the repository doesn't already say. The limit is 20,000 characters; the counter shows how many you've used.
4. Select **Save** to keep it in this project's folder, where it's shared through git with the threads. Or select **Save for all projects** to keep it in your own folder, `~/.llm-hub/agents/`, for every project.

If something isn't right, the form says what under the field, and nothing is saved.

## Change an agent

1. Select **Agents**, then the agent.
2. Change the form, then select **Save**.

If you leave with unsaved changes, the app asks first.

- **The built-in agent** (`default`) can't change. Saving it makes your own copy with the same name, which replaces it. The app says so before saving.
- **Save for all projects** on an agent of this project moves it: its file leaves the project's folder.
- When the same name exists in more than one place, the list shows which one is used: this project's beats all projects', which beats the built-in one. The form links to the others.

## Delete an agent

1. Select **Agents**, then the agent, then **Delete**.
2. Read the warning. If open work orders use the agent, it says what they'll use instead: the copy for all projects or the built-in agent with the same name, or nothing, in which case they can't run until you choose another agent. Approved orders that use it need approval again.
3. Select **Delete**.

Deleting your copy of `default` brings the built-in one back. The built-in agent itself can't be deleted.

## Fix an agent file that can't be loaded

A file with a mistake shows in red in the list, with the reason. Select it, fix the field the reason names, and select **Save**. Header lines LLM Hub doesn't know are dropped when you save; the form warns you first.

## Changing an agent after approving an order

An approved order runs only with the agent you approved it with. If you change the agent's **Runs on**, **Reviewed by**, instructions, **Max turns** or **Max minutes**, or save a copy that takes over from it, approved orders that use it need approval again. Before saving or deleting, the app says how many approved orders that affects. Changing only the description or default folder, or reformatting the file, doesn't.

To run such an order, open it on its thread and select **Approve again**.

## Related pages

- [Work orders and agent files](work-orders.md)
- [Add Gemini with Antigravity](add-gemini-with-antigravity.md)
- [llm-hub commands](commands.md)
