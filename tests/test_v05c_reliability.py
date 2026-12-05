"""v0.5c execution reliability: migration recovery (P-5), audit hash chain (P-2), approval binding (P-1),
operation journal (P-3), cancelling a model call in flight (P-4)."""
import sqlite3
from pathlib import Path

import pytest

from agent import store as store_mod
from agent.store import MigrationError, Store, find_backups, restore_backup

V2_ROWS = ("INSERT INTO sessions (id, task, model, workspace, status, result_json, created, finished) "
           "VALUES ('k1','keep me','m','w','done','{}',1.0,2.0)")


def make_db(path: Path) -> Path:
    s = Store(path)
    s._exec(V2_ROWS)
    s.audit("k1", "tool_call", "read_file", "requested", {"path": "a.py"})
    s.close()
    return path


def rows(path: Path) -> list:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT id, task, status FROM sessions ORDER BY id").fetchall()
    finally:
        db.close()


# ------------------------------------------------------------------ Task 1: migration recovery (P-5)
def test_callable_migration_runs_in_order(tmp_path: Path, monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, lambda db: seen.append(
        db.execute("PRAGMA user_version").fetchone()[0]))])
    s = Store(tmp_path / "o.db")
    assert seen == [store_mod.LATEST] and s.schema_version() == store_mod.LATEST + 1


def test_failed_migration_can_be_restored_from_backup(tmp_path: Path, monkeypatch) -> None:
    path = make_db(tmp_path / "o.db")
    before = rows(path)
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, "CREATE TABLE sessions (x);")])
    with pytest.raises(MigrationError):
        Store(path)
    backups = find_backups(path)
    assert backups, "a backup is written before migrating"
    restore_backup(path, backups[0])
    assert rows(path) == before
    assert list(tmp_path.glob("o.db.before-restore-*")), "the replaced file is kept"


def test_restore_rejects_corrupt_backup(tmp_path: Path) -> None:
    path = make_db(tmp_path / "o.db")
    bad = tmp_path / "o.db.bak-v1-1"
    bad.write_bytes(b"not a database")
    with pytest.raises(ValueError, match="not a valid"):
        restore_backup(path, bad)
    assert rows(path)[0][0] == "k1"


def test_api_reports_history_error_and_restores(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    path = make_db(store_mod.default_path())
    good = rows(path)
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS + [(store_mod.LATEST + 1, "CREATE TABLE sessions (x);")])
    monkeypatch.setattr(api, "manager", SessionManager(store=Store))
    app = FastAPI()
    app.include_router(api.router)
    c = TestClient(app, base_url="http://127.0.0.1")
    h = c.get("/api/agent/health").json()["history"]
    assert h["ok"] is False and "migration" in h["error"] and h["backup"]
    monkeypatch.setattr(store_mod, "MIGRATIONS", store_mod.MIGRATIONS[:-1])   # the fixed app version
    r = c.post("/api/agent/recovery/restore-backup")
    assert r.status_code == 200 and c.get("/api/agent/health").json()["history"]["ok"] is True
    assert rows(path) == good


def test_restore_endpoint_refuses_without_error(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(api, "manager", SessionManager(store=Store))
    app = FastAPI()
    app.include_router(api.router)
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.post("/api/agent/recovery/restore-backup").status_code == 409
