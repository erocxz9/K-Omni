"""Terminal-app preferences (theme, pet, first-run done) in the OMNI config folder, next to the GUI's settings."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields


@dataclass
class Prefs:
    theme: str = "textual-dark"
    pet: bool = True
    welcomed: bool = False


def _path():
    from agent.settings import config_dir
    return config_dir() / "tui.json"


def load() -> Prefs:
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
        return Prefs(**{f.name: raw[f.name] for f in fields(Prefs) if f.name in raw})
    except (OSError, ValueError, TypeError):
        return Prefs()


def save(p: Prefs) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(p), indent=2), encoding="utf-8")
