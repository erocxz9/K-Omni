# OMNI: Project Documentation and History (v0.2 → v0.4.0)

> A record up to v0.4.0 (5 December 2026). Today's state: [TASK_STATE.md](../TASK_STATE.md) and [ARCHITECTURE.md](../ARCHITECTURE.md).

This document records everything built, fixed, measured and decided in OMNI from the first audit to the v0.4.0 release.
It is written for anyone joining the project: users, contributors and reviewers.

| Item | Where |
|---|---|
| Repository | https://github.com/erocxz9/K-Omni |
| Latest release | https://github.com/erocxz9/K-Omni/releases/latest |
| Requirements, status, plan, decisions | [OMNI_SPEC.md](../OMNI_SPEC.md) |
| Engineering rules | [MASTER_ENGINEERING_DIRECTIVE.md](../MASTER_ENGINEERING_DIRECTIVE.md) |
| Release notes | [../CHANGELOG.md](../../CHANGELOG.md) |
| v0.3.4 review | [REVIEW_2026-12-05.md](REVIEW_2026-12-05.md) |

---

## 1. What OMNI is

OMNI is a coding agent that runs on your own PC. You pick a project folder and a model, and describe a task. OMNI then:
1. reads and searches the code,
2. proposes edits shown as diffs,
3. runs the project's tests,
4. lets you approve, deny or undo each change.

It works fully offline with local models through Ollama. Since v0.4.0 it can also use other local servers or online
providers if you opt in. It runs on Windows 10/11 and Linux, and the target hardware is a laptop with 8 GB RAM and a 4 GB GPU.

---

## 2. Timeline

| Date | Version / commit | What happened |
|---|---|---|
| 2026-12-04 | `3045c78` | Imported the existing OMNI code and the instruction documents as a baseline |
| 2026-12-04 | **v0.2** `2646ce9` | Phase 0 audit and repair; first desktop app (Next.js UI + Python agent); security and portability fixes |
| 2026-12-04 | `6119051`–`25e098f` | Handover, Phase 2 plan, and all planning merged into `OMNI_SPEC.md`; owner features added to the spec |
| 2026-12-04 | **Step 2.1** `2983ec5` | SQLite history store, project language detection, safe test runners, output-language setting, benchmark with 9 tasks in 5 languages |
| 2026-12-04 | `915a810` | Speed made a first-class goal (PF-01..12) |
| 2026-12-04 | `d9f4b08` | Model providers: OpenAI-compatible (local and online) and Claude |
| 2026-12-04 | **v0.3** `bced708` | Packaged desktop app (Windows exe, Linux tar.gz), CI packaging |
| 2026-12-04 | `a07ca4b` | First real-model benchmark with qwen3:4b: 2/6 passed in 82 minutes |
| 2026-12-04 | **v0.3.1** `d6709bf` | Fixes from the real-model runs: 3/6 passed in 58 minutes, about 2× faster generation |
| 2026-12-05 | `4c1f4dc` | Packing list and benchmark results added |
| 2026-12-05 | push | Published to GitHub (`erocxz9/K-Omni`); merged GitHub's initial commit |
| 2026-12-05 | **v0.3.2** `c150679` | Repository flattened; CI starts running on GitHub; release job; README download link |
| 2026-12-05 | **v0.3.3** `ce04dc4` | Clean-up: local user names removed from results; first release published by CI |
| 2026-12-05 | **v0.3.4** `2586126` | README rewrite, clearer release page, http(s)-only model addresses, security checks |
| 2026-12-05 | `d7a5c68` | Functionality and performance review |
| 2026-12-05 | **v0.4.0** `7b99957` | Model source picker, live speed bar, native folder picker, GPU-fit planner, WebView2 check, history bug fix |

---

## 3. Work by phase

### 3.1 Phase 0: audit and repair (v0.2)
The existing code was audited before anything new was built. These problems were found and fixed:

| Problem | Fix |
|---|---|
| A shell tool that could run any command | Commands run as argument lists with no shell; a deny-list blocks shells, deletion, network, package installs and `git push/reset/clean` |
| The host Docker socket was used | Docker is off unless `OMNI_ENABLE_DOCKER=1`; containers run without network |
| The model could choose the filesystem root | Every path is resolved inside the project folder (`core/workspace/jail.py`) |
| Unfiltered self-builder test arguments | Filtered |
| 5 tests failed on Windows | Fixed (paths, encodings) |
| Database files committed to the repo | Removed and ignored |
| Missing install, diagnose and start scripts | `bootstrap`, `doctor`, `start` added for PowerShell and POSIX shell |
| Documentation did not match the code | Rewritten |

v0.2 delivered the desktop app:
- a sessions sidebar and a live transcript,
- approval cards showing a diff for each edit,
- one-click undo,
- three approval modes: Ask first, Auto and Read-only,
- a local API protected by a per-launch token and loopback-only checks.

### 3.2 Planning consolidation
All plans were merged into one working document, [OMNI_SPEC.md](../OMNI_SPEC.md) (decision D-011). The owner then added these features to the spec:
- multi-language support,
- neural controls,
- several model runtimes,
- frontier-class capabilities with an opt-in "Full access" mode,
- sub-agents,
- output-language choice,
- connectors, skills and plugins (including paid ones),
- 10 learning and working methods,
- a calibration and efficiency dashboard.

These are **specified, not all built**. Section 9 lists what remains.

### 3.3 Step 2.1: foundations for measuring accuracy
- **History store** (`agent/store.py`): sessions, events and benchmark runs in SQLite.
- **Language detection** (`agent/languages.py`): Python, JavaScript/TypeScript, Java, Rust, C#, Go, C/C++. It finds each project's test command and checks whether the toolchain is installed.
- **Safe test runners:** network-free test commands are allowed for each language (`node --test`, `cargo test --offline`, `mvn -o test`, `dotnet test --no-restore`, `go test`, `ctest`).
- **Output language** setting: tells the agent which programming language to write new code in.
- **Benchmark** (`benchmarks/`): 9 tasks in 5 languages, each with hidden tests. It can run with a scripted fake model in CI.

### 3.4 Model providers
`agent/providers.py` puts all models behind one interface:
- **Local servers:** Ollama, LM Studio, llama.cpp, vLLM, Jan, LocalAI, KoboldCpp, TabbyAPI.
- **Online providers:** OpenAI, Gemini, Mistral, Groq, OpenRouter, DeepSeek, and Claude through the official `anthropic` SDK.
- Keys are read only from environment variables, and online use needs explicit opt-in.
- A Claude Pro or ChatGPT Plus subscription login cannot be used for API calls. Reusing one would require extracting a subscription session, which is not allowed.

### 3.5 v0.3: packaged desktop app
- `omni_desktop.py` serves the built interface and the agent API from one Python process. No Node.js is needed at runtime (D-021).
- `scripts/build_app.py` builds the app in four steps:
  1. export the UI,
  2. package with PyInstaller as a one-folder app,
  3. run a self-check (`omni.exe --check`),
  4. zip it for Windows, or make a tar.gz with a per-user `install.sh` (no sudo) for Linux.

### 3.6 v0.3.1: fixing the real-model runs
The first runs with qwen3:4b exposed these problems:

| Problem found | Fix |
|---|---|
| One slow reply (over 10 minutes) ended the whole task | Token cap per step (`num_predict`, default 4096) and one retry after a timeout |
| A reply cut off by the cap was accepted as "finished" | Cut-off replies count as unfinished; the cap doubles (up to 16,384); stops after 3 in a row |
| The agent could say "done" while tests still failed | OMNI re-runs the project's tests before accepting "done" and sends failures back, up to 2 times |
| Context 8192 pushed the model partly off the 4 GB GPU | Default context is now 4096 |
| Turning qwen3's thinking off made it ramble and never answer | Default is the model's own thinking behaviour; a Thinking setting exists |
| The benchmark didn't record why tasks failed | The agent's summary or error is saved with each result |
| An unreachable Ollama was reported as a slow model | Reported correctly |

### 3.7 Publishing and distribution (v0.3.2 – v0.3.4)
- **Repository flattened:** the app moved from a nested `K-Omni-main/` folder to the repository root. This also put the CI workflow where GitHub runs it; before this, it had never run.
- **Release pipeline:** pushing a `v*` tag makes GitHub Actions do the following:
  1. run the tests on Ubuntu and Windows,
  2. build the UI,
  3. build both packages and run their self-checks,
  4. publish a GitHub Release with stable file names: `omni-windows-x64.zip` and `omni-linux-x64.tar.gz`.
- **Download without cloning:** the README links straight to the latest Windows zip. The release page explains that GitHub's automatic "Source code" archives contain only the source, not the app.
- **Clean-up:**
  - local Windows user names removed from the stored benchmark logs,
  - Next.js starter README removed,
  - the `<your-username>` placeholder replaced,
  - README, PREREQUISITES and AGENTS rewritten for the current app.
- **Security:** model server addresses must be `http://` or `https://`. Before this, a `file://` address in settings or the environment was accepted.
- **Problems along the way:**
  - The first push was refused because Git was signed in as a different GitHub account.
  - The `v0.3.2` tag did not start a release run because it was pushed together with `main`. Tags are now pushed on their own.

### 3.8 Review (v0.3.4)
[REVIEW_2026-12-05.md](REVIEW_2026-12-05.md) assessed:
- where the app still depends on a browser,
- limits on models, connectors, skills and folders,
- memory and run-time controls,
- a comparison with frontier coding agents.

It proposed 12 improvements (E1–E12), a release plan from v0.4 to v0.7, and a 10-stage verification pipeline.

### 3.9 v0.4.0: "visible and choosable"

| ID | Feature | How it works |
|---|---|---|
| E1 | **Model source picker** | Settings → *Model source*. Online providers stay locked until **Allow remote models** is on. Settings shows whether the key variable (e.g. `OPENAI_API_KEY`) is set, never the key itself. |
| E2 | **Live speed bar** | Every model step emits a `metrics` event. The bar above the task box shows tokens/s (last and average), step time, context used against the limit, totals, and how much of the model is in GPU memory (from Ollama `/api/ps`). |
| E3 | **Native folder picker** | "Choose…" opens the system folder dialog (pywebview). It is only shown in the app window. |
| E7 | **GPU-fit planner** | `agent/gpu.py` reads the GPU (nvidia-smi) and the model's shape, estimates memory as weights + context cache + overhead, and recommends the largest context that fits. For qwen3:4b on a 4 GB GPU it recommends 4096, and it warns that 8192 or qwen3:8b will spill to the CPU. |
| E10 | **WebView2 check** | On Windows, if the WebView2 runtime is missing, OMNI explains it and offers Microsoft's download page instead of silently opening a browser. On Linux it names the package to install. |

**Bugs found by testing in the app window and fixed in v0.4.0:**
- Session history was **never saved** in the app, a bug present since v0.3. The store class was passed where an instance was expected.
- Ollama's "not enough memory" error is now a readable instruction.
- The online model list could show models from a provider the user had already left.

---

## 4. Architecture

```
 omni.exe (one Python process)
 ├─ static UI (Next.js export)  ── shown in a native window (pywebview / WebView2), browser only as fallback
 └─ agent API /api/*  (loopback only, per-launch token)
     ├─ SessionManager ── one model run at a time (8 GB RAM)
     │   └─ Agent loop ── tools (read/search/edit/run tests/git) → policy (approve / deny) → backups, undo
     │        └─ model client: Ollama | OpenAI-compatible (local or online) | Claude SDK
     ├─ settings (%APPDATA%\OMNI or ~/.config/omni)   ├─ history (SQLite)
     └─ runtime: GPU detection, loaded models, context plan, folder dialog bridge
```

| Folder / file | Role |
|---|---|
| `agent/` | Loop, tools, policy, model clients and providers, settings, history store, languages, GPU planner, API |
| `ui/` | Interface (Next.js): transcript, approvals, settings, speed bar |
| `omni_desktop.py` | Packaged app entry: window, folder dialog, WebView2 check |
| `benchmarks/` | Benchmark runner, fake model, tasks |
| `scripts/` | Bootstrap, doctor, start, build (PowerShell and POSIX shell wrappers around Python) |
| `tests/` | 138 tests |
| `skills/`, `mcp_servers/` | Skill guides and MCP servers (not yet used by the agent) |
| `core/`, `dashboard/`, `learning/`, `evolution/` | Older Docker-tool generator and learning modules; tested, not part of the app |

---

## 5. Security model

| Control | Detail |
|---|---|
| Folder jail | The agent only sees the chosen project folder; drive roots and the home folder are refused |
| No shell | Commands run as argument lists; shells, deletion, network tools, package installs and `git push/reset/clean` are always blocked |
| Approvals | Ask first / Auto / Read-only, with a diff for every edit |
| Backups and undo | Every changed file is backed up under `.omni/backups/`; one click restores the run |
| Local-only API | Listens on 127.0.0.1; a random token per launch; Host and Origin checks stop websites from driving the agent |
| Model addresses | Only `http(s)://` accepted |
| Online models | Off by default; explicit opt-in; keys only from environment variables; never shown |
| Untrusted output | Model replies are treated as suggestions and checked by the policy before anything runs |

**Security checks run for v0.3.4:**

| Check | Result |
|---|---|
| pip-audit | No known vulnerabilities |
| npm audit | No known vulnerabilities |
| bandit | No high-severity findings |
| Secret scan of the full git history | No secrets found |

---

## 6. Measured performance (qwen3:4b, RTX 3050 4 GB, 8 GB RAM)

| Run | Settings | Passed | Total time | Speed |
|---|---|---|---|---|
| Baseline | context 8192, no step cap | 2/6 | 82 min | 12–18 tok/s |
| v2 | 4096, thinking off, cap 1024 | 1/6 | 12 min | — |
| v3 | + cut-off handling | 1/6 | 19 min | ~29 tok/s |
| **v4 (current defaults)** | thinking default, cap 4096 | **3/6** | **58 min** | **30–33 tok/s** |

What the runs showed:
- With context 8192 the model took 4.2 GB, so only 2.7 GB stayed on the 4 GB GPU.
- With thinking off, qwen3 took 141 s and gave no answer. With thinking on, it took 122 s and gave the correct fix.
- The cap-doubling change and qwen3:8b have not been measured yet.

Raw results: [benchmarks/qwen3-4b/](../benchmarks/qwen3-4b/).

---

## 7. How things are verified

| Stage | Status |
|---|---|
| Unit and integration tests (138) on Ubuntu and Windows in CI | ✅ |
| UI build and type check | ✅ CI |
| Benchmark with a scripted fake model | ✅ CI |
| Packaging and exe self-check (Windows and Linux) | ✅ CI |
| Release publishing on a version tag | ✅ v0.3.3 and later |
| Downloaded release tested (`omni.exe --check`) | ✅ v0.3.3, v0.3.4, v0.4.0 |
| In-app test in the native window | ✅ v0.4.0: settings, folder dialog, GPU notice; speed bar checked with a scripted model |
| Security checks | ✅ by hand for v0.3.4; not yet in CI |
| Real-model benchmark | ✅ 4 runs on v0.3.x; not re-run on v0.4.0 (the PC had only 0.7 GB of RAM free) |
| Online providers with real keys | ⬜ not done |
| Linux on a real desktop | ⬜ built in CI, not run on a desktop |

---

## 8. Using and releasing

**Users:**
1. Install [Ollama](https://ollama.com) and run `ollama pull qwen3:4b`.
2. Download `omni-windows-x64.zip`, unzip it and run `omni\omni.exe`.
3. On Linux, extract `omni-linux-x64.tar.gz` and run `./install.sh`.

The app is not code-signed yet, so Windows may warn on first run: choose *More info → Run anyway*.

**Developers:**
```powershell
git clone https://github.com/erocxz9/K-Omni.git; cd K-Omni
.\scripts\bootstrap.ps1; .\scripts\doctor.ps1; .\scripts\start.ps1
uv run --python 3.12 pytest -q
```

**Releasing:**
1. Set `VERSION` in `scripts/build_app.py`.
2. Add a CHANGELOG entry, then commit and push `main`.
3. Push the tag on its own: `git tag -a vX.Y.Z -m "OMNI vX.Y.Z"`, then `git push origin vX.Y.Z`.

---

## 9. Decisions (summary)
The full log is in [OMNI_SPEC.md §9](../OMNI_SPEC.md). The ones that shaped the current app:
- **D-002, D-021:** web interface in a native window; a single Python process when packaged.
- **D-005:** per-launch token and loopback checks.
- **D-011:** one working document for all planning.
- **D-016, D-022, D-024:** online and paid models are opt-in; users manage their own keys and billing; keys come from environment variables until a keychain decision is made.
- **D-020:** speed is a first-class goal.
- **D-023:** the app is distributed through GitHub Releases built by CI; binaries are never committed.

## 10. Open items and next steps
**Waiting on the owner:**
- Whether to store API keys in the OS keychain.
- Whether to buy a code-signing certificate.

**Next release (v0.5, "faster"):**
- prompt-prefix reuse, fewer model calls and time budgets,
- measure the cap-doubling change,
- run qwen3:8b,
- more benchmark tasks and a held-out set.

**Later (v0.6+):**
- skills and MCP connectors in the agent,
- an accuracy dashboard,
- a Windows installer and code signing,
- plugins and sub-agents.

**Known issues:**
- An unsigned exe shows a SmartScreen warning.
- Skills and connectors are not used by the agent yet.
- One project folder per session.
- The GPU check covers NVIDIA cards only.
