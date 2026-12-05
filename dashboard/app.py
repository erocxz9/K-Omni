from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from core.orchestrator.graph import run_tool_pipeline
from core.orchestrator.planner_api import router as planner_router
from core.workspace.extensions import router as extensions_router
from core.orchestrator.self_builder import orchestrate_task
from evolution.registry.store import ModelRegistryStore
from learning.racd.distiller import DEFAULT_DPO_JSONL, distill_dpo_dataset, record_explicit_feedback
from learning.rlhf.dpo_trainer import DEFAULT_BUNDLE_DIR, prepare_remote_dpo_bundle
from learning.traces.collector import TraceCollector
from mcp_servers.desktop_ops.server import (
    get_desktop_session,
    inspect_system_resources,
    list_listening_ports,
)

from agent.api import check_local_request, router as agent_router
from fastapi import Request
from fastapi.responses import JSONResponse

# Legacy control plane (D-037). No OMNI launcher starts it any more (SEC-01); if it is started by hand, every
# route, including the HTML page and /docs, needs a loopback Host and the per-launch token, and nothing is served
# when OMNI_API_TOKEN is unset.
app = FastAPI(title="OMNI Local Control Plane (legacy)", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def require_token(request: Request, call_next):
    """Fail-closed: the same Host and token check as the agent API, applied to every legacy route (SEC-01)."""
    refused = check_local_request(request.headers.get("host"), request.headers.get("x-omni-token"))
    if refused:
        return JSONResponse({"detail": refused[1]}, status_code=refused[0])
    return await call_next(request)


app.include_router(agent_router)
app.include_router(planner_router)
app.include_router(extensions_router)
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKSPACE = REPO_ROOT / "workspace"


class BuildRequest(BaseModel):
    tool_name: str
    tool_spec: str
    ci_platform: str = "github"


class FeedbackRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    chosen: str = Field(..., min_length=1)
    rejected: str = Field(..., min_length=1)


class SelfBuildRequest(BaseModel):
    goal: str = Field(..., min_length=1)
    target_files: list[str] = Field(..., min_length=1)
    depth: Literal["agentic", "subagentic", "deep"] = "agentic"
    approved: bool = False
    model: str | None = None


UI_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>OMNI Control Plane</title>
<style>
  :root { --bg:#0d1117; --panel:#161b22; --border:#30363d; --fg:#c9d1d9; --accent:#58a6ff; --ok:#3fb950; --err:#f85149; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; background:var(--bg); color:var(--fg); }
  header { display:flex; justify-content:space-between; align-items:center; padding:12px 20px; background:var(--panel); border-bottom:1px solid var(--border); }
  .badge { padding:4px 10px; border-radius:12px; font-size:12px; background:#1f2937; border:1px solid var(--border); }
  .grid { display:grid; grid-template-columns:1.2fr 1fr; gap:16px; padding:16px 20px; max-width:1360px; margin:auto; }
  .card { background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:14px; margin-bottom:14px; }
  h3 { margin:0 0 10px 0; font-size:13px; color:var(--accent); text-transform:uppercase; letter-spacing:0.5px; }
  input, textarea, select { width:100%; background:var(--bg); color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:7px; margin-bottom:8px; font-family:inherit; font-size:12px; }
  button { padding:7px 12px; border-radius:6px; border:1px solid var(--border); cursor:pointer; font-family:inherit; font-weight:bold; font-size:12px; }
  .btn-primary { background:var(--accent); color:#0d1117; }
  .btn-ok { background:var(--ok); color:#0d1117; }
  .btn-err { background:var(--err); color:#fff; }
  .row { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:8px; }
  .step-item { padding:8px 10px; border:1px solid var(--border); border-radius:6px; margin-bottom:8px; background:var(--bg); }
  .step-item code { display:block; color:#8b949e; margin-top:4px; font-size:12px; }
  pre { background:var(--bg); border:1px solid var(--border); border-radius:6px; padding:10px; max-height:240px; overflow:auto; font-size:12px; white-space:pre-wrap; }
  ul { margin:0; padding-left:22px; list-style-position:inside; font-size:12px; line-height:1.6; }
  @media (max-width:860px) { .grid { grid-template-columns:1fr; } }
</style></head><body>
<header>
  <div><strong>OMNI</strong> <span style="color:#8b949e">v0.3 Local Autonomous Engineering</span></div>
  <div>
    <span class="badge" id="companion-pet" title="OMNI Companion State">[o_o] IDLE</span>
    <span class="badge" id="model-badge">Model: loading...</span>
    <span class="badge" id="health-badge" style="color:var(--ok)">● LOCAL READY</span>
  </div>
</header>
<div class="grid">
  <div>
    <div class="card">
      <h3>1. Task Composer</h3>
      <input id="tool-name" placeholder="Tool name (e.g. mini-va-scanner)">
      <textarea id="tool-spec" rows="3" placeholder="Describe build, dependencies, and smoke test..."></textarea>
      <div class="row">
        <select id="provider-select" style="width:130px;margin:0">
          <option value="ollama">Ollama</option>
          <option value="huggingface">Hugging Face</option>
          <option value="custom">Custom OpenAI</option>
        </select>
        <input id="model-override" list="qwen-models" placeholder="Model (qwen3.5:2b)" style="width:170px;margin:0">
        <datalist id="qwen-models"><option value="qwen3.5:2b"><option value="qwen3.5:4b"><option value="qwen3.5:9b"></datalist>
        <select id="depth-select" style="width:130px;margin:0">
          <option value="agentic">Agentic</option>
          <option value="subagentic">Subagentic</option>
          <option value="deep">Deep Checkpointed</option>
        </select>
        <select id="ci-platform" style="width:140px;margin:0">
          <option value="github">GitHub Actions</option>
          <option value="gitlab">GitLab CI</option>
        </select>
      </div>
      <div class="row" style="margin:0">
        <button class="btn-primary" onclick="generatePlan()">Generate Plan</button>
        <button onclick="previewSelfBuild()">Self-Build Preview</button>
      </div>
    </div>
    <div class="card">
      <h3>2. Step Approval &amp; Live Phasing <span id="task-timer" style="color:#8b949e;font-size:12px;margin-left:8px"></span><span id="task-status" class="badge" style="float:right">IDLE</span></h3>
      <div id="phase-bar" class="row" style="font-size:11px">
        <span id="ph-1" class="badge">1. Plan</span>
        <span id="ph-2" class="badge">2. Build &amp; Verify</span>
        <span id="ph-3" class="badge">3. CI &amp; Git</span>
        <span id="ph-4" class="badge">4. Complete</span>
      </div>
      <div id="plan-steps"><span style="color:#8b949e;font-size:12px">Submit a task above to generate an execution plan.</span></div>
      <div id="approval-actions" style="display:none;margin-top:10px;gap:8px">
        <button class="btn-ok" onclick="decidePlan(true)">Approve &amp; Execute</button>
        <button class="btn-err" onclick="decidePlan(false)">Reject</button>
      </div>
    </div>
    <div class="card">
      <h3>3. RLHF / DPO Preference Feedback <button style="float:right;padding:2px 8px;font-size:11px" onclick="exportDpo()">Export DPO Bundle</button></h3>
      <input id="fb-prompt" placeholder="Prompt / task specification">
      <div class="row" style="margin:0">
        <input id="fb-chosen" placeholder="Chosen (good Dockerfile/output)" style="flex:1">
        <input id="fb-rejected" placeholder="Rejected (bad output)" style="flex:1">
        <button class="btn-primary" onclick="submitFeedback()">Save Pair</button>
      </div>
    </div>
  </div>
  <div>
    <div class="card">
      <h3>4. Live SSE Execution &amp; Self-Build Console</h3>
      <pre id="sse-console">Waiting for approved task stream...</pre>
    </div>
    <div class="card">
      <h3>5. System Telemetry</h3>
      <pre id="desktop-telemetry" style="max-height:110px">Loading host telemetry...</pre>
    </div>
    <div class="card">
      <h3>6. Workspace &amp; Status Inspector <button style="float:right;padding:2px 8px;font-size:11px" onclick="refreshInspector()">Refresh</button></h3>
      <ul id="ws-files"></ul>
      <pre id="status-json" style="margin-top:10px;max-height:150px">{}</pre>
    </div>
  </div>
</div>
<script>
let currentTaskId = null;
let evtSource = null;
let timerHandle = null;
let startTs = 0;

function startTimer() {
  stopTimer();
  startTs = Date.now();
  timerHandle = setInterval(() => {
    document.getElementById('task-timer').textContent = `(${((Date.now() - startTs) / 1000).toFixed(1)}s)`;
  }, 200);
}
function stopTimer() { if (timerHandle) { clearInterval(timerHandle); timerHandle = null; } }
function highlightPhase(p, ok = true) {
  for (let i = 1; i <= 4; i++) {
    const el = document.getElementById(`ph-${i}`);
    if (!el) continue;
    el.style.borderColor = i === p ? (ok ? 'var(--accent)' : 'var(--err)') : (i < p ? 'var(--ok)' : 'var(--border)');
    el.style.color = i <= p ? (ok ? 'var(--ok)' : 'var(--err)') : 'var(--fg)';
  }
}
function setCompanionState(st) {
  const faces = {
    IDLE: "[o_o] IDLE",
    PLANNING: "[o_O] PLANNING",
    AWAITING_APPROVAL: "[?_?] AWAITING_APPROVAL",
    RUNNING: "[>_<] RUNNING",
    COMPLETED: "[^_^] COMPLETED",
    FAILED: "[x_x] FAILED",
    REJECTED: "[-_-] REJECTED"
  };
  document.getElementById("task-status").textContent = st;
  document.getElementById("companion-pet").textContent = faces[st] || `[o_o] ${st}`;
}
function logConsole(msg) {
  const box = document.getElementById('sse-console');
  box.textContent += '\\n' + msg;
  box.scrollTop = box.scrollHeight;
}

async function generatePlan() {
  const name = document.getElementById('tool-name').value.trim();
  const spec = document.getElementById('tool-spec').value.trim();
  const ci = document.getElementById('ci-platform').value;
  const provider = document.getElementById('provider-select').value;
  const model = document.getElementById('model-override').value.trim() || null;
  if (!name || !spec) return;
  setCompanionState('PLANNING'); highlightPhase(1, true); startTimer();
  const res = await fetch('/api/plan', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({tool_name: name, tool_spec: spec, ci_platform: ci, provider, model})
  });
  const task = await res.json();
  if (!res.ok) {
    stopTimer(); setCompanionState('FAILED');
    document.getElementById('sse-console').textContent = `[error ${res.status}] ${task.detail || JSON.stringify(task)}`;
    return;
  }
Use code with caution.
currentTaskId = task.task_id;
stopTimer(); setCompanionState(task.status);
document.getElementById('plan-steps').innerHTML = (task.steps || []).map(s =>
<div class="step-item"><strong>Step ${s.step_num}: ${s.title}</strong><code>${s.command_hint}</code></div>
).join('');
document.getElementById('approval-actions').style.display = 'flex';
document.getElementById('sse-console').textContent = [plan_ready] Task ${currentTaskId} awaiting approval.;
}
async function decidePlan(approved) {
if (!currentTaskId) return;
document.getElementById('approval-actions').style.display = 'none';
if (approved) startTimer();
const res = await fetch(/api/approve/${currentTaskId}, {
method: 'POST',
headers: {'Content-Type': 'application/json'},
body: JSON.stringify({approved})
});
const task = await res.json();
setCompanionState(task.status);
if (!approved) { stopTimer(); logConsole('[rejected] Plan rejected by operator.'); return; }
if (evtSource) evtSource.close();
evtSource = new EventSource(/api/stream/${currentTaskId});
['plan_ready', 'step', 'done'].forEach(ev => {
evtSource.addEventListener(ev, e => {
const d = JSON.parse(e.data);
logConsole([${ev}] ${d.message || e.data});
if (d.phase) highlightPhase(d.phase, d.status !== 'FAILED');
if (ev === 'done') {
stopTimer();
highlightPhase(4, d.status === 'COMPLETED');
setCompanionState(d.status || 'COMPLETED');
evtSource.close();
refreshInspector();
}
});
});
}
async function previewSelfBuild() {
const goal = document.getElementById('tool-spec').value.trim();
const target = document.getElementById('tool-name').value.trim();
const depth = document.getElementById('depth-select').value;
if (!goal || !target) return;
setCompanionState('PLANNING');
const res = await fetch('/api/self-build', {
method: 'POST',
headers: {'Content-Type': 'application/json'},
body: JSON.stringify({goal, target_files: [target], depth, approved: false})
});
const data = await res.json();
setCompanionState('AWAITING_APPROVAL');
document.getElementById('sse-console').textContent = [self-build preview (${depth})]\\n + JSON.stringify(data, null, 2);
}
async function submitFeedback() {
const prompt = document.getElementById('fb-prompt').value.trim();
const chosen = document.getElementById('fb-chosen').value.trim();
const rejected = document.getElementById('fb-rejected').value.trim();
if (!prompt || !chosen || !rejected) return;
const r = await fetch('/api/feedback', {
method: 'POST',
headers: {'Content-Type': 'application/json'},
body: JSON.stringify({prompt, chosen, rejected})
});
const d = await r.json();
logConsole([feedback] Saved explicit DPO preference pair (total: ${d.total_pairs}).);
}
async function exportDpo() {
const r = await fetch('/api/distill', {method: 'POST'});
const data = await r.json();
logConsole([distill] Exported ${data.pairs_distilled} DPO pairs -> ${data.bundle_dir});
}
async function refreshInspector() {
const [stRes, wsRes, dkRes] = await Promise.all([fetch('/api/status'), fetch('/api/workspace'), fetch('/api/desktop')]);
const st = await stRes.json();
const ws = await wsRes.json();
const dk = await dkRes.json();
const res = dk.resources || {};
const mem = res.memory_mb || {};
document.getElementById('desktop-telemetry').textContent =
OS: ${res.platform || 'unknown'} (${res.arch || ''}) | CPUs: ${res.cpu_count || 1} | RAM Avail: ${mem.available_mb || 0}/${mem.total_mb || 0} MB | Disk Free: ${res.disk_free_gb || 0} GB;
const m = st.active_model ? st.active_model.ollama_model : 'qwen3.5:2b (default)';
document.getElementById('model-badge').textContent = Model: ${m};
document.getElementById('status-json').textContent = JSON.stringify(st, null, 2);
document.getElementById('ws-files').innerHTML = (ws.files || []).length
? ws.files.map(f => <li>${f}</li>).join('')
: 'No workspace artifacts yet.';
}
refreshInspector();
"""
@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return UI_HTML


@app.get("/api/workspace")
def list_workspace(workspace_dir: str = str(DEFAULT_WORKSPACE)) -> dict:
    root = Path(workspace_dir)
    if not root.exists():
        return {"files": []}
    files = sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.name != ".gitkeep" and ".git" not in p.parts
    )
    return {"files": files}


@app.get("/api/desktop")
def get_desktop_telemetry(workspace_dir: str = str(DEFAULT_WORKSPACE)) -> dict:
    return {
        "resources": inspect_system_resources(workspace_dir),
        "ports": list_listening_ports(),
        "session": get_desktop_session(),
    }


@app.post("/api/feedback")
def submit_preference_feedback(
    req: FeedbackRequest, dpo_jsonl: str = str(DEFAULT_DPO_JSONL)
) -> dict:
    total = record_explicit_feedback(req.prompt, req.chosen, req.rejected, output_jsonl=dpo_jsonl)
    return {"saved": True, "total_pairs": total}


@app.post("/api/distill")
def trigger_distill(
    traces_db: str = str(REPO_ROOT / "memory" / "sqlite" / "traces.db"),
    dpo_jsonl: str = str(DEFAULT_DPO_JSONL),
    bundle_dir: str = str(DEFAULT_BUNDLE_DIR),
) -> dict:
    collector = TraceCollector(db_path=traces_db)
    count = distill_dpo_dataset(collector, output_jsonl=dpo_jsonl)
    manifest = prepare_remote_dpo_bundle(dataset_path=dpo_jsonl, bundle_dir=bundle_dir)
    return {
        "pairs_distilled": count,
        "bundle_dir": str(Path(bundle_dir).as_posix()),
        "manifest": manifest,
    }


@app.post("/api/self-build")
def trigger_self_build(req: SelfBuildRequest) -> dict:
    try:
        return orchestrate_task(
            goal=req.goal,
            target_files=req.target_files,
            depth=req.depth,
            approved=req.approved,
            model=req.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/status")
def get_status(
    registry_db: str = str(REPO_ROOT / "memory" / "sqlite" / "registry.db"),
    traces_db: str = str(REPO_ROOT / "memory" / "sqlite" / "traces.db"),
) -> dict:
    store = ModelRegistryStore(db_path=registry_db)
    collector = TraceCollector(db_path=traces_db)
    return {
        "active_model": store.get_active_or_baseline(),
        "recent_traces": collector.list_traces(limit=10),
    }


@app.post("/api/build")
def trigger_build(req: BuildRequest) -> dict:
    res = run_tool_pipeline(req.tool_name, req.tool_spec, ci_platform=req.ci_platform)
    return {
        "tool_name": res["tool_name"],
        "build_success": res["build_success"],
        "retries": res["retries"],
        "ci_file": res["ci_file"],
        "last_error": res.get("last_error", ""),
    }
