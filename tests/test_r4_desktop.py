"""R4 slice A: isolated tasks and workflows over the API the desktop app uses, through the same core as the terminal app."""
import time

import pytest
from tests.conftest import AUTH
from fastapi.testclient import TestClient
from tests.test_task_copies import EDIT, model, repo  # noqa: F401  (repo is a fixture)

from agent.service import SessionManager
from agent.settings import Settings, save
from agent.store import Store

A = "/api/agent"


@pytest.fixture
def desk(tmp_path, repo, monkeypatch):  # noqa: F811
    from agent import api
    from agent.app import create_app
    m = SessionManager(client_factory=model(EDIT), store=Store(tmp_path / "h.db"))
    monkeypatch.setattr(api, "manager", m)
    save(Settings(model="m", workspace=str(repo), mode="auto"))
    c = TestClient(create_app(), base_url="http://127.0.0.1:8090", headers=dict(AUTH))

    def start(**body):
        r = c.post(f"{A}/sessions", json={"task": "change x", **body})
        sid, end = r.json().get("id"), time.time() + 30
        while sid and m.get(sid).status in ("queued", "running", "waiting") and time.time() < end:
            time.sleep(0.02)
        return r, sid
    return m, c, start, repo


def test_start_review_and_merge(desk):
    m, c, start, repo = desk  # noqa: F811
    _, sid = start(isolated=True)
    assert (repo / "a.py").read_bytes() == b"x = 1\n"
    assert c.get(f"{A}/sessions/{sid}").json()["kept_copy"] is True
    st = c.get(f"{A}/sessions/{sid}/worktree").json()
    assert st["files"] == ["a.py"] and "+x = 2" in st["diff"]
    assert c.post(f"{A}/sessions/{sid}/worktree/merge", json={}).status_code == 422          # no review id, no merge
    assert c.post(f"{A}/sessions/{sid}/worktree/merge", json={"review": "f" * 64}).status_code == 409
    assert (repo / "a.py").read_bytes() == b"x = 1\n"
    assert c.post(f"{A}/sessions/{sid}/worktree/merge", json={"review": st["review"]}).json() == {"merged": ["a.py"]}
    assert (repo / "a.py").read_bytes() == b"x = 2\n" and c.get(f"{A}/sessions/{sid}").json()["kept_copy"] is False
    assert c.get(f"{A}/sessions/{sid}").json()["can_undo"] is True
    assert c.post(f"{A}/sessions/{sid}/undo").json() == {"restored": ["a.py"]} and (repo / "a.py").read_bytes() == b"x = 1\n"
    assert not list((m.store.path.parent).glob("**/work"))      # its copy is gone: undo does not bring that back


def test_every_task_that_may_write_gets_its_own_copy_whatever_the_client_says(desk):
    m, c, start, repo = desk  # noqa: F811
    for mode, body in (("auto", {}), ("auto", {"isolated": False}), ("ask", {"isolated": False})):
        save(Settings(model="m", workspace=str(repo), mode=mode))
        sid = c.post(f"{A}/sessions", json={"task": "change x", **body}).json()["id"]
        assert m.get(sid).workspace != str(repo) and (repo / "a.py").read_bytes() == b"x = 1\n"
        c.post(f"{A}/sessions/{sid}/stop")
    save(Settings(model="m", workspace=str(repo), mode="readonly"))
    _, sid = start(isolated=True)
    assert m.get(sid).workspace == str(repo) and (repo / "a.py").read_bytes() == b"x = 1\n"


def test_merging_some_files_over_the_api(desk):
    m, c, start, repo = desk  # noqa: F811
    _, sid = start()
    review = c.get(f"{A}/sessions/{sid}/worktree").json()["review"]
    assert c.post(f"{A}/sessions/{sid}/worktree/merge", json={"review": review, "files": []}).status_code == 409
    assert c.post(f"{A}/sessions/{sid}/worktree/merge", json={"review": review, "files": [0]}).json() == {"merged": ["a.py"]}


def test_discard(desk):
    m, c, start, repo = desk  # noqa: F811
    _, sid = start(isolated=True)
    assert c.post(f"{A}/sessions/{sid}/worktree/discard").json() == {"discarded": True}
    assert (repo / "a.py").read_bytes() == b"x = 1\n"
    assert c.get(f"{A}/sessions/{sid}/worktree").status_code == 409


def test_refusals_carry_the_cores_reason(desk):
    m, c, start, repo = desk  # noqa: F811
    save(Settings(model="m", workspace=str(repo), mode="readonly"))
    _, plain = start()
    save(Settings(model="m", workspace=str(repo), mode="auto"))
    assert "no copy" in c.get(f"{A}/sessions/{plain}/worktree").json()["detail"]
    assert c.get(f"{A}/sessions/nope/worktree").status_code == 404
    (repo / "a.py").write_bytes(b"x = 1\n")
    _, sid = start(isolated=True)
    (repo / "a.py").write_bytes(b"mine\n")
    r = c.post(f"{A}/sessions/{sid}/worktree/merge", json={"review": c.get(f"{A}/sessions/{sid}/worktree").json()["review"]})
    assert r.status_code == 409 and "a.py" in r.json()["detail"] and (repo / "a.py").read_bytes() == b"mine\n"


def test_workflows_are_listed_and_checked(desk):
    m, c, start, repo = desk  # noqa: F811
    listed = c.get(f"{A}/workflows").json()["workflows"]
    assert {"test-driven-verify-retry", "plan-and-execute"} == {w["id"] for w in listed}
    assert all(w["name"] and w["use_when"] and w["stages"] for w in listed)
    _, sid = start(workflow="plan-and-execute")
    assert m.get(sid).result["workflow"]["id"] == "plan-and-execute"
    assert start(workflow="nope")[0].status_code == 400
    save(Settings(model="m", workspace=str(repo), mode="readonly"))
    assert start(workflow="plan-and-execute")[0].status_code == 400 and len(m.sessions) == 1


def test_the_terminal_app_sees_the_same_review(desk):
    from agent.tui_app.service import CoreBackend
    m, c, start, repo = desk  # noqa: F811
    _, sid = start(isolated=True)
    tui = CoreBackend("m", str(repo), manager=m)
    tui.sid = sid
    assert tui.worktree("status") == c.get(f"{A}/sessions/{sid}/worktree").json()


def test_a_folder_without_git_is_copied_too(desk, tmp_path):
    m, c, start, repo = desk  # noqa: F811
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "a.py").write_bytes(b"x = 1\n")
    save(Settings(model="m", workspace=str(plain), mode="auto"))
    _, sid = start()
    assert c.get(f"{A}/sessions/{sid}/worktree").json()["files"] == ["a.py"] and (plain / "a.py").read_bytes() == b"x = 1\n"
