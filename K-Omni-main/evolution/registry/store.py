from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import sqlite_utils


class ModelRegistryStore:
    def __init__(self, db_path: str | Path = "memory/sqlite/registry.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite_utils.Database(str(db_path))
        if "models" not in self.db.table_names():
            self.db["models"].create(
                {
                    "version": str,
                    "ollama_model": str,
                    "status": str,
                    "tier1_schema": float,
                    "tier2_pass1": float,
                    "tier3_safety": float,
                    "created_at": str,
                },
                pk="version",
            )
        if "canary_events" not in self.db.table_names():
            self.db["canary_events"].create(
                {"id": int, "version": str, "success": int, "created_at": str},
                pk="id",
            )

    def upsert_model(
        self, version: str, ollama_model: str, status: str,
        tier1_schema: float, tier2_pass1: float, tier3_safety: float,
    ) -> dict[str, Any]:
        rec = {
            "version": version,
            "ollama_model": ollama_model,
            "status": status,
            "tier1_schema": float(tier1_schema),
            "tier2_pass1": float(tier2_pass1),
            "tier3_safety": float(tier3_safety),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.db["models"].upsert(rec, pk="version")
        return rec

    def get_model(self, version: str) -> dict[str, Any] | None:
        try:
            return dict(self.db["models"].get(version))
        except sqlite_utils.db.NotFoundError:
            return None

    def get_active_or_baseline(self) -> dict[str, Any] | None:
        for st in ("ACTIVE", "BASELINE"):
            rows = list(self.db["models"].rows_where("status = ?", [st], order_by="created_at desc", limit=1))
            if rows:
                return dict(rows[0])
        return None

    def set_status(self, version: str, status: str) -> None:
        self.db["models"].update(version, {"status": status})

    def record_canary_event(self, version: str, success: bool) -> list[bool]:
        self.db["canary_events"].insert(
            {"version": version, "success": int(success), "created_at": datetime.now(timezone.utc).isoformat()}
        )
        rows = list(self.db["canary_events"].rows_where("version = ?", [version], order_by="id desc", limit=25))
        return [bool(r["success"]) for r in rows]
