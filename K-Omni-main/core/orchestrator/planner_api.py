import asyncio
import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator
import litellm
import sqlite_utils
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from core.orchestrator.graph import run_tool_pipeline
from learning.eval.benchmark import load_gateway_model

router = APIRouter(prefix="/api", tags=["planner"])
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TASKS_DB = REPO_ROOT / "memory" / "sqlite" / "tasks.db"


class PlanRequest(BaseModel):
    tool_name: str = Field(..., min_length=1)
    tool_spec: str = Field(..., min_length=1)
    ci_platform: str = "github"
    model: str | None = None
    provider: str | None = None
    api_base: str | None = None


class PlanStep(BaseModel):
    step_num: int
    title: str
    command_hint: str


class GeneratedPlan(BaseModel):
    steps: list[PlanStep] = Field(..., min_length=3, max_length=5)


class ApproveRequest(BaseModel):
    approved: bool = True
    steps: list[PlanStep] | None = None


class TaskPlanStore:
    def __init__(self, db_path: str | Path = DEFAULT_TASKS_DB) -> None:
        resolved = Path(db_path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite_utils.Database(str(resolved))
        if "tasks" not in self.db.table_names():
            self.db["tasks"].create(
                {
                    "task_id": str,
                    "tool_name": str,
                    "tool_spec": str,
                    "ci_platform": str,
                    "model": str,
                    "status": str,
                    "steps_json": str,
                    "result_json": str,
                    "created_at": str,
                },
                pk="task_id",
            )
        elif "model" not in self.db["tasks"].columns_dict:
            self.db["tasks"].add_column("model", str)
        if "task_events" not in self.db.table_names():
            self.db["task_events"].create(
                {"id": int, "task_id": str, "event_type": str, "payload_json": str, "created_at": str},
                pk="id",
            )

    def create_task(
        self, tool_name: str, tool_spec: str, ci_platform: str, steps: list[dict[str, Any]], model: str | None = None
    ) -> dict[str, Any]:
        tid = uuid.uuid4().hex[:12]
        rec = {
            "task_id": tid,
            "tool_name": tool_name,
            "tool_spec": tool_spec,
            "ci_platform": ci_platform,
            "model": model or "",
            "status": "AWAITING_APPROVAL",
            "steps_json": json.dumps(steps),
            "result_json": "{}",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db["tasks"].insert(rec)
        self.append_event(tid, "plan_ready", {"status": "AWAITING_APPROVAL", "steps": steps, "model": model or ""})
        return self.get_task(tid) or {}

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        try:
            row = dict(self.db["tasks"].get(task_id))
            row["steps"] = json.loads(row.pop("steps_json"))
            row["result"] = json.loads(row.pop("result_json"))
            row["model"] = row.get("model") or None
            return row
        except sqlite_utils.db.NotFoundError:
            return None

    def update_task(self, task_id: str, **fields: Any) -> None:
        if "steps" in fields:
            fields["steps_json"] = json.dumps(fields.pop("steps"))
        if "result" in fields:
            fields["result_json"] = json.dumps(fields.pop("result"))
        self.db["tasks"].update(task_id, fields)

    def append_event(self, task_id: str, event_type: str, payload: dict[str, Any]) -> int:
        return self.db["task_events"].insert(
            {
                "task_id": task_id,
                "event_type": event_type,
                "payload_json": json.dumps(payload),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ).last_pk

    def list_events_after(self, task_id: str, last_id: int = 0) -> list[dict[str, Any]]:
        rows = self.db["task_events"].rows_where(
            "task_id = ? AND id > ?", [task_id, last_id], order_by="id asc"
        )
        return [{"id": r["id"], "type": r["event_type"], "data": json.loads(r["payload_json"])} for r in rows]


def _generate_steps(tool_name: str, tool_spec: str, model: str | None = None, provider: str | None = None, api_base: str | None = None) -> list[dict[str, Any]]:
    params = load_gateway_model("planner", model_override=model, provider=provider, api_base_override=api_base)
    prompt = (
        f"Create a 3 to 5 step build and verification plan for tool '{tool_name}': {tool_spec}.\n"
        'Respond ONLY with JSON: {"steps": [{"step_num": 1, "title": "...", "command_hint": "..."}]}'
    )
    resp = litellm.completion(
        model=params["model"],
        api_base=params.get("api_base"),
        api_key=params.get("api_key"),
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        extra_body={"think": False},
        max_tokens=512,
        temperature=0.1,
        timeout=60,
    )
    raw = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "", flags=re.DOTALL).strip()
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    data = json.loads(match.group(0) if match else raw)
    raw_steps = data.get("steps", [])
    normalized = [
        {
            "step_num": i + 1,
            "title": str(s.get("title") or f"Step {i + 1}"),
            "command_hint": str(s.get("command_hint") or s.get("cmd") or "echo OK"),
        }
        for i, s in enumerate(raw_steps[:5])
        if isinstance(s, dict)
    ]
    while len(normalized) < 3:
        n = len(normalized) + 1
        normalized.append({"step_num": n, "title": f"Verify {tool_name} ({n})", "command_hint": "echo OK"})
    plan = GeneratedPlan(steps=[PlanStep(**s) for s in normalized])
    return [s.model_dump() for s in plan.steps]


def _execute_task_worker(task_id: str, db_path: str) -> None:
    store = TaskPlanStore(db_path=db_path)
    task = store.get_task(task_id)
    if not task:
        return
    store.append_event(task_id, "step", {"phase": 1, "status": "RUNNING", "message": f"[Phase 1/3] Starting pipeline for {task['tool_name']}..."})
    try:
        res = run_tool_pipeline(
            task["tool_name"],
            task["tool_spec"],
            ci_platform=task["ci_platform"],
            model=task.get("model"),
            approved_steps=task.get("steps"),
            on_event=lambda ev_type, payload: store.append_event(task_id, ev_type, payload),
        )
        final_status = "COMPLETED" if res["build_success"] else "FAILED"
        summary = {
            "build_success": res["build_success"],
            "retries": res["retries"],
            "ci_file": res["ci_file"],
            "last_error": res.get("last_error", ""),
        }
        store.update_task(task_id, status=final_status, result=summary)
        store.append_event(task_id, "done", {"phase": 4, "status": final_status, **summary})
    except Exception as exc:
        err = str(exc)[-1000:]
        store.update_task(task_id, status="FAILED", result={"last_error": err})
        store.append_event(task_id, "done", {"phase": 4, "status": "FAILED", "last_error": err})


@router.post("/plan")
def create_plan(req: PlanRequest, db_path: str = str(DEFAULT_TASKS_DB)) -> dict[str, Any]:
    try:
        steps = _generate_steps(req.tool_name, req.tool_spec, model=req.model, provider=req.provider, api_base=req.api_base)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Planner failed: {exc}") from exc
    return TaskPlanStore(db_path=db_path).create_task(
        req.tool_name, req.tool_spec, req.ci_platform, steps, model=req.model
    )


@router.post("/approve/{task_id}")
def approve_plan(
    task_id: str, req: ApproveRequest | None = None, db_path: str = str(DEFAULT_TASKS_DB)
) -> dict[str, Any]:
    store = TaskPlanStore(db_path=db_path)
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] != "AWAITING_APPROVAL":
        raise HTTPException(status_code=400, detail=f"Cannot approve task in state {task['status']}")
    body = req or ApproveRequest()
    if not body.approved:
        store.update_task(task_id, status="REJECTED")
        store.append_event(task_id, "done", {"status": "REJECTED"})
        return store.get_task(task_id) or {}
    updates: dict[str, Any] = {"status": "RUNNING"}
    if body.steps:
        updates["steps"] = [s.model_dump() for s in body.steps]
    store.update_task(task_id, **updates)
    threading.Thread(target=_execute_task_worker, args=(task_id, db_path), daemon=True).start()
    return store.get_task(task_id) or {}


@router.get("/stream/{task_id}")
async def stream_task(task_id: str, db_path: str = str(DEFAULT_TASKS_DB)) -> StreamingResponse:
    store = TaskPlanStore(db_path=db_path)
    if not store.get_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")

    async def event_gen() -> AsyncGenerator[str, None]:
        last_id = 0
        for _ in range(300):
            task = store.get_task(task_id)
            for ev in store.list_events_after(task_id, last_id):
                last_id = ev["id"]
                yield f"event: {ev['type']}\ndata: {json.dumps(ev['data'])}\n\n"
            if task and task["status"] in ("COMPLETED", "FAILED", "REJECTED"):
                for ev in store.list_events_after(task_id, last_id):
                    last_id = ev["id"]
                    yield f"event: {ev['type']}\ndata: {json.dumps(ev['data'])}\n\n"
                break
            await asyncio.sleep(0.1)

    return StreamingResponse(event_gen(), media_type="text/event-stream")
