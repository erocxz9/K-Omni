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
        from agent.llm import OllamaClient
        model = args.model
        factory = lambda task: OllamaClient(model=model, num_ctx=args.num_ctx, temperature=args.temperature,  # noqa: E731
                                            seed=args.seed)
    store = None
    if not args.no_store:
        from agent.store import Store
        store = Store()
    settings = {"num_ctx": args.num_ctx, "temperature": args.temperature, "max_steps": args.max_steps,
                "output_language": args.output_language}
    out = run_benchmark(tasks, factory, model, seed=args.seed, store=store, task_set=args.task_set,
                        settings=settings, max_steps=args.max_steps, output_language=args.output_language,
                        progress=lambda m: print(m, file=sys.stderr, flush=True))
    print(json.dumps(out if args.json else out["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
