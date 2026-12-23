"""Build the OMNI desktop app for the current OS (FR-16).

Windows -> dist/omni/omni.exe + dist/omni-<version>-windows-x64.zip
Linux   -> dist/omni/omni     + dist/omni-<version>-linux-x64.tar.gz (contains install.sh: per-user install, no sudo)

Steps: static UI export (Next.js) -> PyInstaller one-folder bundle -> archive. PyInstaller is fetched into a temporary
uv environment for the build only; it is not added to the project. Node.js is needed to build, not to run.

Usage: python scripts/build_app.py [--skip-ui] [--console]
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import PYTHON_VERSION, ROOT, UI_DIR, say, which  # noqa: E402

VERSION = "0.6.0-beta"
SEP = ";" if os.name == "nt" else ":"


def run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    say("INFO", " ".join(cmd))
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True, shell=False)


def build_ui() -> None:
    npm = which("npm")
    if not npm:
        raise SystemExit("npm not found: install Node.js 20+ to build the UI")
    if not (UI_DIR / "node_modules").exists():
        run([npm, "ci"], UI_DIR)
    env = dict(os.environ, OMNI_EXPORT="1", NEXT_TELEMETRY_DISABLED="1")
    shutil.rmtree(UI_DIR / "out", ignore_errors=True)
    run([npm, "run", "build"], UI_DIR, env)
    if not (UI_DIR / "out" / "index.html").exists():
        raise SystemExit("UI export failed: ui/out/index.html missing")


def window_sources(uv: str) -> None:
    """The window runs in the system's Python on Linux (omni_desktop.window_in_system_python), which cannot read the
    packaged modules: it gets the plain files of the parts it uses."""
    found = subprocess.run([uv, "run", "--frozen", "--no-dev", "--python", PYTHON_VERSION, "python", "-c",
                            "import webview, proxy_tools, bottle, typing_extensions as t\n"
                            "print(webview.__path__[0], proxy_tools.__path__[0], bottle.__file__, t.__file__, sep='\\n')"],
                           cwd=str(ROOT), capture_output=True, text=True, check=True).stdout.split("\n")[:4]
    dest = ROOT / "build" / "window"
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for src in [ROOT / "omni_desktop.py", ROOT / "agent", *map(Path, found)]:
        if src.is_dir():
            shutil.copytree(src, dest / src.name, ignore=shutil.ignore_patterns("__pycache__", "lib"))
        else:
            shutil.copy(src, dest)


def build_bundle(console: bool) -> Path:
    uv = which("uv")
    if not uv:
        raise SystemExit("uv not found: run scripts/bootstrap first")
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "VERSION").write_text(VERSION, encoding="utf-8")
    data = [("ui/out", "ui/out"), ("benchmarks/tasks", "benchmarks/tasks"), ("build/VERSION", "."), ("ui/app/icon.svg", "."),
            ("ui/app/favicon.ico", ".")]
    cmd = [uv, "run", "--frozen", "--no-dev", "--python", PYTHON_VERSION, "--with", "pyinstaller", "pyinstaller",
           "--noconfirm", "--clean", "--onedir", "--name", "omni", "--icon", "ui/app/favicon.ico",
           "--collect-submodules", "uvicorn", "--collect-submodules", "agent", "--collect-submodules", "benchmarks",
           "--collect-submodules", "webview",
           "--exclude-module", "tkinter", "--exclude-module", "pytest", "--exclude-module", "_pytest"]
    if not console:
        cmd.append("--windowed")
    if platform.system() == "Linux":
        window_sources(uv)
        data.append(("build/window", "."))
    for src, dst in data:
        if (ROOT / src).exists():
            cmd += ["--add-data", f"{src}{SEP}{dst}"]
    cmd.append("omni_desktop.py")
    run(cmd, ROOT)
    out = ROOT / "dist" / "omni"
    if not out.exists():
        raise SystemExit("PyInstaller did not produce dist/omni")
    return out


WINDOWS_INSTALL = """@echo off
rem Per-user install of OMNI: no administrator rights. Remove it again in Windows Settings, Apps.
start "" "%~dp0omni\\omni.exe" --install
"""

LINUX_INSTALL = """#!/bin/sh
# Per-user install of OMNI: no sudo, nothing outside your home folder.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/omni"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
for p in /proc/[0-9]*/exe; do
  if [ "$(readlink "$p" 2>/dev/null)" = "$(readlink -f "$DEST")/app/omni" ]; then
    echo "OMNI is running. Close it with Settings > Quit OMNI, then try again." >&2
    exit 1
  fi
done
mkdir -p "$DEST" "$BIN" "$APPS"
# the installed version goes only once the new copy is complete
rm -rf "$DEST/app.new"
cp -R "$HERE/omni" "$DEST/app.new" || { rm -rf "$DEST/app.new"; echo "Not installed: the copy failed. Nothing was changed." >&2; exit 1; }
chmod +x "$DEST/app.new/omni"
rm -rf "$DEST/app"
mv "$DEST/app.new" "$DEST/app"
ln -sf "$DEST/app/omni" "$BIN/omni"
cat > "$APPS/omni.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=OMNI
Comment=Local AI coding agent
Exec="$DEST/app/omni"
Icon=$DEST/app/_internal/icon.svg
Terminal=false
StartupWMClass=omni
Categories=Development;
EOF
echo "OMNI installed. Run 'omni' (make sure $BIN is on your PATH) or open it from your applications menu."
echo "Needs Ollama (or another local model server) running: https://ollama.com"
echo "Uninstall: rm -rf \\"$DEST\\" \\"$BIN/omni\\" \\"$APPS/omni.desktop\\""
"""


def archive(bundle: Path) -> Path:
    dist = bundle.parent
    if os.name == "nt":
        path = dist / f"omni-{VERSION}-windows-x64.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in bundle.rglob("*"):
                z.write(f, Path("omni") / f.relative_to(bundle))
            z.writestr("Install OMNI.cmd", WINDOWS_INSTALL.replace("\n", "\r\n"))
        return path
    install = dist / "install.sh"
    install.write_text(LINUX_INSTALL, encoding="utf-8", newline="\n")
    install.chmod(0o755)
    arch = platform.machine().lower().replace("amd64", "x64").replace("x86_64", "x64")
    path = dist / f"omni-{VERSION}-linux-{arch}.tar.gz"
    with tarfile.open(path, "w:gz") as t:
        t.add(bundle, arcname="omni-dist/omni")
        t.add(install, arcname="omni-dist/install.sh")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the OMNI desktop app")
    ap.add_argument("--skip-ui", action="store_true", help="reuse an existing ui/out export")
    ap.add_argument("--console", action="store_true", help="keep a console window (debugging)")
    args = ap.parse_args()
    if not args.skip_ui:
        build_ui()
    bundle = build_bundle(args.console)
    exe = bundle / ("omni.exe" if os.name == "nt" else "omni")
    say("INFO", f"self-check: {exe} --check")
    subprocess.run([str(exe), "--check", "--no-window"], check=True, timeout=180, shell=False)
    out = archive(bundle)
    say("OK", f"built {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
