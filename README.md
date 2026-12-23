# OMNI

**OMNI is a general-purpose, adaptive, autonomous AI operating environment** that brings together intelligence, memory, development,
execution, multi-agent work, learning and automation on your own computer. It is being built step by step:
[what it is meant to become, and the state of each part](docs/PRODUCT_VISION.md).

**What works today** is its software engineering part. OMNI runs with local models through [Ollama](https://ollama.com). You describe a
task, OMNI reads your project and proposes edits as diffs. How much it may do without asking is your setting, and you can undo each change.

> **Current limit:** in the current source, running commands, tests and git from OMNI is turned off ([why](docs/SECURITY_MODEL.md)). Run your project's tests yourself after a task. The published downloads are older and still run them, see [Download](#download).

No cloud account or paid API is needed. Windows 10/11 and Linux.

Status: early release. Published: v0.5.1 and the pre-release v0.6.0-beta, both older than this page. The next version is in preparation. See [CHANGELOG.md](CHANGELOG.md) for what changed.

## Download

> [!WARNING]
> **The published versions are old and have known security limits.** Commands that a task starts run directly on your computer, without a sandbox, and in **Auto** mode OMNI does not ask first. If you use one, open only projects you trust and do not use Auto mode. A safer version is in preparation.

| System | File | How to run |
|---|---|---|
| Windows 10/11 | **[omni-windows-x64.zip](https://github.com/erocxz9/K-Omni/releases/latest/download/omni-windows-x64.zip)** | Unzip, open the `omni` folder, double-click `omni.exe` |
| Linux | **[omni-linux-x64.tar.gz](https://github.com/erocxz9/K-Omni/releases/latest/download/omni-linux-x64.tar.gz)** | Extract, run `./install.sh` (installs for your user only, no sudo) |

From the next version on there is also a Windows installer (`omni-windows-x64-setup.exe`) and a Linux AppImage (`omni-linux-x64.AppImage`),
and OMNI opens in a native window on both systems.

These are the app itself. On the [Releases page](https://github.com/erocxz9/K-Omni/releases/latest), GitHub also lists
"Source code (zip)" and "Source code (tar.gz)": those contain only the source files, not the app.

Before the first start:
1. Install [Ollama](https://ollama.com).
2. Download a model, for example `ollama pull qwen3:4b` (about 2.5 GB). On a PC with 8 GB RAM, 4B models are the practical limit.

Windows may show "Windows protected your PC" the first time, because the app is not code-signed yet.
Click **More info → Run anyway**.

## Using it

1. Follow the setup, or open **File > Settings**: choose the project folder (**Browse…** opens the folder dialog), the model and how much the agent may
   do on its own. Settings also shows whether your context size fits in GPU memory and recommends one.
   Approvals:
   - **Ask first**: every edit waits for your approval.
   - **Automatic**: the task works without questions, still only in its own copy.
   - **Read-only**: questions only; reads files and changes nothing.
2. Type a task, e.g. "make total() return 0 for an empty list".
3. Review each proposed edit and approve or deny it. The task works in its own copy of your project: your folder changes only
   when you choose **Review and merge** and tick the files you want. **Undo changes** takes a merge back.

What the agent can and cannot do:
- It can list, read and search files, and edit them.
- It cannot leave the project folder, run commands, tests or Git, delete files, use the network or install packages.
- Every file a merge replaces is kept, so the merge can be undone.
- The app listens only on `127.0.0.1` and uses a fresh random token each launch, so websites can't control it. The window is not a web page.

**Online models (optional).** Under *Model source*, pick OpenAI, Gemini, Claude, Mistral, Groq, OpenRouter or DeepSeek,
turn on **Allow remote models**, and set your API key as an environment variable (for example `OPENAI_API_KEY`) before
starting OMNI. Your task and project files are then sent to that provider, and usage is billed to your account.
ChatGPT Plus or Claude Pro subscriptions cannot be used; you need an API key. Local servers (LM Studio, llama.cpp, vLLM,
Jan…) work without a key.

**Speed.** While a task runs, the bar at the bottom of the window shows tokens per second, step time, context use and how much of
the model sits on the GPU.

Settings are saved in `%APPDATA%\OMNI\settings.json` on Windows and `~/.config/omni/` on Linux.

## Accuracy so far

Measured on the built-in benchmark, which has 6 small bug-fix and feature tasks in Python and JavaScript/TypeScript.
The test PC had an RTX 3050 with 4 GB of VRAM.

| Model | Passed | Time |
|---|---|---|
| qwen3:4b | 3 of 6 | 58 min |

Full results and settings are in [docs/OMNI_SPEC.md](docs/OMNI_SPEC.md) §7.

## Run from source (developers)

Needs [uv](https://docs.astral.sh/uv/) and Ollama.

```powershell
git clone https://github.com/erocxz9/K-Omni.git
cd K-Omni
.\scripts\bootstrap.ps1     # once: Python environment
.\scripts\doctor.ps1        # checks what is missing
.\scripts\start.ps1         # starts OMNI
```
On Linux, use `./scripts/bootstrap.sh`, `./scripts/doctor.sh` and `./scripts/start.sh`.

Other commands:
```powershell
uv run --python 3.12 pytest -q                      # tests (offline, no model needed)
uv run --python 3.12 python -m benchmarks --fake    # benchmark with a scripted model
uv run --python 3.12 python -m benchmarks --model qwen3:4b --set quick
uv run --python 3.12 python scripts/build_app.py    # build the desktop app into dist/
```

Terminal app: an interactive session like a chat. Start it in your project folder:
```powershell
scripts\omni-agent.cmd --model qwen2.5-coder:1.5b
```
On Linux: `~/K-Omni/scripts/omni-agent.sh --model qwen2.5-coder:1.5b`.
- Type a task, and approve each change with `y`, `n` or `a` (always).
- Ctrl+C stops a task, and Ctrl+D quits.
- `/help` lists the commands.
- `/chat` switches to answers only, with no file edits or commands.
- `/verbose` shows every step.

One-shot command, no session:
```powershell
scripts\omni-agent.cmd run "add a test for parse()" -w C:\path\to\project
```
See [docs/DEMO.md](docs/DEMO.md).

## Repository layout

| Folder | Contents |
|---|---|
| `agent/` | The core: agent loop, tools, safety policy, model clients, settings, history ([which module does what](docs/ARCHITECTURE.md)) |
| `agent/qt_app/`, `agent/tui_app/` | The desktop window (Qt 6) and the full-screen terminal app |
| `omni_desktop.py` | Entry point of the desktop app: window and background core |
| `ui/` | Legacy: the earlier web page (Next.js), for source runs with `--web`; the app's icons |
| `benchmarks/` | Measures how well a model solves small tasks |
| `scripts/` | Install, diagnose, start and build scripts for Windows and Linux |
| `tests/` | Test suite |
| `skills/` | Guides for later skills; the app does not read them yet |
| `docs/` | Start with [docs/README.md](docs/README.md). Product and engineering pages; `design/`: one page per feature; `history/`: old records |

## Releasing

Set `VERSION` in `scripts/build_app.py`, add a CHANGELOG entry, then commit and push `main`. After that, push a tag on its own:
`git tag -a vX.Y.Z -m "OMNI vX.Y.Z"` and `git push origin vX.Y.Z`. GitHub Actions tests the code, builds the packages and publishes the release.

## License

[MIT](LICENSE)
