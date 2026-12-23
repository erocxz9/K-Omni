"""Audit findings 10-12: only the current product is in the repository, its packages are the ones it imports, and the
release workflow runs pinned code with the least rights."""
import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {"core", "dashboard", "learning", "evolution", "mcp_servers", "omni_app"}
PRODUCT = [*(ROOT / "agent").rglob("*.py"), *(ROOT / "benchmarks").glob("*.py"), *(ROOT / "scripts").glob("*.py"),
           ROOT / "omni_desktop.py"]


def imports(path: Path) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and not n.level:
            out.add((n.module or "").split(".")[0])
    return out


def test_the_legacy_code_is_gone():
    left = [str(p.relative_to(ROOT)) for name in LEGACY for p in [ROOT / f"{name}.py", *(ROOT / name).rglob("*.py")] if p.exists()]
    assert left == []


def test_nothing_imports_the_legacy_code():
    users = {str(p.relative_to(ROOT)): imports(p) & LEGACY for p in [*PRODUCT, *(ROOT / "tests").glob("*.py")]}
    assert {k: v for k, v in users.items() if v} == {}


def test_declared_packages_are_exactly_the_ones_the_product_imports():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = lambda reqs: {re.split(r"[<>=\[; ]", r)[0].lower() for r in reqs}  # noqa: E731
    runtime = names(project["project"]["dependencies"])
    extras = {k: names(v) for k, v in project["project"]["optional-dependencies"].items()}
    dev = names(project["dependency-groups"]["dev"])
    third = set().union(*(imports(p) for p in PRODUCT)) - set(sys.stdlib_module_names) - \
        {"agent", "benchmarks", "_common", "__future__", ""}
    package_of = {"webview": "pywebview", "markdown_it": "textual", "rich": "textual",   # textual brings these two
                  "PySide6": "pyside6-essentials", "shiboken6": "pyside6-essentials"}
    used = {package_of.get(m, m) for m in third}
    assert used - {"anthropic", "gi"} == runtime | extras["tui"] | extras["web"]     # anthropic, gi: installed by the user if wanted
    assert set(extras) == {"tui", "web"} and "pytest" in dev and not dev & runtime


def test_release_workflow_is_pinned_and_least_privilege():
    text = (ROOT / ".github" / "workflows" / "omni-ci.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses: (\S+)", text)
    assert uses and all(re.fullmatch(r"(actions|astral-sh)/[a-z-]+@[0-9a-f]{40}", u) for u in uses), uses
    assert text.count("contents: write") == 1 and text.index("contents: write") > text.index("\n  release:")
    assert re.search(r"^permissions:\n  contents: read$", text, re.M)
    assert text.count("persist-credentials: false") == text.count("actions/checkout@")
    release = text[text.index("\n  release:"):]
    assert "startsWith(github.ref, 'refs/tags/v')" in release and "--verify-tag" in release
    for asset in ("omni-windows-x64-setup.exe", "omni-windows-x64.zip", "omni-linux-x64.AppImage", "omni-linux-x64.tar.gz",
                  "artifacts/omni-Windows/*", "artifacts/omni-Linux/*"):
        assert asset in release
    package = text[text.index("\n  package:"):text.index("\n  release:")]
    assert "enable-cache: false" in package and "cache: npm" not in package   # a poisoned cache must not reach users
