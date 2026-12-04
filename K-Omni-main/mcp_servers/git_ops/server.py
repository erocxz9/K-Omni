import subprocess
from pathlib import Path
from typing import Any
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("omni-git-ops")


def generate_ci_workflow(platform: str, image_tag: str, test_cmd: str) -> tuple[str, str]:
    if platform.lower() == "github":
        content = (
            "name: OMNI Tool Build & Test\non: [push, pull_request]\njobs:\n  build:\n"
            "    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
            f"      - run: docker build -t {image_tag} .\n"
            f"      - run: docker run --rm {image_tag} /bin/sh -c \"{test_cmd}\"\n"
        )
        return ".github/workflows/omni-build.yml", content
    if platform.lower() == "gitlab":
        content = (
            "image: docker:24.0.5\nservices:\n  - docker:24.0.5-dind\nbuild_and_test:\n"
            f"  script:\n    - docker build -t {image_tag} .\n"
            f"    - docker run --rm {image_tag} /bin/sh -c \"{test_cmd}\"\n"
        )
        return ".gitlab-ci.yml", content
    raise ValueError(f"Unsupported CI platform: {platform}")


@mcp.tool()
def write_ci_pipeline(
    repo_dir: str, platform: str, image_tag: str, test_cmd: str
) -> dict[str, Any]:
    rel_path, yaml_content = generate_ci_workflow(platform, image_tag, test_cmd)
    target = Path(repo_dir) / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml_content, encoding="utf-8")
    return {"ci_file": str(target), "platform": platform.lower()}


@mcp.tool()
def commit_tool_changes(repo_dir: str, branch: str, message: str) -> dict[str, Any]:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "checkout", "-B", branch], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    res = subprocess.run(
        ["git", "commit", "-m", message], cwd=repo_dir, capture_output=True, text=True
    )
    return {"committed": res.returncode == 0, "branch": branch, "output": res.stdout + res.stderr}
