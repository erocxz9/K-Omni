import pytest

TEST_TOKEN = "omni-test-token"
AUTH = {"x-omni-token": TEST_TOKEN}   # header for TestClients of the token-protected API (SEC-01)


@pytest.fixture(autouse=True)
def isolate_live_runtime_dbs(tmp_path, monkeypatch) -> None:
    """Prevent any pytest run from writing mock traces/tasks/models into live memory/sqlite/."""
    iso_dir = tmp_path / "omni_test_runtime"
    iso_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OMNI_API_TOKEN", TEST_TOKEN)  # tests that need another value set their own
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(iso_dir / "config"))  # settings.json and omni.db stay out of %APPDATA%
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
