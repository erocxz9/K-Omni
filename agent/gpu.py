"""GPU-fit planner (PF-01, review E7): pick a context size that keeps the model on the GPU.

Memory estimate for a model with context N:
    weights (size of the model file) + KV cache (2 * layers * kv_heads * head_dim * 2 bytes * N) + compute overhead.
Checked on qwen3:4b Q4_K_M with a 4 GB RTX 3050: predicts 4.08 GB at N=8192 (Ollama reported 4.2 GB, only 2.7 GB of it
on the GPU) and 3.48 GB at N=4096 (ran fully on the GPU), so it recommends 4096 there. Only NVIDIA cards are detected (nvidia-smi); otherwise the GPU is reported unknown.
"""
import shutil
import subprocess
from typing import Any

from agent.containment import NO_WINDOW, clean_env

GB = 1024 ** 3
OVERHEAD_BYTES = int(0.35 * GB)   # compute graph and buffers
RESERVE_BYTES = int(0.2 * GB)     # left for the desktop / other apps
CANDIDATES = (2048, 4096, 8192, 16384, 32768)
CPU_CTX = 16384   # most that is suggested without a card: measured on Kali, qwen3.5:4b reads new text at 32 tokens/s


def default_ctx() -> int:
    """Context before the user chooses one. 4096 suits an 8 GB computer with a 4 GB card; without a card and with memory
    to spare, more costs little. shortcut: does not know the model, the plan in Settings does."""
    ram = detect_memory()
    return CPU_CTX if ram and ram["total_bytes"] >= 12 * GB and not shutil.which("nvidia-smi") else 4096


def detect_gpu() -> dict[str, Any] | None:
    """First NVIDIA GPU: name, total and used memory in bytes. None when nvidia-smi is missing or fails."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, shell=False, check=True,
                             env=clean_env(), creationflags=NO_WINDOW).stdout
        name, total, used = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {"name": name, "total_bytes": int(float(total)) * 1024 ** 2, "used_bytes": int(float(used)) * 1024 ** 2}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def usable_vram(card: dict[str, Any] | None, loaded: list[dict[str, Any]]) -> int | None:
    """GPU memory a model can use: total minus what other programs hold. Memory held by models Ollama has loaded is
    counted as usable, because Ollama frees it when it loads the model being planned. Measured on the RTX 3050: with
    about 0.8 GB used by the desktop and other apps, qwen3:4b at 4096 got only 2.8 of 3.6 GB onto the GPU."""
    if not card:
        return None
    ours = sum(int(m.get("vram_bytes") or 0) for m in loaded)
    others = max(0, int(card.get("used_bytes", 0)) - ours)
    return max(0, int(card["total_bytes"]) - others)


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
    layers //= get(".full_attention_interval") or 1   # qwen3.5: only every fourth layer keeps something for each token
    return 2 * layers * kv_heads * head_dim * 2


def estimate_bytes(weights: int, kv_per_token: int, num_ctx: int) -> int:
    return weights + kv_per_token * num_ctx + OVERHEAD_BYTES


def plan(weights: int, kv_per_token: int | None, vram_total: int | None, max_ctx: int | None = None,
         current_ctx: int | None = None, ram: int | None = None) -> dict[str, Any]:
    """Largest candidate context that fits in VRAM, or without a card in `ram` (bytes a model can use); 4096 is the
    fallback when anything is unknown. `fits` and `current_fits` speak of the card only."""
    result: dict[str, Any] = {"weights_bytes": weights, "vram_bytes": vram_total, "recommended_ctx": 4096,
                              "fits": None, "estimate_bytes": None, "current_fits": None, "reason": ""}
    if not vram_total and ram and kv_per_token and weights:
        fitting = [c for c in CANDIDATES if c <= min(max_ctx or CPU_CTX, CPU_CTX)
                   and estimate_bytes(weights, kv_per_token, c) <= ram - GB]   # 1 GB stays free for other programs
        best = max(fitting, default=CANDIDATES[0])
        result.update(recommended_ctx=best, estimate_bytes=estimate_bytes(weights, kv_per_token, best),
                      reason="chosen for this computer's memory; a processor reads long texts slowly, so more is rarely better")
        return result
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


def detect_avx2(cpuinfo: str = "/proc/cpuinfo") -> bool | None:
    """True/False if the CPU has AVX2 (CPU inference is several times slower without it); None if unknown."""
    import sys
    if sys.platform == "win32":
        import ctypes
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))   # 40 = PF_AVX2_INSTRUCTIONS_AVAILABLE
    try:
        with open(cpuinfo, encoding="utf-8") as f:
            for line in f:
                if line.startswith("flags"):
                    return "avx2" in line.split(":", 1)[1].split()
    except OSError:
        pass
    return None   # macOS or no /proc: make no claim


def detect_memory() -> dict[str, int] | None:
    """Total and available system RAM in bytes (Windows: GlobalMemoryStatusEx; Linux: /proc/meminfo)."""
    import sys
    if sys.platform == "win32":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return {"total_bytes": int(status.ullTotalPhys), "available_bytes": int(status.ullAvailPhys)}
    try:
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                key, value = line.split(":", 1)
                info[key] = int(value.split()[0]) * 1024
        return {"total_bytes": info["MemTotal"], "available_bytes": info.get("MemAvailable", info.get("MemFree", 0))}
    except (OSError, KeyError, ValueError):
        return None


def detect_disk(path) -> dict[str, int] | None:
    """Free and total space on the drive holding path."""
    try:
        usage = shutil.disk_usage(path)
        return {"total_bytes": int(usage.total), "free_bytes": int(usage.free)}
    except OSError:
        return None


def memory_advice(model_bytes: int, ram: dict[str, int] | None) -> str:
    """Plain warning when the model cannot load with the RAM that is free right now."""
    if not ram or not model_bytes:
        return ""
    need = int(model_bytes * 1.1)
    if ram["available_bytes"] < need:
        return (f"Only {ram['available_bytes'] / GB:.1f} GB of RAM is free; loading this model needs about "
                f"{need / GB:.1f} GB. Close other apps (browsers use the most) before starting a task.")
    return ""
