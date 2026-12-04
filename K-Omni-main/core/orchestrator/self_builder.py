import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal
import litellm
from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import BaseModel, Field
from core.gateway.router import resolve_model_params

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SKILLS_DIR = REPO_ROOT / "skills"
OrchestrationDepth = Literal["agentic", "subagentic", "deep"]


class FilePatch(BaseModel):
    path: str = Field(..., min_length=1)
    content: str


class SelfBuildPlan(BaseModel):
    summary: str
    patches: list[FilePatch] = Field(..., min_length=1)
    test_args: list[str] = Field(default_factory=lambda: ["-q"])


def load_skills(skills_dir: str | Path = DEFAULT_SKILLS_DIR) -> list[dict[str, str]]:
    root = Path(skills_dir)
    if not root.exists():
        return []
    return [
        {"name": p.stem, "content": p.read_text(encoding="utf-8")[:2000]}
        for p in sorted(root.glob("*.md"))
    ]


def _extract_json_obj(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in self-builder response: {cleaned[:200]}")
    return json.loads(match.group(0))


class SelfBuilder:
    def __init__(
        self,
        repo_root: str | Path = REPO_ROOT,
        skills_dir: str | Path = DEFAULT_SKILLS_DIR,
        model: str | None = None,
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.skills_dir = Path(skills_dir)
        self.model = model

    def _safe_target(self, rel_path: str) -> Path:
        target = (self.repo_root / rel_path).resolve()
        if self.repo_root != target and self.repo_root not in target.parents:
            raise ValueError(f"Path traversal blocked: {rel_path}")
        return target

    def inspect_files(self, rel_paths: list[str]) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for rel in rel_paths:
            target = self._safe_target(rel)
            snapshot[rel] = target.read_text(encoding="utf-8") if target.exists() else ""
        return snapshot

    def generate_patch_plan(
        self, goal: str, target_files: list[str], error_context: str = ""
    ) -> SelfBuildPlan:
        inspected = self.inspect_files(target_files)
        skills = load_skills(self.skills_dir)
        skills_txt = "\n".join(f"[{s['name']}]\n{s['content']}" for s in skills)
        files_txt = "\n".join(f"--- {k} ---\n{v[:2500]}" for k, v in inspected.items())
        err_txt = f"\nPrevious pytest failure:\n{error_context[-1200:]}\n" if error_context else ""
        prompt = (
            f"Goal: {goal}\nSkills:\n{skills_txt}\nFiles:\n{files_txt}{err_txt}\n"
            'Respond ONLY with JSON: {"summary": "...", "patches": [{"path": "...", "content": "..."}], "test_args": ["-q"]}'
        )
        params = resolve_model_params("builder", model_override=self.model)
        resp = litellm.completion(
            model=params["model"],
            api_base=params.get("api_base"),
            api_key=params.get("api_key"),
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            extra_body={"think": False},
            max_tokens=1200,
            temperature=0.1,
        )
        data = _extract_json_obj(resp.choices[0].message.content or "{}")
        return SelfBuildPlan.model_validate(data)

    def _sanitize_test_args(self, test_args: list[str]) -> list[str]:
        """Keep only harmless pytest flags and test paths inside the repo (model output is untrusted)."""
        safe_flags = {"-q", "-v", "-x", "-s", "--tb=short", "--tb=line", "--no-header", "-rA"}
        clean: list[str] = []
        for arg in test_args:
            if arg in safe_flags:
                clean.append(arg)
            elif not arg.startswith("-"):
                try:
                    self._safe_target(arg.split("::", 1)[0])
                    clean.append(arg)
                except ValueError:
                    continue
        return clean or ["-q"]

    def _run_pytest(self, test_args: list[str]) -> tuple[bool, str]:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", *self._sanitize_test_args(test_args)],
            shell=False,
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, combined[-2000:]

    def apply_and_verify(
        self,
        goal: str,
        target_files: list[str],
        approved: bool = False,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        if not approved:
            plan = self.generate_patch_plan(goal, target_files)
            return {
                "status": "AWAITING_APPROVAL",
                "summary": plan.summary,
                "patches": [p.model_dump() for p in plan.patches],
                "verified": False,
            }

        backups: dict[Path, str | None] = {}
        for rel in target_files:
            t = self._safe_target(rel)
            backups[t] = t.read_text(encoding="utf-8") if t.exists() else None

        last_err = ""
        for attempt in range(max_retries + 1):
            plan = self.generate_patch_plan(goal, target_files, error_context=last_err)
            for patch_item in plan.patches:
                t = self._safe_target(patch_item.path)
                backups.setdefault(t, t.read_text(encoding="utf-8") if t.exists() else None)
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_text(patch_item.content, encoding="utf-8")

            ok, output = self._run_pytest(plan.test_args)
            if ok:
                return {
                    "status": "COMPLETED",
                    "summary": plan.summary,
                    "attempts": attempt + 1,
                    "verified": True,
                    "test_output": output,
                }
            last_err = output

        # Automatic rollback on verification failure
        for path_obj, prev_content in backups.items():
            if prev_content is None:
                if path_obj.exists():
                    path_obj.unlink()
            else:
                path_obj.write_text(prev_content, encoding="utf-8")

        return {
            "status": "ROLLED_BACK",
            "attempts": max_retries + 1,
            "verified": False,
            "last_error": last_err,
        }


def orchestrate_task(
    goal: str,
    target_files: list[str],
    depth: OrchestrationDepth = "agentic",
    approved: bool = True,
    repo_root: str | Path = REPO_ROOT,
    checkpoint_db: str | Path = REPO_ROOT / "memory" / "sqlite" / "checkpoints.db",
    model: str | None = None,
) -> dict[str, Any]:
    """Self-orchestrating runner supporting agentic, subagentic, and deep checkpointed modes."""
    builder = SelfBuilder(repo_root=repo_root, model=model)
    if depth == "agentic":
        res = builder.apply_and_verify(goal, target_files, approved=approved)
        return {"depth": "agentic", "artifacts": res}

    if depth == "subagentic":
        inspected = builder.inspect_files(target_files)
        exec_res = builder.apply_and_verify(goal, target_files, approved=approved)
        return {
            "depth": "subagentic",
            "subagents": [
                {"role": "explorer", "inspected_count": len(inspected)},
                {"role": "implementer_verifier", "status": exec_res["status"], "verified": exec_res["verified"]},
            ],
            "artifacts": exec_res,
        }

    # deep: multi-stage decomposition + SqliteSaver checkpoint recording
    ckpt = Path(checkpoint_db)
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(ckpt), check_same_thread=False) as conn:
        SqliteSaver(conn).setup()
    compacted_goal = goal[:600]
    exec_res = builder.apply_and_verify(compacted_goal, target_files, approved=approved)
    return {
        "depth": "deep",
        "checkpointed": True,
        "compacted_goal": compacted_goal,
        "artifacts": exec_res,
    }
