"""Build the OMNI desktop app for the current OS (FR-16).

Windows -> dist/omni/omni.exe + dist/omni-<version>-windows-x64-setup.exe (the installer) + dist/omni-<version>-windows-x64.zip
Linux   -> dist/omni/omni     + dist/omni-<version>-linux-x64.AppImage + dist/omni-<version>-linux-x64.tar.gz (with install.sh)

Steps: PyInstaller one-folder bundle with the native window -> self-check -> packages. PyInstaller is fetched into a
temporary uv environment for the build only; it is not added to the project. The AppImage needs `mksquashfs` (package
squashfs-tools) and AppImage's small start program, which is downloaded once at a fixed version and checked against its hash.

Usage: python scripts/build_app.py [--console]
"""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import PYTHON_VERSION, ROOT, say, which  # noqa: E402

VERSION = "0.6.0-beta"
SEP = ";" if os.name == "nt" else ":"


def run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    say("INFO", " ".join(cmd))
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True, shell=False)


def pyinstaller(*args: str) -> None:
    uv = which("uv")
    if not uv:
        raise SystemExit("uv not found: run scripts/bootstrap first")
    run([uv, "run", "--frozen", "--no-dev", "--python", PYTHON_VERSION, "--with", "pyinstaller", "pyinstaller", "--noconfirm",
         "--clean", "--icon", "ui/app/favicon.ico", *args], ROOT)


def build_bundle(console: bool) -> Path:
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "VERSION").write_text(VERSION, encoding="utf-8")
    data = [("benchmarks/tasks", "benchmarks/tasks"), ("build/VERSION", "."), ("ui/app/icon.svg", "."), ("ui/app/favicon.ico", "."),
            ("LICENSE", "."), ("docs/licenses", "licenses")]
    cmd = ["--onedir", "--name", "omni",
           "--collect-submodules", "uvicorn", "--collect-submodules", "agent", "--collect-submodules", "benchmarks",
           "--copy-metadata", "pyside6-essentials", "--exclude-module", "webview",
           "--exclude-module", "tkinter", "--exclude-module", "pytest", "--exclude-module", "_pytest"]
    if not console:
        cmd.append("--windowed")
    for src, dst in data:
        if (ROOT / src).exists():
            cmd += ["--add-data", f"{src}{SEP}{dst}"]
    pyinstaller(*cmd, "omni_desktop.py")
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
    echo "OMNI is running. Close it with File > Quit OMNI, then try again." >&2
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


def windows_setup(bundle: Path) -> Path:
    name = f"omni-{VERSION}-windows-x64-setup"
    pyinstaller("--onefile", "--windowed", "--name", name, "--add-data", f"{bundle}{SEP}omni", "scripts/windows_setup.py")
    return bundle.parent / f"{name}.exe"


APPIMAGE_RUNTIME = ("https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64",
                    "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d")
DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=OMNI
Comment=Local AI coding agent
Exec=omni
Icon=omni
Terminal=false
StartupWMClass=omni
Categories=Development;
"""


def appimage(bundle: Path) -> Path:
    """One file that runs on its own: AppImage's start program followed by a compressed image of the app."""
    url, digest = APPIMAGE_RUNTIME
    runtime = ROOT / "build" / f"appimage-runtime-{digest[:12]}"
    if not runtime.exists():
        data = urllib.request.urlopen(url, timeout=60).read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit("the AppImage start program is not the expected one: nothing was built from it")
        runtime.write_bytes(data)
    top = ROOT / "build" / "AppDir"
    shutil.rmtree(top, ignore_errors=True)
    shutil.copytree(bundle, top / "usr" / "lib" / "omni", symlinks=True)
    icons, apps = top / "usr/share/icons/hicolor/scalable/apps", top / "usr/share/applications"
    for folder in (icons, apps):
        folder.mkdir(parents=True)
    for icon in (icons / "omni.svg", top / "omni.svg", top / ".DirIcon"):
        shutil.copy(ROOT / "ui" / "app" / "icon.svg", icon)
    for entry in (apps / "omni.desktop", top / "omni.desktop"):
        entry.write_text(DESKTOP_ENTRY, encoding="utf-8")
    (top / "AppRun").symlink_to("usr/lib/omni/omni")
    image, out = ROOT / "build" / "omni.squashfs", bundle.parent / f"omni-{VERSION}-linux-x64.AppImage"
    run(["mksquashfs", str(top), str(image), "-root-owned", "-noappend", "-comp", "zstd", "-quiet", "-no-progress"], ROOT)
    out.write_bytes(runtime.read_bytes() + image.read_bytes())
    out.chmod(0o755)
    return out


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
    ap.add_argument("--console", action="store_true", help="keep a console window (debugging)")
    args = ap.parse_args()
    bundle = build_bundle(args.console)
    exe = bundle / ("omni.exe" if os.name == "nt" else "omni")
    say("INFO", f"self-check: {exe} --check")
    subprocess.run([str(exe), "--check"], check=True, timeout=180, shell=False)
    for make in (archive, windows_setup if os.name == "nt" else appimage):
        out = make(bundle)
        say("OK", f"built {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
