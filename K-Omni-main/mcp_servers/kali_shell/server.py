import os
import shlex
import subprocess
from pathlib import Path
from typing import Any
import docker
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

mcp = MCPServer("omni-kali-shell")
DEFAULT_WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"
MAX_MEMORY_BYTES = 2684354560


class ShellCommandRequest(BaseModel):
    cmd: str = Field(..., min_length=1)
    cwd: str = str(DEFAULT_WORKSPACE)
    timeout: int = Field(default=300, ge=1, le=600)


@mcp.tool()
def run_kali_command(
    cmd: str, cwd: str = str(DEFAULT_WORKSPACE), timeout: int = 300
) -> dict[str, Any]:
    req = ShellCommandRequest(cmd=cmd, cwd=cwd, timeout=timeout)
    Path(req.cwd).mkdir(parents=True, exist_ok=True)
    args = shlex.split(req.cmd, posix=(os.name != "nt"))
    proc = subprocess.run(
        args,
        shell=False,
        cwd=req.cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=req.timeout,
    )
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-4000:],
    }


@mcp.tool()
def build_and_verify_docker(
    context_dir: str,
    tag: str,
    test_cmd: str = "echo OK",
    prune_dangling: bool = True,
) -> dict[str, Any]:
    client = docker.from_env()
    try:
        image, build_logs = client.images.build(
            path=context_dir,
            tag=tag,
            rm=True,
            container_limits={"memory": MAX_MEMORY_BYTES},
        )
        logs_text = "".join(chunk.get("stream", "") for chunk in build_logs)[-3000:]
        output = client.containers.run(
            image.id,
            command=["/bin/sh", "-c", test_cmd],
            remove=True,
            mem_limit="2560m",
        )
        return {
            "success": True,
            "image_id": image.id,
            "build_logs": logs_text,
            "test_output": output.decode("utf-8", errors="replace")[-2000:],
        }
    finally:
        if prune_dangling:
            client.images.prune(filters={"dangling": True})
