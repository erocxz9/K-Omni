"""Workspace-jailed file tools. The jail root comes from OMNI_WORKSPACE, never from the caller."""
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from core.workspace.jail import resolve_inside, workspace_root

mcp = MCPServer("omni-filesystem")


class FileWriteRequest(BaseModel):
    rel_path: str = Field(..., min_length=1)
    content: str


def resolve_workspace_path(rel_path: str, base_dir: Path | None = None) -> Path:
    """Resolve rel_path inside base_dir (internal callers/tests) or the configured workspace."""
    return resolve_inside(rel_path, (base_dir or workspace_root()).resolve())


def write_workspace_file(rel_path: str, content: str, base_dir: str | None = None) -> str:
    req = FileWriteRequest(rel_path=rel_path, content=content)
    target = resolve_workspace_path(req.rel_path, Path(base_dir) if base_dir else None)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(req.content, encoding="utf-8")
    return str(target)


def read_workspace_file(rel_path: str, base_dir: str | None = None) -> str:
    target = resolve_workspace_path(rel_path, Path(base_dir) if base_dir else None)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {rel_path}")
    return target.read_text(encoding="utf-8")


def list_workspace_files(sub_dir: str = ".", base_dir: str | None = None) -> list[str]:
    root = (Path(base_dir) if base_dir else workspace_root()).resolve()
    target = resolve_workspace_path(sub_dir, root)
    if not target.exists():
        return []
    return sorted(p.relative_to(root).as_posix() for p in target.rglob("*") if p.is_file())


# MCP-exposed tools: no base_dir parameter, so a model cannot choose its own jail.
@mcp.tool(name="write_workspace_file")
def mcp_write_workspace_file(rel_path: str, content: str) -> str:
    return write_workspace_file(rel_path, content)


@mcp.tool(name="read_workspace_file")
def mcp_read_workspace_file(rel_path: str) -> str:
    return read_workspace_file(rel_path)


@mcp.tool(name="list_workspace_files")
def mcp_list_workspace_files(sub_dir: str = ".") -> list[str]:
    return list_workspace_files(sub_dir)
