"""Runs the model's search patterns in a separate process that can be stopped.

Python's `re` can need exponential time for some patterns, holds the interpreter lock meanwhile (every other thread,
the UI included, freezes) and cannot be interrupted. No check of the pattern can tell all slow ones from harmless ones,
so nothing is refused up front: the search gets a time limit, and Stop ends it. The process is OMNI's own code; it
starts no other program.
"""
import multiprocessing
import os
import re
import stat
import threading
import time

SECONDS = 30   # one search, start-up included
MAX_FILE_BYTES = 1_000_000


def _glob_regex(pattern: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def _search(files: list[tuple[str, str, str]], glob: str, pattern: str | None, ignore_case: bool, limit: int) -> list[str]:
    """`files` are (name matched against `glob`, name to show, full path). Without `pattern`: the matching names.
    With it: up to `limit` hits as name:line:text."""
    regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0) if pattern is not None else None
    wanted = _glob_regex(glob if "/" in glob else "**/" + glob)
    names = [(shown, path) for rel, shown, path in files if wanted.match(rel)]
    if regex is None:
        return [shown for shown, _ in names]
    hits: list[str] = []
    for shown, path in names:
        try:
            if not stat.S_ISREG(os.stat(path).st_mode):   # opening a pipe would wait for ever
                continue
            with open(path, "rb") as f:
                data = f.read(MAX_FILE_BYTES + 1)
        except OSError:   # not readable, locked, or a link to nothing: search the others
            continue
        if len(data) > MAX_FILE_BYTES or b"\0" in data[:1024]:
            continue
        for n, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            if regex.search(line):
                hits.append(f"{shown}:{n}:{line.strip()[:200]}")
                if len(hits) >= limit:
                    return hits
    return hits


def _work(conn, *job) -> None:
    try:
        conn.send((True, _search(*job)))
    except Exception as exc:   # e.g. an invalid pattern: the caller shows it to the model
        conn.send((False, str(exc)))


def search(files: list[tuple[str, str, str]], glob: str, pattern: str | None = None, ignore_case: bool = False,
           limit: int = 50, cancel: threading.Event | None = None) -> list[str]:
    ctx = multiprocessing.get_context("spawn")   # fork is unsafe with OMNI's threads
    here, there = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_work, args=(there, files, glob, pattern, ignore_case, limit), daemon=True)
    end = time.monotonic() + SECONDS
    child.start()
    there.close()
    try:
        while not here.poll(0.05):
            if cancel is not None and cancel.is_set():
                raise ValueError("the search was stopped")
            if time.monotonic() > end:
                raise ValueError(f"the search took too long and was stopped after {SECONDS} s; use a simpler pattern")
        ok, value = here.recv()
    except EOFError:
        raise ValueError("the search ended unexpectedly") from None
    finally:
        child.kill()
        child.join()
        here.close()
    if not ok:
        raise ValueError(value)
    return value
