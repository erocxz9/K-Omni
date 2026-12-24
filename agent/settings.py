"""User settings for the desktop app, stored in a platform-appropriate config folder."""
import contextlib
import json
import os
import sys
import threading
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from agent.gpu import default_ctx
from agent.policy import MODES


_saving = threading.RLock()   # reads wait for a save in this process; _raw() retries for other processes


def config_dir() -> Path:
    """%APPDATA%\\OMNI on Windows, $XDG_CONFIG_HOME/omni (or ~/.config/omni) elsewhere. OMNI_CONFIG_DIR overrides."""
    override = os.environ.get("OMNI_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "OMNI"
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(base) if base else Path.home() / ".config") / "omni"


def private_config_dir() -> Path:
    """The folder, made if needed and closed to other accounts: it holds chats, history and logs. Home folders are open to them
    on some Linux systems. Also for folders made by earlier versions. (Windows: the folder is this user's own.)"""
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with contextlib.suppress(OSError):   # a file system without permissions
            folder.chmod(0o700)
    return folder


@dataclass
class Settings:
    model: str = ""                # empty until the user picks one of the installed models
    workspace: str = ""            # project folder the agent is jailed to
    mode: str = "ask"              # ask | auto | readonly
    num_ctx: int = default_ctx()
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
    locks/core.key). The one exception is a task's own copy, tasks/<id>/work."""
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


TYPE_NAMES = {str: "text", bool: "true or false", int: "a whole number", float: "a number"}


def validate(s: Settings) -> Settings:
    for f in fields(Settings):
        value, want = getattr(s, f.name), type(f.default)
        if want is int and type(value) is float and value.is_integer() or want is float and type(value) is int:
            setattr(s, f.name, want(value))   # 4096.0 and 0 in JSON mean the same number
        elif type(value) is not want:
            raise ValueError(f"{f.name} must be {TYPE_NAMES[want]}")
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


def _raw(path: Path) -> tuple[dict, str]:
    """(content, state). State: "" readable, "missing", "damaged" (not a JSON object) or "locked" (cannot be opened)."""
    for _ in range(20):
        try:
            with _saving:
                content = path.read_bytes()
            data = json.loads(content)
            return (data, "") if isinstance(data, dict) else ({}, "damaged")
        except FileNotFoundError:
            return {}, "missing"
        except (ValueError, RecursionError):
            return {}, "damaged"
        except OSError:   # Windows: it is being replaced at this moment
            time.sleep(0.025)
    return {}, "locked"


def _usable(raw: dict) -> tuple[Settings, list[str]]:
    """The settings in `raw`, and the names of fields that had to go back to their default. One bad field never costs
    the others. Unknown fields (a newer version's) are ignored here and kept by save()."""
    known = {f.name: raw[f.name] for f in fields(Settings) if f.name in raw}
    try:
        return validate(Settings(**known)), []
    except ValueError:
        pass
    good, bad = {}, []
    first = ["allow_remote", "provider"]   # the others are checked against these
    for name in [n for n in first if n in known] + [n for n in known if n not in first]:
        try:
            validate(Settings(**good, **{name: known[name]}))
            good[name] = known[name]
        except ValueError:
            bad.append(name)
    if "provider" in bad:   # the model and address belonged to the provider that was refused
        good.pop("base_url", None)
        if known.get("provider") != "ollama":
            good.pop("model", None)
    return validate(Settings(**good)), bad


def read() -> tuple[Settings, str]:
    """The settings to use and, if something is wrong with the file, a sentence for the user (no values: they can hold
    secrets). Changes nothing on disk."""
    path = _path()
    raw, state = _raw(path)
    if state == "missing":
        return Settings(), ""
    if state:
        why = f"the settings file is {'damaged' if state == 'damaged' else 'locked by another program'} ({path})"
        copy, copy_state = _raw(path.with_name(path.name + ".bak"))
        if not copy_state:
            return _usable(copy)[0], f"{why}; OMNI uses the copy from before the last change. Save Settings to repair it"
        return Settings(), f"{why}; OMNI uses default settings. The file is kept"
    s, bad = _usable(raw)
    return s, f"these settings are not valid and use their default: {', '.join(bad)}. Check Settings" if bad else ""


def load() -> Settings:
    return read()[0]


def save(s: Settings) -> Settings:
    """Validate and write. The file is replaced in one step, the version before it is kept as settings.json.bak, and a
    damaged file is kept as settings.json.damaged-<time>."""
    from agent.tools import _atomic_write
    s = validate(s)
    path = _path()
    with _saving:
        try:
            raw, state = _raw(path)
            if state == "locked":
                raise OSError("the file cannot be opened")
            if state != "missing":
                kept = f".damaged-{time.time_ns()}" if state else ".bak"
                _atomic_write(path.with_name(path.name + kept), path.read_bytes())
            newer = {k: v for k, v in raw.items() if k not in asdict(s)}
            _atomic_write(path, json.dumps({**asdict(s), **newer}, indent=2).encode("utf-8"))
        except OSError as exc:
            raise ValueError(f"settings could not be saved ({exc.strerror or exc}); your previous settings are "
                             "unchanged") from exc
    return s
