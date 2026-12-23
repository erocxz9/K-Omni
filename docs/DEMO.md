# OMNI agent: Windows demo guide (preview)

The terminal app needs only **Python 3.11+** and **Ollama**. No `pip install` or `uv sync` is required for it.

## One-time setup (Windows 10/11, 8 GB RAM)
1. Install Python 3.12 from python.org (tick "Add python.exe to PATH").
2. Install Ollama for Windows, then in a terminal: `ollama pull qwen3.5:4b`
3. Copy or clone this repository, open a terminal in its folder.
4. Check the setup: `scripts\omni-agent.cmd check`
   It reports whether Ollama is reachable and the model is installed.

Close heavy applications first (browsers, Docker Desktop). If replies are very slow or Ollama runs out of memory, use the smaller model: `--model qwen3.5:2b`.

## Demo script (about 5 minutes)
1. `scripts\omni-agent.cmd demo` creates a small project with a fault in a temp folder and asks the agent to fix it.
2. The agent lists and reads files and proposes edits. **Each edit is shown as a diff and needs your approval** (`y` yes, `n` no, `a` approve everything from now on).
3. It ends with a summary and says that the tests were not run: OMNI does not run commands or tests at the moment ([why](SECURITY_MODEL.md)). Run them yourself with `python -m unittest` in that folder. Original files are kept under `.omni\backups\` there.
4. On the client's own code: `scripts\omni-agent.cmd run "explain how login works" -w C:\path\to\project --readonly` (questions only, nothing can change), then without `--readonly` for a small edit. This command edits the folder itself; the desktop app works in a copy.
5. `--log session.jsonl` saves every step as a transcript to show afterwards.

The desktop app shows more: approvals, review file by file, merge and undo.

## What to be upfront about
- This is an early version. On the built-in benchmark a 4B model solved 3 of 6 small tasks.
- Small models make mistakes and are slow without a GPU. The approvals and the review are there to catch them.
- It can read, search and edit files inside the chosen folder. It runs no commands, tests or Git, and does not leave the folder.
- A task is never resumed by itself after OMNI was closed.

## Questions to ask the client
- What do you want the agent to do first: explain code, fix bugs, write tests, make small edits, or generate whole features?
- Which languages and frameworks matter? How big are the projects (files, lines)?
- Must everything stay offline? Which machines will run it, and how much RAM do they have?
- Which actions should always need approval, and which can run freely (editing, running tests, git commits)?
- Is a terminal interface acceptable, or is a desktop window required?
- What does a good result look like (tests pass, a reviewable diff, a commit)? What would make you stop trusting it?
- Do you have example tasks we can use to build a benchmark?
