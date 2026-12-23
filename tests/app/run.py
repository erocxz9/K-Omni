"""Runs the test cases of this system (cases_windows.py or cases_linux.py) against an installed OMNI.

    python tests/app/run.py <omni program> [--out FOLDER] [--only W03,W07]

Windows: any Python 3.10 or newer. Linux: the system's python3 with python3-gi, on a desktop (or under Xvfb with a session bus).
Each case gets settings, a home folder and a project of its own in a temporary folder. The end code is 0 only if everything
that can run here passed, nothing was left out by hand, and the real user's OMNI settings are as they were."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import platform
import queue
import shutil
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.dont_write_bytecode = True
FORMAT = 1


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def contents(folder: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()} if folder.is_dir() else {}


def unlock(again, path, _) -> None:
    """Windows does not delete read-only files (git's are); one that is still in use waits for the next round."""
    try:
        os.chmod(path, 0o700)
        again(path)
    except OSError:
        pass


def run_one(s, program: Path, out: Path, driver) -> dict:
    from harness import App, Missing
    result = {"id": s.id, "group": s.group, "title": s.title, "result": "failed", "reason": "", "checks": [], "evidence": []}
    started = time.monotonic()
    tmp = tempfile.mkdtemp(prefix=f"omni-{s.id}-")
    app = App(program, Path(tmp).resolve() / "home", driver)
    try:
        s.run(app)
        bad = [c["check"] for c in app.checks if not c["ok"]]
        result["result"], result["reason"] = ("failed", "; ".join(bad)) if bad or not app.checks else ("passed", "")
    except Missing as exc:
        result["reason"] = str(exc)
    except Exception:   # a fault in the case is a failure too, never a gap in the table  # noqa: BLE001
        result["reason"] = traceback.format_exc()
    finally:
        try:
            if result["result"] == "failed":
                result["evidence"] = [f"{s.id}/{name}" for name in app.diagnose(out / s.id)]
            elif app.picture(out / f"{s.id}.png"):
                result["evidence"] = [f"{s.id}.png"]
        finally:
            app.stop()
    result["checks"] = app.checks
    for _ in range(20):   # Windows frees the files of a program a moment after its end
        shutil.rmtree(tmp, onerror=unlock)
        if not os.path.exists(tmp):
            break
        time.sleep(0.25)
    result["seconds"] = round(time.monotonic() - started, 1)
    return result


def report(data: dict) -> str:
    passed, left = (sum(s["result"] == r for s in data["cases"]) for r in ("passed", "not run"))
    lines = [f"# OMNI on {data['system']['name']}", "",
             f"**{passed} of {len(data['cases']) - left} passed, {left} not run** in {data['seconds'] / 60:.1f} minutes · {data['started']} · {data['system']['version']}",
             f"Program SHA-256 `{data['program_sha256'][:16]}…` · case list `{data['cases_sha256'][:12]}` · "
             f"real OMNI settings untouched: {'yes' if data['real_settings_untouched'] else '**NO**'}", "",
             "| ID | Group | Test case | Result | Checks | Seconds |", "|---|---|---|---|---|---|"]
    lines += [f"| {s['id']} | {s['group']} | {s['title']} | {s['result']} | {sum(c['ok'] for c in s['checks'])}/{len(s['checks'])} | {s.get('seconds', '')} |"
              for s in data["cases"]]
    for s in data["cases"]:
        if s["result"] != "passed":
            lines += ["", f"## {s['id']}: {s['result']}", "", "```", s["reason"].strip(), "```",
                      *(f"- {'ok' if c['ok'] else 'FAILED'}: {c['check']}" + (f" ({c['detail']})" if c.get("detail") else "") for c in s["checks"]),
                      "", "Evidence: " + (", ".join(s["evidence"]) or "none")]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("program", type=Path)
    ap.add_argument("--out", type=Path, default=Path("app-results"))
    ap.add_argument("--only", default="", help="for work on single cases; the end code is then never 0")
    ap.add_argument("--jobs", type=int, default=1, help="Windows: so many cases at the same time (Linux has one mouse pointer)")
    ap.add_argument("--desktop", action="store_true", help="also the cases that need the visible screen: do not touch the computer meanwhile")
    ap.add_argument("--clean-machine", action="store_true", help="also the cases that install OMNI for the real user: only on a throw-away machine")
    ap.add_argument("--hidden", action="store_true", help="Windows: use a desktop of its own, so that the person at the computer is not disturbed")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.desktop and args.hidden:
        ap.error("--desktop needs the visible screen, --hidden avoids it")
    if not args.program.is_file():
        ap.error("name the installed OMNI program")

    from harness import system
    if args.hidden:
        return system.on_own_desktop([str(Path(__file__).resolve()), *(a for a in sys.argv[1:] if a != "--hidden")])
    cases = importlib.import_module(f"cases_{system.SYSTEM}")
    digest = hashlib.sha256(b"".join((Path(__file__).parent / f).read_bytes().replace(b"\r\n", b"\n")
                                     for f in (f"cases_{system.SYSTEM}.py", "steps.py", "model.py"))).hexdigest()
    wanted = {s.strip().upper() for s in args.only.split(",") if s.strip()}
    real, started = contents(system.real_settings()), time.monotonic()
    data = {"format": FORMAT, "started": time.strftime("%Y-%m-%d %H:%M"), "cases_sha256": digest, "program_sha256": fingerprint(args.program),
            "system": {"name": system.SYSTEM, "version": platform.platform()},
            "cases": []}
    drivers: queue.SimpleQueue = queue.SimpleQueue()
    for _ in range(args.jobs if system.SYSTEM == "windows" else 1):
        drivers.put(system.Driver())

    given = {"", *(["desktop"] if args.desktop else []), *(["clean machine"] if args.clean_machine else [])}

    def one(s) -> dict:
        if s.needs not in given:
            return {"id": s.id, "group": s.group, "title": s.title, "result": "not run", "reason": f"needs a {s.needs}", "checks": [], "evidence": []}
        if wanted and s.id not in wanted:
            return {"id": s.id, "group": s.group, "title": s.title, "result": "not run", "reason": "left out by --only", "checks": [], "evidence": []}
        driver = drivers.get()
        try:
            r = run_one(s, args.program.resolve(), args.out, driver)
        finally:
            drivers.put(driver)
        print(f"{r['result'].upper():7}{s.id} {s.title} ({r['seconds']} s)" + (f"\n       {r['reason'].strip().splitlines()[-1][:300]}" if r["reason"] else ""), flush=True)
        return r
    with ThreadPoolExecutor(drivers.qsize()) as pool:
        data["cases"] = list(pool.map(one, cases.CASES))
    while not drivers.empty():
        drivers.get().close()
    data["real_settings_untouched"] = contents(system.real_settings()) == real
    data["seconds"] = round(time.monotonic() - started, 1)
    (args.out / "results.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (args.out / "report.md").write_text(report(data), encoding="utf-8")
    passed, failed = (sum(s["result"] == r for s in data["cases"]) for r in ("passed", "failed"))
    left = [f"{s['id']} {s['reason']}" for s in data["cases"] if s["result"] == "not run"]
    print(f"{passed} passed, {failed} failed, {len(left)} not run in {data['seconds']:.0f} s; report: {args.out / 'report.md'}"
          + ("\nnot run: " + "; ".join(left) if left and not wanted else ""))
    return 0 if passed and not failed and not wanted and data["real_settings_untouched"] else 1


if __name__ == "__main__":
    sys.exit(main())
