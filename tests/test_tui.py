"""Tests for the interactive terminal app (agent/tui.py) and the honest final status. No model or network."""
import pytest
import sys
import tempfile
import unittest
from pathlib import Path

from agent.loop import Agent
from agent.tools import Toolbox
from tests.test_agent import ScriptedLLM, call
from agent.llm import ChatReply


def failing_project() -> Path:
    root = Path(tempfile.mkdtemp(prefix="omni-tui-"))
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (root / "test_calc.py").write_text("from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
                                       encoding="utf-8")
    return root


class HonestStatusTests(unittest.TestCase):
    @pytest.mark.usefixtures("uncontained")
    def test_failed_last_test_run_is_not_done(self) -> None:
        root = failing_project()
        llm = ScriptedLLM([call("run_command", command=f"{sys.executable} -m pytest -q"),
                           ChatReply(content="Fixed, tests pass.")])
        result = Agent(llm, Toolbox(root), mode="auto").run("fix it")
        self.assertEqual(result.status, "needs_review")

    def test_passing_last_test_run_is_done(self) -> None:
        root = failing_project()
        llm = ScriptedLLM([call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                           call("run_command", command=f"{sys.executable} -m pytest -q"),
                           ChatReply(content="Fixed.")])
        result = Agent(llm, Toolbox(root), mode="auto").run("fix it")
        self.assertEqual(result.status, "done")


class Scripted(ScriptedLLM):
    def __init__(self, replies):
        super().__init__(replies)
        self.tools_seen = []

    def chat(self, messages, tools):
        self.tools_seen.append(tools)
        return super().chat(messages, tools)


def session(lines, llm=None, **kw):
    from agent.tui import Session
    out, feed = [], iter(lines)

    def read(_prompt):
        try:
            return next(feed)
        except StopIteration:
            raise EOFError

    s = Session(kw.pop("workspace", failing_project()), model="m", read=read, write=out.append, color=False,
                client_factory=lambda *a, **k: llm, **kw)
    s.loop()
    return s, "\n".join(out)


class SessionTests(unittest.TestCase):
    @pytest.mark.usefixtures("uncontained")
    def test_task_mode_edits_with_approval(self) -> None:
        llm = Scripted([call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                        ChatReply(content="Fixed.")])
        s, out = session(["fix it", "y"], llm)
        self.assertIn("a + b", (s.workspace / "calc.py").read_text(encoding="utf-8"))
        self.assertIn("done", out)

    def test_declined_approval_blocks_the_edit(self) -> None:
        llm = Scripted([call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                        ChatReply(content="Ok.")])
        s, _ = session(["fix it", "n"], llm)
        self.assertIn("a - b", (s.workspace / "calc.py").read_text(encoding="utf-8"))

    def test_readonly_mode_blocks_writes(self) -> None:
        llm = Scripted([call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                        ChatReply(content="Ok.")])
        s, out = session(["/mode readonly", "fix it"], llm)
        self.assertIn("a - b", (s.workspace / "calc.py").read_text(encoding="utf-8"))
        self.assertIn("blocked", out)

    def test_chat_mode_sends_no_tools(self) -> None:
        llm = Scripted([ChatReply(content="Hello there.")])
        s, out = session(["/chat", "hi"], llm)
        self.assertEqual(llm.tools_seen, [[]])
        self.assertIn("Hello there.", out)
        self.assertEqual(len(s.chat_history), 2)

    def test_slash_commands_change_state(self) -> None:
        other = failing_project()
        s, out = session(["/model qwen", "/mode auto", f"/workspace {other}", "/task", "/status", "/nope", "/quit",
                          "never read"])
        self.assertEqual((s.model, s.mode, s.workspace), ("qwen", "auto", other.resolve()))
        self.assertIn("no task run yet", out)
        self.assertIn("unknown command /nope", out)
        self.assertFalse(s.running)

    def test_bad_mode_and_folder_are_rejected(self) -> None:
        s, out = session(["/mode yolo", "/workspace /no/such/dir"])
        self.assertEqual(s.mode, "ask")
        self.assertIn("not a folder", out)

    def test_ctrl_c_cancels_the_model_request(self) -> None:
        import signal
        from agent.llm import LLMCancelled

        class Slow(Scripted):
            cancel = None

            def chat(self, messages, tools):
                import time
                signal.raise_signal(signal.SIGINT)  # the user presses Ctrl+C while the model is working
                end = time.monotonic() + 5          # the request runs on the core's worker thread; the handler runs
                while time.monotonic() < end:       # on the main thread, so the cancel arrives a moment later
                    if self.cancel is not None and self.cancel.is_set():
                        raise LLMCancelled("stopped by the user")
                    time.sleep(0.01)
                raise AssertionError("Ctrl+C did not reach the request's cancel event")

        llm = Slow([])
        _, out = session(["fix it"], llm)
        self.assertTrue(llm.cancel.is_set())
        self.assertIn("stopped", out)

    def test_wrong_fix_is_caught_by_the_project_tests(self) -> None:
        llm = Scripted([call("edit_file", path="calc.py", old_text="a - b", new_text="a * b")]
                       + [ChatReply(content="Fixed, tests pass.")] * 5)
        s, out = session(["/mode auto", "fix it"], llm)
        self.assertEqual(s.last.status, "needs_review")

    def test_unchanged_project_is_flagged(self) -> None:
        _, out = session(["fix it"], Scripted([ChatReply(content="I fixed it.")]))
        self.assertIn("no files were changed", out)

    def test_default_output_hides_internals(self) -> None:
        llm = Scripted([call("read_file", path="calc.py"),
                        call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                        ChatReply(content="Fixed the sign in add().")])
        _, out = session(["/mode auto", "fix it"], llm)
        for hidden in ("step 1", '"old_text"', "tok/s", "asking the model", "return a - b"):
            self.assertNotIn(hidden, out)
        self.assertIn("Read calc.py", out)
        self.assertIn("Edited calc.py", out)
        self.assertIn("Fixed the sign in add().", out)

    def test_final_answer_drops_raw_tool_call_text(self) -> None:
        from agent.tui import clean_answer
        raw = 'Fixed it.\n{"name": "read_file", "arguments": {"path": "a"}}\n</tool_call>\nAll good.'
        self.assertEqual(clean_answer(raw), "Fixed it.\nAll good.")

    def test_tool_response_blocks_are_dropped(self) -> None:
        from agent.tui import clean_answer
        raw = "<tool_response>\nThe user declined this action.\n</tool_response>\nI could not apply the fix."
        self.assertEqual(clean_answer(raw), "I could not apply the fix.")

    def test_declined_edit_is_not_shown_as_edited(self) -> None:
        llm = Scripted([call("edit_file", path="calc.py", old_text="a - b", new_text="a + b"),
                        ChatReply(content="Ok.")])
        _, out = session(["fix it", "n"], llm)
        self.assertIn("Edit calc.py — declined", out)
        self.assertNotIn("Edited calc.py", out)

    def test_verbose_shows_internals(self) -> None:
        llm = Scripted([call("read_file", path="calc.py"), ChatReply(content="ok")])
        _, out = session(["/verbose", "fix it"], llm)
        self.assertIn("step 1", out)

    def test_no_colour_codes_when_disabled(self) -> None:
        _, out = session(["/help"])
        self.assertNotIn("\033[", out)
        self.assertIn("/gui", out)


if __name__ == "__main__":
    unittest.main()
