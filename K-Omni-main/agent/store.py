"""SQLite persistence for sessions, events and benchmark results (FR-11). Standard library only."""
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from agent.settings import config_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, task TEXT, model TEXT, workspace TEXT, status TEXT,
    result_json TEXT, created REAL, finished REAL);
CREATE TABLE IF NOT EXISTS events (
    session_id TEXT, seq INTEGER, kind TEXT, message TEXT, data_json TEXT, time REAL,
    PRIMARY KEY (session_id, seq));
CREATE TABLE IF NOT EXISTS bench_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT, task_set TEXT, seed INTEGER,
    settings_json TEXT, started REAL, finished REAL, summary_json TEXT);
CREATE TABLE IF NOT EXISTS bench_results (
    run_id INTEGER, task_id TEXT, language TEXT, category TEXT, status TEXT, metrics_json TEXT,
    PRIMARY KEY (run_id, task_id));
"""


def default_path() -> Path:
    return config_dir() / "omni.db"


class Store:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()

    def close(self) -> None:
        self._db.close()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._db.execute(sql, params)
            self._db.commit()
            return cur

    def _all(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    # ---- sessions
    def save_session(self, s: dict[str, Any], events: list[dict[str, Any]] | None = None) -> None:
        self._exec("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                   (s["id"], s["task"], s["model"], s["workspace"], s["status"],
                    json.dumps(s.get("result")), s.get("created", time.time()), s.get("finished")))
        for e in events or []:
            self._exec("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?)",
                       (s["id"], e["seq"], e["kind"], e["message"], json.dumps(e.get("data", {}), default=str),
                        e["time"]))

    def sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM sessions ORDER BY created DESC LIMIT ?", (limit,))
        for r in rows:
            r["result"] = json.loads(r.pop("result_json") or "null")
        return rows

    def events(self, session_id: str) -> list[dict[str, Any]]:
        rows = self._all("SELECT seq, kind, message, data_json, time FROM events WHERE session_id=? ORDER BY seq",
                         (session_id,))
        for r in rows:
            r["data"] = json.loads(r.pop("data_json") or "{}")
        return rows

    # ---- benchmarks
    def start_run(self, model: str, task_set: str, seed: int, settings: dict[str, Any]) -> int:
        cur = self._exec("INSERT INTO bench_runs (model, task_set, seed, settings_json, started) VALUES (?,?,?,?,?)",
                         (model, task_set, seed, json.dumps(settings), time.time()))
        return int(cur.lastrowid)

    def add_result(self, run_id: int, task_id: str, language: str, category: str, status: str,
                   metrics: dict[str, Any]) -> None:
        self._exec("INSERT OR REPLACE INTO bench_results VALUES (?,?,?,?,?,?)",
                   (run_id, task_id, language, category, status, json.dumps(metrics)))

    def finish_run(self, run_id: int, summary: dict[str, Any]) -> None:
        self._exec("UPDATE bench_runs SET finished=?, summary_json=? WHERE id=?",
                   (time.time(), json.dumps(summary), run_id))

    def runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM bench_runs ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["settings"] = json.loads(r.pop("settings_json") or "{}")
            r["summary"] = json.loads(r.pop("summary_json") or "null")
        return rows

    def results(self, run_id: int) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM bench_results WHERE run_id=? ORDER BY task_id", (run_id,))
        for r in rows:
            r["metrics"] = json.loads(r.pop("metrics_json") or "{}")
        return rows
