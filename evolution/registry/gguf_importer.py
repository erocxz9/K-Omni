import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable
from evolution.registry.gate import DeploymentGate
from evolution.registry.store import ModelRegistryStore
from learning.eval.benchmark import run_benchmark


def import_and_evaluate_gguf(
    gguf_path: str | Path,
    model_tag: str,
    version: str,
    store: ModelRegistryStore,
    gateway_config_path: str | Path = "core/gateway/litellm_config.yaml",
    eval_fn: Callable[..., dict[str, float]] = run_benchmark,
) -> dict[str, Any]:
    """Register a fine-tuned GGUF into local Ollama via Modelfile and run DeploymentGate."""
    gguf = Path(gguf_path).resolve()
    if not gguf.exists():
        raise FileNotFoundError(f"GGUF artifact not found: {gguf}")

    modelfile = gguf.parent / f"Modelfile.{model_tag.replace(':', '_')}"
    modelfile.write_text(f"FROM {gguf.as_posix()}\nPARAMETER temperature 0.1\n", encoding="utf-8")

    ollama_bin = shutil.which("ollama")
    if not ollama_bin:
        raise RuntimeError("Ollama binary not found on PATH; cannot import GGUF model.")

    proc = subprocess.run(
        [ollama_bin, "create", model_tag, "-f", str(modelfile)],
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ollama create failed: {proc.stderr[-500:]}")

    metrics = eval_fn(model=f"ollama_chat/{model_tag}")
    gate = DeploymentGate(store=store, gateway_config_path=gateway_config_path)
    decision = gate.evaluate_candidate(version=version, ollama_model=model_tag, metrics=metrics)
    return {"model_tag": model_tag, "modelfile": str(modelfile), **decision}
