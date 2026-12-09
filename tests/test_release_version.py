"""One product version everywhere: build script, Python package, lock file and UI package."""
import json
import re
import tomllib
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = "0.6.0-beta"


def _build_version() -> str:
    text = (ROOT / "scripts" / "build_app.py").read_text(encoding="utf-8")
    return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)


def _lock_version() -> str:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return next(p["version"] for p in lock["package"] if p["name"] == "omni")


def test_build_script_has_the_release_version() -> None:
    assert _build_version() == EXPECTED


def test_python_package_and_lock_match_the_build_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    want = Version(_build_version())          # PEP 440: "0.6.0-beta" == "0.6.0b0"
    assert Version(project) == want
    assert Version(_lock_version()) == want


def test_ui_package_matches_the_build_version() -> None:
    for name in ("package.json", "package-lock.json"):
        data = json.loads((ROOT / "ui" / name).read_text(encoding="utf-8"))
        assert data["version"] == EXPECTED, name
    lock = json.loads((ROOT / "ui" / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["packages"][""]["version"] == EXPECTED
