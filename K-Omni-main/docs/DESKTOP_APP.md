# OMNI desktop app

```
 pywebview window / browser
        │  same-origin fetch, no token
        ▼
 Next.js UI  (ui/, 127.0.0.1:3210)
   app/page.tsx            sessions sidebar, transcript, composer
   components/*            Transcript (tool calls, diffs, approvals), SettingsDrawer (model picker)
   app/api/[...path]       proxy: checks Host/Origin/Sec-Fetch-Site, adds X-OMNI-Token
        │
        ▼
 FastAPI backend  (dashboard/app.py, 127.0.0.1:8090)
   agent/api.py            /api/agent/*  (token + loopback Host required)
   agent/service.py        SessionManager: one agent run at a time, events, approvals, stop, undo
   agent/settings.py       %APPDATA%\OMNI\settings.json  |  ~/.config/omni/settings.json
   agent/ollama_admin.py   health, installed models (/api/tags, /api/show), user-initiated pulls
   agent/loop.py, tools.py, policy.py, commands.py   the agent engine (also used by agent/cli.py)
        │
        ▼
 Ollama  (OLLAMA_API_BASE, default http://127.0.0.1:11434)
```

## API (`/api/agent`)
| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Ollama reachability/version + current settings |
| GET | `/models` | installed models with size, parameters, quantization |
| GET | `/models/{name}/details` | context length and capabilities (`/api/show`) |
| POST | `/models/pull` | `{name}` → SSE pull progress (only on a user click) |
| GET/PUT | `/settings` | model, workspace, mode (ask/auto/readonly), num_ctx, temperature, tool_mode, max_steps |
| GET/POST | `/sessions` | list / start a task |
| GET | `/sessions/{id}` | summary + all events |
| GET | `/sessions/{id}/events?after=N` | SSE stream of events |
| POST | `/sessions/{id}/approval` | `{answer: yes \| no \| always}` |
| POST | `/sessions/{id}/stop`, `/undo` | stop a run; restore every file it changed |

Event kinds: `info`, `assistant`, `tool_call`, `tool_result`, `approval`, `approval_result`, `warn`, `error`, `final`, `end`.

## Security model
- Both servers bind to `127.0.0.1`. `scripts/start.py` generates a new `OMNI_API_TOKEN` per launch and passes it only to the
  two child processes. The browser never holds it; the Next.js proxy adds it.
- The proxy refuses non-loopback `Host`, cross-site `Sec-Fetch-Site` and foreign `Origin` (CSRF, DNS rebinding).
  The backend independently requires the token and a loopback `Host`.
- Agent tools are jailed to the chosen project folder (`core/workspace/jail.py`); drive roots and the home folder are refused.
- Writes and commands follow the approval mode; shells, deletion, network/package tools and destructive git are always denied.
- Every changed file is backed up under `<project>/.omni/backups/<session>/`; **Undo** restores the original bytes.

## Development
```powershell
cd ui; npm run dev -- -H 127.0.0.1 -p 3210     # or: .\scripts\start.ps1 --dev
uv run --python 3.12 pytest -q                  # backend tests (tests/test_agent_api.py covers this API)
```
Configuration: `OMNI_UI_PORT`, `OMNI_BACKEND_PORT`, `OLLAMA_API_BASE`, `OMNI_CONFIG_DIR`.

## Known limitations
- Sessions are kept in memory; restarting OMNI clears the list (backups on disk remain).
- If the launcher is killed (not Ctrl+C / window close), the Node child can keep port 3210 open; end it in Task Manager.
- Ollama runs with whatever authentication your local install has; OMNI only talks to the configured local endpoint.
