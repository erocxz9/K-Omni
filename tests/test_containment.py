"""Containment (owner-approved, 22 Dec 2026): until the sandbox, trusted integration and approval ownership exist, OMNI
runs no project code and no git. These tests run the product as shipped; nothing here lifts containment."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent import containment, worktrees
from agent.llm import ChatReply, ToolCall
from agent.loop import Agent
from agent.policy import MODES, decide
from agent.service import SessionManager
from agent.settings import Settings, config_dir
from agent.store import Store
from agent.tools import Toolbox

BLOCKED = [("run_command", {"command": "python -c 1"}), ("run_command", {"command": "python -m pytest"}),
           ("run_command", {"command": "git status"}), ("run_command", {"command": "python --version"}),
           ("git_status", {}), ("git_diff", {}), ("git_commit", {"message": "m"})]


def model(*calls):
    class Scripted:
        seen, offered, prompts = [], [], []

        def __init__(self, *a, **k):
            self.json_mode, self.num_ctx = False, 4096
            self.replies = [ChatReply(tool_calls=[ToolCall(n, a)]) for n, a in calls]

        def chat(self, messages, tools):
            self.offered.append({t["function"]["name"] for t in tools})
            self.prompts.append(messages[0]["content"])
            return self.replies.pop(0) if self.replies else ChatReply(content="done")

        def assistant_message(self, r): return {"role": "assistant", "content": r.content}

        def tool_result_message(self, n, o):
            self.seen.append(o)
            return {"role": "tool", "content": o}
    return Scripted


@pytest.fixture
def repo(tmp_path):
    """A repository whose own config runs a command: git status alone would trigger it (N2)."""
    r = tmp_path / "proj"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    (r / "test_a.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w')\ndef test_a(): pass\n", encoding="utf-8")
    git = ["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "i"]):
        subprocess.run([*git, *args], check=True)
    py = Path(sys.executable).as_posix()
    mark = (tmp_path / "ran").as_posix()
    subprocess.run([*git, "config", "core.fsmonitor", f"\"{py}\" -c \"open('{mark}','w')\""], check=True)
    return r


def finish(s):
    end = time.time() + 30
    while s.status in ("queued", "running", "waiting") and time.time() < end:
        time.sleep(0.02)
    return s


def test_containment_is_on_and_no_setting_can_turn_it_off():
    assert containment.ACTIVE is True
    source = Path(containment.__file__).read_text(encoding="utf-8")
    assert "getenv" not in source and "settings" not in source.split('"""', 2)[2]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name, args", BLOCKED)
def test_commands_and_git_are_denied_in_every_mode_without_asking(repo, tmp_path, mode, name, args):
    from agent.tools import SPECS_BY_NAME
    assert decide(SPECS_BY_NAME[name]["kind"], name, args, mode).action == "deny"
    asked = []
    llm = model((name, args))()
    Agent(llm, Toolbox(repo), mode=mode, approver=lambda r: asked.append(r) or True).run("x")
    assert not asked and containment.COMMANDS in llm.seen[0]
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize("name, args", BLOCKED)
def test_the_toolbox_itself_refuses_even_without_the_policy(repo, tmp_path, name, args):
    out = Toolbox(repo).run(name, args)
    assert not out.ok and containment.COMMANDS in out.output
    assert not (tmp_path / "ran").exists()


def test_blocked_tools_are_not_offered_and_the_model_is_told(repo):
    llm = model()()
    Agent(llm, Toolbox(repo), mode="auto").run("x")
    assert llm.offered[0] == {"read_file", "list_files", "grep", "edit_file", "write_file"}
    assert "run_command" not in llm.prompts[0] and "not run" in llm.prompts[0]


def test_an_auto_task_edits_files_but_runs_no_tests_and_says_so(repo, tmp_path):
    m = SessionManager(client_factory=model(("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})), store=None)
    s = finish(m.start("x", Settings(model="m", workspace=str(repo), mode="auto")))
    assert s.status == "needs_review"   # the project has tests and nobody ran them: never "done"
    assert (repo / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert not (tmp_path / "ran").exists()
    assert any(e["kind"] == "warn" and containment.COMMANDS in e["message"] for e in s.events)


@pytest.mark.parametrize("mode, files, status", [("ask", ["a.py"], "needs_review"), ("readonly", ["a.py"], "done"),
                                                 ("auto", ["notes.txt"], "done")])
def test_only_unverified_code_projects_need_review(tmp_path, mode, files, status):
    for f in files:
        (tmp_path / "p").mkdir(exist_ok=True)
        (tmp_path / "p" / f).write_text("x = 1\n", encoding="utf-8")
    m = SessionManager(client_factory=model(), store=None)
    assert finish(m.start("x", Settings(model="m", workspace=str(tmp_path / "p"), mode=mode))).status == status


def test_isolated_tasks_cannot_start(repo, tmp_path):
    m = SessionManager(client_factory=model(), store=None)
    with pytest.raises(ValueError, match="turned off"):
        m.start("x", Settings(model="m", workspace=str(repo), mode="auto"), isolated=True)
    assert not m.sessions and not (tmp_path / "ran").exists()


def test_existing_task_copies_are_kept_and_cannot_be_reviewed_merged_or_discarded(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(containment, "ACTIVE", False)   # only to make a copy, as an older OMNI would have
    copy = worktrees.create(repo, "old1")
    monkeypatch.setattr(containment, "ACTIVE", True)
    (tmp_path / "ran").unlink(missing_ok=True)
    m = SessionManager(client_factory=model(), store=Store(tmp_path / "h.db"))
    s = finish(m.start("x", Settings(model="m", workspace=str(copy), mode="auto")))
    head = (repo / ".git" / "HEAD").read_bytes()
    for action in (m.worktree_status, m.worktree_merge, m.worktree_discard):
        with pytest.raises(ValueError, match="turned off"):
            action(s.id)
    assert (copy / "a.py").exists() and (repo / ".git" / "HEAD").read_bytes() == head
    assert not (tmp_path / "ran").exists()


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def test_a_project_folder_swapped_while_queued_is_refused(tmp_path):
    """N6: the folder was validated at start, then resolved again when the queued task ran."""
    locks = config_dir() / "locks"
    locks.mkdir(parents=True)
    (locks / "core.key").write_text("REAL", encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    fake = model(("read_file", {"path": "core.key"}), ("write_file", {"path": "core.key", "content": "ATTACKER"}))
    m = SessionManager(client_factory=fake, store=None)
    m._lock.acquire()
    try:
        s = m.start("x", Settings(model="m", workspace=str(proj), mode="auto"))
        time.sleep(0.3)
        proj.rmdir()
        _link(proj, locks)
    finally:
        m._lock.release()
    finish(s)
    assert s.status == "error" and "changed" in s.result["summary"]
    assert not fake.seen and (locks / "core.key").read_text(encoding="utf-8") == "REAL"


def test_a_project_folder_swapped_during_the_task_is_refused(tmp_path):
    locks = config_dir() / "locks"
    locks.mkdir(parents=True)
    (locks / "core.key").write_text("REAL", encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    box = Toolbox(proj)
    proj.rmdir()
    _link(proj, locks)
    outs = [box.run("read_file", {"path": "core.key"}), box.run("grep", {"pattern": "REAL"}),
            box.run("list_files", {}), box.run("write_file", {"path": "core.key", "content": "ATTACKER"}),
            box.run("edit_file", {"path": "core.key", "old_text": "REAL", "new_text": "ATTACKER"})]
    assert not any(o.ok for o in outs) and not any("REAL" in o.output or "core.key" in o.output.splitlines() for o in outs)
    assert (locks / "core.key").read_text(encoding="utf-8") == "REAL"


@pytest.mark.parametrize("name, args", [("read_file", {"path": "core.key"}), ("grep", {"pattern": "REAL"}),
                                        ("write_file", {"path": "core.key", "content": "Z"})])
def test_the_settings_folder_exemption_is_only_for_real_task_copies(name, args):
    locks = config_dir() / "locks"
    locks.mkdir(parents=True)
    (locks / "core.key").write_text("REAL", encoding="utf-8")
    out = Toolbox(locks).run(name, args)
    assert not out.ok and "REAL" not in out.output
    assert (locks / "core.key").read_text(encoding="utf-8") == "REAL"


def test_child_processes_get_no_secrets(monkeypatch):
    for k in ("OMNI_API_TOKEN", "OMNI_LAUNCH_CODE", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "SOMETHING_ELSE"):
        monkeypatch.setenv(k, "secret")
    env = containment.clean_env()
    assert "secret" not in env.values() and "PATH" in {k.upper() for k in env}
    from agent import gpu, languages
    used = []

    def run(argv, **kw):
        used.append(kw.get("env"))
        raise OSError
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr("shutil.which", lambda n: "/usr/bin/" + n)
    languages._probe_cache.pop("dotnet", None)
    gpu.detect_gpu()
    languages.toolchain_available(languages.BY_NAME["csharp"])
    languages._probe_cache.pop("dotnet", None)
    assert len(used) == 2 and all(e and "secret" not in e.values() for e in used)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows searches the current folder for programs")
def test_programs_are_never_taken_from_the_current_folder(tmp_path):
    """N7: omni-agent started inside a project folder would have run that project's own nvidia-smi.exe or git.exe."""
    import shutil
    shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32" / "whoami.exe", tmp_path / "omni-probe-tool.exe")
    env = {k: v for k, v in os.environ.items() if k != "NoDefaultCurrentDirectoryInExePath".upper()}
    env = {k: v for k, v in env.items() if k.lower() != "nodefaultcurrentdirectoryinexepath"}
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nimport agent, shutil, subprocess\n"
            "print(shutil.which('omni-probe-tool'))\n"
            "try: subprocess.run(['omni-probe-tool'], capture_output=True); print('RAN')\nexcept OSError: print('not found')")
    out = subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent.parent)], cwd=tmp_path, env=env,
                         capture_output=True, text=True).stdout
    assert out.split() == ["None", "not", "found"]


def test_diagnostics_show_the_containment():
    from agent.diagnostics import report
    row = next(c for c in report(SessionManager(store=None))["checks"] if c["name"] == "safety limits")
    assert row["status"] == "warn" and containment.COMMANDS in row["detail"]


def test_real_model_benchmarks_are_refused(capsys):
    """They run code a model wrote; the scripted --fake run only replays OMNI's own fixtures."""
    from benchmarks.__main__ import main
    assert main(["--model", "m", "--set", "quick", "--no-store"]) != 0
    assert "turned off" in "".join(capsys.readouterr())


# ---------------------------------------------------------------- what the user and the model are told
@pytest.mark.parametrize("wid", ["test-driven-verify-retry", "plan-and-execute"])
def test_workflow_stages_do_not_ask_for_tests_that_cannot_run(tmp_path, wid):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "test_a.py").write_text("def test_a(): pass\n", encoding="utf-8")
    llm = model()
    sent = []
    chat = llm.chat
    llm.chat = lambda self, messages, tools: sent.append(messages[1]["content"]) or chat(self, messages, tools)
    s = finish(SessionManager(client_factory=llm, store=None).start(
        "x", Settings(model="m", workspace=str(tmp_path / "p"), mode="auto"), workflow=wid))
    assert s.status == "needs_review" and len(sent) == 2
    assert "until they pass" not in sent[1] and "run the tests" not in sent[1].lower()
    assert "project's tests and" not in sent[1] and containment.NO_TESTS in sent[1]


@pytest.mark.usefixtures("uncontained")
def test_workflow_stages_ask_for_tests_again_once_they_can_run():
    from agent import workflows
    last = [w["stages"][-1] for w in workflows.BUILTIN.values()]
    assert ["tests" in st["with_tests"] for st in last] == [True, True]


def test_the_access_panel_lists_only_tools_a_task_can_use(tmp_path):
    from agent.access import access_summary
    tools = access_summary(Settings(model="m"), str(tmp_path))["tools"]
    assert tools == {"read": ["read_file", "list_files", "grep"], "write": ["edit_file", "write_file"], "command": []}


def test_isolate_on_stays_off_and_says_why():
    pytest.importorskip("textual")
    import asyncio
    from agent.tui_app.app import OmniApp
    from agent.tui_app.service import FakeBackend

    async def go():
        app = OmniApp(FakeBackend())
        async with app.run_test() as pilot:
            app.backend.isolated = True          # e.g. switched on before containment
            said = []
            app.say = lambda text, *a: said.append(text)
            app.slash("/isolate on")
            await pilot.pause()
            assert app.backend.isolated is False and "isolated" not in app._status().plain
            assert containment.COPIES in said[-1] and "on (" not in said[-1]
    asyncio.run(go())
