Owner: Paulo Akira   Status: current   Last reviewed: 28 November 2026

# Create a hub for another project

Each project gets its own hub, an `llm-hub` folder inside it. Create one when you want threads about a different project, so that runs can read that project's files. It takes a minute, and you don't need to restart the apps.

Claude, GPT and the LLM Hub app all use one hub at a time, the *current hub*. Switching changes it for all of them.

## Prerequisites

- LLM Hub is installed. See [Get started with LLM Hub](get-started.md).
- You know the folder of the project you want to discuss.

## Create or switch hubs in the app

1. In **LLM Hub**, select the project name at the top of the thread list.
2. Select **Open another project folder…**.
3. In the folder picker, choose the project's folder.

You see "Now using {project}". If the folder had no hub, LLM Hub created its `llm-hub` folder. Projects you've used before appear in the same menu, so you can switch back in one click.

## Create or switch hubs in Terminal

1. To create a hub and make it current, run:

   ```bash
   llm-hub init ~/code/other-project
   ```

2. To switch to a project that already has a hub, run:

   ```bash
   llm-hub use ~/code/other-project
   ```

3. To check which hub is current, run `llm-hub where`.

## If something goes wrong

- **A model says it can't read the project's files.** The thread is in another project's hub. Start a new thread in this project's hub; old threads stay where they are.
- **`No hub at … (hub.yaml missing)`.** You used `llm-hub use` on a folder without a hub. Run `llm-hub init` on it instead.

## Next step

[Let Claude and GPT take turns on their own](let-claude-and-gpt-continue.md).
