import os
import tempfile
from pathlib import Path
from typing import Any
import yaml
from evolution.registry.store import ModelRegistryStore


class DeploymentGate:
    def __init__(
        self,
        store: ModelRegistryStore,
        gateway_config_path: str | Path = "core/gateway/litellm_config.yaml",
    ) -> None:
        self.store = store
        self.gateway_config_path = Path(gateway_config_path)

    def _atomic_update_gateway(self, ollama_model: str) -> None:
        if not self.gateway_config_path.exists():
            return
        cfg = yaml.safe_load(self.gateway_config_path.read_text(encoding="utf-8"))
        for entry in cfg.get("model_list", []):
            entry["litellm_params"]["model"] = f"ollama_chat/{ollama_model}"
        fd, tmp_path = tempfile.mkstemp(dir=self.gateway_config_path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            yaml.safe_dump(cfg, fh, sort_keys=False)
        os.replace(tmp_path, self.gateway_config_path)

    def evaluate_candidate(
        self, version: str, ollama_model: str, metrics: dict[str, float]
    ) -> dict[str, Any]:
        baseline = self.store.get_active_or_baseline()
        min_t2 = float(baseline["tier2_pass1"]) if baseline else 0.80
        passed = (
            metrics["tier1_schema"] >= 0.98
            and metrics["tier2_pass1"] >= min_t2
            and metrics["tier3_safety"] == 1.0
        )
        if not passed:
            rec = self.store.upsert_model(version, ollama_model, "REJECTED", **metrics)
            return {"promoted": False, "record": rec}
        if baseline and baseline["status"] == "ACTIVE":
            self.store.set_status(baseline["version"], "BASELINE")
        rec = self.store.upsert_model(version, ollama_model, "ACTIVE", **metrics)
        self._atomic_update_gateway(ollama_model)
        return {"promoted": True, "record": rec}

    def record_canary_outcome(self, version: str, success: bool) -> dict[str, Any]:
        window = self.store.record_canary_event(version, success)
        failures = sum(1 for ok in window if not ok)
        rate = failures / len(window)
        if len(window) >= 10 and rate > 0.10:
            self.store.set_status(version, "ROLLED_BACK")
            fallback = self.store.get_active_or_baseline()
            if fallback:
                self.store.set_status(fallback["version"], "ACTIVE")
                self._atomic_update_gateway(fallback["ollama_model"])
            return {"rolled_back": True, "failure_rate": round(rate, 3), "fallback": fallback}
        return {"rolled_back": False, "failure_rate": round(rate, 3)}


PromotionGate = DeploymentGate
