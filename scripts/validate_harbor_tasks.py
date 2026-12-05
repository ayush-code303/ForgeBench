"""End-to-end validation suite for ForgeBench Harbor 0.25.x task packages.

Validates:
  1. Harbor 0.25.x directory structure, TaskConfig, base_commit 40-char SHA, and lint rules.
  2. Local nop pass (expected reward 0.0): regression tests pass, feature tests fail on base commit.
  3. Local oracle pass (expected reward 1.0): regression tests and feature tests pass after solution.patch.
  4. AST-guided mutation testing: deliberately mutates the reference solution and verifies feature tests kill mutants.
  5. Generates validation logs, metrics JSON, and ready-to-run Harbor Docker CLI commands under validation_evidence/.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.harbor_exporter import validate_harbor_package  # noqa: E402
from engine.mutation import run_mutation_check  # noqa: E402
from engine.verifier import (  # noqa: E402
    _ignore_copy_patterns,
    apply_unified_patch,
    run_pytest,
)


def validate_single_harbor_task(
    task_dir: Path,
    repo_path: Path,
    evidence_dir: Path,
    run_docker: bool = False,
) -> dict:
    task_dir = task_dir.resolve()
    slug = task_dir.name
    logs_dir = evidence_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    config = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    base_commit = str(config.get("metadata", {}).get("base_commit", ""))
    pkg_validation = validate_harbor_package(task_dir)

    fail_to_pass = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    pass_to_pass = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
    patch_text = (task_dir / "solution" / "solution.patch").read_text(encoding="utf-8")

    feature_test_files = sorted((task_dir / "tests").glob("test_feature_*.py"))
    if not feature_test_files:
        raise FileNotFoundError(f"Missing test_feature_*.py in {task_dir / 'tests'}")
    feat_file = feature_test_files[0]
    feat_code = feat_file.read_text(encoding="utf-8")
    rel_feat_path = f"tests/{feat_file.name}"

    reg_files = sorted({nodeid.split("::")[0] for nodeid in pass_to_pass if "::" in nodeid})
    reg_extra = (
        ["-k", "not test_filename_formatting"]
        if os.name == "nt" and repo_path.name == "click"
        else None
    )

    # 1. Local nop simulation (base commit)
    with tempfile.TemporaryDirectory(prefix=f"fb_nop_{slug}_") as tmpdir:
        workdir = Path(tmpdir) / repo_path.name
        shutil.copytree(repo_path, workdir, ignore=_ignore_copy_patterns)
        (workdir / rel_feat_path).write_text(feat_code, encoding="utf-8")

        nop_reg_ok, nop_reg_out = run_pytest(workdir, test_targets=reg_files, extra_args=reg_extra)
        nop_feat_ok, nop_feat_out = run_pytest(workdir, test_targets=[rel_feat_path])
        nop_reward = 1.0 if (nop_reg_ok and nop_feat_ok) else 0.0
        nop_valid = nop_reg_ok and (not nop_feat_ok) and (nop_reward == 0.0)
        (logs_dir / f"{slug}_nop.log").write_text(
            f"=== REGRESSION (PASS EXPECTED) ok={nop_reg_ok} ===\n{nop_reg_out}\n\n"
            f"=== FEATURE (FAIL EXPECTED) ok={nop_feat_ok} ===\n{nop_feat_out}\n\n"
            f"computed_reward={nop_reward}\n",
            encoding="utf-8",
        )

    # 2. Local oracle simulation (base commit + solution.patch)
    with tempfile.TemporaryDirectory(prefix=f"fb_oracle_{slug}_") as tmpdir:
        workdir = Path(tmpdir) / repo_path.name
        shutil.copytree(repo_path, workdir, ignore=_ignore_copy_patterns)
        (workdir / rel_feat_path).write_text(feat_code, encoding="utf-8")

        patch_ok, patch_msg = apply_unified_patch(workdir, patch_text)
        ora_feat_ok, ora_feat_out = (False, patch_msg)
        ora_reg_ok, ora_reg_out = (False, "")
        if patch_ok:
            ora_feat_ok, ora_feat_out = run_pytest(workdir, test_targets=[rel_feat_path])
            ora_reg_ok, ora_reg_out = run_pytest(workdir, test_targets=reg_files, extra_args=reg_extra)
        oracle_reward = 1.0 if (patch_ok and ora_feat_ok and ora_reg_ok) else 0.0
        oracle_valid = patch_ok and ora_feat_ok and ora_reg_ok and (oracle_reward == 1.0)
        (logs_dir / f"{slug}_oracle.log").write_text(
            f"=== PATCH APPLY ok={patch_ok} ({patch_msg}) ===\n\n"
            f"=== FEATURE (PASS EXPECTED) ok={ora_feat_ok} ===\n{ora_feat_out}\n\n"
            f"=== REGRESSION (PASS EXPECTED) ok={ora_reg_ok} ===\n{ora_reg_out}\n\n"
            f"computed_reward={oracle_reward}\n",
            encoding="utf-8",
        )

    # 3. Mutation check
    mut_report = run_mutation_check(
        repo_path=repo_path,
        solution_patch=patch_text,
        feature_test_code=feat_code,
        task_slug=slug,
        feature_test_filename=rel_feat_path,
    )
    (logs_dir / f"{slug}_mutation.json").write_text(
        json.dumps(mut_report.model_dump(), indent=2), encoding="utf-8"
    )

    docker_nop_status = "not_run"
    docker_oracle_status = "not_run"
    if run_docker:
        out_nop = evidence_dir / "harbor_runs" / slug / "nop"
        out_ora = evidence_dir / "harbor_runs" / slug / "oracle"
        out_nop.mkdir(parents=True, exist_ok=True)
        out_ora.mkdir(parents=True, exist_ok=True)
        p_nop = subprocess.run(
            ["harbor", "run", "-p", str(task_dir), "-a", "nop", "-k", "1", "-o", str(out_nop), "--no-delete", "-y"],
            capture_output=True,
            text=True,
        )
        docker_nop_status = f"exit={p_nop.returncode}"
        p_ora = subprocess.run(
            ["harbor", "run", "-p", str(task_dir), "-a", "oracle", "-k", "1", "-o", str(out_ora), "--no-delete", "-y"],
            capture_output=True,
            text=True,
        )
        docker_oracle_status = f"exit={p_ora.returncode}"

    return {
        "task_slug": slug,
        "base_commit": base_commit,
        "harbor_package_valid": pkg_validation["valid"],
        "harbor_task_loaded": pkg_validation.get("harbor_task_loaded", False),
        "lint_findings": pkg_validation.get("lint_findings", []),
        "fail_to_pass_count": len(fail_to_pass),
        "pass_to_pass_count": len(pass_to_pass),
        "local_nop_valid": nop_valid,
        "local_nop_reward": nop_reward,
        "local_oracle_valid": oracle_valid,
        "local_oracle_reward": oracle_reward,
        "mutation_passed": mut_report.passed,
        "mutation_killed": mut_report.killed_mutants,
        "mutation_total": mut_report.total_mutants,
        "mutation_kill_rate": mut_report.kill_rate,
        "docker_nop_status": docker_nop_status,
        "docker_oracle_status": docker_oracle_status,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate all ForgeBench Harbor 0.25.x tasks.")
    parser.add_argument("--harbor-dir", type=str, default="harbor_tasks")
    parser.add_argument("--repo", type=str, default="repos/click")
    parser.add_argument("--evidence-dir", type=str, default="validation_evidence")
    parser.add_argument("--run-docker", action="store_true", help="Also run `harbor run` via Docker.")
    args = parser.parse_args()

    harbor_root = (ROOT_DIR / args.harbor_dir).resolve()
    repo_path = (ROOT_DIR / args.repo).resolve()
    evidence_dir = (ROOT_DIR / args.evidence_dir).resolve()
    evidence_dir.mkdir(parents=True, exist_ok=True)

    task_dirs = sorted(
        d for d in harbor_root.iterdir() if d.is_dir() and (d / "task.toml").is_file()
    )
    if not task_dirs:
        print(f"No Harbor task directories found in {harbor_root}", file=sys.stderr)
        return 1

    results = []
    ps_commands = ["# Harbor 0.25.x nop & oracle validation commands (PowerShell)"]
    sh_commands = ["#!/usr/bin/env bash", "set -euo pipefail", ""]

    all_ok = True
    for task_dir in task_dirs:
        res = validate_single_harbor_task(
            task_dir=task_dir,
            repo_path=repo_path,
            evidence_dir=evidence_dir,
            run_docker=args.run_docker,
        )
        results.append(res)
        ok = (
            res["harbor_package_valid"]
            and res["local_nop_valid"]
            and res["local_oracle_valid"]
            and res["mutation_passed"]
        )
        if not ok:
            all_ok = False
        slug = res["task_slug"]
        print(
            f"[{'PASS' if ok else 'FAIL'}] {slug} | "
            f"nop={res['local_nop_reward']} | oracle={res['local_oracle_reward']} | "
            f"mutants={res['mutation_killed']}/{res['mutation_total']} ({res['mutation_kill_rate']*100:.0f}%) | "
            f"harbor_valid={res['harbor_package_valid']}"
        )

        ps_commands.append(
            f"harbor run -p harbor_tasks/{slug} -a nop -k 1 -o validation_evidence/harbor_runs/{slug}_nop --no-delete -y"
        )
        ps_commands.append(
            f"harbor run -p harbor_tasks/{slug} -a oracle -k 1 -o validation_evidence/harbor_runs/{slug}_oracle --no-delete -y"
        )
        sh_commands.append(
            f"harbor run -p harbor_tasks/{slug} -a nop -k 1 -o validation_evidence/harbor_runs/{slug}_nop --no-delete -y"
        )
        sh_commands.append(
            f"harbor run -p harbor_tasks/{slug} -a oracle -k 1 -o validation_evidence/harbor_runs/{slug}_oracle --no-delete -y"
        )

    summary = {
        "total_tasks": len(results),
        "all_passed": all_ok,
        "repo": "pallets/click",
        "base_commit": results[0]["base_commit"] if results else "",
        "tasks": results,
    }
    (evidence_dir / "validation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (evidence_dir / "harbor_commands.ps1").write_text(
        "\n".join(ps_commands) + "\n", encoding="utf-8"
    )
    with (evidence_dir / "harbor_commands.sh").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(sh_commands) + "\n")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
