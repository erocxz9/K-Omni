"""The native side of the desktop app (R3): install for one user, window memory, icon, and the changes view."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import omni_desktop
from agent.settings import config_dir
from tests.conftest import AUTH

ROOT = Path(__file__).resolve().parents[1]
SCREENS = [SimpleNamespace(x=0, y=0, width=1920, height=1080), SimpleNamespace(x=-1600, y=0, width=1600, height=900)]
DEFAULT = {"width": 1280, "height": 840}


def saved(text: str) -> dict:
    config_dir().mkdir(parents=True, exist_ok=True)
    omni_desktop.window_state_path().write_text(text, encoding="utf-8")
    return omni_desktop.saved_window(SCREENS)


# ---------------------------------------------------------------- window memory
def test_the_window_comes_back_where_it_was():
    config_dir().mkdir(parents=True, exist_ok=True)
    omni_desktop.remember_window(SimpleNamespace(width=1000, height=700, x=-1500, y=40), False)
    assert omni_desktop.saved_window(SCREENS) == {"width": 1000, "height": 700, "x": -1500, "y": 40, "maximized": False}


def test_a_maximized_window_keeps_the_size_to_go_back_to():
    config_dir().mkdir(parents=True, exist_ok=True)
    omni_desktop.remember_window(SimpleNamespace(width=1000, height=700, x=10, y=40), False)
    omni_desktop.remember_window(SimpleNamespace(width=1936, height=1096, x=-8, y=-8), True)
    got = omni_desktop.saved_window(SCREENS)
    assert (got["width"], got["height"], got["maximized"]) == (1000, 700, True)


def test_a_window_on_an_unplugged_screen_opens_on_a_real_one():
    got = saved(json.dumps({"width": 1000, "height": 700, "x": 5000, "y": 40}))
    assert got["width"] == 1000 and "x" not in got


@pytest.mark.parametrize("text", ["", "nope", "[]", "null", '{"width": 1000}', '{"width": "a", "height": 1, "x": 0, "y": 0}',
                                  '{"width": 1e999, "height": 700, "x": 0, "y": 0}'])
def test_a_damaged_file_gives_the_default_window(text):
    assert saved(text) == DEFAULT


@pytest.mark.parametrize("text", ["{}", json.dumps({"width": 1280, "height": 840, "x": 0, "y": 0})])
def test_the_window_fits_a_small_screen(monkeypatch, text):
    """At 840 high on a 768 screen, Merge and the task box were below the edge (seen on Kali, 2026-12-23)."""
    if sys.platform == "win32":
        import ctypes
        monkeypatch.setattr(ctypes.windll.user32, "GetDpiForSystem", lambda: 96)
    monkeypatch.setitem(globals(), "SCREENS", [SimpleNamespace(x=0, y=0, width=1366, height=768)])
    got = saved(text)
    assert got["width"] == 1280 and got["height"] == 678


@pytest.mark.parametrize("w, h", [(10, 10), (99999, 700), (-5, 700)])
def test_an_unusable_size_is_ignored(w, h):
    got = saved(json.dumps({"width": w, "height": h, "x": 0, "y": 0}))
    assert (got["width"], got["height"]) == (1280, 840)


# ---------------------------------------------------------------- install (Windows)
@pytest.fixture
def setup(tmp_path, monkeypatch):
    """The real install code against scratch folders and a scratch registry key."""
    if sys.platform != "win32":
        pytest.skip("the Windows installer")
    import winreg

    from agent import windows_install as wi
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "it's & local"))   # a folder name with characters shells act on
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(wi, "UNINSTALL_KEY", rf"Software\OMNI-test-{os.getpid()}")
    app = tmp_path / "download" / "omni"
    (app / "_internal").mkdir(parents=True)
    (app / "omni.exe").write_bytes(b"MZ new")
    (app / "_internal" / "VERSION").write_text("1", encoding="utf-8")
    yield wi, app
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, wi.UNINSTALL_KEY)
    except FileNotFoundError:
        pass


def registered(wi) -> dict | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, wi.UNINSTALL_KEY) as k:
            return {winreg.EnumValue(k, i)[0]: winreg.EnumValue(k, i)[1] for i in range(winreg.QueryInfoKey(k)[1])}
    except FileNotFoundError:
        return None


def test_install_update_and_uninstall(setup):
    import time
    wi, app = setup
    exe = wi.install(app, "0.6.0-beta")
    assert exe == wi.folder() / "omni.exe" and exe.read_bytes() == b"MZ new"
    assert str(exe).encode("utf-16-le") in wi.shortcut().read_bytes() or str(exe).encode("mbcs") in wi.shortcut().read_bytes()
    entry = registered(wi)
    assert entry["DisplayVersion"] == "0.6.0-beta" and entry["UninstallString"] == f'"{exe}" --uninstall'

    (wi.folder() / "gone-in-the-new-version.dll").write_bytes(b"old")
    (app / "omni.exe").write_bytes(b"MZ newer")
    wi.install(app, "0.7.0")
    assert exe.read_bytes() == b"MZ newer" and registered(wi)["DisplayVersion"] == "0.7.0"
    assert sorted(p.name for p in wi.folder().iterdir()) == ["_internal", "omni.exe"]
    assert [p.name for p in wi.folder().parent.iterdir()] == ["OMNI"]        # no left-over copies

    settings = config_dir()
    settings.mkdir(parents=True, exist_ok=True)
    (settings / "settings.json").write_text("{}", encoding="utf-8")
    wi.uninstall()
    end = time.time() + 20
    while wi.folder().exists() and time.time() < end:
        time.sleep(0.2)
    assert not wi.folder().exists() and not wi.shortcut().exists() and registered(wi) is None
    assert (settings / "settings.json").exists() and wi.folder().parent.exists()


def test_a_failed_copy_leaves_the_installed_version_alone(setup, monkeypatch):
    wi, app = setup
    exe = wi.install(app, "1")
    (app / "omni.exe").write_bytes(b"MZ broken")

    def full(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(wi.shutil, "copytree", full)
    with pytest.raises(OSError):
        wi.install(app, "2")
    assert exe.read_bytes() == b"MZ new" and registered(wi)["DisplayVersion"] == "1"


def test_nothing_is_replaced_or_removed_while_omni_runs(setup, monkeypatch, capsys):
    wi, app = setup
    exe = wi.install(app, "1")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    lock = omni_desktop.core_lock()
    assert lock.try_acquire()
    try:
        for option in ("--install", "--uninstall"):
            assert omni_desktop.main([option, "--quiet"]) == 1 and "Quit OMNI" in capsys.readouterr().out
    finally:
        lock.release()
    assert exe.exists() and registered(wi)["DisplayVersion"] == "1"


def test_installing_from_the_installed_folder_is_refused(setup):
    wi, app = setup
    wi.install(app, "1")
    with pytest.raises(RuntimeError, match="already"):
        wi.install(wi.folder(), "1")
    assert (wi.folder() / "omni.exe").exists()


def test_the_source_run_does_not_install(capsys):
    assert omni_desktop.main(["--install", "--quiet"]) == 2 and "packaged" in capsys.readouterr().err


# ---------------------------------------------------------------- package
def test_the_packaged_app_has_no_web_page_to_fall_back_to(monkeypatch, tmp_path, capsys):
    """The build leaves ui/out and pywebview out; asked for the web page all the same, the app refuses and opens nothing."""
    build = (ROOT / "scripts" / "build_app.py").read_text(encoding="utf-8")
    assert "ui/out" not in build and '"--exclude-module", "webview"' in build
    monkeypatch.setattr(omni_desktop, "bundle_root", lambda: tmp_path)
    monkeypatch.setattr(omni_desktop.webbrowser, "open", lambda *a: pytest.fail("opened a browser"))
    monkeypatch.setattr(omni_desktop, "core_url", lambda *a: pytest.fail("started a core"))
    for option in ("--web", "--no-window"):
        assert omni_desktop.main([option]) == 1 and "UI files missing" in capsys.readouterr().err


def test_the_package_has_omnis_own_icon_and_an_installer():
    build = (ROOT / "scripts" / "build_app.py").read_text(encoding="utf-8")
    assert '"--icon", "ui/app/favicon.ico"' in build and "Install OMNI.cmd" in build and "Icon=$DEST" in build
    icon = (ROOT / "ui" / "app" / "favicon.ico").read_bytes()
    assert icon[:4] == b"\0\0\1\0" and 0 in {icon[6 + 16 * i] for i in range(icon[4])}   # has the 256 px size (stored as 0)


# ---------------------------------------------------------------- changes view
def test_the_desktop_app_shows_what_a_task_changed(tmp_path, monkeypatch):
    import time

    from agent import api
    from agent.app import create_app
    from agent.service import SessionManager
    from agent.settings import Settings
    from agent.store import Store
    from tests.test_task_copies import EDIT, model
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.py").write_bytes(b"x = 1\n")
    m = SessionManager(client_factory=model(EDIT), store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api, "manager", m)
    s = m.start("x", Settings(model="m", workspace=str(tmp_path / "p"), mode="auto"))
    end = time.time() + 20
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    c = TestClient(create_app(), base_url="http://127.0.0.1:8090", headers=dict(AUTH))
    files = c.get(f"/api/agent/sessions/{s.id}/changes").json()["files"]
    assert [f["path"] for f in files] == ["a.py"] and "+x = 2" in files[0]["diff"]
    assert c.get("/api/agent/sessions/none/changes").status_code == 404


@pytest.mark.skipif(sys.platform != "win32", reason="Windows opens a console window for a program that has none")
def test_the_programs_omni_starts_open_no_window(monkeypatch, tmp_path):
    """The core has no console of its own. Without the flag each git, nvidia-smi or python it started showed a terminal window
    for a moment and took the focus; nvidia-smi every three seconds while a task ran."""
    import subprocess
    from agent import gpu, languages, sandbox, worktrees
    started = {}

    def run(argv, *args, creationflags=0, **kwargs):
        started[Path(str(argv[0])).stem.lower()] = creationflags
        raise OSError("not started in this test")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr("shutil.which", lambda name, *a, **k: str(tmp_path / f"{name}.exe"))
    monkeypatch.setattr("agent.commands.python_executable", lambda: "python.exe")
    monkeypatch.setattr(languages, "_probe_cache", {})
    gpu.detect_gpu()
    for lang in languages.LANGUAGES:
        languages.toolchain_available(lang)
    for call in (lambda: worktrees._git("--version"), sandbox._python):
        with pytest.raises((OSError, sandbox.SandboxUnavailable)):
            call()
    assert set(started) == {"nvidia-smi", "dotnet", "git", "python"}
    assert {name for name, flags in started.items() if not flags & 0x08000000} == set()
