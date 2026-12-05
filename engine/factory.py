"""LLM feature-development task synthesis, verification, and Harbor export pipeline."""

import json
import os
import random
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .ast_scanner import get_repo_metadata, scan_repository
from .harbor_exporter import (
    HARBOR_TASKS_DIR,
    export_harbor_task,
    sanitize_slug,
    validate_harbor_package,
)
from .mutation import run_mutation_check
from .schemas import (
    CandidateFunction,
    FeatureTask,
    LLMFeatureOutput,
    RepoMetadata,
)
from .verifier import verify_feature_candidate

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TASKS_FILE = DATA_DIR / "tasks.json"
DEFAULT_REPO_PATH = "repos/click"

FEATURE_CATEGORIES = [
    "cli_option_behavior",
    "help_formatting",
    "type_conversion",
    "parameter_validation",
    "context_lifecycle",
    "shell_completion",
    "error_reporting",
    "interactive_prompt",
]


def load_tasks(tasks_file: Path = TASKS_FILE) -> List[FeatureTask]:
    """Load persisted verified FeatureTask records from disk."""
    if not tasks_file.exists():
        return []
    raw = tasks_file.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    return [FeatureTask.model_validate(item) for item in data]


def save_tasks(tasks: List[FeatureTask], tasks_file: Path = TASKS_FILE) -> None:
    """Persist FeatureTask records to disk."""
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    payload = [t.model_dump() for t in tasks]
    tasks_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def append_task(task: FeatureTask, tasks_file: Path = TASKS_FILE) -> List[FeatureTask]:
    """Append or replace a verified FeatureTask by task_slug in `data/tasks.json`."""
    tasks = [t for t in load_tasks(tasks_file) if t.task_slug != task.task_slug]
    tasks.append(task)
    save_tasks(tasks, tasks_file)
    return tasks


def delete_task(task_id: str, tasks_file: Path = TASKS_FILE) -> bool:
    """Remove a task by `task_id` from `data/tasks.json`."""
    tasks = load_tasks(tasks_file)
    remaining = [t for t in tasks if t.task_id != task_id]
    if len(remaining) == len(tasks):
        return False
    save_tasks(remaining, tasks_file)
    return True


def _get_genai_client() -> genai.Client:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. Copy .env.example to .env and set a valid GEMINI_API_KEY."
        )
    return genai.Client(api_key=api_key)


def _pick_candidates(
    candidates: List[CandidateFunction],
    existing_tasks: List[FeatureTask],
    repo_name: str,
) -> List[CandidateFunction]:
    used_keys = {(t.repo_name, t.file_path, t.func_name) for t in existing_tasks}
    unused = [
        c for c in candidates if (repo_name, c.file_path, c.func_name) not in used_keys
    ]
    used = [
        c for c in candidates if (repo_name, c.file_path, c.func_name) in used_keys
    ]
    if unused:
        return unused + random.sample(used, len(used))
    shuffled = list(candidates)
    random.shuffle(shuffled)
    shuffled.sort(key=lambda c: -len(c.caller_files))
    return shuffled


def _build_feature_prompt(
    repo_root: Path,
    repo_meta: RepoMetadata,
    candidate: CandidateFunction,
    feature_category: Optional[str],
    existing_tasks: List[FeatureTask],
) -> str:
    target_file_content = (repo_root / candidate.file_path).read_text(encoding="utf-8")
    category_instruction = (
        f"You MUST use feature_category='{feature_category}'."
        if feature_category and feature_category in FEATURE_CATEGORIES
        else f"Choose the best-fitting feature_category from: {', '.join(FEATURE_CATEGORIES)}."
    )

    caller_block = ""
    if candidate.caller_snippets:
        parts = [
            f"### Caller in `{fname}`\n```python\n{snippet}\n```"
            for fname, snippet in candidate.caller_snippets.items()
        ]
        caller_block = "\n\n## Cross-File Callers\n" + "\n\n".join(parts)

    existing_summary = ""
    if existing_tasks:
        titles = "\n".join(
            f"- `{t.task_slug}` ({t.feature_category}): {t.feature_title}"
            for t in existing_tasks
        )
        existing_summary = (
            "\n\n## Existing Tasks (MUST Be Substantively Different From These)\n"
            f"{titles}\n"
        )

    return f"""You are a senior software engineer designing a new coding benchmark task for ForgeBench (Innodata AI Hackathon Track 1).

Target repository: `{repo_meta.repo_name}` (tag `{repo_meta.release_tag or 'HEAD'}`, base_commit `{repo_meta.base_commit}`)
Target extension file: `{candidate.file_path}`
Target symbol: `{candidate.class_name + '.' if candidate.class_name else ''}{candidate.func_name}` (lines {candidate.start_line}-{candidate.end_line})

## Full Target File (`{candidate.file_path}`)
```python
{target_file_content}
```

## Target Function / Method Context
```python
{candidate.code}
```
{caller_block}
{existing_summary}

## Strict Rules
1. Design a **NEW FEATURE or BEHAVIORAL ENHANCEMENT** (NOT a bug fix) starting from the unmodified base commit.
   - The feature MUST NOT already exist in `{repo_meta.repo_name}` upstream.
   - It MUST differ substantively in behavior, rules, and API interactions from any existing tasks listed above.
   - Preserve 100% backward compatibility so all existing upstream tests continue to pass.
   - {category_instruction}
2. Write `instruction_md` as a clear, self-contained engineering specification describing:
   - The exact new API/parameter/behavior, validation rules, error handling, and edge cases.
   - DO NOT reveal the implementation diff or reference test names.
3. Provide `file_edits`: one or more exact `original_snippet` -> `updated_snippet` replacements against the unmodified base files.
   - `original_snippet` MUST match the exact verbatim substring in the target file.
   - No `# TODO` or placeholder logic; produce clean, idiomatic Python.
4. Provide `feature_test_code`: a complete standalone `pytest` module testing the new feature thoroughly (happy paths, edge cases, backward compatibility, and error handling).
   - Do NOT make external network calls or use randomness/secrets.
   - List all test function names in `fail_to_pass_tests`.
5. Provide a clean kebab-case `feature_slug` (e.g. `click-choice-suggest-closest`).
"""


def register_and_verify_feature_task(
    repo_path: Path,
    payload: LLMFeatureOutput,
    candidate: Optional[CandidateFunction] = None,
    regression_targets: Optional[List[str]] = None,
    tasks_file: Path = TASKS_FILE,
    harbor_output_root: Path = HARBOR_TASKS_DIR,
    run_mutation: bool = True,
) -> Tuple[FeatureTask, Dict[str, Any]]:
    """Verify a feature task (nop=0, oracle=1, mutation check), export Harbor 0.25.x package, and persist."""
    repo_root = Path(repo_path).resolve()
    repo_meta = get_repo_metadata(repo_root)
    slug = sanitize_slug(payload.feature_slug)
    feature_test_filename = f"tests/test_feature_{slug.replace('-', '_')}.py"

    verified, reason, details = verify_feature_candidate(
        repo_path=repo_root,
        edits=payload.file_edits,
        feature_test_code=payload.feature_test_code,
        feature_test_filename=feature_test_filename,
        regression_targets=regression_targets,
    )
    if not verified:
        raise RuntimeError(f"Feature verification gate failed for '{slug}': {reason}")

    mutation_passed = False
    mutation_summary: Dict[str, Any] = {}
    if run_mutation:
        mut_report = run_mutation_check(
            repo_path=repo_root,
            solution_patch=details["solution_patch"],
            feature_test_code=payload.feature_test_code,
            task_slug=slug,
            feature_test_filename=feature_test_filename,
        )
        mutation_passed = mut_report.passed
        mutation_summary = mut_report.model_dump()
        if not mut_report.passed:
            raise RuntimeError(
                f"Mutation check failed for '{slug}': kill rate {mut_report.kill_rate:.1%} "
                f"({mut_report.killed_mutants}/{mut_report.total_mutants} killed)."
            )

    target_files = sorted({edit.file_path.replace("\\", "/") for edit in payload.file_edits})
    primary_file = candidate.file_path if candidate else target_files[0]
    primary_func = candidate.func_name if candidate else "module_feature"
    caller_files = candidate.caller_files if candidate else []
    caller_snippets = candidate.caller_snippets if candidate else {}

    task = FeatureTask(
        task_id=f"fb_{uuid.uuid4().hex[:10]}",
        task_slug=slug,
        repo_name=repo_meta.repo_name,
        repo_url=repo_meta.repo_url,
        repo_path=repo_meta.repo_path,
        base_commit=repo_meta.base_commit,
        release_tag=repo_meta.release_tag,
        license=repo_meta.license,
        file_path=primary_file,
        func_name=primary_func,
        target_files=target_files,
        caller_files=caller_files,
        caller_snippets=caller_snippets,
        feature_title=payload.feature_title,
        feature_category=payload.feature_category,
        difficulty=payload.estimated_difficulty,
        instruction_md=payload.instruction_md.strip(),
        solution_patch=details["solution_patch"],
        feature_test_filename=feature_test_filename,
        feature_test_code=payload.feature_test_code.strip(),
        fail_to_pass=details["fail_to_pass"],
        pass_to_pass=details["pass_to_pass"],
        nop_trace=details["nop_trace"],
        oracle_trace=details["oracle_trace"],
        mutation_passed=mutation_passed,
        mutation_summary=mutation_summary,
        harbor_dir=f"{harbor_output_root.name}/{slug}",
    )

    harbor_dir = export_harbor_task(task, output_root=harbor_output_root)
    validation = validate_harbor_package(harbor_dir)
    if not validation.get("valid"):
        raise RuntimeError(
            f"Harbor 0.25.x package validation failed for '{slug}': {validation}"
        )

    try:
        rel_harbor = harbor_dir.resolve().relative_to(Path(__file__).resolve().parent.parent).as_posix()
        task.harbor_dir = rel_harbor
    except ValueError:
        task.harbor_dir = harbor_dir.as_posix()

    append_task(task, tasks_file=tasks_file)
    trace = {
        "repo_name": repo_meta.repo_name,
        "base_commit": repo_meta.base_commit,
        "target_files": target_files,
        "nop_passed_expected_zero": True,
        "oracle_passed_expected_one": True,
        "mutation_report": mutation_summary,
        "harbor_validation": validation,
        "harbor_dir": task.harbor_dir,
    }
    return task, trace


def generate_task_with_trace(
    repo_path: Path,
    feature_category: Optional[str] = None,
    max_retries: int = 3,
    tasks_file: Path = TASKS_FILE,
    harbor_output_root: Path = HARBOR_TASKS_DIR,
    model_name: str = "gemini-2.5-flash",
) -> Tuple[FeatureTask, Dict[str, Any]]:
    """Generate and verify a new FeatureTask via Gemini + Feature Sanity Gate + Mutation Check + Harbor Export."""
    repo_root = Path(repo_path).resolve()
    repo_meta = get_repo_metadata(repo_root)
    candidates = scan_repository(repo_root)
    if not candidates:
        raise ValueError(f"No eligible Python functions found in {repo_path}")

    existing_tasks = load_tasks(tasks_file)
    ordered_candidates = _pick_candidates(candidates, existing_tasks, repo_meta.repo_name)
    client = _get_genai_client()

    attempts_log: List[Dict[str, str]] = []
    last_error = "Unknown failure"

    for attempt_idx in range(max_retries):
        candidate = ordered_candidates[attempt_idx % len(ordered_candidates)]
        prompt = _build_feature_prompt(
            repo_root=repo_root,
            repo_meta=repo_meta,
            candidate=candidate,
            feature_category=feature_category,
            existing_tasks=existing_tasks,
        )

        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LLMFeatureOutput,
                    temperature=0.7,
                ),
            )
            raw_text = response.text or ""
            feature_payload = LLMFeatureOutput.model_validate_json(raw_text)
        except Exception as exc:
            last_error = f"LLM generation error on {candidate.func_name}: {exc}"
            attempts_log.append(
                {
                    "attempt": str(attempt_idx + 1),
                    "func_name": candidate.func_name,
                    "status": "llm_error",
                    "reason": str(exc),
                }
            )
            continue

        try:
            task, trace = register_and_verify_feature_task(
                repo_path=repo_root,
                payload=feature_payload,
                candidate=candidate,
                tasks_file=tasks_file,
                harbor_output_root=harbor_output_root,
                run_mutation=True,
            )
            trace["ast_candidates_found"] = len(candidates)
            trace["attempts"] = attempts_log + [
                {
                    "attempt": str(attempt_idx + 1),
                    "func_name": candidate.func_name,
                    "status": "verified",
                    "reason": "Gate A (nop=0), Gate B (oracle=1), Mutation Check, and Harbor Export passed",
                }
            ]
            return task, trace
        except Exception as exc:
            last_error = f"Attempt {attempt_idx + 1} ({candidate.func_name}): {exc}"
            attempts_log.append(
                {
                    "attempt": str(attempt_idx + 1),
                    "func_name": candidate.func_name,
                    "status": "rejected",
                    "reason": str(exc),
                }
            )
            continue

    raise RuntimeError(
        f"Failed to generate a verified feature task after {max_retries} attempts. Last error: {last_error}"
    )


def generate_task(
    repo_path: Path,
    feature_category: Optional[str] = None,
    max_retries: int = 3,
    tasks_file: Path = TASKS_FILE,
    harbor_output_root: Path = HARBOR_TASKS_DIR,
) -> FeatureTask:
    """Generate, verify, export to Harbor 0.25.x, and persist a FeatureTask."""
    task, _ = generate_task_with_trace(
        repo_path=repo_path,
        feature_category=feature_category,
        max_retries=max_retries,
        tasks_file=tasks_file,
        harbor_output_root=harbor_output_root,
    )
    return task
