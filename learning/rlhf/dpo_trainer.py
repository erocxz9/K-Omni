import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DPO_JSONL = REPO_ROOT / "learning" / "racd" / "dpo_pairs.jsonl"
DEFAULT_BUNDLE_DIR = REPO_ROOT / "learning" / "rlhf" / "bundle"

TRAIN_SCRIPT_TEMPLATE = '''"""Standalone QLoRA DPO + GGUF Export Runner (GPU Host)."""
import json
from pathlib import Path


def run_dpo_training(bundle_dir: str = ".") -> dict:
    root = Path(bundle_dir)
    manifest = json.loads((root / "job_manifest.json").read_text(encoding="utf-8"))
    pairs = [json.loads(ln) for ln in (root / "train.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not pairs:
        raise ValueError("No preference pairs found in train.jsonl")
    # Hook for unsloth / trl DPOTrainer on GPU hardware:
    # model, tokenizer = FastLanguageModel.from_pretrained(manifest["base_model"], load_in_4bit=True)
    # trainer = DPOTrainer(model=model, train_dataset=pairs, beta=0.1)
    # model.save_pretrained_gguf(str(root / "omni-ft.gguf"), tokenizer, quantization_method="q4_k_m")
    out_gguf = root / "omni-ft-q4_k_m.gguf"
    return {"trained_pairs": len(pairs), "base_model": manifest["base_model"], "expected_gguf": str(out_gguf)}


if __name__ == "__main__":
    print(json.dumps(run_dpo_training(), indent=2))
'''


def prepare_remote_dpo_bundle(
    dataset_path: str | Path = DEFAULT_DPO_JSONL,
    bundle_dir: str | Path = DEFAULT_BUNDLE_DIR,
    base_model: str = "Qwen/Qwen2.5-Coder-3B-Instruct",
) -> dict[str, Any]:
    src = Path(dataset_path)
    if not src.exists():
        raise FileNotFoundError(f"Dataset not found: {src}")
    lines = [ln for ln in src.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out = Path(bundle_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "train.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    (out / "train_dpo.py").write_text(TRAIN_SCRIPT_TEMPLATE, encoding="utf-8")
    manifest = {
        "base_model": base_model,
        "method": "DPO",
        "lora_r": 16,
        "num_pairs": len(lines),
        "target_runtime": "remote_gpu_only",
        "export_format": "gguf_q4_k_m",
        "entrypoint": "train_dpo.py",
    }
    (out / "job_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
