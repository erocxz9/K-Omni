from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import sqlite_utils


class TraceCollector:
    def __init__(self, db_path: str | Path = "memory/sqlite/traces.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite_utils.Database(str(db_path))
        if "build_traces" not in self.db.table_names():
            self.db["build_traces"].create(
                {
                    "id": int,
                    "tool_name": str,
                    "prompt": str,
                    "dockerfile": str,
                    "error_log": str,
                    "success": int,
                    "created_at": str,
                },
                pk="id",
            )

    def record_trace(
        self, tool_name: str, prompt: str, dockerfile: str, success: bool, error_log: str = ""
    ) -> dict[str, Any]:
        row = {
            "tool_name": tool_name,
            "prompt": prompt,
            "dockerfile": dockerfile,
            "error_log": error_log[-1500:],
            "success": int(success),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        row["id"] = self.db["build_traces"].insert(row).last_pk
        return row

    def list_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db["build_traces"].rows_where(order_by="id desc", limit=limit)]
