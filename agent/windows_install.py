"""Per-user install of the packaged Windows app: `omni.exe --install` and `--uninstall`. No administrator rights, no
installer tool: a copy under %LOCALAPPDATA%\\Programs, a Start menu entry, and an entry in Windows' own list of apps.
Settings and history live elsewhere (agent.settings.config_dir) and are never touched."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OMNI"
NO_WINDOW = 0x08000000


def folder() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "OMNI"


def shortcut() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "OMNI.lnk"


def _system32(*name: str) -> str:
    return str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", *name))


def install(source: Path, version: str) -> Path:
    """Copy the app folder `source` into place, replacing an earlier version only once the new copy is complete.
    The caller makes sure OMNI is not running (omni_desktop.run_setup)."""
    import winreg
    dest = folder()
    if source.resolve() == dest.resolve():
        raise RuntimeError("OMNI is already installed here.")
    new, old = dest.with_name("OMNI.new"), dest.with_name("OMNI.old")
    for left_over in (new, old):
        shutil.rmtree(left_over, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, new)
    if dest.exists():
        dest.rename(old)
    try:
        new.rename(dest)
    except OSError:
        if old.exists():
            old.rename(dest)
        raise
    shutil.rmtree(old, ignore_errors=True)
    exe = dest / "omni.exe"
    shortcut().parent.mkdir(parents=True, exist_ok=True)
    # paths go through the environment, not the command text, so no folder name can be read as PowerShell
    subprocess.run([_system32("WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command",
                    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:OMNI_LNK);$s.TargetPath=$env:OMNI_EXE;"
                    "$s.WorkingDirectory=Split-Path $env:OMNI_EXE;$s.Description='Local AI coding agent';$s.Save()"],
                   env={**os.environ, "OMNI_LNK": str(shortcut()), "OMNI_EXE": str(exe)}, check=True, creationflags=NO_WINDOW)
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) // 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in {"DisplayName": "OMNI", "DisplayVersion": version, "Publisher": "OMNI", "DisplayIcon": str(exe),
                            "InstallLocation": str(dest), "UninstallString": f'"{exe}" --uninstall'}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in {"EstimatedSize": size, "NoModify": 1, "NoRepair": 1}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)
    return exe


def uninstall() -> None:
    """Remove the app, its Start menu entry and its entry in the list of apps."""
    import winreg
    shortcut().unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass
    if folder().is_dir():
        # this program runs from that folder, so it can only go once this process has ended, message box included:
        # try every 3 seconds for up to an hour, and stop as soon as the folder is gone
        subprocess.Popen(f'"{_system32("cmd.exe")}" /d /c "for /l %i in (1,1,1200) do @if exist "%OMNI_DIR%" '
                         f'("{_system32("ping.exe")}" -n 4 127.0.0.1 >nul & rmdir /s /q "%OMNI_DIR%")"',
                         env={**os.environ, "OMNI_DIR": str(folder())}, cwd=os.environ.get("SYSTEMROOT", r"C:\Windows"),
                         creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
