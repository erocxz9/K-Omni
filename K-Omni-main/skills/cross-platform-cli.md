# Skill: Windows + Linux Cross-Platform CLI Tool
- Use `argparse` or `typer` with `pathlib.Path` and `shutil.which` guards.
- Avoid POSIX-only shell commands (`grep`, `sed`, `awk`, `/tmp`) inside Python logic.
- Verify CLI exit codes and `--help` output across both Windows and Linux.
