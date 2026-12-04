"""Workspace path jail shared by tool servers (stdlib only)."""
import os
from pathlib import Path

DEFAULT_WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"


def workspace_root() -> Path:
    """Return the resolved workspace root (OMNI_WORKSPACE overrides the default)."""
    override = os.environ.get("OMNI_WORKSPACE", "").strip()
    return (Path(override).expanduser() if override else DEFAULT_WORKSPACE).resolve()


def resolve_inside(path: str | Path, root: Path | None = None) -> Path:
    """Resolve path (absolute or relative to root); raise ValueError if it leaves root."""
    base = (root or workspace_root()).resolve()
    candidate = Path(path)
    target = (candidate if candidate.is_absolute() else base / candidate).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"Path '{path}' escapes workspace '{base}'")
    return target
