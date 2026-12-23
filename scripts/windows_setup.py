"""The Windows installer: one program that carries the whole app and hands over to its own per-user install
(agent/windows_install.py). Built by build_app.py; no administrator rights are asked for or needed."""
import os
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    app = Path(sys._MEIPASS) / "omni"
    # RESET: omni.exe is a packaged program of its own, not a part of this one
    sys.exit(subprocess.call([str(app / "omni.exe"), "--install", *sys.argv[1:]], cwd=app,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}))
