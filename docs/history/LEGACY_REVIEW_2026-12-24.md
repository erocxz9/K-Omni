# Legacy review, 24 December 2026

> A record of its date. **For information only:** nothing was ported, changed or removed because of it. Each idea below needs its own decision.
> Read in the Git history at `20e7e07`, the state before the removal (`70cb489`, D-049), and in the source at `2ff47c3`. The code was read, not run.

## 1. Removed modules (Git history)
About 2,000 lines of Python built a "tool factory": a model wrote a Dockerfile, OMNI built it, committed it and collected training pairs from it. It was never in the packaged app.

| Module | What it did | State then | Worth keeping as an idea | Do not copy |
|---|---|---|---|---|
| `core/orchestrator/graph.py`, `planner_api.py` | Plan, approve, build, publish, with saved steps (LangGraph) | Working prototype for one purpose | A plan of 3 to 5 steps that is approved **before** work starts | A second task state beside `agent/store.py`; needs LangGraph and LiteLLM |
| `core/orchestrator/self_builder.py` | OMNI changed its own source and ran the tests | Prototype | Reading `skills/*.md` into the prompt: the only code that ever used `skills/` | Writing into its own source tree |
| `core/gateway/router.py` | A model for each role: planner, coder, executor | Working | Role to model mapping, for agent profiles (R9) | Another path to model servers, without today's check for remote addresses |
| `core/workspace/extensions.py` | List of skills and connectors with on and off | Prototype | The list with a visible state for each entry | "Enabled" had no permissions behind it |
| `learning/racd/distiller.py` | Pairs of better and worse answers | Prototype. **Not RACD**, despite its name | Feedback as reviewable records | Pairs taken from success or failure alone |
| `learning/rlhf/dpo_trainer.py` | Wrote a folder for training elsewhere | **Never trained anything.** The training call is a comment, and the result names a file that is not made | The manifest: base model, method, number of pairs | Reporting an output that does not exist |
| `learning/eval/benchmark.py` | Three scores: format, code, refusal | Prototype. The code score is one `add(2, 3)` test | – (`benchmarks/` replaced it) | Running model code without a sandbox |
| `learning/traces/collector.py` | Saved prompts and results | Prototype | – (`agent/store.py` replaced it) | Raw prompts without a way to delete them |
| `evolution/registry/` | Model versions, a gate before use, return to the last good one | Working prototype | **The most useful part:** compare with the active version, reject or activate, go back if failures rise (R7, R10) | Activated without a person (against ADR-012); no origin, licence or checksum (R7 needs them) |
| `mcp_servers/filesystem` | File tools over MCP | Working | The folder limit comes from the server, never from the caller | – |
| `mcp_servers/kali_shell`, `git_ops`, `desktop_ops` | Commands, Docker, Git, system information over MCP | Working | – | Commands without a sandbox. `git_ops` accepted **any** folder and committed there |
| `dashboard/`, `omni_app.py` | Web page on port 8090 | Obsolete | – | Many functions behind one page |

## 2. Legacy still in the source
| Part | Used by | Finding | Suggestion, for later |
|---|---|---|---|
| Web window: `ui/` (23 files), `--web` and `--no-window`, `pywebview`, Node.js in CI | Source runs only | Kept until the native window is accepted (D-055). A second window to keep safe | Remove after the acceptance. `favicon.ico` and `icon.svg` in `ui/app/` are used by the build: move them first |
| First terminal app, `agent/tui.py` | Default of `omni-agent`; `tui_app` uses two of its functions | Uses the shared core with policy, approvals, history and audit log, but works in your folder directly, without a copy | Owner decision; move the two shared functions first |
| `omni-agent run` | Command line | Uses the core, but also edits your folder directly | Owner decision |
| `scripts/install.sh`, `install.ps1`, `launch_gui.*`, `build_onedir.*`, `omni-gui.desktop` | No guide; only tests read some of them | The menu entry starts OMNI from `~/omni`, which is not today's folder. `install.sh` installs system packages with `sudo` | Remove with their tests |
| Copies made by the first isolated tasks | `agent/worktrees.py` keeps them | Shown in Diagnostics, never merged (D-050) | Keep |
| Database upgrades from v0.3 on | `agent/store.py` | Needed for old histories | Keep |

`agent/companion.py` is **not legacy**: it is the first piece of a planned capability (R5) and stays.

## 3. Documents
| Finding | Done in this alignment |
|---|---|
| OMNI was described in different ways in the README, `PRODUCT_VISION.md`, `AGENT_QUICK_START.md`, `AGENTS.md`, `CLAUDE.md` and `OMNI_SPEC.md` | One definition, the others point to it |
| `ARCHITECTURE.md` showed the web window as current | Rewritten from the source |
| `PRODUCT_VISION.md` said "v0.4.0, everything else is proposed" | Rewritten |
| 18 pages said "verified at `2f4946a` (v0.4.0)", and several listed finished work as proposed | Each checked against the source and corrected |
| `DEMO.md` and the README described running tests and Git, which is switched off | Corrected |
| `OMNI_SPEC.md` called itself the single working document, with an architecture of v0.2 | Its requirement IDs and decisions stay in force; the outdated sections are marked as a record |
| Plans that the Bible replaced lay beside current pages | Moved to `history/`, text unchanged |
| `OMNI_MASTER_EXECUTION_BLUEPRINT.md` §1 and `MASTER_ENGINEERING_DIRECTIVE.md` describe OMNI more narrowly | Not changed: owner documents, kept as written |
| The Bible names Tauri (R3, ADR-003); Qt was chosen since (D-055) | Not changed: only the owner changes the Bible |

## 4. Migration risks, if an idea is taken up later
1. **Two authorities.** The old modules had their own databases for tasks, traces and models. New work must use `agent/store.py` and its audit log.
2. **Heavy packages.** They needed LangGraph, LiteLLM, Docker, MCP and sqlite-utils. The product needs four packages today, and `tests/test_product_boundary.py` guards that.
3. **No sandbox.** Every old path that ran programs ran them directly on the computer.
4. **Supervision.** The old gate activated models by itself. ADR-012 requires a person.
5. **Names.** "RACD" and "trainer" promised more than the code did. New modules should be named after what they do.
