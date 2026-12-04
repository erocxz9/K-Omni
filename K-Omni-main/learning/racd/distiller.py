import json
from pathlib import Path
from learning.traces.collector import TraceCollector

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DPO_JSONL = REPO_ROOT / "learning" / "racd" / "dpo_pairs.jsonl"


def record_explicit_feedback(
    prompt: str,
    chosen: str,
    rejected: str,
    output_jsonl: str | Path = DEFAULT_DPO_JSONL,
) -> int:
    """Append an explicit human preference pair to the DPO JSONL dataset."""
    out_path = Path(output_jsonl)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing = [ln for ln in out_path.read_text(encoding="utf-8").splitlines() if ln.strip()] if out_path.exists() else []
    existing.append(json.dumps({"prompt": prompt, "chosen": chosen, "rejected": rejected, "source": "explicit_ui"}))
    out_path.write_text("\n".join(existing) + "\n", encoding="utf-8")
    return len(existing)


def distill_dpo_dataset(
    collector: TraceCollector, output_jsonl: str | Path = DEFAULT_DPO_JSONL
) -> int:
    traces = collector.list_traces(limit=500)
    by_tool: dict[str, dict[str, list[dict]]] = {}
    for t in traces:
        bucket = by_tool.setdefault(t["tool_name"], {"ok": [], "fail": []})
        (bucket["ok"] if t["success"] else bucket["fail"]).append(t)

    out_path = Path(output_jsonl)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines = (
        [ln for ln in out_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if out_path.exists()
        else []
    )
    seen = {json.loads(ln)["prompt"] for ln in existing_lines if "prompt" in ln}

    added = 0
    for bucket in by_tool.values():
        if bucket["ok"] and bucket["fail"]:
            chosen = bucket["ok"][0]
            rejected = bucket["fail"][0]
            if chosen["prompt"] not in seen:
                existing_lines.append(
                    json.dumps(
                        {
                            "prompt": chosen["prompt"],
                            "chosen": chosen["dockerfile"],
                            "rejected": rejected["dockerfile"],
                            "source": "racd_trace",
                        }
                    )
                )
                seen.add(chosen["prompt"])
                added += 1

    out_path.write_text("\n".join(existing_lines) + ("\n" if existing_lines else ""), encoding="utf-8")
    return added if added > 0 else len(existing_lines)
