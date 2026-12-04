# Skill: DevSecOps Container & Code Hardening
- Run containers as a non-root user (`USER appuser`) whenever root privileges are unnecessary.
- Never pass `shell=True` to `subprocess.run`; always pass argument lists and sanitize file paths against traversal (`..`).
- Never embed hardcoded tokens, passwords, or private keys in source files or Dockerfiles.
