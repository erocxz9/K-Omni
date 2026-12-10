"""Finding 1: the audit hash chain stays intact when two Store objects (two processes in real use: the desktop app and
a terminal app) append to the same database at the same time."""
import threading

import pytest

from agent.store import Store


def test_two_stores_appending_at_once_keep_one_intact_chain(tmp_path):
    db = tmp_path / "omni.db"
    a, b = Store(db), Store(db)
    start = threading.Barrier(2)

    def write(store, who):
        start.wait()
        for i in range(50):
            store.audit(f"s-{who}", "tool_call", "edit_file", "requested", {"i": i})

    threads = [threading.Thread(target=write, args=(s, n)) for s, n in ((a, "a"), (b, "b"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    v = Store(db).verify_audit()
    assert v["ok"], v
    assert v["rows"] == 100
    assert len(a.audit_entries("s-a")) == 50 and len(a.audit_entries("s-b")) == 50


def test_failed_append_rolls_back_and_leaves_the_chain_usable(tmp_path, monkeypatch):
    st = Store(tmp_path / "omni.db")
    st.audit("s", "tool_call", "read_file", "requested")
    import agent.store as store_mod

    def boom(*a, **k):
        raise RuntimeError("hash failed")
    monkeypatch.setattr(store_mod, "audit_hash", boom)
    with pytest.raises(RuntimeError):
        st.audit("s", "tool_call", "read_file", "requested")
    monkeypatch.undo()
    st.audit("s", "tool_call", "read_file", "requested")     # the write lock was released by the rollback
    v = st.verify_audit()
    assert v["ok"] and v["rows"] == 2
