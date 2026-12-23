"""Set up OMNI in user space: the Python environment (via uv), which includes the native window.

Never runs privileged commands and never installs system software; it tells you what is missing.
Usage: python scripts/bootstrap.py [--web]
`--web` also builds the earlier web page (scripts/start.py --web), which needs Node.js.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import PYTHON_VERSION, ROOT, UI_DIR, child_env, run, say, which  # noqa: E402


def main(argv: list[str]) -> int:
    uv = which("uv")
    if not uv:
        say("ERR", "uv is required: https://docs.astral.sh/uv/getting-started/installation/")
        return 1
    web = "--web" in argv
    if run([uv, "sync", "--frozen", "--python", PYTHON_VERSION, *(["--extra", "web"] if web else [])], cwd=ROOT) != 0:
        say("ERR", "Python dependency install failed")
        return 1
    say("OK", "Python environment ready")
    if not web:
        say("OK", "Next: python scripts/doctor.py, then start OMNI with scripts/start")
        return 0
    npm = which("npm")
    if not npm:
        say("ERR", "Node.js 20+ (with npm) is required for the web page: https://nodejs.org")
        return 1
    env = child_env()
    lock = UI_DIR / "package-lock.json"
    if run([npm, "ci" if lock.exists() else "install", "--no-fund", "--no-audit"], cwd=UI_DIR, env=env) != 0:
        say("ERR", "UI dependency install failed")
        return 1
    if run([npm, "run", "build"], cwd=UI_DIR, env=env) != 0:
        say("ERR", "UI build failed")
        return 1
    say("OK", "UI built. Next: python scripts/doctor.py, then start OMNI with scripts/start")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
