"""Restricted command and container-verification tools.

Commands: no shell, workspace-jailed cwd, same deny rules as the agent (agent.commands).
Docker: disabled unless OMNI_ENABLE_DOCKER=1, because it talks to the host Docker daemon;
the build context must be inside the workspace.
"""
import os
import subprocess
from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agent.commands import denial_reason, parse_command
from core.workspace.jail import resolve_inside, workspace_root

mcp = MCPServer("omni-kali-shell")
MAX_MEMORY_BYTES = 2684354560


class ShellCommandRequest(BaseModel):
    cmd: str = Field(..., min_length=1)
    cwd: str = "."
    timeout: int = Field(default=300, ge=1, le=600)


def docker_enabled() -> bool:
    return os.environ.get("OMNI_ENABLE_DOCKER", "").strip() == "1"


@mcp.tool()
def run_kali_command(cmd: str, cwd: str = ".", timeout: int = 300) -> dict[str, Any]:
    req = ShellCommandRequest(cmd=cmd, cwd=cwd, timeout=timeout)
    run_dir = resolve_inside(req.cwd, workspace_root())
    run_dir.mkdir(parents=True, exist_ok=True)
    argv, error = parse_command(req.cmd)
    if error or argv is None:
        return {"exit_code": -1, "stdout": "", "stderr": f"rejected: {error}"}
    reason = denial_reason(argv)
    if reason:
        return {"exit_code": -1, "stdout": "", "stderr": f"rejected: {reason}"}
    try:
        proc = subprocess.run(argv, shell=False, cwd=str(run_dir), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=req.timeout)
    except FileNotFoundError:
        return {"exit_code": -1, "stdout": "", "stderr": f"command not found: {argv[0]}"}
    except subprocess.TimeoutExpired:
        return {"exit_code": -1, "stdout": "", "stderr": f"timed out after {req.timeout}s"}
    return {"exit_code": proc.returncode, "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}


@mcp.tool()
def build_and_verify_docker(context_dir: str, tag: str, test_cmd: str = "echo OK",
                            prune_dangling: bool = True) -> dict[str, Any]:
    if not docker_enabled():
        raise PermissionError("Docker verification is disabled; set OMNI_ENABLE_DOCKER=1 to allow it")
    import docker  # imported lazily so the server works without Docker installed

    context = resolve_inside(context_dir, workspace_root())
    client = docker.from_env()
    try:
        image, build_logs = client.images.build(path=str(context), tag=tag, rm=True,
                                                container_limits={"memory": MAX_MEMORY_BYTES})
        logs_text = "".join(chunk.get("stream", "") for chunk in build_logs)[-3000:]
        output = client.containers.run(image.id, command=["/bin/sh", "-c", test_cmd], remove=True,
                                       mem_limit="2560m", network_disabled=True)
        return {"success": True, "image_id": image.id, "build_logs": logs_text,
                "test_output": output.decode("utf-8", errors="replace")[-2000:]}
    finally:
        if prune_dangling:
            client.images.prune(filters={"dangling": True})
