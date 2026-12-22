import os
import sys

import pytest

# Tool detection looks up `python` on PATH; put the interpreter running the tests first, so results don't depend on
# the shell (on Windows PATH may hold only the Microsoft Store placeholder). Audit finding 6.
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")

TEST_TOKEN = "omni-test-token"
AUTH = {"x-omni-token": TEST_TOKEN}   # headers for TestClients of the protected API: token (SEC-01), plus a
                                      # browser session cookie and X-OMNI-Request (SEC-02), refreshed per test


@pytest.fixture
def uncontained(monkeypatch) -> None:
    """Containment off, for tests of the command, git and isolated-task code it switches off (kept for when a sandbox
    exists). Not autouse on purpose: every other test runs OMNI as shipped, with containment on."""
    from agent import containment
    monkeypatch.setattr(containment, "ACTIVE", False)


@pytest.fixture(autouse=True)
def isolate_live_runtime_dbs(tmp_path, monkeypatch) -> None:
    """Prevent any pytest run from writing mock traces/tasks/models into live memory/sqlite/."""
    iso_dir = tmp_path / "omni_test_runtime"
    iso_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OMNI_API_TOKEN", TEST_TOKEN)  # tests that need another value set their own
    from agent import session_auth
    store = session_auth.SessionStore()             # a fresh in-memory session store per test (like a restart)
    monkeypatch.setattr(session_auth, "sessions", store)
    sid = store.redeem(store.issue_launch_code())
    AUTH.clear()
    AUTH.update({"x-omni-token": TEST_TOKEN, "cookie": f"{session_auth.COOKIE}={sid}", "x-omni-request": "1"})
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(iso_dir / "config"))  # settings.json and omni.db stay out of %APPDATA%
    try:  # legacy modules need the optional 'legacy' extra; without it their tests skip and there is nothing to isolate
        import core.orchestrator.graph  # noqa: F401
        import dashboard.app  # noqa: F401
    except ImportError:
        return
    monkeypatch.setattr("core.orchestrator.planner_api.DEFAULT_TASKS_DB", iso_dir / "tasks.db", raising=False)
    monkeypatch.setattr("dashboard.app.DEFAULT_WORKSPACE", iso_dir / "workspace", raising=False)

    import core.orchestrator.graph as graph_mod
    import learning.traces.collector as col_mod
    import evolution.registry.store as store_mod

    orig_col_init = col_mod.TraceCollector.__init__
    orig_store_init = store_mod.ModelRegistryStore.__init__

    def safe_col_init(self, db_path="memory/sqlite/traces.db") -> None:
        if str(db_path).endswith("memory/sqlite/traces.db") or str(db_path).endswith("memory\\sqlite\\traces.db"):
            db_path = iso_dir / "traces.db"
        orig_col_init(self, db_path=db_path)

    def safe_store_init(self, db_path="memory/sqlite/registry.db") -> None:
        if str(db_path).endswith("memory/sqlite/registry.db") or str(db_path).endswith("memory\\sqlite\\registry.db"):
            db_path = iso_dir / "registry.db"
        orig_store_init(self, db_path=db_path)

    monkeypatch.setattr(col_mod.TraceCollector, "__init__", safe_col_init)
    monkeypatch.setattr(store_mod.ModelRegistryStore, "__init__", safe_store_init)
    monkeypatch.setattr(graph_mod, "REPO_ROOT", iso_dir, raising=False)
