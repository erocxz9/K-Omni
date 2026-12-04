# Skill: Minimal Kali Container & Smoke Test
- Base image: `FROM kalilinux/kali-rolling`
- Non-interactive installs: `ENV DEBIAN_FRONTEND=noninteractive`
- Clean apt cache in the same layer: `apt-get update && apt-get install -y --no-install-recommends <pkg> && rm -rf /var/lib/apt/lists/*`
- Always provide a fast, deterministic smoke test (`--version` or `--help`).
