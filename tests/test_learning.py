import pytest

pytest.importorskip("sqlite_utils", reason="legacy module: install the legacy extra")
from learning.racd.distiller import distill_dpo_dataset, record_explicit_feedback
from learning.rlhf.dpo_trainer import prepare_remote_dpo_bundle
from learning.traces.collector import TraceCollector


def test_trace_distillation_and_remote_dpo_bundle(tmp_path) -> None:
    collector = TraceCollector(db_path=tmp_path / "traces.db")
    collector.record_trace("gobuster", "Build gobuster", "FROM kali\nRUN bad", success=False, error_log="exit 1")
    collector.record_trace("gobuster", "Build gobuster", "FROM kali\nRUN apt install -y gobuster", success=True)

    jsonl_path = tmp_path / "dpo.jsonl"
    count = distill_dpo_dataset(collector, output_jsonl=jsonl_path)
    assert count == 1

    manifest = prepare_remote_dpo_bundle(dataset_path=jsonl_path, bundle_dir=tmp_path / "bundle")
    assert manifest["num_pairs"] == 1
    assert manifest["target_runtime"] == "remote_gpu_only"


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
