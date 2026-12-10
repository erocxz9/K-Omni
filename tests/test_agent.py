"""Offline tests for the agent core (Phase 1). Standard library only; no model or network needed."""
import argparse
import json
import os
import threading
import subprocess
import sys
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from agent import cli
from agent.commands import parse_command
from agent.demo import DEMO_TASK, create_demo_project
from agent.llm import ChatReply, LLMError, OllamaClient, ToolCall, ToolsUnsupported, parse_json_reply, strip_think
from agent.loop import Agent, ApprovalRequest, compact_messages
from agent.policy import decide
from agent.schema import validate_args
from agent.tools import SPECS_BY_NAME, TOOL_SPECS, Toolbox


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.box = Toolbox(self.root)


class ToolboxTests(TempDirCase):
    def test_read_list_and_grep(self) -> None:
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
        (self.root / "notes.txt").write_text("hello world\n", encoding="utf-8")
        (self.root / "__pycache__").mkdir()
        (self.root / "__pycache__" / "x.py").write_text("hello", encoding="utf-8")
        self.assertIn("return 1", self.box.run("read_file", {"path": "src/a.py"}).output)
        listed = self.box.run("list_files", {"pattern": "*.py"}).output
        self.assertEqual(listed, "src/a.py")
        grep = self.box.run("grep", {"pattern": "HELLO", "ignore_case": True}).output
        self.assertIn("src/a.py:1:", grep)
        self.assertIn("notes.txt:1:", grep)
        self.assertNotIn("__pycache__", grep)
        self.assertFalse(self.box.run("grep", {"pattern": "("}).ok)

    def test_edit_requires_exactly_one_match(self) -> None:
        target = self.root / "f.py"
        target.write_text("x = 1\ny = 1\n", encoding="utf-8")
        many = self.box.run("edit_file", {"path": "f.py", "old_text": "= 1", "new_text": "= 2"})
        self.assertFalse(many.ok)
        self.assertIn("matches 2 places", many.output)
        none = self.box.run("edit_file", {"path": "f.py", "old_text": "z = 9", "new_text": "z = 0"})
        self.assertFalse(none.ok)
        self.assertIn("x = 1", none.output)  # the real file content is returned for the retry
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 1\ny = 1\n")
        ok = self.box.run("edit_file", {"path": "f.py", "old_text": "x = 1", "new_text": "x = 5"})
        self.assertTrue(ok.ok)
        self.assertEqual(target.read_text(encoding="utf-8"), "x = 5\ny = 1\n")

    def test_edit_keeps_windows_line_endings(self) -> None:
        target = self.root / "w.txt"
        target.write_bytes(b"one\r\ntwo\r\nthree\r\n")
        res = self.box.run("edit_file", {"path": "w.txt", "old_text": "two\nthree", "new_text": "2\nthree"})
        self.assertTrue(res.ok, res.output)
        self.assertEqual(target.read_bytes(), b"one\r\n2\r\nthree\r\n")

    def test_undo_restores_byte_identical_files(self) -> None:
        a = self.root / "a.txt"
        a.write_bytes(b"original\r\n")
        self.box.run("edit_file", {"path": "a.txt", "old_text": "original", "new_text": "changed"})
        self.box.run("write_file", {"path": "new.txt", "content": "hi"})
        self.assertEqual(sorted(self.box.changed), ["a.txt", "new.txt"])
        self.assertTrue(any((self.root / ".omni" / "backups").rglob("a.txt")))
        self.box.undo_all()
        self.assertEqual(a.read_bytes(), b"original\r\n")
        self.assertFalse((self.root / "new.txt").exists())

    def test_protected_folders_cannot_be_written(self) -> None:
        for rel in (".git/config", ".omni/x.txt"):
            self.assertFalse(self.box.run("write_file", {"path": rel, "content": "x"}).ok)

    def test_every_path_escape_is_blocked(self) -> None:
        outside = self.base / "secret.txt"
        outside.write_text("secret", encoding="utf-8")
        bad_paths = ["../secret.txt", str(outside), "..", "sub/../../secret.txt", "/"]
        for path in bad_paths:
            for name, args in (("read_file", {"path": path}),
                               ("write_file", {"path": path, "content": "x"}),
                               ("edit_file", {"path": path, "old_text": "a", "new_text": "b"}),
                               ("grep", {"pattern": "secret", "path": path}),
                               ("git_diff", {"path": path})):
                res = self.box.run(name, args)
                self.assertFalse(res.ok, f"{name} {path} was not blocked: {res.output}")
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret")
        for pattern in ("../*", "../../**/*", "/etc/*"):
            self.assertFalse(self.box.run("list_files", {"pattern": pattern}).ok)
        self.assertNotIn("secret", self.box.run("grep", {"pattern": "secret"}).output)

    @unittest.skipIf(os.name == "nt", "symlinks need extra privileges on Windows")
    def test_symlink_escape_is_blocked(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "s.txt").write_text("secret", encoding="utf-8")
        os.symlink(outside, self.root / "link")
        self.assertFalse(self.box.run("read_file", {"path": "link/s.txt"}).ok)
        self.assertFalse(self.box.run("write_file", {"path": "link/new.txt", "content": "x"}).ok)

    def test_run_command_and_timeout(self) -> None:
        ok = self.box.run("run_command", {"command": 'python -c "print(42)"'})
        self.assertIn("exit code 0", ok.output)
        self.assertIn("42", ok.output)
        slow = self.box.run("run_command", {"command": 'python -c "import time; time.sleep(5)"', "timeout": 1})
        self.assertFalse(slow.ok)
        self.assertIn("timed out", slow.output)
        self.assertFalse(self.box.run("run_command", {"command": "no-such-program-xyz"}).ok)

    def test_git_tools(self) -> None:
        self.assertFalse(self.box.run("git_status", {}).ok)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "a.txt").write_text("one\n", encoding="utf-8")
        self.assertIn("a.txt", self.box.run("git_status", {}).output)
        self.box.run("write_file", {"path": "b.txt", "content": "two\n"})
        committed = self.box.run("git_commit", {"message": "add files"})
        self.assertTrue(committed.ok, committed.output)
        log = subprocess.run(["git", "log", "--oneline"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertIn("add files", log)
        tracked = subprocess.run(["git", "ls-files"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertNotIn(".omni", tracked)


class PolicyTests(unittest.TestCase):
    def test_unsafe_commands_are_always_denied(self) -> None:
        cmds = ["rm -rf /", "del /s *.*", "powershell -c whoami", "curl http://example.com", "git push origin main",
                "git reset --hard", "pip install requests", "python -m pip install requests", "cmd /c dir",
                "bash -c ls", "ls | sh", "echo a && echo b", "cat x > y", "sudo ls", "npm install"]
        for mode in ("ask", "auto", "readonly"):
            for cmd in cmds:
                self.assertEqual(decide("command", "run_command", {"command": cmd}, mode).action, "deny", (mode, cmd))

    @unittest.skipUnless(os.name == "nt", "Windows path form")
    def test_windows_full_path_to_shell_is_denied(self) -> None:
        d = decide("command", "run_command", {"command": r"C:\Windows\System32\cmd.exe /c dir"}, "auto")
        self.assertEqual(d.action, "deny")

    def test_modes(self) -> None:
        self.assertEqual(decide("read", "read_file", {}, "readonly").action, "allow")
        self.assertEqual(decide("write", "edit_file", {}, "ask").action, "ask")
        self.assertEqual(decide("write", "edit_file", {}, "auto").action, "allow")
        self.assertEqual(decide("write", "edit_file", {}, "readonly").action, "deny")
        test_cmd = {"command": "python -m unittest"}  # runs project code (D-029)
        self.assertEqual(decide("command", "run_command", test_cmd, "ask").action, "ask")
        self.assertEqual(decide("command", "run_command", test_cmd, "ask").tag, "test")
        self.assertEqual(decide("command", "run_command", test_cmd, "auto").action, "allow")
        self.assertEqual(decide("command", "run_command", test_cmd, "readonly").action, "deny")
        for mode in ("ask", "auto", "readonly"):
            self.assertEqual(decide("command", "run_command", {"command": "git status"}, mode).action, "allow")
        other = {"command": "python script.py"}
        self.assertEqual(decide("command", "run_command", other, "ask").action, "ask")
        self.assertEqual(decide("command", "run_command", other, "auto").action, "allow")
        self.assertEqual(decide("command", "run_command", other, "readonly").action, "deny")

    def test_python_and_pytest_map_to_current_interpreter(self) -> None:
        self.assertEqual(parse_command("python -m unittest")[0][0], sys.executable)
        self.assertEqual(parse_command("pytest -q")[0][:3], [sys.executable, "-m", "pytest"])


class SchemaTests(unittest.TestCase):
    def test_validation_and_coercion(self) -> None:
        schema = SPECS_BY_NAME["read_file"]["parameters"]
        clean, errors = validate_args(schema, {"path": "a.py", "start_line": "5"})
        self.assertEqual((clean, errors), ({"path": "a.py", "start_line": 5}, []))
        self.assertIn("missing required argument 'path'", validate_args(schema, {})[1][0])
        self.assertTrue(validate_args(schema, {"path": "a", "bogus": 1})[1])
        self.assertTrue(validate_args(schema, {"path": 5})[1])
        self.assertTrue(validate_args(schema, "not a dict")[1])
        self.assertTrue(validate_args(schema, {"path": "a", "start_line": True})[1])


class LLMTests(unittest.TestCase):
    def test_strip_think_and_json_fallback_shapes(self) -> None:
        self.assertEqual(strip_think("<think>hmm</think>done"), "done")
        self.assertEqual(strip_think("<think>never closed"), "")
        r = parse_json_reply('<think>x</think>{"tool": "read_file", "args": {"path": "a.py"}}')
        self.assertEqual((r.tool_calls[0].name, r.tool_calls[0].arguments), ("read_file", {"path": "a.py"}))
        r = parse_json_reply('{"name": "grep", "arguments": "{\\"pattern\\": \\"x\\"}"}')
        self.assertEqual(r.tool_calls[0].arguments, {"pattern": "x"})
        self.assertEqual(parse_json_reply('{"final": "all done"}').content, "all done")
        self.assertIsNone(parse_json_reply("plain text"))
        self.assertIsNone(parse_json_reply("{broken json"))

    def test_native_tool_calls_are_parsed(self) -> None:
        client = OllamaClient(model="ollama_chat/qwen3.5:4b")
        self.assertEqual(client.model, "qwen3.5:4b")
        payload = {"message": {"content": "", "tool_calls": [
            {"function": {"name": "read_file", "arguments": {"path": "a.py"}}},
            {"function": {"name": "grep", "arguments": '{"pattern": "x"}'}}]}}
        with patch.object(client, "_post", return_value=payload):
            reply = client.chat([{"role": "user", "content": "hi"}], [])
        self.assertEqual([c.name for c in reply.tool_calls], ["read_file", "grep"])
        self.assertEqual(reply.tool_calls[1].arguments, {"pattern": "x"})

    def test_json_in_plain_content_is_accepted_in_native_mode(self) -> None:
        client = OllamaClient()
        payload = {"message": {"content": '{"tool": "git_status", "args": {}}'}}
        with patch.object(client, "_post", return_value=payload):
            reply = client.chat([{"role": "user", "content": "hi"}], [])
        self.assertEqual(reply.tool_calls[0].name, "git_status")

    def test_auto_mode_falls_back_to_json_when_tools_unsupported(self) -> None:
        client = OllamaClient(tool_mode="auto")
        calls = []

        def fake_post(path, payload):
            calls.append(payload)
            if "tools" in payload:
                raise ToolsUnsupported("model does not support tools")
            return {"message": {"content": '{"final": "ok"}'}}

        with patch.object(client, "_post", side_effect=fake_post):
            reply = client.chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
                                [{"type": "function", "function": {"name": "t", "description": "d",
                                                                    "parameters": {"properties": {}}}}])
        self.assertTrue(client.json_mode)
        self.assertEqual(reply.content, "ok")
        self.assertEqual(calls[1]["format"], "json")
        self.assertIn("only one JSON object", calls[1]["messages"][0]["content"].replace("ONLY ", "only "))

    def test_unreachable_server_gives_clear_error(self) -> None:
        client = OllamaClient(base_url="http://127.0.0.1:9", timeout=2)
        with self.assertRaises(LLMError) as ctx:
            client.chat([{"role": "user", "content": "hi"}], [])
        self.assertIn("is it running", str(ctx.exception))


class ScriptedLLM:
    """Stands in for the model: returns pre-written replies, one per call."""
    json_mode = False
    num_ctx = 4096

    def __init__(self, replies: list[ChatReply]) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict]] = []

    def chat(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.replies.pop(0) if self.replies else ChatReply(content="(out of script)")

    def assistant_message(self, reply):
        return {"role": "assistant", "content": reply.content}

    def tool_result_message(self, name, output):
        return {"role": "tool", "tool_name": name, "content": output}


def call(name: str, **args) -> ChatReply:
    return ChatReply(tool_calls=[ToolCall(name, args)])


class AgentLoopTests(TempDirCase):
    def run_agent(self, replies, mode="auto", approver=None, max_steps=25):
        llm = ScriptedLLM(replies)
        events = []
        agent = Agent(llm, self.box, mode=mode, approver=approver, sink=events.append, max_steps=max_steps)
        return agent, llm, events

    def test_demo_project_starts_failing(self) -> None:
        create_demo_project(self.root)
        res = self.box.run("run_command", {"command": "python -m unittest"})
        self.assertNotIn("exit code 0", res.output)

    def test_fixes_failing_tests_end_to_end(self) -> None:
        create_demo_project(self.root)
        agent, _llm, events = self.run_agent([
            call("list_files", pattern="*.py"),
            call("run_command", command="python -m unittest"),
            call("read_file", path="calc.py"),
            call("edit_file", path="calc.py", old_text="return a - b", new_text="return a + b"),
            call("edit_file", path="calc.py", old_text="(len(numbers) + 1)", new_text="len(numbers)"),
            call("run_command", command="python -m unittest"),
            ChatReply(content="Fixed add and average; all tests pass."),
        ])
        result = agent.run(DEMO_TASK)
        self.assertEqual(result.status, "done")
        self.assertEqual(result.changed_files, ["calc.py"])
        final = self.box.run("run_command", {"command": "python -m unittest"})
        self.assertIn("exit code 0", final.output)
        self.assertEqual([e.kind for e in events][-1], "final")
        self.assertTrue(any(e.kind == "tool_result" and e.data.get("ok") for e in events))

    def test_declined_approval_leaves_files_untouched(self) -> None:
        (self.root / "a.txt").write_text("keep\n", encoding="utf-8")
        seen: list[ApprovalRequest] = []

        def decline(req: ApprovalRequest) -> bool:
            seen.append(req)
            return False

        agent, llm, _ = self.run_agent([call("edit_file", path="a.txt", old_text="keep", new_text="lost"),
                                        ChatReply(content="ok, not changing it")], mode="ask", approver=decline)
        result = agent.run("change a.txt")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "keep\n")
        self.assertEqual(result.changed_files, [])
        self.assertIn("-keep", seen[0].preview)
        self.assertIn("+lost", seen[0].preview)
        self.assertIn("declined", llm.seen[1][-1]["content"])

    def test_no_approver_means_no_changes(self) -> None:
        agent, _llm, _ = self.run_agent([call("write_file", path="x.txt", content="x"), ChatReply(content="done")],
                                        mode="ask", approver=None)
        agent.run("write x")
        self.assertFalse((self.root / "x.txt").exists())

    def test_readonly_mode_blocks_writes_and_commands(self) -> None:
        agent, llm, _ = self.run_agent([call("write_file", path="x.txt", content="x"),
                                        call("run_command", command="python script.py"),
                                        ChatReply(content="done")], mode="readonly")
        agent.run("try")
        self.assertFalse((self.root / "x.txt").exists())
        self.assertIn("DENIED", llm.seen[1][-1]["content"])
        self.assertIn("DENIED", llm.seen[2][-1]["content"])

    def test_denied_command_never_runs_even_with_auto(self) -> None:
        victim = self.root / "victim.txt"
        victim.write_text("data", encoding="utf-8")
        agent, llm, _ = self.run_agent([call("run_command", command="rm victim.txt"),
                                        call("run_command", command="python -c pass && del victim.txt"),
                                        ChatReply(content="done")], mode="auto")
        agent.run("delete it")
        self.assertTrue(victim.exists())
        self.assertIn("DENIED", llm.seen[1][-1]["content"])

    def test_invalid_calls_are_fed_back_and_loop_gives_up(self) -> None:
        agent, llm, _ = self.run_agent([call("read_file")] + [call("nonexistent_tool")] * 5)
        result = agent.run("x")
        self.assertEqual(result.status, "error")
        self.assertIn("missing required argument", llm.seen[1][-1]["content"])
        self.assertIn("unknown tool", llm.seen[2][-1]["content"])

    def test_step_limit_and_model_errors(self) -> None:
        agent, _llm, _ = self.run_agent([call("list_files")] * 10, max_steps=3)
        self.assertEqual(agent.run("loop").status, "max_steps")

        class Broken(ScriptedLLM):
            def chat(self, messages, tools):
                raise LLMError("cannot reach Ollama")

        agent = Agent(Broken([]), self.box)
        result = agent.run("x")
        self.assertEqual(result.status, "error")
        self.assertIn("Ollama", result.summary)

    def test_empty_replies_stop_the_loop(self) -> None:
        agent, _llm, _ = self.run_agent([ChatReply(), ChatReply()])
        self.assertEqual(agent.run("x").status, "error")

    def test_context_compaction_trims_old_tool_output_only(self) -> None:
        messages = [{"role": "system", "content": "s" * 100}, {"role": "user", "content": "task"},
                    {"role": "tool", "content": "a" * 5000}, {"role": "tool", "content": "b" * 5000}]
        compact_messages(messages, 6000)
        self.assertTrue(messages[2]["content"].startswith("[older output trimmed]"))
        self.assertEqual(messages[3]["content"], "b" * 5000)
        self.assertEqual(messages[1]["content"], "task")


class FakeOllama:
    """A tiny local HTTP server that speaks Ollama's /api/chat and /api/tags, to test the real HTTP path."""

    def __init__(self, replies: list[dict], tools_supported: bool = True) -> None:
        self.replies, self.requests, self.tools_supported = list(replies), [], tools_supported
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a) -> None:
                return None

            def _send(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._send(200, {"models": [{"name": "qwen3.5:4b"}]})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                if "tools" in body and not outer.tools_supported:
                    return self._send(400, {"error": "registry.ollama.ai/x does not support tools"})
                self._send(200, {"message": outer.replies.pop(0)})

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def tool_msg(name: str, **args) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


class HttpEndToEndTests(TempDirCase):
    def fix_with(self, fake: FakeOllama, client: OllamaClient):
        self.addCleanup(fake.close)
        create_demo_project(self.root)
        agent = Agent(client, self.box, mode="auto")
        return agent.run(DEMO_TASK)

    def test_native_tool_calling_over_http(self) -> None:
        fake = FakeOllama([
            {"role": "assistant", "content": "<think>look first</think>", "tool_calls": tool_msg("read_file", path="calc.py")["tool_calls"]},
            tool_msg("edit_file", path="calc.py", old_text="return a - b", new_text="return a + b"),
            tool_msg("edit_file", path="calc.py", old_text="(len(numbers) + 1)", new_text="len(numbers)"),
            tool_msg("run_command", command="python -m unittest"),
            {"role": "assistant", "content": "<think>done</think>Fixed two bugs."},
        ])
        result = self.fix_with(fake, OllamaClient(base_url=fake.url, timeout=10))
        self.assertEqual(result.status, "done")
        self.assertEqual(result.summary, "Fixed two bugs.")
        self.assertIn("exit code 0", self.box.run("run_command", {"command": "python -m unittest"}).output)
        first = fake.requests[0]
        self.assertEqual(first["options"]["num_ctx"], 4096)
        self.assertEqual({t["function"]["name"] for t in first["tools"]}, set(SPECS_BY_NAME))
        tool_replies = [m for m in fake.requests[1]["messages"] if m["role"] == "tool"]
        self.assertEqual(tool_replies[0]["tool_name"], "read_file")

    def test_json_fallback_over_http_when_model_has_no_tool_support(self) -> None:
        fake = FakeOllama([
            {"role": "assistant", "content": json.dumps({"tool": "edit_file", "args": {
                "path": "calc.py", "old_text": "return a - b", "new_text": "return a + b"}})},
            {"role": "assistant", "content": json.dumps({"tool": "edit_file", "args": {
                "path": "calc.py", "old_text": "(len(numbers) + 1)", "new_text": "len(numbers)"}})},
            {"role": "assistant", "content": json.dumps({"final": "fixed"})},
        ], tools_supported=False)
        client = OllamaClient(base_url=fake.url, timeout=10, tool_mode="auto")
        result = self.fix_with(fake, client)
        self.assertEqual(result.status, "done")
        self.assertTrue(client.json_mode)
        self.assertIn("exit code 0", self.box.run("run_command", {"command": "python -m unittest"}).output)

    def test_check_command_against_server(self) -> None:
        fake = FakeOllama([])
        self.addCleanup(fake.close)
        with patch.dict(os.environ, {"OLLAMA_API_BASE": fake.url}):
            self.assertEqual(cli.main(["check"]), 0)
            self.assertEqual(cli.main(["check", "--model", "missing-model"]), 1)


class CliTests(unittest.TestCase):
    def test_tool_specs_cover_the_plan(self) -> None:
        names = {s["name"] for s in TOOL_SPECS}
        self.assertTrue({"read_file", "grep", "list_files", "edit_file", "write_file", "run_command",
                         "git_status", "git_diff", "git_commit"} <= names)

    def test_check_reports_unreachable_ollama(self) -> None:
        with patch("agent.cli.OllamaClient.list_models", side_effect=LLMError("cannot reach Ollama")):
            self.assertEqual(cli.main(["check"]), 1)

    def test_demo_creates_project_and_reports_model_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("agent.llm.OllamaClient.chat", side_effect=LLMError("cannot reach Ollama")):
                code = cli.main(["demo", "--dir", tmp])
            self.assertEqual(code, 1)
            self.assertTrue((Path(tmp) / "test_calc.py").exists())

    def test_parser_defaults(self) -> None:
        args = cli.build_parser().parse_args(["run", "do it", "-w", "x"])
        self.assertEqual((args.num_ctx, args.tool_mode, args.max_steps, args.yes), (4096, "auto", 25, False))
        self.assertIsInstance(args, argparse.Namespace)


if __name__ == "__main__":
    unittest.main()


def test_cli_run_task_wires_project_verifier(tmp_path, monkeypatch):
    """The one-shot CLI must run the same final test check as the TUI and GUI."""
    import argparse
    import agent.cli as cli
    from agent.demo import create_demo_project
    create_demo_project(tmp_path)
    seen = {}

    class FakeAgent:
        def __init__(self, *a, **kw):
            seen["verifier"] = kw.get("verifier")
            self.toolbox = a[1]

        def run(self, task):
            from types import SimpleNamespace
            return SimpleNamespace(changed_files=[], status="done", steps=1, tool_calls=0)

    monkeypatch.setattr(cli, "Agent", FakeAgent)
    args = argparse.Namespace(readonly=False, yes=True, log=None, max_steps=3, model="m", num_ctx=2048,
                              tool_mode="auto")
    cli.run_task(args, tmp_path, "x")
    assert seen["verifier"] is not None


def test_verifier_runs_when_nothing_was_edited(tmp_path):
    """A model that edits nothing and claims done must not pass while the project's tests fail."""
    from agent.demo import create_demo_project
    from agent.languages import detect
    from agent.service import project_verifier
    from agent.tools import Toolbox
    create_demo_project(tmp_path)  # ships with failing tests
    box = Toolbox(tmp_path)
    verify = project_verifier(box, detect(tmp_path))
    assert verify is not None
    ok, out = verify()
    assert not ok and out


def test_auto_mode_unedited_done_with_failing_tests_is_needs_review(tmp_path):
    """Kali repro: model edits nothing, says done; in Auto mode the test check runs and flags it."""
    from agent.demo import create_demo_project
    from agent.languages import detect
    from agent.loop import Agent
    from agent.service import project_verifier
    from agent.tools import Toolbox
    create_demo_project(tmp_path)
    box = Toolbox(tmp_path)
    agent = Agent(ScriptedLLM([ChatReply(content="All fixed.")] * 5), box, mode="auto",
                  verifier=project_verifier(box, detect(tmp_path)))
    assert agent.run("fix the tests").status == "needs_review"


def test_readonly_unedited_never_runs_tests(tmp_path):
    from agent.demo import create_demo_project
    from agent.loop import Agent
    from agent.tools import Toolbox
    create_demo_project(tmp_path)
    calls = []

    def verify():
        calls.append(1)
        return False, "x"
    verify.needs_run = lambda: False
    agent = Agent(ScriptedLLM([ChatReply(content="Answer.")]), Toolbox(tmp_path), mode="readonly", verifier=verify)
    assert agent.run("what does this do?").status == "done" and calls == []
