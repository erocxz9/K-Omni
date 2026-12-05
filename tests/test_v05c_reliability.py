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


# ------------------------------------------------------------------ Task 2: audit hash chain (P-2)
def _audit_store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "a.db")
    for i in range(4):
        s.audit("s1", "tool_call", "edit_file", "requested", {"path": f"f{i}.py"})
    return s


def _raw_edit(s: Store, sql: str) -> None:
    s._db.execute("DROP TRIGGER audit_no_update")
    s._db.execute("DROP TRIGGER audit_no_delete")
    s._db.execute(sql)
    s._db.commit()


def test_clean_audit_chain_verifies(tmp_path: Path) -> None:
    v = _audit_store(tmp_path).verify_audit()
    assert v["ok"] is True and v["rows"] == 4 and v["first_bad_id"] is None and len(v["head"]) == 64


def test_edited_audit_row_is_detected(tmp_path: Path) -> None:
    s = _audit_store(tmp_path)
    _raw_edit(s, "UPDATE audit SET decision='allow' WHERE id=2")
    v = s.verify_audit()
    assert v["ok"] is False and v["first_bad_id"] == 2


def test_deleted_audit_row_is_detected(tmp_path: Path) -> None:
    s = _audit_store(tmp_path)
    _raw_edit(s, "DELETE FROM audit WHERE id=3")
    v = s.verify_audit()
    assert v["ok"] is False and v["first_bad_id"] == 4


def test_v2_audit_rows_migrate_as_legacy_with_valid_chain(tmp_path: Path) -> None:
    path = tmp_path / "v2.db"
    old = Store(path)
    old._db.execute("PRAGMA user_version = 2")
    old._db.execute("DROP TRIGGER IF EXISTS audit_no_update")
    old._db.execute("DROP TRIGGER IF EXISTS audit_no_delete")
    old._db.commit()
    old.close()
    # rebuild a genuine v2 audit table (no hash columns) with rows
    db = sqlite3.connect(path)
    db.execute("DROP TABLE audit")
    db.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, time REAL, session_id TEXT, kind TEXT, "
               "tool TEXT, decision TEXT, detail_json TEXT)")
    db.executemany("INSERT INTO audit (time, session_id, kind, tool, decision, detail_json) VALUES (?,?,?,?,?,?)",
                   [(1.0, "s", "tool_call", "read_file", "requested", "{}"), (2.0, "s", "denied", "run_command", "deny", "{}")])
    db.execute("PRAGMA user_version = 2")
    db.commit()
    db.close()
    s = Store(path)
    assert s.schema_version() >= 3
    legacy = [r["legacy"] for r in s._all("SELECT legacy FROM audit ORDER BY id")]
    assert legacy == [1, 1]
    s.audit("s", "tool_call", "edit_file", "requested", {})
    assert s.verify_audit()["ok"] is True
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        s._exec("UPDATE audit SET decision='x'")


def test_audit_verify_endpoint(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agent import api
    from agent.service import SessionManager
    monkeypatch.setattr(api, "manager", SessionManager(store=_audit_store(tmp_path)))
    app = FastAPI()
    app.include_router(api.router)
    r = TestClient(app, base_url="http://127.0.0.1").get("/api/agent/audit/verify").json()
    assert r["ok"] is True and r["rows"] == 4
