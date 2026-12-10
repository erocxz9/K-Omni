import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest


def _mock_llm(payload: dict):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])


def test_bundle_and_runtime_dirs_handle_frozen_and_dev_modes(tmp_path, monkeypatch) -> None:
    pytest.importorskip("litellm", reason="legacy launcher (omni_app.py): install the legacy extra")
    import omni_app
    # Development mode resolves relative to repo root
    dev_bundle = omni_app.get_bundle_root()
    assert (dev_bundle / "omni_app.py").exists()

    # Frozen mode (_MEIPASS) separates read-only bundle from writable runtime dir
    fake_meipass = tmp_path / "meipass"
    fake_meipass.mkdir()
    monkeypatch.setattr(omni_app.sys, "_MEIPASS", str(fake_meipass), raising=False)
    assert omni_app.get_bundle_root() == fake_meipass.resolve()

    custom_rt = tmp_path / "custom_runtime"
    monkeypatch.setenv("OMNI_RUNTIME_DIR", str(custom_rt))
    rt = omni_app.get_runtime_dir()
    assert rt == custom_rt.resolve()
    assert (rt / "memory" / "sqlite").is_dir()
    assert (rt / "workspace").is_dir()


def test_launch_ui_headless_and_browser_fallback() -> None:
    pytest.importorskip("litellm", reason="legacy launcher (omni_app.py): install the legacy extra")
    import omni_app
    import sys
    no_gui = SimpleNamespace(create_window=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no GUI in tests")))
    with (
        patch("omni_app.start_server_background", return_value=None) as mock_srv,
        patch("webbrowser.open", return_value=True) as mock_browser,
        patch.dict(sys.modules, {"webview": no_gui}),  # never open a real window (blocks on desktops)
    ):
        url_headless = omni_app.launch_ui(host="127.0.0.1", port=8090, headless=True)
        assert url_headless == "http://127.0.0.1:8090"
        mock_browser.assert_not_called()

        url_gui = omni_app.launch_ui(host="127.0.0.1", port=8090, headless=False)
        assert url_gui == "http://127.0.0.1:8090"
        mock_srv.assert_called()


def test_onedir_and_multi_distro_installers_exist_and_valid_utf8() -> None:
    repo = Path(__file__).resolve().parents[1]
    build_sh = (repo / "scripts" / "build_onedir.sh").read_text(encoding="utf-8")
    build_ps1 = (repo / "scripts" / "build_onedir.ps1").read_text(encoding="utf-8")
    install_sh = (repo / "scripts" / "install.sh").read_text(encoding="utf-8")
    install_ps1 = (repo / "scripts" / "install.ps1").read_text(encoding="utf-8")

    build_py = (repo / "scripts" / "build_app.py").read_text(encoding="utf-8")
    assert "build_app.py" in build_sh and "build_app.py" in build_ps1  # thin launchers
    assert "--onedir" in build_py and "windows-x64.zip" in build_py and "linux-{arch}.tar.gz" in build_py
    install_lines = build_py.split("LINUX_INSTALL")[1].split('"""')[1].splitlines()
    assert not any("sudo" in ln for ln in install_lines if not ln.lstrip().startswith("#"))  # per-user install only
    assert "omni_desktop.py" in build_py
    for pkg_mgr in ("apt-get", "dnf", "pacman", "zypper", "apk"):
        assert pkg_mgr in install_sh
    assert "uv sync" in install_ps1


def test_cross_platform_launchers_exist_and_valid_utf8() -> None:
    repo = Path(__file__).resolve().parents[1]
    sh_script = (repo / "scripts" / "launch_gui.sh").read_text(encoding="utf-8")
    ps1_script = (repo / "scripts" / "launch_gui.ps1").read_text(encoding="utf-8")
    desktop_file = (repo / "scripts" / "omni-gui.desktop").read_text(encoding="utf-8")

    # SEC-01: the launchers go through scripts/start.py (per-launch token, agent-only backend), not dashboard.app
    assert "scripts/start.py" in sh_script and "dashboard.app" not in sh_script
    assert "scripts/start.py" in ps1_script and "dashboard.app" not in ps1_script
    assert "Exec=" in desktop_file
