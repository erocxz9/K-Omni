import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import sqlite_utils
import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["workspace-extensions"])
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SKILLS_DIR = REPO_ROOT / "skills"
DEFAULT_EXT_DB = REPO_ROOT / "memory" / "sqlite" / "extensions.db"
DEFAULT_GATEWAY_CFG = REPO_ROOT / "core" / "gateway" / "litellm_config.yaml"

BUILTIN_PLUGINS: list[dict[str, Any]] = [
    {"id": "mcp-filesystem", "name": "MCP Filesystem Jail", "kind": "mcp_server", "endpoint": "mcp_servers/filesystem/server.py", "enabled": True, "description": "Sandboxed workspace file read/write/list operations"},
    {"id": "mcp-kali-shell", "name": "MCP Shell & Docker Verifier", "kind": "mcp_server", "endpoint": "mcp_servers/kali_shell/server.py", "enabled": True, "description": "Argument-list command execution & 2.5GB-capped container verification"},
    {"id": "mcp-git-ops", "name": "MCP Git & CI Publisher", "kind": "mcp_server", "endpoint": "mcp_servers/git_ops/server.py", "enabled": True, "description": "Automated branch creation, GitHub/GitLab CI generation, and commits"},
    {"id": "mcp-desktop-ops", "name": "MCP Desktop & System Bridge", "kind": "mcp_server", "endpoint": "mcp_servers/desktop_ops/server.py", "enabled": True, "description": "Cross-platform CPU/RAM/port telemetry & approval-gated desktop actions"},
    {"id": "conn-ollama", "name": "Local Ollama Runtime", "kind": "connector", "endpoint": "http://127.0.0.1:11434", "enabled": True, "description": "Zero-cost local open-weights inference engine"},
    {"id": "conn-huggingface", "name": "Hugging Face Open Models", "kind": "connector", "endpoint": "https://huggingface.co", "enabled": True, "description": "Optional open-weights model routing via HF_TOKEN env var"},
]


class SkillCreateRequest(BaseModel):
    slug: str = Field(..., min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class ConnectorCreateRequest(BaseModel):
    id: str = Field(..., min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(..., min_length=1)
    kind: str = "connector"
    endpoint: str = Field(..., min_length=1)
    description: str = ""
    enabled: bool = True


class ModelSelectRequest(BaseModel):
    provider: str = "ollama"
    model_id: str = Field(..., min_length=1)
    api_base: str = "http://127.0.0.1:11434"
    api_key_env: str = ""


class ExtensionStore:
    def __init__(self, db_path: str | Path = DEFAULT_EXT_DB) -> None:
        resolved = Path(db_path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite_utils.Database(str(resolved))
        if "connectors" not in self.db.table_names():
            self.db["connectors"].create(
                {"id": str, "name": str, "kind": str, "endpoint": str, "description": str, "enabled": int, "updated_at": str},
                pk="id",
            )
            for item in BUILTIN_PLUGINS:
                self.upsert_connector(item)

    def list_connectors(self) -> list[dict[str, Any]]:
        rows = list(self.db["connectors"].rows_where(order_by="kind asc, name asc"))
        for r in rows:
            r["enabled"] = bool(r["enabled"])
        return rows

    def upsert_connector(self, data: dict[str, Any]) -> dict[str, Any]:
        rec = {
            "id": data["id"],
            "name": data["name"],
            "kind": data.get("kind", "connector"),
            "endpoint": data["endpoint"],
            "description": data.get("description", ""),
            "enabled": int(bool(data.get("enabled", True))),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db["connectors"].upsert(rec, pk="id")
        rec["enabled"] = bool(rec["enabled"])
        return rec


def list_skills(skills_dir: str | Path = DEFAULT_SKILLS_DIR) -> list[dict[str, str]]:
    root = Path(skills_dir)
    if not root.exists():
        return []
    items: list[dict[str, str]] = []
    for path in sorted(root.glob("*.md")):
        raw = path.read_text(encoding="utf-8").strip()
        first_line = raw.splitlines()[0].lstrip("# ").strip() if raw else path.stem
        items.append({"slug": path.stem, "title": first_line, "content": raw})
    return items


@router.get("/skills")
def get_skills(skills_dir: str = str(DEFAULT_SKILLS_DIR)) -> dict[str, Any]:
    return {"skills": list_skills(skills_dir)}


@router.post("/skills")
def save_skill(req: SkillCreateRequest, skills_dir: str = str(DEFAULT_SKILLS_DIR)) -> dict[str, Any]:
    root = Path(skills_dir)
    root.mkdir(parents=True, exist_ok=True)
    target = (root / f"{req.slug}.md").resolve()
    if root.resolve() not in target.parents:
        raise HTTPException(status_code=400, detail="Invalid skill path")
    body = req.content.strip()
    if not body.startswith("#"):
        body = f"# Skill: {req.title}\n{body}"
    target.write_text(body + "\n", encoding="utf-8")
    return {"saved": True, "slug": req.slug, "title": req.title, "content": body}


@router.get("/connectors")
def get_connectors(db_path: str = str(DEFAULT_EXT_DB)) -> dict[str, Any]:
    return {"connectors": ExtensionStore(db_path).list_connectors()}


@router.post("/connectors")
def add_or_toggle_connector(req: ConnectorCreateRequest, db_path: str = str(DEFAULT_EXT_DB)) -> dict[str, Any]:
    rec = ExtensionStore(db_path).upsert_connector(req.model_dump())
    return {"connector": rec}


@router.get("/models")
def list_available_models(gateway_cfg: str = str(DEFAULT_GATEWAY_CFG)) -> dict[str, Any]:
    cfg_path = Path(gateway_cfg)
    active = "ollama_chat/qwen3.5:2b"
    api_base = "http://127.0.0.1:11434"
    if cfg_path.exists():
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        entries = cfg.get("model_list", [])
        if entries:
            active = entries[0].get("litellm_params", {}).get("model", active)
            api_base = entries[0].get("litellm_params", {}).get("api_base", api_base)
    catalog = [
        {"provider": "ollama", "model_id": "qwen3.5:2b", "label": "Qwen 3.5 2B (Fast Low-RAM Local)", "api_base": "http://127.0.0.1:11434"},
        {"provider": "ollama", "model_id": "qwen3.5:4b", "label": "Qwen 3.5 4B (Balanced Local)", "api_base": "http://127.0.0.1:11434"},
        {"provider": "ollama", "model_id": "qwen3.5:9b", "label": "Qwen 3.5 9B (High-Reasoning Local)", "api_base": "http://127.0.0.1:11434"},
        {"provider": "huggingface", "model_id": "huggingface/Qwen/Qwen2.5-Coder-7B-Instruct", "label": "HF Open Weights (via HF_TOKEN)", "api_base": "https://huggingface.co"},
    ]
    return {"active_model": active, "api_base": api_base, "catalog": catalog}


@router.post("/models/select")
def select_active_model(req: ModelSelectRequest, gateway_cfg: str = str(DEFAULT_GATEWAY_CFG)) -> dict[str, Any]:
    cfg_path = Path(gateway_cfg)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    full_model = req.model_id if "/" in req.model_id else f"ollama_chat/{req.model_id}"
    if req.api_key_env and req.api_key_env.strip():
        os.environ.setdefault(req.api_key_env.strip(), os.environ.get(req.api_key_env.strip(), ""))
    roles = ["omni-planner", "omni-coder", "omni-executor"]
    cfg = {
        "model_list": [
            {
                "model_name": role,
                "litellm_params": {"model": full_model, "api_base": req.api_base.strip()},
            }
            for role in roles
        ]
    }
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return {"updated": True, "active_model": full_model, "api_base": req.api_base.strip()}
