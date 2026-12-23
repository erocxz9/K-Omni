"""Project language detection, network-free test commands and output-language guidance (FR-12, FR-13, SR-04, OL-01, OL-03)."""
import os
import shutil
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

SKIP_DIRS = {".git", ".omni", "node_modules", "target", "bin", "obj", "build", "dist", "__pycache__", ".venv", "venv"}


@dataclass(frozen=True)
class Language:
    name: str
    markers: tuple[str, ...]      # files whose presence identifies the build system
    extensions: tuple[str, ...]
    test_command: tuple[str, ...]  # network-free form only (AC-02)
    toolchain: str                 # executable that must be on PATH


LANGUAGES: tuple[Language, ...] = (
    Language("rust", ("Cargo.toml",), (".rs",), ("cargo", "test", "--offline"), "cargo"),
    Language("java-maven", ("pom.xml",), (".java",), ("mvn", "-o", "-q", "test"), "mvn"),
    Language("java-gradle", ("build.gradle", "build.gradle.kts"), (".java", ".kt"), ("gradle", "--offline", "test"), "gradle"),
    Language("csharp", ("*.csproj", "*.sln"), (".cs",), ("dotnet", "test", "--no-restore"), "dotnet"),
    Language("go", ("go.mod",), (".go",), ("go", "test", "./..."), "go"),
    Language("javascript", ("package.json",), (".js", ".mjs", ".ts"), ("node", "--test"), "node"),
    Language("python", ("pyproject.toml", "setup.py", "requirements.txt"), (".py",), ("python", "-m", "pytest", "-q"), "python"),
    Language("java", (), (".java",), ("java",), "java"),
    Language("c-cpp", ("CMakeLists.txt", "Makefile"), (".c", ".cc", ".cpp", ".h", ".hpp"), ("ctest",), "ctest"),
)
BY_NAME = {lang.name: lang for lang in LANGUAGES}


def is_store_placeholder(path: str | None) -> bool:
    """Windows' "App execution alias" for python: a placeholder that opens the Microsoft Store instead of running."""
    parts = [p.lower() for p in str(path or "").replace("\\", "/").split("/")]
    return any(a == "microsoft" and b == "windowsapps" for a, b in zip(parts, parts[1:]))

# Network-free test invocations that may run without approval (SR-04). Each tuple is a required argv prefix
# (executable name without extension, then arguments) plus arguments that must also be present.
SAFE_TEST_FORMS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("node", ("--test",), ()),
    ("cargo", ("test",), ("--offline",)),
    ("mvn", (), ("-o", "test")),
    ("gradle", (), ("--offline", "test")),
    ("dotnet", ("test",), ("--no-restore",)),
    ("go", ("test",), ()),
    ("ctest", (), ()),
)


def is_safe_test_form(exe: str, args: list[str]) -> bool:
    for name, prefix, required in SAFE_TEST_FORMS:
        if exe == name and tuple(args[: len(prefix)]) == prefix and all(r in args for r in required):
            return True
    return False


_PROBES = {"dotnet": ["dotnet", "--list-sdks"]}  # the .NET runtime alone cannot build or test
_probe_cache: dict[str, bool] = {}


def toolchain_available(lang: Language) -> bool:
    exe = shutil.which(lang.toolchain)
    if exe is None or (lang.toolchain.startswith("py") and is_store_placeholder(exe)):
        return False
    probe = _PROBES.get(lang.toolchain)
    if not probe:
        return True
    if lang.toolchain not in _probe_cache:
        import subprocess

        from agent.containment import NO_WINDOW, clean_env
        try:
            out = subprocess.run([exe, *probe[1:]], capture_output=True, text=True, timeout=20, shell=False,
                                 env=clean_env(), creationflags=NO_WINDOW)
            _probe_cache[lang.toolchain] = out.returncode == 0 and bool(out.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            _probe_cache[lang.toolchain] = False
    return _probe_cache[lang.toolchain]


def _has_marker(root: Path, marker: str) -> bool:
    return any(root.glob(marker)) if "*" in marker else (root / marker).exists()


def project_files(root: str | Path) -> Iterator[str]:
    """Files below `root` as relative paths with '/', without ever entering SKIP_DIRS (node_modules can hold 100,000)."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            yield (Path(folder) / name).relative_to(root).as_posix()


def _count_extensions(root: Path, limit: int = 5000) -> dict[str, int]:
    return dict(Counter(Path(f).suffix.lower() for f in islice(project_files(root), limit)))


def detect(root: str | Path) -> list[dict]:
    """Languages found in a project, most likely first, with their test command and toolchain status."""
    root = Path(root)
    counts = _count_extensions(root)
    found = []
    for lang in LANGUAGES:
        files = sum(counts.get(ext, 0) for ext in lang.extensions)
        marker = next((m for m in lang.markers if _has_marker(root, m)), "")
        if not marker and not files:
            continue
        if not marker and lang.markers and lang.name != "python":
            continue  # source files without the build file: covered by a marker-less entry if one exists
        found.append({"language": lang.name, "marker": marker, "files": files,
                      "test_command": " ".join(lang.test_command),
                      "toolchain_available": toolchain_available(lang), "_score": (bool(marker), files)})
    found.sort(key=lambda d: d["_score"], reverse=True)
    for d in found:
        d.pop("_score")
    return found


def family(name: str) -> str:
    """'java-maven' -> 'java', 'javascript' -> 'javascript'."""
    word = name.strip().lower().split()[0] if name.strip() else ""
    word = word.split("-")[0]
    return {"typescript": "javascript", "ts": "javascript", "js": "javascript", "c#": "csharp",
            "c++": "c", "cpp": "c", "py": "python"}.get(word, word)


def output_language_guidance(preference: str, detected: list[dict]) -> str:
    """System-prompt text for the user's preferred output language (OL-01) without overriding the project (OL-03)."""
    pref = preference.strip()
    primary = detected[0]["language"] if detected else ""
    if primary:
        text = f"This project is written in {primary}; its tests run with '{detected[0]['test_command']}'."
        if pref and family(pref.lower()) != family(primary):
            text += (f" The user's preferred language for new code is {pref}, but keep existing code in {primary}. "
                     f"Do not rewrite code into another language unless the user explicitly asks.")
        return text
    if pref:
        return f"Write new code in {pref} unless the user asks for another language."
    return ""
