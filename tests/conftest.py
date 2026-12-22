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
