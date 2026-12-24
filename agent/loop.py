"""The agent loop: the model picks tools, sees results, and continues until the task is done."""
import hashlib
import re
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from agent import containment
from agent.commands import is_test_command, parse_command
from agent.events import Event, EventSink, null_sink
from agent.languages import project_files
from agent.llm import ChatReply, LLMBadOutput, LLMCancelled, LLMError, LLMTimeout
from agent.policy import Decision, decide
from agent.schema import validate_args
from agent.tools import SPECS_BY_NAME, TOOL_SPECS, Toolbox, native_tool_schemas

SYSTEM_PROMPT = (
    "You are OMNI, a coding agent working inside one project folder. "
    "Look before you change: use list_files, grep and read_file first. "
    "Change code with edit_file, copying old_text exactly from the file. "
    "After changing code, run the project's tests with run_command (for example 'python -m unittest'). "
    "If a tool returns an error, read it and fix your call. "
    "Never repeat a call that failed the same way. Keep your reasoning short and act with tool calls. "
    "When the task is done and the tests pass, reply with a short summary and no tool call."
)
CONTAINED_PROMPT = SYSTEM_PROMPT.replace(
    "After changing code, run the project's tests with run_command (for example 'python -m unittest'). ",
    "You cannot run commands, tests or git. ").replace(
    "When the task is done and the tests pass, reply with a short summary and no tool call.",
    "When the task is done, reply with a short summary that says the tests were not run, and no tool call.")
MAX_VERIFY_RETRIES = 2
MAX_TRUNCATED_IN_A_ROW = 3
MAX_TIMEOUT_RETRIES = 1
MAX_BAD_OUTPUT_RETRIES = 2
MAX_CALLS_PER_TURN = 4
MAX_INVALID_IN_A_ROW = 4


@dataclass
class ApprovalRequest:
    tool: str
    args: dict[str, Any]
    preview: str
    reason: str = ""
    approval_id: str = ""   # one id per request; the answer must quote it (P-1)
    action_hash: str = ""   # SHA-256 of session, tool, exact args, workspace and target file content (D-038)


Approver = Callable[[ApprovalRequest], bool]


class LLM(Protocol):
    json_mode: bool
    num_ctx: int

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatReply: ...
    def assistant_message(self, reply: ChatReply) -> dict[str, Any]: ...
    def tool_result_message(self, name: str, output: str) -> dict[str, Any]: ...


@dataclass
class AgentResult:
    status: str  # done | needs_review | max_steps | error | time_limit
    summary: str
    steps: int = 0
    tool_calls: int = 0
    changed_files: list[str] = field(default_factory=list)


def message_chars(m: dict[str, Any]) -> int:
    """What a message takes in the request: its text and the tool calls in it (a written file is one of their arguments).
    shortcut: Claude's own reply blocks are not counted, they must go back unchanged; matters when its 200,000 run out."""
    return len(str(m.get("content") or "")) + (len(json.dumps(m["tool_calls"], default=str)) if m.get("tool_calls") else 0)


def _short_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same calls with long texts cut. New objects: history and the review keep the full ones."""
    out = []
    for call in calls:
        args = call["function"]["arguments"]
        short = {k: v[:200] + " [older text trimmed]" if isinstance(v, str) and len(v) > 300 else v
                 for k, v in (json.loads(args) if isinstance(args, str) else args).items()}
        out.append({**call, "function": {**call["function"], "arguments": json.dumps(short) if isinstance(args, str) else short}})
    return out


def compact_messages(messages: list[dict[str, Any]], budget_chars: int, target: float = 0.6) -> bool:
    """When the conversation exceeds the budget, shrink the oldest tool outputs and edits until it is down to target * budget.

    Trimming well below the budget in one go (instead of one message per step) keeps the start of the conversation
    identical for the next several steps, so the model server can reuse its cached prompt (PF-04). Returns True if
    anything was trimmed."""
    total = sum(map(message_chars, messages))
    if total <= budget_chars:
        return False
    goal = int(budget_chars * target)
    trimmed = False
    for msg in messages[2:-1]:  # never the newest message: the model needs the latest result in full
        if total <= goal:
            return trimmed
        text, before = str(msg.get("content") or ""), message_chars(msg)
        if msg["role"] in ("tool", "user") and len(text) > 300 and not text.startswith("[older output trimmed]"):
            msg["content"] = "[older output trimmed] " + text[:200]
        if msg.get("tool_calls"):
            msg["tool_calls"] = _short_calls(msg["tool_calls"])
        if (after := message_chars(msg)) < before:
            total -= before - after
            trimmed = True
    return trimmed


def project_overview(root, limit: int = 60) -> str:
    """A short file list for the first message, so the model need not spend a step listing files (PF-05)."""
    from itertools import islice
    files = list(islice((f for f in project_files(root) if "/." not in f"/{f}"), limit + 1))
    if not files:
        return ""
    more = " (more files not shown)" if len(files) > limit else ""
    return "Project files" + more + ":\n" + "\n".join(files[:limit])


def tests_ok(output: str, command: str) -> bool:
    """A test run passed, or pytest found no tests at all (exit 5): nothing failed, so it is not a failure."""
    return output.startswith("exit code 0") or (output.startswith("exit code 5") and "pytest" in command)


TOOL_TEXT = re.compile(r'^\s*(</?tool_call>|\{\s*"(name|tool)"\s*:.*\}\s*(</tool_call>)?)\s*$')


def clean_answer(text: str) -> str:
    """The model's final answer without stray tool-call markup that small models sometimes leave in it.
    A reply that is only such markup cleans to "" and counts as empty (Kali repro: tool-call JSON as text)."""
    text = re.sub(r"<tool_response>.*?(</tool_response>|\Z)", "", text, flags=re.DOTALL)
    return "\n".join(l for l in text.strip().splitlines() if not TOOL_TEXT.match(l)).strip()


class Agent:
    def __init__(self, llm: LLM, toolbox: Toolbox, mode: str = "ask", approver: Approver | None = None,
                 sink: EventSink = null_sink, max_steps: int = 25, system_extra: str = "",
                 verifier: Callable[[], tuple[bool, str]] | None = None, max_seconds: float | None = None,
                 overview: bool = True, allowed: set[str] | None = None) -> None:
        self.allowed = allowed    # a workflow stage's tools; None = all. Enforced in _execute, not only offered
        self.verifier = verifier  # runs the project's tests when the model says it is done (LM-03, PF-06)
        self.tests_approved: set[str] = set()  # Ask mode: each exact test command is approved once per task (P-1)
        self.max_seconds = max_seconds  # wall-clock budget for the whole task (PF-08); None = no limit
        self.overview = overview
        self.llm, self.toolbox, self.mode = llm, toolbox, mode
        toolbox.max_read = int((getattr(llm, "num_ctx", 0) or 0) * 3 * 0.4)   # about 3 characters a token; the rest is for everything else
        self.system_extra = system_extra
        self.invalid_calls = 0
        self.approver, self.sink, self.max_steps = approver, sink, max_steps

    def _write_where(self) -> str:
        from agent import worktrees
        if worktrees.owns(self.toolbox.root):   # isolated task (Phase 6a): the user's folder changes only on merge
            return "changes files in this task's own copy of your project; your folder changes only if you merge"
        return "changes files in your project folder"

    def _preimage(self, tool: str, args: dict[str, Any]) -> str:
        """SHA-256 of the file a write tool will change, "absent" if it does not exist yet (D-038)."""
        if tool not in ("write_file", "edit_file") or not args.get("path"):
            return ""
        try:
            path = self.toolbox._path(str(args["path"]))
            return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "absent"
        except (OSError, ValueError):
            return "unreadable"

    def _request(self, tool: str, args: dict[str, Any], preview: str, reason: str,
                 preimage: str = "") -> ApprovalRequest:
        """An approval request bound to this exact action (P-1) and to the file as it was previewed (D-038)."""
        canonical = json.dumps({"session": getattr(self.toolbox, "session_id", ""), "tool": tool, "args": args,
                                "workspace": str(self.toolbox.root), "preimage": preimage},
                               sort_keys=True, default=str, ensure_ascii=False)
        return ApprovalRequest(tool, args, preview, reason, approval_id=uuid.uuid4().hex,
                               action_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest())

    def _may_verify(self) -> bool:
        """In Ask mode the final test check also needs the once-per-task approval (D-029)."""
        command = getattr(self.verifier, "command", "")
        changed = getattr(self.verifier, "needs_run", lambda: True)()
        if not changed and self.mode != "auto":
            return False  # nothing edited: Ask asks no extra test approval, Read-only never runs code
        if self.mode != "ask" or not command or command in self.tests_approved:
            return True
        args = {"command": command}
        req = self._request("run_command", args, f"$ {command}", "runs the project's test code; approved once for this task")
        self._emit("approval", "approval needed: run the project's tests to check the result", tool="run_command",
                   reason="runs the project's test code; approved once for this task", args=args, preview=f"$ {command}", approval_id=req.approval_id, action_hash=req.action_hash)
        if self.approver and self.approver(req):
            self.tests_approved.add(command)
            return True
        self._emit("warn", "the final test check was skipped because test runs were not approved")
        return False

    def _metrics(self, step: int, reply: ChatReply, seconds: float, context_est: int = 0) -> None:
        """Per-step speed figures for the UI (E2): tokens, tokens/s, step time, context use."""
        u = getattr(reply, "usage", None) or {}
        gen, prompt, gen_ns = int(u.get("gen_tokens") or 0), int(u.get("prompt_tokens") or 0), int(u.get("gen_ns") or 0)
        # tiny eval durations (one token) give absurd rates; fall back to wall time then
        rate = gen / (gen_ns / 1e9) if gen and gen_ns >= 10_000_000 else (gen / seconds if gen and seconds else 0.0)
        self._emit("metrics", "", step=step, seconds=round(seconds, 2), prompt_tokens=prompt, gen_tokens=gen,
                   tokens_per_s=round(rate, 1), num_ctx=int(getattr(self.llm, "num_ctx", 0) or 0),
                   context_tokens_est=context_est,  # whole conversation (~3 chars/token); prompt_tokens excludes cache
                   truncated=bool(getattr(reply, "truncated", False)))

    def _emit(self, kind: str, message: str = "", **data: Any) -> None:
        self.sink(Event(kind, message, data))

    def _execute(self, name: str, raw_args: Any) -> str:
        spec = SPECS_BY_NAME.get(name)
        if spec is None:
            return f"error: unknown tool '{name}'. Available: {', '.join(self.allowed or SPECS_BY_NAME)}"
        if self.allowed is not None and name not in self.allowed:
            self._emit("warn", f"blocked {name}: not part of this workflow stage", tool=name)
            return f"DENIED: {name} is not available in this stage. Available: {', '.join(sorted(self.allowed))}"
        args, errors = validate_args(spec["parameters"], raw_args)
        if errors:
            return "error: invalid arguments: " + "; ".join(errors)
        decision = decide(spec["kind"], name, args, self.mode)
        if decision.tag == "test" and str(args.get("command", "")) in self.tests_approved:
            decision = Decision("allow", "test runs approved for this task")
        if decision.action == "deny":
            self._emit("warn", f"blocked {name}: {decision.reason}", tool=name)
            return f"DENIED by policy: {decision.reason}"
        if spec["kind"] != "read":
            preimage = self._preimage(name, args) if decision.action == "ask" else ""
            preview = self.toolbox.preview(name, args)
            if preview.error:
                return f"error: {preview.error}"
            if decision.action == "ask":
                req = self._request(name, args, preview.text, decision.reason, preimage)
                self._emit("approval", f"approval needed: {name}", tool=name, args=args, preview=preview.text,
                           reason=decision.reason or {"write": self._write_where(),
                                                      "command": "runs a program on your computer"}.get(
                               spec["kind"], "needs your approval in Ask mode"),
                           approval_id=req.approval_id, action_hash=req.action_hash)
                if not (self.approver and self.approver(req)):
                    return "The user declined this action. Do not retry it; explain what you wanted or propose another way."
                if decision.tag == "test":
                    self.tests_approved.add(str(args.get("command", "")))
                if preimage and self._preimage(name, args) != preimage:  # changed while the user was reviewing
                    path = str(args.get("path", ""))
                    self._emit("warn", f"{path} changed since you approved this change, so it was not applied; "
                                       "review the new request", tool=name, approval_id=req.approval_id)
                    return (f"error: {path} changed after the preview the user approved; the change was not applied. "
                            "Read the file again and propose the change anew.")
        if spec["kind"] == "read":
            return self.toolbox.run(name, args).output
        # operation journal (P-3): the start is persisted before the side effect, the finish after it; after a crash
        # an unmatched start is reported as "outcome unknown" and never re-run
        op_id = uuid.uuid4().hex
        target = str(args.get("path") or str(args.get("command") or args.get("message") or "")[:200])   # a path stays whole: recovery needs it
        try:
            self._emit("op_started", f"{name} {target}", op_id=op_id, tool=name, target=target)
        except Exception as exc:  # could not record it: do not run it (P-3)
            return f"error: OMNI could not record this action before running it ({exc}); it was not run"
        output = self.toolbox.run(name, args).output
        self._emit("op_finished", "", op_id=op_id, ok=not output.startswith("error"))
        return output

    def run(self, task: str) -> AgentResult:
        system = (CONTAINED_PROMPT if containment.ACTIVE else SYSTEM_PROMPT) + ("\n" + self.system_extra if self.system_extra else "")
        first = task
        if self.overview:
            listing = project_overview(self.toolbox.root)
            first = f"{task}\n\n{listing}" if listing else task
        messages: list[dict[str, Any]] = [{"role": "system", "content": system},
                                          {"role": "user", "content": first}]
        deadline = time.monotonic() + self.max_seconds if self.max_seconds else None
        tools = [t for t in native_tool_schemas() if self.allowed is None or t["function"]["name"] in self.allowed]
        calls_made, invalid_streak, empty_streak, last_sig, repeats = 0, 0, 0, "", 0
        verify_retries, timeout_retries, truncated_streak, bad_output_retries = 0, 0, 0, 0
        tests_failing = False  # the model's own last test run failed: never report that as done
        verified = False       # the project test check actually ran this task
        for step in range(1, self.max_steps + 1):
            if deadline and time.monotonic() > deadline:
                minutes = round(self.max_seconds / 60, 1)
                self._emit("warn", f"stopped: the task used its time budget of {minutes} min")
                return AgentResult("time_limit", f"time budget of {minutes} min used up", step - 1, calls_made,
                                   list(self.toolbox.changed))
            if compact_messages(messages, int(self.llm.num_ctx * 3 * 0.7)):
                self._emit("info", "trimmed older tool output to fit the context", step=step)
            self._emit("info", f"step {step}: asking the model", step=step)
            started = time.perf_counter()
            try:
                reply = self.llm.chat(messages, tools)
                bad_output_retries = 0  # the budget is per bad streak, not per task
                self._metrics(step, reply, time.perf_counter() - started,
                              sum(map(message_chars, messages)) // 3)
            except LLMCancelled:
                raise  # the session turns this into "stopped" (P-4)
            except LLMTimeout as exc:
                if timeout_retries < MAX_TIMEOUT_RETRIES:
                    timeout_retries += 1
                    self._emit("warn", f"{exc}; retrying the step with a request to be brief")
                    messages.append({"role": "user", "content": "Your last reply took too long. Be brief: make one tool call now."})
                    continue
                self._emit("error", str(exc))
                return AgentResult("error", str(exc), step, calls_made, list(self.toolbox.changed))
            except LLMBadOutput as exc:
                self.invalid_calls += 1
                if bad_output_retries < MAX_BAD_OUTPUT_RETRIES:
                    bad_output_retries += 1
                    self._emit("warn", f"{exc}; asking the model again")
                    messages.append({"role": "user", "content": "Your last tool call was malformed. Make one valid "
                                     "tool call now, with every argument as plain text."})
                    continue
                self._emit("error", str(exc))
                return AgentResult("error", str(exc), step, calls_made, list(self.toolbox.changed))
            except LLMError as exc:
                self._emit("error", str(exc))
                return AgentResult("error", str(exc), step, calls_made, list(self.toolbox.changed))
            if reply.truncated and not reply.tool_calls:
                # cut off by the per-step token cap: an unfinished thought, not a final answer
                truncated_streak += 1
                if truncated_streak > MAX_TRUNCATED_IN_A_ROW:
                    self._emit("error", "the model kept writing without acting; stopping")
                    return AgentResult("error", "model output repeatedly hit the token cap", step, calls_made,
                                       list(self.toolbox.changed))
                cap = getattr(self.llm, "num_predict", 0) or 0
                if 0 < cap < 16384:
                    self.llm.num_predict = cap * 2  # long thinking: give the next step more room
                self._emit("warn", "reply hit the token limit; asking the model to act")
                messages.append({"role": "user", "content": "You ran out of space before acting. Do not explain. "
                                 "Reply with exactly one tool call now (or the final summary if the tests already pass)."})
                continue
            truncated_streak = 0
            if not reply.tool_calls:
                answer = clean_answer(reply.content)
                if answer and self.verifier is not None and verify_retries < MAX_VERIFY_RETRIES \
                        and self._may_verify():
                    ok, output = self.verifier()
                    verified = True
                    tests_failing = not ok
                    command = getattr(self.verifier, "command", "")
                    if ok:
                        self._emit("info", f"the project's tests pass ({command})", tests="passed", command=command)
                    if not ok:
                        verify_retries += 1
                        self._emit("warn", "tests still fail; asking the model to continue", output=output[-500:],
                                   tests="failed", command=command)
                        messages.append(self.llm.assistant_message(reply))
                        messages.append({"role": "user", "content":
                                         "The project's tests still fail, so the task is not done. Test output:\n"
                                         + output[-1500:] + "\nFind the cause and fix the code (not the tests)."})
                        continue
                if answer:
                    self._emit("final", answer)
                    if tests_failing:
                        self._emit("warn", "the last test run failed, so this result needs your review")
                        return AgentResult("needs_review", answer, step, calls_made, list(self.toolbox.changed))
                    if self.mode == "ask" and getattr(self.verifier, "command", "") and not verified \
                            and not self.toolbox.changed:
                        self._emit("warn", "nothing was changed and the project's tests were not run, so this "
                                           "result is not verified; review it")
                        return AgentResult("needs_review", answer, step, calls_made, list(self.toolbox.changed))
                    return AgentResult("done", answer, step, calls_made, list(self.toolbox.changed))
                empty_streak += 1
                if empty_streak >= 2:
                    self._emit("error", "the model returned nothing twice in a row")
                    return AgentResult("error", "model returned empty replies", step, calls_made,
                                       list(self.toolbox.changed))
                messages.append({"role": "user", "content": "Reply with a tool call or your final summary."})
                continue
            empty_streak = 0
            if reply.content.strip():
                self._emit("assistant", reply.content)
            asked = len(reply.tool_calls)
            if asked > MAX_CALLS_PER_TURN:   # cut before it is stored: a stored call without a result breaks the next request
                reply.tool_calls = reply.tool_calls[:MAX_CALLS_PER_TURN]
                self._emit("warn", f"the model asked for {asked} tools at once; OMNI ran the first {MAX_CALLS_PER_TURN} "
                                   "and told it to ask again for the rest")
            messages.append(self.llm.assistant_message(reply))
            for call in reply.tool_calls:
                sig = call.name + json.dumps(call.arguments, sort_keys=True, default=str)
                repeats = repeats + 1 if sig == last_sig else 1
                last_sig = sig
                self._emit("tool_call", f"{call.name} {json.dumps(call.arguments, default=str)[:200]}",
                           tool=call.name, args=call.arguments)
                output = self._execute(call.name, call.arguments)
                calls_made += 1
                tests_passed_now = False
                if call.name == "run_command" and output.startswith("exit code"):
                    argv, _ = parse_command(str(call.arguments.get("command", "")))
                    if argv and is_test_command(argv):
                        tests_failing = not tests_ok(output, str(call.arguments.get("command", "")))
                        tests_passed_now = not tests_failing
                failed = output.startswith(("error:", "DENIED", "The user declined"))
                invalid_streak = invalid_streak + 1 if output.startswith("error: invalid") or \
                    output.startswith("error: unknown tool") else 0
                if invalid_streak:
                    self.invalid_calls += 1
                if repeats >= 2 and tests_passed_now:   # small models re-run passing tests instead of finishing
                    output += "\n[The tests pass. If the task is complete, reply with your final summary now.]"
                elif repeats >= 3:
                    output += "\n[You have made this exact call 3 times. Change your approach.]"
                if asked > MAX_CALLS_PER_TURN and call is reply.tool_calls[-1]:
                    output += (f"\n[Only the first {MAX_CALLS_PER_TURN} of your {asked} tool calls ran. "
                               "The others did not run; ask for them again if you still need them.]")
                self._emit("tool_result", output[:300], tool=call.name, ok=not failed)
                messages.append(self.llm.tool_result_message(call.name, output))
            if invalid_streak >= MAX_INVALID_IN_A_ROW:
                self._emit("error", "too many invalid tool calls in a row; stopping")
                return AgentResult("error", "too many invalid tool calls", step, calls_made,
                                   list(self.toolbox.changed))
        self._emit("warn", f"stopped after {self.max_steps} steps without finishing")
        return AgentResult("max_steps", "step limit reached", self.max_steps, calls_made, list(self.toolbox.changed))
