import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Callable, TypedDict
import litellm
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from evolution.registry.gate import DeploymentGate
from learning.eval.benchmark import load_gateway_model
from learning.racd.distiller import distill_dpo_dataset
from learning.traces.collector import TraceCollector
from mcp_servers.filesystem.server import write_workspace_file
from mcp_servers.git_ops.server import commit_tool_changes, write_ci_pipeline
from mcp_servers.kali_shell.server import build_and_verify_docker

REPO_ROOT = Path(__file__).resolve().parents[2]
EventCallback = Callable[[str, dict[str, Any]], None]


class PipelineState(TypedDict):
    tool_name: str
    tool_spec: str
    ci_platform: str
    workspace_dir: str
    dockerfile: str
    test_cmd: str
    build_success: bool
    last_error: str
    retries: int
    max_retries: int
    ci_file: str
    committed: bool
    dpo_pairs_distilled: int
    traces_db: str
    model: str | None
    approved_steps: list[dict[str, Any]]


def _extract_json(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in model output: {cleaned[:300]}")
    return json.loads(match.group(0))


def planner_node(state: PipelineState) -> dict[str, Any]:
    params = load_gateway_model("omni-planner", model_override=state.get("model"))
    steps = state.get("approved_steps") or []
    steps_ctx = (
        "\nFollow these approved steps:\n"
        + "\n".join(f"- Step {s.get('step_num', i+1)}: {s.get('title', '')} ({s.get('command_hint', '')})" for i, s in enumerate(steps))
        if steps
        else ""
    )
    err_hint = f"\nPrevious build failed:\n{state['last_error']}\nFix the Dockerfile." if state.get("last_error") else ""
    prompt = (
        f"Create a minimal kalilinux/kali-rolling Dockerfile and smoke test command for tool "
        f"'{state['tool_name']}': {state['tool_spec']}.{steps_ctx}{err_hint}\n"
        "Rules: Use FROM kalilinux/kali-rolling, DEBIAN_FRONTEND=noninteractive, and rm -rf /var/lib/apt/lists/* when installing packages. "
        'Escape newlines as \\n inside JSON strings. Respond ONLY with JSON: {"dockerfile": "FROM kalilinux/kali-rolling\\n...", "test_cmd": "..."}'
    )
    resp = litellm.completion(
        model=params["model"],
        api_base=params.get("api_base"),
        api_key=params.get("api_key"),
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        extra_body={"think": False},
        max_tokens=700,
        temperature=0.1,
    )
    payload = _extract_json(resp.choices[0].message.content or "{}")
    dockerfile = payload["dockerfile"]
    write_workspace_file(f"{state['tool_name']}/Dockerfile", dockerfile, state["workspace_dir"])
    return {"dockerfile": dockerfile, "test_cmd": payload.get("test_cmd", "echo OK")}


def builder_verifier_node(state: PipelineState) -> dict[str, Any]:
    tool_dir = str(Path(state["workspace_dir"]) / state["tool_name"])
    tag = f"omni-{state['tool_name'].lower()}:latest"
    collector = TraceCollector(db_path=state.get("traces_db") or str(REPO_ROOT / "memory" / "sqlite" / "traces.db"))
    try:
        res = build_and_verify_docker(tool_dir, tag, state["test_cmd"], prune_dangling=True)
        collector.record_trace(state["tool_name"], state["tool_spec"], state["dockerfile"], success=True)
        return {"build_success": bool(res.get("success")), "last_error": ""}
    except Exception as exc:
        err_msg = str(exc)[-1500:]
        collector.record_trace(state["tool_name"], state["tool_spec"], state["dockerfile"], success=False, error_log=err_msg)
        return {"build_success": False, "last_error": err_msg, "retries": state["retries"] + 1}


def ci_publisher_node(state: PipelineState) -> dict[str, Any]:
    tool_dir = str(Path(state["workspace_dir"]) / state["tool_name"])
    tag = f"omni-{state['tool_name'].lower()}:latest"
    ci_res = write_ci_pipeline(tool_dir, state["ci_platform"], tag, state["test_cmd"])
    git_res = commit_tool_changes(tool_dir, f"feat/{state['tool_name'].lower()}", f"ci: add {state['tool_name']}")
    return {"ci_file": ci_res["ci_file"], "committed": bool(git_res["committed"])}


def _route_after_verify(state: PipelineState) -> str:
    if state["build_success"]:
        return "ci_publisher"
    return "planner" if state["retries"] < state["max_retries"] else END


def build_pipeline_graph(checkpoint_db: str | Path = REPO_ROOT / "memory" / "sqlite" / "checkpoints.db"):
    ckpt = Path(checkpoint_db)
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(ckpt), check_same_thread=False)
    graph = StateGraph(PipelineState)
    graph.add_node("planner", planner_node)
    graph.add_node("builder_verifier", builder_verifier_node)
    graph.add_node("ci_publisher", ci_publisher_node)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "builder_verifier")
    graph.add_conditional_edges("builder_verifier", _route_after_verify)
    graph.add_edge("ci_publisher", END)
    return graph.compile(checkpointer=SqliteSaver(conn))


def run_tool_pipeline(
    tool_name: str,
    tool_spec: str,
    ci_platform: str = "github",
    workspace_dir: str = str(REPO_ROOT / "workspace"),
    max_retries: int = 5,
    checkpoint_db: str = str(REPO_ROOT / "memory" / "sqlite" / "checkpoints.db"),
    gate: DeploymentGate | None = None,
    canary_version: str | None = None,
    traces_db: str = str(REPO_ROOT / "memory" / "sqlite" / "traces.db"),
    dpo_output: str = str(REPO_ROOT / "learning" / "racd" / "dpo_pairs.jsonl"),
    model: str | None = None,
    approved_steps: list[dict[str, Any]] | None = None,
    on_event: EventCallback | None = None,
) -> PipelineState:
    app = build_pipeline_graph(checkpoint_db=checkpoint_db)
    state: PipelineState = {
        "tool_name": tool_name, "tool_spec": tool_spec, "ci_platform": ci_platform,
        "workspace_dir": workspace_dir, "dockerfile": "", "test_cmd": "",
        "build_success": False, "last_error": "", "retries": 0, "max_retries": max_retries,
        "ci_file": "", "committed": False, "dpo_pairs_distilled": 0,
        "traces_db": traces_db, "model": model, "approved_steps": approved_steps or [],
    }
    config = {"configurable": {"thread_id": f"build-{tool_name}"}}
    final: PipelineState = dict(state)  # type: ignore[assignment]
    for update in app.stream(state, config=config, stream_mode="updates"):
        for node_name, node_out in update.items():
            final.update(node_out)  # type: ignore[typeddict-item]
            if on_event:
                if node_name == "planner":
                    on_event("step", {"phase": 1, "node": "planner", "status": "RUNNING", "message": f"[planner] Generated Dockerfile (test: {final['test_cmd']})"})
                elif node_name == "builder_verifier":
                    ok = final["build_success"]
                    msg = "[builder_verifier] Container build & smoke test passed" if ok else f"[builder_verifier] Retry {final['retries']}/{max_retries}: {final['last_error'][:240]}"
                    on_event("step", {"phase": 2, "node": "builder_verifier", "status": "RUNNING", "retries": final["retries"], "message": msg})
                elif node_name == "ci_publisher":
                    on_event("step", {"phase": 3, "node": "ci_publisher", "status": "RUNNING", "message": f"[ci_publisher] Committed CI workflow: {final['ci_file']}"})
    if final["build_success"] and final["retries"] > 0:
        final["dpo_pairs_distilled"] = distill_dpo_dataset(
            TraceCollector(db_path=traces_db), output_jsonl=dpo_output
        )
    if gate and canary_version:
        gate.record_canary_outcome(canary_version, success=final["build_success"])
    return final
