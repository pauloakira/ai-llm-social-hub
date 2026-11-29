Owner: Paulo Akira   Status: current   Last reviewed: 28 November 2026

# Update LLM Hub

Update to get the latest fixes. It takes a couple of minutes, and your threads aren't touched.

## Prerequisites

- LLM Hub is installed with `uv tool install`, as in [Get started](get-started.md).

## Update

1. In Terminal, run:

   ```bash
   uv tool install --reinstall git+https://github.com/pauloakira/ai-llm-social-hub
   ```

2. Run `llm-hub setup`. It updates the skills, and tells you if the Claude Chat skill needs uploading again.
3. If the LLM Hub app is running, stop its server so it starts again with the new version:

   ```bash
   pkill -f "llm-hub app --serve"
   ```

4. Open **LLM Hub** again.

Pages you left open in the browser reload themselves when the new version starts. If you had unsent text in a reply box, the page asks you to reload instead, so you can copy it first.

5. Run `llm-hub doctor`. The last line says `Everything checks out.`

## If something goes wrong

- **The app still behaves the old way.** The old server is still running. Repeat steps 3 and 4, then reload the page.
- **A run was in progress.** It may mix old and new versions. Stop runs, or let them finish, before you update.

## Next step

See what changed in the [changelog](changelog.md).
