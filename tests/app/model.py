"""A stand-in for Ollama that answers from a script, so that every run on every system sees the same model."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = "stub:4b"


def call(tool: str, **args) -> tuple[str, dict]:
    return tool, args


# The usual task: read one file, change it, add another.
EDITS = [call("read_file", path="prices.py"),
         call("edit_file", path="prices.py", old_text="    return sum(items)",
              new_text="    if not items:\n        return 0\n    return sum(items)"),
         call("write_file", path="notes.md", content="- check discounts\n")]


class Model:
    def __init__(self) -> None:
        self.requests: list[dict] = []   # every chat request the app sent
        self.free = threading.Event()    # cleared: the model "thinks" until it is set again
        self.server: ThreadingHTTPServer | None = None
        self.port = 0
        self.play(EDITS)
        self.on()

    def play(self, calls: list[tuple[str, dict]], stages: dict[str, list] | None = None) -> None:
        """The tool calls of the next task, in order. `stages`: other calls for a workflow stage, by its id."""
        self.calls, self.stages = calls, stages or {}
        self.free.set()

    def on(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), self._handler())
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def off(self) -> None:
        if self.server:
            self.free.set()
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def answer(self, request: dict) -> dict:
        messages = request.get("messages", [])
        if not request.get("tools"):
            return {"role": "assistant", "content": "A chat answer."}
        text = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
        calls = next((c for stage, c in self.stages.items() if f"Workflow stage '{stage}'" in text), self.calls)
        done = sum(m.get("role") == "tool" for m in messages)
        if done < len(calls):
            name, args = calls[done]
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}
        return {"role": "assistant", "content": "The task is finished."}

    def _handler(self):
        model = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, data: dict) -> None:
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                self._send({"/api/version": {"version": "0.0-stub"}, "/api/ps": {"models": []},
                            "/api/tags": {"models": [{"name": NAME, "size": 2_500_000_000, "details":
                                                      {"parameter_size": "4B", "quantization_level": "Q4"}}]}}.get(self.path, {}))

            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path != "/api/chat":
                    return self._send({"model_info": {}, "details": {}})
                model.requests.append(request)
                model.free.wait(120)
                try:
                    self._send({"model": NAME, "message": model.answer(request), "done": True, "done_reason": "stop",
                                "prompt_eval_count": 100, "eval_count": 20, "eval_duration": 10 ** 9})
                except OSError:
                    pass   # the app ended the request: that is what Stop does
        return Handler
