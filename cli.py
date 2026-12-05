"""CLI for ForgeBench Feature Task Factory, Harbor 0.25.x export, mutation testing, and benchmarking."""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from engine.ast_scanner import get_repo_metadata
from engine.evaluator import (
    EVALUATIONS_FILE,
    build_leaderboard_summary,
    evaluate_task,
)
from engine.factory import (
    DATA_DIR,
    DEFAULT_REPO_PATH,
    FEATURE_CATEGORIES,
    TASKS_FILE,
    generate_task,
    load_tasks,
)
from engine.harbor_exporter import HARBOR_TASKS_DIR, export_harbor_task, validate_harbor_package
from engine.mutation import run_mutation_check

REPORT_FILE = DATA_DIR / "benchmark_report.json"


def _resolve_repo(repo_path: str) -> Path:
    repo = Path(repo_path)
    if not repo.is_absolute():
        repo = (Path(__file__).resolve().parent / repo).resolve()
    return repo


def cmd_generate(count: int, repo_path: str, feature_category: str | None) -> int:
    repo = _resolve_repo(repo_path)
    meta = get_repo_metadata(repo)
    print(
        f"[ForgeBench] Generating {count} feature-development task(s) from "
        f"{meta.repo_name} @ {meta.base_commit} ({meta.release_tag or 'HEAD'})"
    )
    generated = 0
    for i in range(1, count + 1):
        try:
            task = generate_task(
                repo_path=repo,
                feature_category=feature_category,
                max_retries=3,
            )
            generated += 1
            print(
                f"  [{i}/{count}] VERIFIED {task.task_slug} ({task.task_id}) | "
                f"{task.feature_category} | {task.difficulty} | Harbor -> {task.harbor_dir}"
            )
        except Exception as exc:
            print(f"  [{i}/{count}] FAILED: {exc}", file=sys.stderr)
            return 1

    print(
        f"[ForgeBench] Completed: {generated}/{count} tasks verified, exported to {HARBOR_TASKS_DIR}, and saved to {TASKS_FILE}"
    )
    return 0


def cmd_export_harbor() -> int:
    tasks = load_tasks(TASKS_FILE)
    if not tasks:
        print("[ForgeBench] No tasks found in data/tasks.json.", file=sys.stderr)
        return 1

    all_ok = True
    for task in tasks:
        out_dir = export_harbor_task(task, output_root=HARBOR_TASKS_DIR)
        validation = validate_harbor_package(out_dir)
        status = "VALID" if validation["valid"] else "INVALID"
        if not validation["valid"]:
            all_ok = False
        print(f"  [{status}] {task.task_slug} -> {out_dir} | base_commit={task.base_commit[:12]}")
        if validation.get("lint_findings"):
            for f in validation["lint_findings"]:
                print(f"    LINT {f['rule']}: {f['message']}")
    return 0 if all_ok else 1


def cmd_mutate_check(task_slug: str | None) -> int:
    tasks = load_tasks(TASKS_FILE)
    if task_slug:
        tasks = [t for t in tasks if t.task_slug == task_slug or t.task_id == task_slug]
    if not tasks:
        print("[ForgeBench] No matching tasks found for mutation check.", file=sys.stderr)
        return 1

    all_passed = True
    for task in tasks:
        repo = _resolve_repo(task.repo_path)
        report = run_mutation_check(
            repo_path=repo,
            solution_patch=task.solution_patch,
            feature_test_code=task.feature_test_code,
            task_slug=task.task_slug,
            feature_test_filename=task.feature_test_filename,
        )
        status = "PASS" if report.passed else "FAIL"
        if not report.passed:
            all_passed = False
        print(
            f"  [{status}] {task.task_slug}: killed {report.killed_mutants}/{report.total_mutants} "
            f"mutants ({report.kill_rate * 100:.1f}%)"
        )
        for case in report.cases:
            c_status = "KILLED" if case.killed else "SURVIVED"
            print(f"    - {case.mutant_id} [{c_status}] {case.mutation_type}: {case.description}")
    return 0 if all_passed else 1


def cmd_benchmark(models: list[str], limit: int | None) -> int:
    tasks = load_tasks(TASKS_FILE)
    if not tasks:
        print("[ForgeBench] No verified tasks found in data/tasks.json.", file=sys.stderr)
        return 1

    if limit is not None and limit > 0:
        tasks = tasks[:limit]

    print(f"[ForgeBench] Benchmarking {len(tasks)} feature task(s) across models: {', '.join(models)}")
    for idx, task in enumerate(tasks, start=1):
        for model_name in models:
            try:
                res = evaluate_task(task, model_name)
                status = "PASS" if res.passed else "FAIL"
                print(
                    f"  [{idx}/{len(tasks)}] {task.task_slug} | {model_name} | "
                    f"{status} ({res.latency_sec}s)"
                )
            except Exception as exc:
                print(
                    f"  [{idx}/{len(tasks)}] {task.task_slug} | {model_name} | ERROR: {exc}",
                    file=sys.stderr,
                )

    summary = build_leaderboard_summary(tasks_file=TASKS_FILE, evals_file=EVALUATIONS_FILE)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== ForgeBench Leaderboard Summary ===")
    for m in summary["models"]:
        print(
            f"  {m['model_name']:<20} | "
            f"Evaluated: {m['tasks_evaluated']:<3} | "
            f"Passed: {m['passed']:<3} | "
            f"Pass@1: {m['pass_at_1']:>6.2f}% | "
            f"Avg Latency: {m['avg_latency_sec']}s"
        )
    print(f"\n[ForgeBench] Benchmark report saved to {REPORT_FILE}")
    return 0


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="ForgeBench CLI — Feature-Development Coding Task Factory & Harbor 0.25.x Pipeline"
    )
    parser.add_argument(
        "--generate",
        type=int,
        default=0,
        help="Number of verified feature-development tasks to generate.",
    )
    parser.add_argument(
        "--repo",
        type=str,
        default=DEFAULT_REPO_PATH,
        help=f"Path to allowed Track 1 repository (default: {DEFAULT_REPO_PATH}).",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        choices=FEATURE_CATEGORIES,
        help="Optional feature category filter.",
    )
    parser.add_argument(
        "--export-harbor",
        action="store_true",
        help="Export and validate Harbor 0.25.x packages for all tasks in data/tasks.json.",
    )
    parser.add_argument(
        "--mutate-check",
        action="store_true",
        help="Run mutation testing against reference solutions and feature tests.",
    )
    parser.add_argument(
        "--task-slug",
        type=str,
        default=None,
        help="Optional task slug or task_id filter for --mutate-check.",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="Run evaluation harness across tasks in data/tasks.json.",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=["gemini-2.5-flash", "gemini-2.5-pro"],
        help="List of model names to benchmark.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of tasks to evaluate during --benchmark.",
    )

    args = parser.parse_args()
    if not any([args.generate > 0, args.export_harbor, args.mutate_check, args.benchmark]):
        parser.print_help()
        return 0

    if args.generate > 0:
        code = cmd_generate(args.generate, args.repo, args.category)
        if code != 0:
            return code

    if args.export_harbor:
        code = cmd_export_harbor()
        if code != 0:
            return code

    if args.mutate_check:
        code = cmd_mutate_check(args.task_slug)
        if code != 0:
            return code

    if args.benchmark:
        code = cmd_benchmark(args.models, args.limit)
        if code != 0:
            return code

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
