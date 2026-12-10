"""Fake data for the Phase 1 prototype. Nothing here comes from the agent core."""

SESSIONS = [("●", "Fix parser bug", "running"), ("○", "Add CLI flag", "done"), ("○", "Refactor store", "needs_review")]
CHANGED = ["M src/parser.py", "M tests/test_parser.py"]
MODELS = ["ollama/qwen2.5-coder:1.5b", "ollama/qwen3:1.7b", "ollama/bonsai8b"]
TRANSCRIPT = [
    ("user", "Implement parser fix and run focused tests."),
    ("assistant", "Plan\n1. Inspect parser and tests\n2. Add regression test\n3. Implement and verify"),
    ("tool", "read_file src/parser.py · 0.2s ✓"),
    ("tool", "run_tests tests/test_parser.py · 4.8s ✓"),
    ("assistant", "Done. 1 file changed, focused tests pass."),
]
APPROVAL = {"action": "Edit file", "path": "src/parser.py", "detail": "-    return None\n+    return default"}
STATUS = "ollama/qwen2.5-coder:1.5b · ASK · running · ctx ~1.2k (est.) · 0:42"
