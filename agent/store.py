"""SQLite persistence for sessions, events, task lifecycle, audit log and benchmark results. Standard library only.

Schema versions are tracked with PRAGMA user_version and applied by ordered migrations (OMNI-DATA-001). Before an
existing database is migrated, a copy is written next to it; a failed migration is rolled back (SQLite DDL is
transactional) and the error is raised, so the old data is never half-converted.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from agent.settings import config_dir, private_config_dir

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


MIGRATIONS: list[tuple[int, str]] = [
    (1, SCHEMA),
    (2, """
ALTER TABLE sessions ADD COLUMN updated REAL;
CREATE TABLE IF NOT EXISTS task_transitions (
    session_id TEXT, seq INTEGER, state TEXT, reason TEXT, time REAL, PRIMARY KEY (session_id, seq));
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time REAL, session_id TEXT, kind TEXT, tool TEXT, decision TEXT,
    detail_json TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""),
    (3, lambda db: _migrate_audit_chain(db)),
    (4, lambda db: _migrate_conversations(db)),
    (5, lambda db: _migrate_task_archive(db)),
    (6, lambda db: _migrate_task_title(db)),
]
LATEST = MIGRATIONS[-1][0]

GENESIS = "0" * 64
AUDIT_TRIGGERS = (
    "CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit "
    "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END",
    "CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit "
    "BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END",
)


def audit_hash(prev: str, time_: float, session_id: str, kind: str, tool: str, decision: str, detail_json: str) -> str:
    """Hash-chain link for one audit row (P-2): SHA-256 over the previous hash and the row's content."""
    body = json.dumps([repr(float(time_)), session_id, kind, tool, decision, detail_json], ensure_ascii=False)
    return hashlib.sha256((prev + "\n" + body).encode("utf-8")).hexdigest()


# Audit details: text up to TEXT_LIMIT characters is kept whole (every normal command and path). Longer text keeps its
# start, its length and its SHA-256, so an entry still proves exactly what was requested; the full text is in the task's
# own events. An entry never exceeds DETAIL_LIMIT characters.
TEXT_LIMIT, DETAIL_LIMIT, KEEP = 2000, 16_000, 500


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "backslashreplace")).hexdigest()


def _like(query: str) -> str:
    """For LIKE ... ESCAPE '\\': texts that contain exactly these characters."""
    return "%" + re.sub(r"([\\%_])", r"\\\1", query) + "%"


def _shorten(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _shorten(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_shorten(v) for v in value]
    if isinstance(value, str):
        if len(value) > TEXT_LIMIT:
            value = f"{value[:KEEP]}… [shortened: {len(value)} characters in all, SHA-256 {_digest(value)}]"
        return value.encode("utf-8", "backslashreplace").decode("utf-8")
    return value


def audit_detail(detail: dict | None) -> str:
    """The detail as valid JSON of limited size. Never fails: an entry that cannot be stored as it is says so."""
    try:
        text = json.dumps(_shorten(detail or {}), default=str, allow_nan=False)
    except (TypeError, ValueError, RecursionError):   # not plain data, or it contains itself
        text = None
    if text is None or len(text) > DETAIL_LIMIT:
        whole = text if text is not None else repr(detail)
        start = whole[:TEXT_LIMIT].encode("utf-8", "backslashreplace").decode("utf-8")
        text = json.dumps({"incomplete": True, "characters": len(whole), "sha256": _digest(whole), "text": start})
    return text


def read_detail(text: str | None) -> dict[str, Any]:
    """Older versions cut details at 2,000 characters, which left broken JSON: such entries are shown as text."""
    try:
        detail = json.loads(text or "{}")
        json.dumps(detail, ensure_ascii=False, allow_nan=False).encode("utf-8")   # what the API will have to do
        return detail
    except (ValueError, RecursionError):
        return {"incomplete": True, "text": text}


def _migrate_conversations(db: sqlite3.Connection) -> None:
    """v4: chat conversations and their messages; tasks can link to the chat they came from (OMNI-CHAT-003/004)."""
    db.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT, created REAL, updated REAL, "
               "archived INTEGER DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS messages (conversation_id TEXT, seq INTEGER, role TEXT, content TEXT, "
               "model TEXT, time REAL, PRIMARY KEY (conversation_id, seq))")
    columns = {r[1] for r in db.execute("PRAGMA table_info(sessions)").fetchall()}
    if "conversation_id" not in columns:  # safe to run again
        db.execute("ALTER TABLE sessions ADD COLUMN conversation_id TEXT")


def _migrate_task_archive(db: sqlite3.Connection) -> None:
    """v5: tasks can be archived (hidden from the list) like chats."""
    columns = {r[1] for r in db.execute("PRAGMA table_info(sessions)").fetchall()}
    if "archived" not in columns:
        db.execute("ALTER TABLE sessions ADD COLUMN archived INTEGER DEFAULT 0")


def _migrate_task_title(db: sqlite3.Connection) -> None:
    """v6: tasks can be renamed like chats. The title is a label only; the request (`task`) is kept."""
    columns = {r[1] for r in db.execute("PRAGMA table_info(sessions)").fetchall()}
    if "title" not in columns:
        db.execute("ALTER TABLE sessions ADD COLUMN title TEXT")


def _migrate_audit_chain(db: sqlite3.Connection) -> None:
    """v3: add hash-chain columns; chain existing rows in id order and mark them legacy (recorded before the chain
    existed, so their content is vouched for only from this point on)."""
    db.execute("ALTER TABLE audit ADD COLUMN prev_hash TEXT")
    db.execute("ALTER TABLE audit ADD COLUMN hash TEXT")
    db.execute("ALTER TABLE audit ADD COLUMN legacy INTEGER DEFAULT 0")
    db.execute("DROP TRIGGER IF EXISTS audit_no_update")
    db.execute("DROP TRIGGER IF EXISTS audit_no_delete")
    prev = GENESIS
    for r in db.execute("SELECT id, time, session_id, kind, tool, decision, detail_json FROM audit ORDER BY id").fetchall():
        h = audit_hash(prev, r[1], r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[6] or "")
        db.execute("UPDATE audit SET prev_hash=?, hash=?, legacy=1 WHERE id=?", (prev, h, r[0]))
        prev = h
    for trigger in AUDIT_TRIGGERS:
        db.execute(trigger)

# lifecycle state shown in history for each session status (OMNI-TASK-001); draft/planned arrive with workflows
LIFECYCLE = {"queued": "queued", "running": "running", "waiting": "awaiting_approval", "done": "completed", "stopped": "cancelled",
             "error": "blocked", "max_steps": "blocked", "interrupted": "blocked", "time_limit": "blocked",
             "needs_review": "blocked"}
UNFINISHED = ("queued", "running", "waiting")
TERMINAL = tuple(s for s in LIFECYCLE if s not in UNFINISHED)   # the one state list (R1): a terminal status never changes


def _text(value: str) -> str:
    """SQLite stores UTF-8 only; a model's reply or a Linux file name can hold half characters."""
    return re.sub("[\ud800-\udfff]", "\ufffd", value)


class MigrationError(RuntimeError):
    pass


def find_backups(db_path: str | Path) -> list[Path]:
    """Backups written before migrations (<db>.bak-v<old>-<time>), newest first."""
    p = Path(db_path)
    return sorted(p.parent.glob(p.name + ".bak-v*"), key=lambda b: b.stat().st_mtime, reverse=True)


def restore_backup(db_path: str | Path, backup_path: str | Path) -> Path:
    """Replace the database with a backup (P-5). The caller must have closed the database. The backup is checked first;
    the replaced file is kept as <db>.before-restore-<time>. Returns that kept file."""
    db, backup = Path(db_path), Path(backup_path)
    try:
        check = sqlite3.connect(f"file:{backup}?mode=ro", uri=True)
        try:
            ok = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            check.close()
    except sqlite3.DatabaseError:
        ok = False
    if not ok:
        raise ValueError(f"{backup.name} is not a valid OMNI database backup")
    tmp = db.with_name(db.name + ".restoring")
    shutil.copy2(backup, tmp)
    kept = db.with_name(f"{db.name}.before-restore-{int(time.time())}")
    if db.exists():
        os.replace(db, kept)
    os.replace(tmp, db)
    return kept


class Store:
    def __init__(self, path: str | Path | None = None) -> None:
        if not path:
            private_config_dir()
        self.path = Path(path) if path else default_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self.backup_path: Path | None = None
        try:
            problem = self._db.execute("PRAGMA quick_check(1)").fetchone()[0]
            if problem != "ok":
                raise sqlite3.DatabaseError(problem)
        except sqlite3.Error:
            self._db.close()   # leave the file as it is, and free
            raise
        self._migrate()

    def schema_version(self) -> int:
        return int(self._db.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        """Apply pending migrations one version at a time. Each step takes SQLite's write lock (BEGIN IMMEDIATE) and
        re-reads the version inside it, so two openers (threads or processes) never apply the same step twice."""
        with self._lock:
            backed_up = False
            while True:
                self._db.execute("BEGIN IMMEDIATE")
                version = self.schema_version()
                has_tables = self._db.execute("SELECT count(*) FROM sqlite_master WHERE name='sessions'").fetchone()[0]
                if version == 0 and has_tables:
                    version = 1  # a v0.3/v0.4 database: created by SCHEMA without a version number
                pending = [(v, step) for v, step in MIGRATIONS if v > version]
                if not pending:
                    self._db.execute("COMMIT")
                    return
                if has_tables and not backed_up and str(self.path) != ":memory:":
                    self.backup_path = self.path.with_name(f"{self.path.name}.bak-v{version}-{int(time.time())}")
                    shutil.copy2(self.path, self.backup_path)
                    backed_up = True
                v, step = pending[0]
                try:
                    if callable(step):  # a Python step, run inside the same transaction
                        step(self._db)
                    else:
                        for statement in [s.strip() for s in _split_sql(step) if s.strip()]:
                            self._db.execute(statement)
                    self._db.execute(f"PRAGMA user_version = {int(v)}")
                    self._db.execute("COMMIT")
                except Exception as exc:
                    self._db.execute("ROLLBACK")
                    self._db.close()  # release the file so it can be restored (Windows locks open files)
                    raise MigrationError(f"database migration to version {v} failed ({exc}); "
                                         f"your data is unchanged; a copy is at {self.backup_path}") from exc

    # ---- task lifecycle (OMNI-TASK-001/002)
    def add_event(self, session_id: str, e: dict[str, Any]) -> None:
        self._exec("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?)",
                   (session_id, e["seq"], e["kind"], e["message"], json.dumps(e.get("data", {}), default=str), e["time"]))

    def transition(self, session_id: str, status: str, reason: str = "") -> None:
        """Record a status change and keep the session row's status current."""
        now = time.time()
        with self._lock, self._db:
            seq = self._db.execute("SELECT count(*) FROM task_transitions WHERE session_id=?", (session_id,)).fetchone()[0]
            self._db.execute("INSERT INTO task_transitions VALUES (?,?,?,?,?)",
                             (session_id, seq, LIFECYCLE.get(status, status), _text(reason[:300]), now))
            self._db.execute("UPDATE sessions SET status=?, updated=? WHERE id=?", (status, now, session_id))

    def transitions(self, session_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT seq, state, reason, time FROM task_transitions WHERE session_id=? ORDER BY seq",
                         (session_id,))

    def interrupt_unfinished(self) -> list[str]:
        """After a restart, tasks that were running are marked interrupted (blocked). They are never resumed or
        replayed automatically; the user decides what to do next."""
        from agent.proclock import task_is_live   # another OMNI process (core, CLI, terminal app) may be running it
        folders = {r["id"]: r["workspace"] for r in self._all(f"SELECT id, workspace FROM sessions WHERE status IN {UNFINISHED}")
                   if not task_is_live(r["id"])}
        for sid, folder in folders.items():
            events = self.events(sid)
            seq = (max((e["seq"] for e in events), default=-1)) + 1
            finished = {e["data"].get("op_id") for e in events if e["kind"] == "op_finished"}
            uncertain = [{"tool": e["data"].get("tool", ""), "target": e["data"].get("target", "")}
                         for e in events if e["kind"] == "op_started" and e["data"].get("op_id") not in finished]
            for op in uncertain:  # P-3: say so, never re-run
                self.add_event(sid, {"seq": seq, "kind": "warn", "time": time.time(), "data": op,
                                     "message": f"outcome unknown: {op['tool']} {op['target']} was running when OMNI "
                                                "closed. Check the files before running it again."})
                seq += 1
            msg = "interrupted: OMNI was closed while this task was running. It was not resumed automatically."
            result = {"status": "interrupted", "summary": msg, "changed_files": _files_written(events, folder, sid),
                      "uncertain_ops": uncertain}
            self.add_event(sid, {"seq": seq, "kind": "end", "message": msg, "time": time.time(), "data": result})
            self._exec("UPDATE sessions SET result_json=? WHERE id=?", (json.dumps(result), sid))
            self.transition(sid, "interrupted", "app restarted")
        return list(folders)

    def session(self, session_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM sessions WHERE id=?", (session_id,))
        if not rows:
            return None
        r = rows[0]
        r["result"] = json.loads(r.pop("result_json") or "null")
        return r

    # ---- conversations (chat; OMNI-CHAT-002/003/007)
    def create_conversation(self, title: str = "") -> str:
        import uuid
        cid, now = uuid.uuid4().hex[:12], time.time()
        self._exec("INSERT INTO conversations (id, title, created, updated, archived) VALUES (?,?,?,?,0)",
                   (cid, title, now, now))
        return cid

    def conversation(self, cid: str) -> dict[str, Any] | None:
        rows = self._all("SELECT id, title, created, updated, archived FROM conversations WHERE id=?", (cid,))
        return rows[0] if rows else None

    def conversations(self, query: str = "", archived: bool = False, limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT id, title, created, updated, archived FROM conversations WHERE archived=?"
        params: list[Any] = [1 if archived else 0]
        if query:
            sql += (" AND (title LIKE ? ESCAPE '\\' OR id IN (SELECT conversation_id FROM messages WHERE content LIKE ? ESCAPE '\\'))")
            params += [_like(query)] * 2
        return self._all(sql + " ORDER BY updated DESC LIMIT ?", (*params, limit))

    def add_message(self, cid: str, role: str, content: str, model: str = "") -> None:
        now = time.time()
        with self._lock, self._db:
            if not self._db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
                raise KeyError(cid)   # deleted while the model was answering: a deleted chat must leave no text behind
            seq = self._db.execute("SELECT count(*) FROM messages WHERE conversation_id=?", (cid,)).fetchone()[0]
            self._db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?)", (cid, seq, role, _text(content), model, now))
            self._db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, cid))

    def messages(self, cid: str) -> list[dict[str, Any]]:
        return self._all("SELECT seq, role, content, model, time FROM messages WHERE conversation_id=? ORDER BY seq",
                         (cid,))

    def rename_conversation(self, cid: str, title: str) -> None:
        self._exec("UPDATE conversations SET title=? WHERE id=?", (title, cid))

    def archive_conversation(self, cid: str, archived: bool = True) -> None:
        self._exec("UPDATE conversations SET archived=? WHERE id=?", (1 if archived else 0, cid))

    def delete_conversation(self, cid: str) -> None:
        """Remove a chat and its messages. Tasks started from it stay; they just lose the link."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
            self._db.execute("DELETE FROM conversations WHERE id=?", (cid,))
            self._db.execute("UPDATE sessions SET conversation_id=NULL WHERE conversation_id=?", (cid,))

    def rename_session(self, sid: str, title: str) -> None:
        self._exec("UPDATE sessions SET title=? WHERE id=?", (title or None, sid))

    def archive_session(self, sid: str, archived: bool = True) -> None:
        self._exec("UPDATE sessions SET archived=? WHERE id=?", (1 if archived else 0, sid))

    def delete_session(self, sid: str) -> None:
        """Remove a task's record, events and state history. The audit log is append-only and keeps its entries."""
        with self._lock, self._db:
            for table, col in (("events", "session_id"), ("task_transitions", "session_id"), ("sessions", "id")):
                self._db.execute(f"DELETE FROM {table} WHERE {col}=?", (sid,))

    def tasks_for_conversation(self, cid: str) -> list[dict[str, Any]]:
        return self._all("SELECT id, task, status, created FROM sessions WHERE conversation_id=? ORDER BY created",
                         (cid,))

    # ---- audit log (append-only; OMNI-SEC-010)
    def audit(self, session_id: str, kind: str, tool: str = "", decision: str = "", detail: dict | None = None) -> None:
        now, detail_json = time.time(), audit_detail(detail)
        with self._lock:  # read the chain head and append in one step, also across processes sharing this file:
            # BEGIN IMMEDIATE takes SQLite's write lock before the read (waits up to the connection's busy timeout)
            self._db.commit()   # end any implicit transaction left open on this connection
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
                prev = (row[0] if row and row[0] else GENESIS)
                h = audit_hash(prev, now, session_id, kind, tool, decision, detail_json)
                self._db.execute("INSERT INTO audit (time, session_id, kind, tool, decision, detail_json, prev_hash, "
                                 "hash) VALUES (?,?,?,?,?,?,?,?)", (now, session_id, kind, tool, decision, detail_json,
                                                                   prev, h))
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    def verify_audit(self) -> dict[str, Any]:
        """Recompute the hash chain. Detects edited, deleted or reordered rows made outside OMNI. It cannot detect
        someone who rewrites the whole chain consistently; compare `head` with a copy kept elsewhere for that."""
        prev, count = GENESIS, 0
        for r in self._all("SELECT id, time, session_id, kind, tool, decision, detail_json, prev_hash, hash "
                           "FROM audit ORDER BY id"):
            count += 1
            expected = audit_hash(prev, r["time"], r["session_id"] or "", r["kind"] or "", r["tool"] or "",
                                  r["decision"] or "", r["detail_json"] or "")
            if r["prev_hash"] != prev or r["hash"] != expected:
                return {"ok": False, "rows": count, "first_bad_id": r["id"], "head": prev}
            prev = r["hash"]
        return {"ok": True, "rows": count, "first_bad_id": None, "head": prev}

    def audit_entries(self, session_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        if session_id:
            rows = self._all("SELECT * FROM audit WHERE session_id=? ORDER BY id DESC LIMIT ?", (session_id, limit))
        else:
            rows = self._all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["detail"] = read_detail(r.pop("detail_json"))
        return rows

    def close(self) -> None:
        self._db.close()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        # `with self._db` saves, or takes everything back: a change left open would be saved later and lock other windows out
        with self._lock, self._db:
            cur = self._db.execute(sql, tuple(_text(p) if isinstance(p, str) else p for p in params))
            return cur

    def _all(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    # ---- sessions
    def save_session(self, s: dict[str, Any], events: list[dict[str, Any]] | None = None) -> None:
        self._exec("INSERT OR REPLACE INTO sessions (id, task, model, workspace, status, result_json, created, finished, "
                   "updated, conversation_id, title) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (s["id"], s["task"], s["model"], s["workspace"], s["status"],
                    json.dumps(s.get("result")), s.get("created", time.time()), s.get("finished"), time.time(),
                    s.get("conversation_id") or None, s.get("title") or None))
        for e in events or []:
            self._exec("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?)",
                       (s["id"], e["seq"], e["kind"], e["message"], json.dumps(e.get("data", {}), default=str),
                        e["time"]))

    def sessions(self, limit: int = 100, archived: bool = False, query: str = "") -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM sessions WHERE coalesce(archived, 0)=?", [1 if archived else 0]
        if query:
            sql += " AND (title LIKE ? ESCAPE '\\' OR task LIKE ? ESCAPE '\\')"
            params += [_like(query)] * 2
        rows = self._all(sql + " ORDER BY created DESC LIMIT ?", (*params, limit))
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


def _files_written(events: list[dict[str, Any]], folder: str, sid: str) -> list[str]:
    """The files an interrupted task changed, from its journal. A write that was cut off counts if the file's backup was
    made, or in the task's own copy, where a review compares with the starting commit anyway."""
    from agent import worktrees
    from agent.tools import resolve_inside
    root, out = Path(folder).resolve(), []
    ended = {e["data"].get("op_id"): e["data"].get("ok") for e in events if e["kind"] == "op_finished"}
    for d in (e["data"] for e in events if e["kind"] == "op_started" and e["data"].get("tool") in ("edit_file", "write_file")):
        try:
            path = resolve_inside(d.get("target", ""), root)
            rel = path.relative_to(root).as_posix()
            wrote = ended.get(d.get("op_id"), (root / ".omni" / "backups" / sid / rel).is_file() or worktrees.owns(root))
            if wrote and path.is_file() and rel not in out:
                out.append(rel)
        except (OSError, ValueError):
            continue
    return out


def _split_sql(sql: str) -> list[str]:
    """Split a migration script into statements, keeping CREATE TRIGGER ... END; blocks whole."""
    out, buf, in_trigger = [], [], False
    for line in sql.splitlines():
        buf.append(line)
        upper = line.strip().upper()
        if upper.startswith("CREATE TRIGGER"):
            in_trigger = True
        if (in_trigger and upper.endswith("END;")) or (not in_trigger and upper.endswith(";")):
            out.append("\n".join(buf).rstrip(";"))
            buf, in_trigger = [], False
    if "".join(buf).strip():
        out.append("\n".join(buf))
    return out
