"""User settings for the desktop app, stored in a platform-appropriate config folder."""
import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from agent.policy import MODES


def config_dir() -> Path:
    """%APPDATA%\\OMNI on Windows, $XDG_CONFIG_HOME/omni (or ~/.config/omni) elsewhere. OMNI_CONFIG_DIR overrides."""
    override = os.environ.get("OMNI_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "OMNI"
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(base) if base else Path.home() / ".config") / "omni"


@dataclass
class Settings:
    model: str = ""                # empty until the user picks one of the installed models
    workspace: str = ""            # project folder the agent is jailed to
    mode: str = "ask"              # ask | auto | readonly
    num_ctx: int = 4096
    temperature: float = 0.2
    tool_mode: str = "auto"        # auto | native | json
    max_steps: int = 25
    output_language: str = ""      # preferred language for new code, e.g. "Python 3.12" or "Rust" (OL-01)
    think: str = "default"         # default | on | off | low | medium | high (PF-02); qwen3 does worse with off
    num_predict: int = 4096        # max tokens per model step, thinking included (PF-03)
    provider: str = "ollama"       # a preset from agent/providers.py (PR-01..09)
    base_url: str = ""             # optional server address for local OpenAI-compatible servers
    allow_remote: bool = False     # remote/paid APIs send code off this PC: explicit opt-in (D-016)
    max_minutes: int = 30          # wall-clock budget per task (PF-08); 0 = no limit
    setup_done: bool = False       # first-run wizard finished or skipped (OMNI-DESK-010)
    companion_enabled: bool = False  # read-only status companion (OMNI-V06-COMP-02); off by default


def is_within(child: Path, parent: Path) -> bool:
    """True if resolved `child` is `parent` or inside it, comparing names the way this OS does (Windows ignores case)."""
    c, p = os.path.normcase(str(child)), os.path.normcase(str(parent))
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def validate_workspace(path: str) -> Path:
    """A project folder must exist, be a directory and not be a drive/filesystem root, the home folder, or a folder
    holding or inside OMNI's own settings folder (file tools could then rewrite settings.json, omni.db or
    locks/core.key). The one exception is a task's own copy, worktrees/<id>."""
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        raise ValueError(f"folder does not exist: {p}")
    if p == Path(p.anchor) or p == Path.home().resolve():
        raise ValueError("choose a project folder, not a drive root or your whole home folder")
    cfg = config_dir().expanduser().resolve()
    if is_within(cfg, p):
        raise ValueError(f"choose a project folder that does not contain OMNI's own settings folder ({cfg})")
    if is_within(p, cfg):
        from agent.worktrees import owns
        if not owns(p):
            raise ValueError(f"choose a project folder outside OMNI's own settings folder ({cfg})")
    return p


def validate(s: Settings) -> Settings:
    if s.mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    if s.tool_mode not in ("auto", "native", "json"):
        raise ValueError("tool_mode must be auto, native or json")
    if not 512 <= int(s.num_ctx) <= 262144:
        raise ValueError("num_ctx must be between 512 and 262144")
    if not 0.0 <= float(s.temperature) <= 2.0:
        raise ValueError("temperature must be between 0 and 2")
    if not 1 <= int(s.max_steps) <= 200:
        raise ValueError("max_steps must be between 1 and 200")
    if s.think not in ("off", "on", "low", "medium", "high", "default"):
        raise ValueError("think must be off, on, low, medium, high or default")
    if not 0 <= int(s.max_minutes) <= 480:
        raise ValueError("max_minutes must be between 0 (no limit) and 480")
    if not 64 <= int(s.num_predict) <= 32768:
        raise ValueError("num_predict must be between 64 and 32768")
    from agent.providers import PRESETS
    if s.provider not in PRESETS:
        raise ValueError(f"provider must be one of {', '.join(PRESETS)}")
    if PRESETS[s.provider].remote and not s.allow_remote:
        raise ValueError("this provider sends your code to a remote service; turn on 'Allow remote models' first")
    if s.base_url:
        from agent.llm import LLMError, http_url, is_local
        try:
            s.base_url = http_url(s.base_url)
        except LLMError as exc:
            raise ValueError(str(exc)) from exc
        if not s.allow_remote and not is_local(s.base_url):
            raise ValueError("this server address is not on this computer, so your code would leave it; turn on "
                             "'Allow remote models' first")
    if len(s.output_language) > 80:
        raise ValueError("output_language must be at most 80 characters")
    if s.workspace:
        s.workspace = str(validate_workspace(s.workspace))
    return s


def _path() -> Path:
    return config_dir() / "settings.json"


def load() -> Settings:
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    s = Settings(**{k: v for k, v in raw.items() if k in known})
    from agent.llm import is_local
    if s.base_url and not s.allow_remote and not is_local(s.base_url):
        s.base_url = ""   # saved before the address was checked: use the provider's own local address instead
    try:
        return validate(s)
    except ValueError:
        pass
    s.workspace = ""   # a folder refused now (moved, or newly disallowed) must not wipe the other settings
    try:
        return validate(s)
    except ValueError:
        return Settings(model=s.model if s.provider == "ollama" else "")


def save(s: Settings) -> Settings:
    s = validate(s)
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")
    return s
