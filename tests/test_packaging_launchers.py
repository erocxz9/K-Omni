from pathlib import Path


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
