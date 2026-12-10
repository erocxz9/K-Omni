"""Pick a model by need from what is installed. Uses only facts we have: file size, free RAM, and pass rate/time from
OMNI benchmark runs saved in history. Models without a benchmark run say "not measured"; nothing is guessed."""
from __future__ import annotations

from typing import Any

GOALS = ("fastest", "best", "balanced")
GB = 1024 ** 3


def gather(backend) -> tuple[list[dict[str, Any]], int]:
    """Installed models with size and any measured results, plus available RAM in bytes (0 if unknown)."""
    from agent import ollama_admin
    from agent.gpu import detect_memory
    infos = [dict(m) for m in ollama_admin.list_models()]
    st = getattr(getattr(backend, "manager", None), "store", None)
    measured: dict[str, dict[str, Any]] = {}
    for r in (st.runs(200) if st is not None else []):          # newest first: keep the latest per model
        if r.get("summary") and r["model"] not in measured:
            measured[r["model"]] = r["summary"]
    for m in infos:
        s = measured.get(m["name"]) or measured.get(m["name"].removesuffix(":latest"))
        if s and s.get("ran"):
            m["pass_rate"], m["sec_per_task"] = s.get("pass_rate"), s["time_s"] / s["ran"]
    mem = detect_memory() or {}
    return infos, int(mem.get("available_bytes", 0))


def rank(infos: list[dict[str, Any]], goal: str, ram: int) -> list[tuple[str, str]]:
    """[(name, reason)] best first. A model needs about 1.3x its file size in free RAM to run comfortably."""
    fits = [m for m in infos if not ram or m["size_bytes"] * 1.3 <= ram] or list(infos)
    def size(m): return m["size_bytes"]
    def rate(m): return m.get("pass_rate")
    if goal == "fastest":
        order = sorted(fits, key=lambda m: (m.get("sec_per_task") is None, m.get("sec_per_task") or 0, size(m)))
    elif goal == "best":
        order = sorted(fits, key=lambda m: (rate(m) is None, -(rate(m) or 0), -size(m)))
    else:  # balanced: measured models by pass rate per GB, then unmeasured mid-size ones
        order = sorted(fits, key=lambda m: (rate(m) is None, -((rate(m) or 0) / max(size(m) / GB, 0.25)),
                                            abs(size(m) - sorted(map(size, fits))[len(fits) // 2])))
    out = []
    for m in order:
        bits = [f"{m['size_bytes'] / GB:.1f} GB"]
        if m.get("parameter_size"):
            bits.append(m["parameter_size"])
        bits.append(f"pass {m['pass_rate']:.0%}, {m['sec_per_task']:.0f}s/task" if rate(m) is not None
                    else "not measured")
        out.append((m["name"], " · ".join(bits)))
    return out
