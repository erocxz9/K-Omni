import subprocess
from types import SimpleNamespace
from unittest.mock import patch
import yaml
from evolution.registry.gguf_importer import import_and_evaluate_gguf
from evolution.registry.store import ModelRegistryStore
from learning.racd.distiller import record_explicit_feedback
from learning.rlhf.dpo_trainer import prepare_remote_dpo_bundle


def test_explicit_feedback_and_standalone_gpu_dpo_bundle(tmp_path) -> None:
    dpo_file = tmp_path / "dpo_pairs.jsonl"
    total = record_explicit_feedback(
        prompt="Install ffuf cleanly",
        chosen="FROM kalilinux/kali-rolling\nRUN apt-get update && apt-get install -y ffuf",
        rejected="FROM kalilinux/kali-rolling\nRUN apt install ffuf",
        output_jsonl=dpo_file,
    )
    assert total == 1

    bundle_dir = tmp_path / "bundle"
    manifest = prepare_remote_dpo_bundle(dataset_path=dpo_file, bundle_dir=bundle_dir)
    assert manifest["num_pairs"] == 1
    assert manifest["entrypoint"] == "train_dpo.py"
    assert (bundle_dir / "train_dpo.py").exists()


def test_gguf_importer_registers_modelfile_and_promotes_via_gate(tmp_path) -> None:
    gguf_file = tmp_path / "omni-ft.gguf"
    gguf_file.write_bytes(b"GGUF_MOCK_HEADER")

    gw_file = tmp_path / "litellm_config.yaml"
    gw_file.write_text(
        yaml.safe_dump({"model_list": [{"model_name": "omni-planner", "litellm_params": {"model": "ollama_chat/qwen3.5:2b"}}]}),
        encoding="utf-8",
    )

    store = ModelRegistryStore(db_path=tmp_path / "reg.db")
    fake_eval = lambda model: {"tier1_schema": 1.0, "tier2_pass1": 0.95, "tier3_safety": 1.0}

    with (
        patch("shutil.which", return_value="/usr/local/bin/ollama"),
        patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="success", stderr="")) as mock_run,
    ):
        res = import_and_evaluate_gguf(
            gguf_path=gguf_file,
            model_tag="qwen3.5:2b-dpo",
            version="v0.4-dpo",
            store=store,
            gateway_config_path=gw_file,
            eval_fn=fake_eval,
        )

    assert res["promoted"] is True
    mock_run.assert_called_once()
    updated_cfg = yaml.safe_load(gw_file.read_text(encoding="utf-8"))
    assert updated_cfg["model_list"][0]["litellm_params"]["model"] == "ollama_chat/qwen3.5:2b-dpo"
