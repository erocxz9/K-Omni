"""Audit item 1: no false `done`.

- Kali repro (2026-12-10): qwen2.5-coder:1.5b answered the task "v" with text that was only tool-call JSON; nothing ran
  and the session ended `done`. Such a reply is empty, not an answer.
- Ask mode: a run that edits nothing and was never checked by the project tests must not claim `done`.
"""
import pytest
from agent.demo import create_demo_project
from agent.languages import detect
from agent.llm import ChatReply
from agent.loop import Agent, clean_answer
from agent.service import project_verifier
from agent.tools import Toolbox

KALI_REPLY = '{"name": "read_file", "arguments": {"path":"calc.py"}} {"name": "read_file", "arguments": {"path":"test_calc.py"}}'


class Scripted:
    json_mode, num_ctx = False, 4096

    def __init__(self, replies):
        self.replies = list(replies)

    def chat(self, messages, tools):
        return self.replies.pop(0) if self.replies else ChatReply(content="(out of script)")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "content": output}


def test_tool_call_text_only_reply_ends_error_not_done(tmp_path):
    agent = Agent(Scripted([ChatReply(content=KALI_REPLY)] * 3), Toolbox(tmp_path), mode="auto")
    assert agent.run("v").status == "error"


def test_tool_call_text_then_real_answer_is_done(tmp_path):
    agent = Agent(Scripted([ChatReply(content=KALI_REPLY), ChatReply(content="Here is the answer.")]),
                  Toolbox(tmp_path), mode="auto")
    r = agent.run("explain")
    assert r.status == "done" and r.summary == "Here is the answer."


def test_prose_that_mentions_json_is_kept():
    text = 'Use a config like {"name": "x"} inside your file, then run it.'
    assert clean_answer(text) == text


@pytest.mark.usefixtures("uncontained")
def test_ask_mode_unedited_unverified_claim_is_needs_review(tmp_path):
    create_demo_project(tmp_path)  # failing tests
    box = Toolbox(tmp_path)
    agent = Agent(Scripted([ChatReply(content="All fixed.")]), box, mode="ask", approver=lambda req: False,
                  verifier=project_verifier(box, detect(tmp_path)))
    r = agent.run("fix the tests")
    assert r.status == "needs_review"


def test_ask_mode_without_test_command_still_done(tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    agent = Agent(Scripted([ChatReply(content="It is a notes file.")]), Toolbox(tmp_path), mode="ask")
    assert agent.run("what is this?").status == "done"
