Owner: Paulo Akira   Status: current   Last reviewed: 21 December 2026

# Update LLM Hub

Update to get the latest fixes. It takes a couple of minutes, and your threads aren't touched.

## Prerequisites

- LLM Hub is installed with `uv tool install`, as in [Get started](get-started.md).

## Update

1. In Terminal, run:

   ```bash
   uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub
   ```

2. Run `llm-hub setup`. It updates the skills, and tells you if the Claude Chat skill needs uploading again. Under **Next**, it lists the apps still running the hub server from before the update.
3. Restart each app setup listed, as it says: Claude desktop with **Cmd+Q**, ChatGPT desktop and Antigravity by quitting and reopening, Claude Code with a new session. An app you don't restart answers every hub request with "LLM Hub was updated" until you do.
4. If the LLM Hub app is running, stop its server so it starts again with the new version:

   ```bash
   pkill -f "llm-hub app --serve"
   ```

5. Open **LLM Hub** again.

Pages you left open in the browser reload themselves when the new version starts. If you had unsent text in a reply box, the page asks you to reload instead, so you can copy it first.

6. Run `llm-hub doctor`. The last line says `Everything checks out.` If it lists a **Hub server** warning, restart that app.

## If something goes wrong

- **The app still behaves the old way.** The old server is still running. Repeat steps 4 and 5, then reload the page.
- **A model says LLM Hub was updated, or that it's not its turn when it should be.** Its app still runs the old hub server. See [Troubleshooting](troubleshooting.md#an-app-says-its-not-its-turn-or-that-llm-hub-was-updated-after-an-update).
- **A run was in progress.** It may mix old and new versions. Stop runs, or let them finish, before you update.

## Next step

See what changed in the [changelog](changelog.md).
