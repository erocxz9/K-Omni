import os
import sys

import pytest

# Tool detection looks up `python` on PATH; put the interpreter running the tests first, so results don't depend on
# the shell (on Windows PATH may hold only the Microsoft Store placeholder). Audit finding 6.
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")

if sys.platform == "win32" and os.environ.get("OMNI_CRASH_RECORDER"):
    # Says where, if the run itself dies (RK-12). Only on request: it runs Python for every signal Windows raises in any thread,
    # which can block a run for good.
    from tests import crash_recorder
    _recorder = crash_recorder.install()

TEST_TOKEN = "omni-test-token"
AUTH = {"x-omni-token": TEST_TOKEN}   # headers for TestClients of the protected API: token (SEC-01), plus a
                                      # browser session cookie and X-OMNI-Request (SEC-02), refreshed per test


@pytest.fixture
def uncontained(monkeypatch) -> None:
    """Containment off and programs run directly, for tests of the command rules around them. OMNI itself has no direct
    way to run a program for a task: Toolbox._exec only knows the sandbox (tests/test_task_sandbox.py). Not autouse on
    purpose: every other test runs OMNI as shipped, with containment on."""
    import subprocess
    from agent import containment, tools

    def direct(self, argv, timeout):
        env = {**containment.clean_env(), "PYTHONIOENCODING": "utf-8", "GIT_TERMINAL_PROMPT": "0"}
        try:
            p = subprocess.run(argv, cwd=str(self.root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return tools.ToolResult(False, f"error: command timed out after {timeout}s")
        except FileNotFoundError:
            return tools.ToolResult(False, f"error: command not found: {argv[0]}")
        return tools.ToolResult(True, f"exit code {p.returncode}\nstdout:\n{tools._truncate(p.stdout)}\nstderr:\n{tools._truncate(p.stderr)}")
    monkeypatch.setattr(containment, "ACTIVE", False)
    monkeypatch.setattr(tools.Toolbox, "_exec", direct)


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
