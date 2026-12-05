"""Multi-model LLM feature-implementation benchmarking harness and Difficulty Calibrator."""

import json
import os
import re
import shutil
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

from .factory import DATA_DIR, TASKS_FILE, load_tasks, save_tasks
from .schemas import EvaluationResult, FeatureTask
from .verifier import _ignore_copy_patterns, find_default_regression_targets, run_pytest

EVALUATIONS_FILE = DATA_DIR / "evaluations.json"


class _PatchFilePayload(BaseModel):
    file_path: str
    content: str


class _ModelFeaturePatch(BaseModel):
    files: List[_PatchFilePayload]


def load_evaluations(evals_file: Path = EVALUATIONS_FILE) -> List[EvaluationResult]:
    """Load persisted EvaluationResult records from disk."""
    if not evals_file.exists():
        return []
    raw = evals_file.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    return [EvaluationResult.model_validate(item) for item in data]


def save_evaluations(
    evaluations: List[EvaluationResult],
    evals_file: Path = EVALUATIONS_FILE,
) -> None:
    """Persist EvaluationResult records to disk."""
    evals_file.parent.mkdir(parents=True, exist_ok=True)
    payload = [e.model_dump() for e in evaluations]
    evals_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def append_evaluation(
    result: EvaluationResult,
    evals_file: Path = EVALUATIONS_FILE,
) -> List[EvaluationResult]:
    """Append an EvaluationResult to `data/evaluations.json`."""
    evaluations = load_evaluations(evals_file)
    evaluations.append(result)
    save_evaluations(evaluations, evals_file)
    return evaluations


def _strip_markdown_fences(text: str) -> str:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json|python|py)?\s*\n(.*?)```", cleaned, flags=re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    return cleaned


def _build_feature_eval_prompt(task: FeatureTask, base_files: Dict[str, str]) -> str:
    files_section = "\n\n".join(
        f"### `{rel_path}`\n```python\n{content}\n```"
        for rel_path, content in base_files.items()
    )
    caller_context = ""
    if task.caller_snippets:
        sections = [
            f"### `{fname}` (read-only caller context)\n```python\n{snippet}\n```"
            for fname, snippet in task.caller_snippets.items()
        ]
        caller_context = "\n\n## Cross-File Caller Context\n" + "\n\n".join(sections)

    return f"""You are a senior Python engineer implementing a new feature in `{task.repo_name}` (base commit `{task.base_commit}`).

## Feature Specification
{task.instruction_md}

## Base Repository Files to Modify
{files_section}
{caller_context}

## Instructions
- Implement the complete requested feature cleanly inside the target file(s) while keeping 100% backward compatibility.
- Return JSON matching schema `{{"files": [{{"file_path": "...", "content": "<full file python source>"}}]}}`.
- Preserve all existing imports, public APIs, unrelated functions, and docstrings.
"""


def _call_gemini(model_name: str, prompt: str) -> str:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is not configured in environment or .env.")
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_ModelFeaturePatch,
            temperature=0.2,
        ),
    )
    return response.text or ""


def _call_openai_compatible(model_name: str, prompt: str) -> str:
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key or api_key == "your_optional_openai_api_key_here":
        raise RuntimeError(
            f"OPENAI_API_KEY is required to evaluate non-Gemini model '{model_name}'."
        )
    base_url = os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
    url = base_url.rstrip("/") + "/chat/completions"

    payload = json.dumps(
        {
            "model": model_name,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a senior Python engineer. Return ONLY valid JSON with key 'files'.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"]


def _invoke_model(model_name: str, prompt: str) -> str:
    if model_name.startswith("gemini-"):
        return _call_gemini(model_name, prompt)
    return _call_openai_compatible(model_name, prompt)


def _calibrate_difficulty(
    task_id: str,
    model_name: str,
    passed: bool,
    tasks_file: Path = TASKS_FILE,
) -> None:
    """Upgrade task difficulty to 'Hard' if gemini-2.5-flash fails to solve it."""
    if passed or model_name != "gemini-2.5-flash":
        return
    tasks = load_tasks(tasks_file)
    updated = False
    for t in tasks:
        if t.task_id == task_id and t.difficulty != "Hard":
            t.difficulty = "Hard"
            updated = True
    if updated:
        save_tasks(tasks, tasks_file)


def evaluate_task(
    task: FeatureTask,
    model_name: str,
    evals_file: Path = EVALUATIONS_FILE,
    tasks_file: Path = TASKS_FILE,
) -> EvaluationResult:
    """Evaluate `model_name` on `task` from the unmodified base commit and record PASS/FAIL."""
    repo_root = Path(task.repo_path)
    if not repo_root.is_absolute():
        repo_root = (Path(__file__).resolve().parent.parent / repo_root).resolve()
    if not repo_root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {repo_root}")

    target_files = task.target_files or [task.file_path]

    with tempfile.TemporaryDirectory(prefix="forgebench_eval_") as tmpdir:
        workdir = Path(tmpdir) / repo_root.name
        shutil.copytree(repo_root, workdir, ignore=_ignore_copy_patterns)

        base_files: Dict[str, str] = {}
        for rel in target_files:
            tf = workdir / rel
            if not tf.is_file():
                raise FileNotFoundError(f"Target file missing in workspace: {rel}")
            base_files[rel] = tf.read_text(encoding="utf-8")

        # Write feature verification test file
        rel_test_path = task.feature_test_filename.replace("\\", "/")
        test_file = workdir / rel_test_path
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(task.feature_test_code.strip() + "\n", encoding="utf-8")

        prompt = _build_feature_eval_prompt(task, base_files)
        t0 = time.perf_counter()
        raw_response = _invoke_model(model_name, prompt)
        latency_sec = round(time.perf_counter() - t0, 3)

        cleaned = _strip_markdown_fences(raw_response)
        try:
            parsed = _ModelFeaturePatch.model_validate_json(cleaned)
            for pf in parsed.files:
                dest = workdir / pf.file_path
                if dest.parent.exists():
                    dest.write_text(pf.content.rstrip() + "\n", encoding="utf-8")
            generated_patch = json.dumps([f.model_dump() for f in parsed.files], indent=2)
        except Exception:
            # Fallback for single-file raw python response
            target_file = workdir / target_files[0]
            target_file.write_text(cleaned + "\n", encoding="utf-8")
            generated_patch = cleaned

        reg_targets = find_default_regression_targets(workdir)
        reg_extra = (
            ["-k", "not test_filename_formatting"]
            if os.name == "nt" and repo_root.name == "click"
            else None
        )
        feat_ok, feat_out = run_pytest(workdir, test_targets=[rel_test_path])
        reg_ok, reg_out = run_pytest(workdir, test_targets=reg_targets, extra_args=reg_extra)
        passed = feat_ok and reg_ok
        test_output = f"=== FEATURE TESTS ===\n{feat_out}\n\n=== REGRESSION TESTS ===\n{reg_out}"

    result = EvaluationResult(
        eval_id=f"ev_{uuid.uuid4().hex[:10]}",
        task_id=task.task_id,
        model_name=model_name,
        passed=passed,
        latency_sec=latency_sec,
        generated_patch=generated_patch,
        test_output=test_output,
    )
    append_evaluation(result, evals_file=evals_file)
    _calibrate_difficulty(task.task_id, model_name, passed, tasks_file=tasks_file)
    return result


def build_leaderboard_summary(
    tasks_file: Path = TASKS_FILE,
    evals_file: Path = EVALUATIONS_FILE,
) -> Dict[str, Any]:
    """Aggregate evaluations into per-model Pass@1, avg latency, and feature-category breakdown."""
    tasks = load_tasks(tasks_file)
    evals = load_evaluations(evals_file)
    task_map = {t.task_id: t for t in tasks}

    model_stats: Dict[str, Dict[str, Any]] = {}
    category_stats: Dict[str, Dict[str, int]] = {}

    for ev in evals:
        m = model_stats.setdefault(
            ev.model_name,
            {
                "model_name": ev.model_name,
                "tasks_evaluated": 0,
                "passed": 0,
                "failed": 0,
                "pass_at_1": 0.0,
                "total_latency": 0.0,
                "avg_latency_sec": 0.0,
                "by_category": {},
            },
        )
        m["tasks_evaluated"] += 1
        m["total_latency"] += ev.latency_sec
        if ev.passed:
            m["passed"] += 1
        else:
            m["failed"] += 1

        task = task_map.get(ev.task_id)
        cat = task.feature_category if task else "unknown"
        cat_bucket = m["by_category"].setdefault(
            cat, {"evaluated": 0, "passed": 0, "pass_rate": 0.0}
        )
        cat_bucket["evaluated"] += 1
        if ev.passed:
            cat_bucket["passed"] += 1

        global_cat = category_stats.setdefault(cat, {"evaluated": 0, "passed": 0})
        global_cat["evaluated"] += 1
        if ev.passed:
            global_cat["passed"] += 1

    models_list: List[Dict[str, Any]] = []
    for m in model_stats.values():
        total = m["tasks_evaluated"]
        m["pass_at_1"] = round((m["passed"] / total) * 100.0, 2) if total else 0.0
        m["avg_latency_sec"] = round(m["total_latency"] / total, 3) if total else 0.0
        for cat_bucket in m["by_category"].values():
            c_total = cat_bucket["evaluated"]
            cat_bucket["pass_rate"] = (
                round((cat_bucket["passed"] / c_total) * 100.0, 2) if c_total else 0.0
            )
        del m["total_latency"]
        models_list.append(m)

    models_list.sort(key=lambda x: (-x["pass_at_1"], x["avg_latency_sec"]))

    category_breakdown = []
    for cat, counts in sorted(category_stats.items()):
        c_total = counts["evaluated"]
        pass_rate = round((counts["passed"] / c_total) * 100.0, 2) if c_total else 0.0
        category_breakdown.append(
            {
                "feature_category": cat,
                "evaluated": c_total,
                "passed": counts["passed"],
                "pass_rate": pass_rate,
            }
        )

    hardest_category = None
    if category_breakdown:
        hardest_category = min(category_breakdown, key=lambda c: c["pass_rate"])[
            "feature_category"
        ]

    return {
        "total_tasks": len(tasks),
        "total_evaluations": len(evals),
        "best_model": models_list[0] if models_list else None,
        "hardest_feature_category": hardest_category,
        "models": models_list,
        "category_breakdown": category_breakdown,
        "recent_evaluations": [e.model_dump() for e in reversed(evals[-50:])],
    }
