"""Terminal interface: python -m agent.cli {check,run,demo}. Output uses [INFO]/[OK]/[WARN]/[ERR]."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from agent.demo import DEMO_TASK, create_demo_project
from agent.events import Event
from agent.gpu import default_ctx
from agent.llm import LLMError, OllamaClient, resolve_model


def say(tag: str, text: str) -> None:
    print(f"[{tag}] {text}", flush=True)


def make_sink(log_path: str | None):
    log = open(log_path, "a", encoding="utf-8") if log_path else None

    def sink(event: Event) -> None:
        if log:
            log.write(json.dumps({"kind": event.kind, "message": event.message, "data": event.data},
                                 default=str) + "\n")
            log.flush()
        one_line = event.message.replace("\n", " ")[:160]
        if event.kind == "tool_call":
            say("INFO", f"tool: {one_line}")
        elif event.kind == "tool_result":
            say("OK" if event.data.get("ok") else "WARN", one_line)
        elif event.kind == "warn":
            say("WARN", one_line)
        elif event.kind == "error":
            say("ERR", event.message)
        elif event.kind == "final":
            say("OK", "finished:\n" + event.message)
        elif event.kind in ("info", "assistant"):
            say("INFO", one_line)
    return sink


def ask_approval(backend, data: dict[str, Any]) -> None:
    """Show the exact action the core asks about and send the answer back with the core's approval id."""
    print("\n--- proposed action: " + str(data.get("tool", "")) + " ---")
    print(data.get("preview") or json.dumps(data.get("args"), indent=2))
    try:
        answer = input("Apply this? [y]es / [n]o / [a]ll from now on: ").strip().lower()
    except EOFError:
        answer = "n"
    backend.answer(str(data.get("approval_id", "")), {"a": "always", "y": "yes"}.get(answer[:1], "no"))


def build_client(args: argparse.Namespace) -> OllamaClient:
    return OllamaClient(model=args.model, num_ctx=args.num_ctx, tool_mode=args.tool_mode)


def run_task(args: argparse.Namespace, workspace: Path, task: str) -> int:
    """Runs through SessionManager (CoreBackend): same policy, approvals, audit log, history, model lock and write
    lease as the desktop app. --yes is Auto mode inside the core, never a bypass."""
    from agent.events import to_event
    from agent.tui_app.service import CoreBackend
    mode = "readonly" if args.readonly else ("auto" if args.yes else "ask")
    backend = CoreBackend(resolve_model(args.model), str(workspace.resolve()), mode, num_ctx=args.num_ctx,
                          max_steps=args.max_steps, tool_mode=args.tool_mode)
    sink = make_sink(args.log)
    say("INFO", f"workspace: {backend.workspace}")
    say("INFO", f"model: {backend.model}  mode: {mode}")

    def emit(env) -> None:
        sink(to_event(env))
        if env.type == "approval.requested":
            ask_approval(backend, env.payload)
    try:
        backend.run(task, emit)
    except KeyboardInterrupt:
        backend.stop()   # the core stops the task and records it; nothing keeps running unattended
        raise
    result = backend.result or {}
    changed = result.get("changed_files") or []
    if changed:
        say("INFO", "files changed: " + ", ".join(changed))
        say("INFO", f"originals are saved under {Path(backend.workspace) / '.omni' / 'backups'}")
    status = backend.last_status
    say("OK" if status == "done" else "WARN", f"status: {status} "
                                              f"({result.get('steps', 0)} steps, {result.get('tool_calls', 0)} tool calls)")
    return 0 if status == "done" else 1


def cmd_check(args: argparse.Namespace) -> int:
    from agent.providers import refuse_remote
    client = build_client(args)
    say("INFO", f"python {sys.version.split()[0]}; Ollama at {client.base_url}")
    try:
        refuse_remote("ollama")
        models = client.list_models()
    except LLMError as exc:
        say("ERR", str(exc))
        return 1
    say("OK", "Ollama is reachable. Installed models: " + (", ".join(models) or "none"))
    if client.model not in models and f"{client.model}:latest" not in models:
        say("WARN", f"model '{client.model}' is not installed; run: ollama pull {client.model}")
        return 1
    say("OK", f"model '{client.model}' is ready")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    dest = Path(args.dir) if args.dir else Path(tempfile.mkdtemp(prefix="omni-demo-"))
    create_demo_project(dest)
    say("INFO", f"created demo project with failing tests in {dest}")
    return run_task(args, dest, DEMO_TASK)


def cmd_run(args: argparse.Namespace) -> int:
    return run_task(args, Path(args.workspace), args.task)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omni-agent", description="OMNI local coding agent (preview)",
                                     allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.allow_abbrev = False   # "--mode readonly" must not quietly become "--model readonly"
        p.add_argument("--model", help="Ollama model (default: OMNI_MODEL or qwen3.5:4b)")
        p.add_argument("--num-ctx", type=int, default=default_ctx(), help="context window in tokens")
        p.add_argument("--tool-mode", choices=["auto", "native", "json"], default="auto")

    def runopts(p: argparse.ArgumentParser) -> None:
        common(p)
        p.add_argument("--yes", action="store_true", help="apply changes without asking (blocked commands stay blocked)")
        p.add_argument("--readonly", action="store_true", help="answer questions only; no edits, and only read-only git commands")
        p.add_argument("--max-steps", type=int, default=25)
        p.add_argument("--log", help="write every event to this JSONL file")

    common(sub.add_parser("check", help="check Ollama and the model"))
    d = sub.add_parser("demo", help="run the agent on a sample project with failing tests")
    runopts(d)
    d.add_argument("--dir", help="where to create the demo project (default: a temp folder)")
    r = sub.add_parser("run", help="run a task in a project folder")
    runopts(r)
    r.add_argument("task", help="what you want done")
    r.add_argument("-w", "--workspace", default=".", help="project folder (default: current folder)")
    t = sub.add_parser("tui", help="interactive terminal app (the default with no command)")
    runopts(t)
    t.add_argument("-w", "--workspace", default=os.environ.get("OMNI_CWD", "."), help="project folder")
    t.add_argument("--provider", default="ollama", help="provider preset: ollama, lmstudio, llamacpp, openai, ...")
    t.add_argument("--base-url", help="override the provider's address")
    t.add_argument("--textual", action="store_true",
                   help="full-screen Textual app (preview; needs the 'tui' extra)")
    t.add_argument("--fake", action="store_true", help="with --textual: fake backend, no model calls")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help"):
        argv = ["tui", *argv]  # no command: open the interactive app
    args = build_parser().parse_args(argv)
    from agent import tui
    handlers = {"check": cmd_check, "demo": cmd_demo, "run": cmd_run, "tui": tui.main}
    if args.command == "tui" and args.textual:
        try:
            from agent.tui_app.app import main as textual_main
            handlers["tui"] = textual_main
        except ImportError:
            say("WARN", "Textual is not installed (uv sync --extra tui); opening the classic terminal app")
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:
        say("WARN", "interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
