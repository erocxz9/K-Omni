from pathlib import Path
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

mcp = MCPServer("omni-filesystem")
DEFAULT_WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"


class FileWriteRequest(BaseModel):
    rel_path: str = Field(..., min_length=1)
    content: str


def resolve_workspace_path(rel_path: str, base_dir: Path = DEFAULT_WORKSPACE) -> Path:
    base_resolved = base_dir.resolve()
    target = (base_resolved / rel_path).resolve()
    if target != base_resolved and base_resolved not in target.parents:
        raise ValueError(f"Path '{rel_path}' escapes workspace '{base_resolved}'")
    return target


@mcp.tool()
def write_workspace_file(rel_path: str, content: str, base_dir: str | None = None) -> str:
    req = FileWriteRequest(rel_path=rel_path, content=content)
    root = Path(base_dir) if base_dir else DEFAULT_WORKSPACE
    target = resolve_workspace_path(req.rel_path, root)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(req.content, encoding="utf-8")
    return str(target)


@mcp.tool()
def read_workspace_file(rel_path: str, base_dir: str | None = None) -> str:
    root = Path(base_dir) if base_dir else DEFAULT_WORKSPACE
    target = resolve_workspace_path(rel_path, root)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {rel_path}")
    return target.read_text(encoding="utf-8")


@mcp.tool()
def list_workspace_files(sub_dir: str = ".", base_dir: str | None = None) -> list[str]:
    root = Path(base_dir) if base_dir else DEFAULT_WORKSPACE
    target = resolve_workspace_path(sub_dir, root)
    if not target.exists():
        return []
    return sorted(
        str(p.relative_to(root.resolve())) for p in target.rglob("*") if p.is_file()
    )
