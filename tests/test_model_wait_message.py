"""Waiting for the model" is shown only when the task really waits for it (GUI test 2026-12-18: it showed on every
task, worded as if another task held the model)."""
import time

from tests.test_d038_safeguards import _settings, _wait, mgr  # noqa: F401  (mgr is a fixture)

WAIT = "waiting for the model to be free"


def _infos(m, sid):
    return [e["message"] for e in m.get(sid).events if e["kind"] == "info"]


def test_no_wait_message_when_the_model_is_free(mgr, tmp_path) -> None:
    s = mgr.start("WRITE a.txt", _settings(tmp_path / "w", mode="auto"))
    _wait(mgr, s.id, {"done", "needs_review", "failed"})
    assert WAIT not in _infos(mgr, s.id)


def test_wait_message_when_the_model_is_busy(mgr, tmp_path) -> None:
    assert mgr._lock.acquire(timeout=5)   # another task (or OMNI process) holds the model
    try:
        s = mgr.start("WRITE a.txt", _settings(tmp_path / "w", mode="auto"))
        end = time.time() + 10
        while WAIT not in _infos(mgr, s.id) and time.time() < end:
            time.sleep(0.02)
        assert WAIT in _infos(mgr, s.id) and mgr.get(s.id).status == "queued"
    finally:
        mgr._lock.release()
    _wait(mgr, s.id, {"done", "needs_review", "failed"})
    assert _infos(mgr, s.id).count(WAIT) == 1
