"""Standalone mutation check script for Harbor 0.25.x task packages."""

import argparse
import json
import sys
import tomllib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.mutation import run_mutation_check  # noqa: E402


def check_task_dir(task_dir: Path, repo_path: Path, max_mutants: int = 5) -> dict:
    task_dir = task_dir.resolve()
    config = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    slug = config.get("task", {}).get("name", task_dir.name).split("/")[-1]
    patch_text = (task_dir / "solution" / "solution.patch").read_text(encoding="utf-8")

    feature_tests = sorted((task_dir / "tests").glob("test_feature_*.py"))
    if not feature_tests:
        raise FileNotFoundError(f"No tests/test_feature_*.py found in {task_dir}")
    test_file = feature_tests[0]
    test_code = test_file.read_text(encoding="utf-8")

    report = run_mutation_check(
        repo_path=repo_path,
        solution_patch=patch_text,
        feature_test_code=test_code,
        task_slug=slug,
        feature_test_filename=f"tests/{test_file.name}",
        max_mutants=max_mutants,
    )
    return report.model_dump()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deliberately mutate reference solutions to verify feature tests catch broken code."
    )
    parser.add_argument(
        "--task-dir",
        type=str,
        default=None,
        help="Path to a single Harbor task directory (e.g. harbor_tasks/click-choice-suggest-closest).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run mutation checks across all packages in harbor_tasks/.",
    )
    parser.add_argument(
        "--repo",
        type=str,
        default="repos/click",
        help="Path to the pinned base repository (default: repos/click).",
    )
    parser.add_argument(
        "--max-mutants",
        type=int,
        default=5,
        help="Maximum mutants per task (default: 5).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="validation_evidence/mutation_summary.json",
        help="Where to save the JSON mutation report.",
    )
    args = parser.parse_args()

    repo_path = Path(args.repo)
    if not repo_path.is_absolute():
        repo_path = (ROOT_DIR / repo_path).resolve()

    if args.task_dir:
        p = Path(args.task_dir)
        targets = [p if p.is_absolute() else (ROOT_DIR / p).resolve()]
    elif args.all:
        targets = sorted(
            d for d in (ROOT_DIR / "harbor_tasks").iterdir() if d.is_dir() and (d / "task.toml").is_file()
        )
    else:
        parser.print_help()
        return 0

    reports = []
    all_passed = True
    for task_dir in targets:
        rep = check_task_dir(task_dir, repo_path=repo_path, max_mutants=args.max_mutants)
        reports.append(rep)
        if not rep["passed"]:
            all_passed = False
        status = "PASS" if rep["passed"] else "FAIL"
        print(
            f"[{status}] {rep['task_slug']}: killed {rep['killed_mutants']}/{rep['total_mutants']} "
            f"mutants ({rep['kill_rate'] * 100:.1f}%)"
        )
        for case in rep["cases"]:
            tag = "KILLED" if case["killed"] else "SURVIVED"
            print(f"  - {case['mutant_id']} [{tag}] {case['mutation_type']}: {case['description']}")

    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = (ROOT_DIR / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(f"\nSaved mutation summary to {out_path}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
