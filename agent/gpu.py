"""GPU-fit planner (PF-01, review E7): pick a context size that keeps the model on the GPU.

Memory estimate for a model with context N:
    weights (size of the model file) + KV cache (2 * layers * kv_heads * head_dim * 2 bytes * N) + compute overhead.
Checked on qwen3:4b Q4_K_M with a 4 GB RTX 3050: predicts 4.08 GB at N=8192 (Ollama reported 4.2 GB, only 2.7 GB of it
on the GPU) and 3.48 GB at N=4096 (ran fully on the GPU), so it recommends 4096 there. Only NVIDIA cards are detected (nvidia-smi); otherwise the GPU is reported unknown.
"""
import shutil
import subprocess
from typing import Any

GB = 1024 ** 3
OVERHEAD_BYTES = int(0.35 * GB)   # compute graph and buffers
RESERVE_BYTES = int(0.2 * GB)     # left for the desktop / other apps
CANDIDATES = (2048, 4096, 8192, 16384, 32768)


def detect_gpu() -> dict[str, Any] | None:
    """First NVIDIA GPU: name, total and used memory in bytes. None when nvidia-smi is missing or fails."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, shell=False, check=True).stdout
        name, total, used = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {"name": name, "total_bytes": int(float(total)) * 1024 ** 2, "used_bytes": int(float(used)) * 1024 ** 2}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def kv_bytes_per_token(model_info: dict[str, Any]) -> int | None:
    """f16 KV-cache bytes per token from Ollama's /api/show model_info, or None if the shape is unknown."""
    def get(suffix: str) -> int | None:
        v = next((v for k, v in model_info.items() if k.endswith(suffix)), None)
        return int(v) if isinstance(v, (int, float)) else None
    layers, kv_heads = get(".block_count"), get(".attention.head_count_kv")
    head_dim = get(".attention.key_length")
    if head_dim is None:
        emb, heads = get(".embedding_length"), get(".attention.head_count")
        head_dim = emb // heads if emb and heads else None
    if not (layers and kv_heads and head_dim):
        return None
    return 2 * layers * kv_heads * head_dim * 2


def estimate_bytes(weights: int, kv_per_token: int, num_ctx: int) -> int:
    return weights + kv_per_token * num_ctx + OVERHEAD_BYTES


def plan(weights: int, kv_per_token: int | None, vram_total: int | None, max_ctx: int | None = None,
         current_ctx: int | None = None) -> dict[str, Any]:
    """Largest candidate context that fits in VRAM; 4096 is the fallback when anything is unknown."""
    result: dict[str, Any] = {"weights_bytes": weights, "vram_bytes": vram_total, "recommended_ctx": 4096,
                              "fits": None, "estimate_bytes": None, "current_fits": None, "reason": ""}
    if not vram_total or not kv_per_token or not weights:
        result["reason"] = "GPU memory or model shape unknown; 4096 is a safe default for 8 GB RAM / 4 GB GPU"
        return result
    budget = int(vram_total * 0.95) - RESERVE_BYTES
    choices = [c for c in CANDIDATES if not max_ctx or c <= max_ctx]
    fitting = [c for c in choices if estimate_bytes(weights, kv_per_token, c) <= budget]
    if fitting:
        best = max(fitting)
        result.update(recommended_ctx=best, fits=True, estimate_bytes=estimate_bytes(weights, kv_per_token, best),
                      reason=f"largest context that keeps the model on the GPU ({best} tokens)")
    else:
        best = min(choices) if choices else 2048
        result.update(recommended_ctx=best, fits=False, estimate_bytes=estimate_bytes(weights, kv_per_token, best),
                      reason="the model is larger than GPU memory and will partly run on the CPU (slower); "
                             "a smaller model or quantisation is faster")
    if current_ctx:
        result["current_fits"] = estimate_bytes(weights, kv_per_token, current_ctx) <= budget
        result["current_estimate_bytes"] = estimate_bytes(weights, kv_per_token, current_ctx)
    return result
