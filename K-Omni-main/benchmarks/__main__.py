"""python -m benchmarks [--model NAME | --fake] [--set quick|full] [--lang python ...] [--seed 42]"""
import argparse
import json
import sys

from benchmarks.fake import ScriptedLLM
from benchmarks.harness import load_tasks, run_benchmark


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmarks", description="Run the OMNI coding benchmark.")
    ap.add_argument("--model", default="", help="installed Ollama model, e.g. qwen3.5:4b")
    ap.add_argument("--fake", action="store_true", help="use the scripted fake model (CI)")
    ap.add_argument("--provider", default="ollama", help="ollama, lmstudio, llamacpp, vllm, openai, gemini, anthropic, groq, openrouter, ... (see agent/providers.py)")
    ap.add_argument("--base-url", default="", help="override the provider address")
    ap.add_argument("--effort", default="low", help="Claude effort: low, medium, high, xhigh, max")
    ap.add_argument("--yes-remote", action="store_true", help="confirm sending benchmark tasks to a remote, billed API")
    ap.add_argument("--set", dest="task_set", choices=("quick", "full"), default="quick")
    ap.add_argument("--lang", nargs="*", default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-steps", type=int, default=15)
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--temperature", type=float, default=0.2)
    ap.add_argument("--output-language", default="")
    ap.add_argument("--no-store", action="store_true", help="do not record results in the OMNI database")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = ap.parse_args(argv)
    if not args.fake and not args.model:
        ap.error("give --model NAME or --fake")

    tasks = load_tasks(task_set=args.task_set, languages=args.lang)
    if args.fake:
        model = "fake"
        factory = lambda task: ScriptedLLM(task.reference)  # noqa: E731
    else:
        from agent.llm import LLMError
        from agent.providers import PRESETS, make_client
        preset = PRESETS.get(args.provider)
        if preset and preset.remote and not args.yes_remote:
            ap.error(f"'{args.provider}' is a remote, billed API: the benchmark tasks are sent to it. "
                     f"Re-run with --yes-remote to confirm.")
        model = f"{args.provider}:{args.model}" if args.provider != "ollama" else args.model
        try:
            make_client(args.provider, args.model, args.base_url, seed=args.seed, temperature=args.temperature,
                        num_ctx=args.num_ctx, effort=args.effort)  # fail fast on a missing key or SDK
        except LLMError as exc:
            ap.error(str(exc))
        factory = lambda task: make_client(args.provider, args.model, args.base_url, seed=args.seed,  # noqa: E731
                                           temperature=args.temperature, num_ctx=args.num_ctx, effort=args.effort)
    store = None
    if not args.no_store:
        from agent.store import Store
        store = Store()
    settings = {"provider": "fake" if args.fake else args.provider, "num_ctx": args.num_ctx, "temperature": args.temperature, "max_steps": args.max_steps,
                "output_language": args.output_language}
    out = run_benchmark(tasks, factory, model, seed=args.seed, store=store, task_set=args.task_set,
                        settings=settings, max_steps=args.max_steps, output_language=args.output_language,
                        progress=lambda m: print(m, file=sys.stderr, flush=True))
    print(json.dumps(out if args.json else out["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
