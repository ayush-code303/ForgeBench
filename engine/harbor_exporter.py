"""Harbor 0.25.x task package exporter and validator for ForgeBench."""

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import toml

from .schemas import FeatureTask

HARBOR_TASKS_DIR = Path(__file__).resolve().parent.parent / "harbor_tasks"


def sanitize_slug(value: str) -> str:
    """Normalize a string into a valid Harbor package short name."""
    slug = re.sub(r"[^a-z0-9-]+", "-", value.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug or "feature-task"


def build_task_toml(task: FeatureTask) -> str:
    """Build a Harbor 0.25.x compliant `task.toml` string."""
    slug = sanitize_slug(task.task_slug)
    payload: Dict[str, Any] = {
        "schema_version": "1.4",
        "task": {
            "name": f"forgebench/{slug}",
            "version": "1.0.0",
            "description": task.feature_title,
            "keywords": [
                "click",
                "python",
                "feature-development",
                task.feature_category,
            ],
        },
        "metadata": {
            "repo": task.repo_name,
            "repo_url": task.repo_url,
            "base_commit": task.base_commit,
            "release_tag": task.release_tag or "",
            "license": task.license,
            "task_type": "feature_development",
            "feature_category": task.feature_category,
            "difficulty": task.difficulty,
            "target_files": task.target_files or [task.file_path],
            "test_framework": "pytest",
        },
        "verifier": {
            "timeout_sec": 300.0,
        },
        "agent": {
            "timeout_sec": 600.0,
        },
        "environment": {
            "build_timeout_sec": 600.0,
            "cpus": 2,
            "memory_mb": 2048,
            "storage_mb": 4096,
        },
    }

    sections = [
        toml.dumps({"schema_version": payload["schema_version"]}).strip(),
        toml.dumps({"task": payload["task"]}).strip(),
        toml.dumps({"metadata": payload["metadata"]}).strip(),
        toml.dumps({"verifier": payload["verifier"]}).strip(),
        toml.dumps({"agent": payload["agent"]}).strip(),
        toml.dumps({"environment": payload["environment"]}).strip(),
    ]
    return "\n\n".join(sections) + "\n"


def build_dockerfile(task: FeatureTask) -> str:
    """Build `environment/Dockerfile` pinned to the exact 40-char base_commit."""
    return (
        "FROM python:3.12-slim\n\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends \\\n"
        "    git \\\n"
        "    patch \\\n"
        "    && rm -rf /var/lib/apt/lists/*\n\n"
        "WORKDIR /app\n\n"
        f"RUN git clone {task.repo_url}.git /app \\\n"
        f"    && git checkout {task.base_commit}\n\n"
        "RUN python -m pip install --no-cache-dir flit-core==3.10.1 pytest==8.3.4 \\\n"
        "    && python -m pip install --no-cache-dir --no-build-isolation -e .\n"
    )


def build_solve_sh() -> str:
    """Build `solution/solve.sh` for Harbor's oracle agent."""
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n\n"
        "cd /app\n"
        "git apply --whitespace=nowarn /solution/solution.patch\n"
    )


def build_test_sh(feature_test_basename: str) -> str:
    """Build `tests/test.sh` computing Harbor reward: 0.0 on regression failure, else share of passing feature tests."""
    return (
        "#!/usr/bin/env bash\n"
        "set -u\n\n"
        "mkdir -p /logs/verifier\n"
        "cd /app\n\n"
        "pytest -q --tb=short -p no:cacheprovider tests/\n"
        "REG_STATUS=$?\n\n"
        "if [ \"$REG_STATUS\" -ne 0 ]; then\n"
        "  echo \"0.0\" > /logs/verifier/reward.txt\n"
        "  exit 0\n"
        "fi\n\n"
        f"pytest -q --tb=short -p no:cacheprovider --junitxml=/tmp/feature_results.xml /tests/{feature_test_basename}\n"
        "python - <<'PY'\n"
        "import xml.etree.ElementTree as ET\n"
        "from pathlib import Path\n\n"
        "xml_path = Path('/tmp/feature_results.xml')\n"
        "reward_path = Path('/logs/verifier/reward.txt')\n"
        "if not xml_path.is_file():\n"
        "    reward_path.write_text('0.0\\n', encoding='utf-8')\n"
        "    raise SystemExit(0)\n"
        "root = ET.parse(xml_path).getroot()\n"
        "suites = [root] if root.tag == 'testsuite' else list(root.findall('testsuite'))\n"
        "total = sum(int(s.attrib.get('tests', 0)) for s in suites)\n"
        "failed = sum(int(s.attrib.get('failures', 0)) + int(s.attrib.get('errors', 0)) + int(s.attrib.get('skipped', 0)) for s in suites)\n"
        "passed = max(0, total - failed)\n"
        "if total <= 0:\n"
        "    reward = 0.0\n"
        "elif passed == total:\n"
        "    reward = 1.0\n"
        "else:\n"
        "    reward = round(passed / total, 4)\n"
        "reward_path.write_text(f'{reward}\\n', encoding='utf-8')\n"
        "PY\n"
        "exit 0\n"
    )


def _write_lf(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


def export_harbor_task(
    task: FeatureTask,
    output_root: Path = HARBOR_TASKS_DIR,
) -> Path:
    """Export a verified FeatureTask to a Harbor 0.25.x task package directory."""
    slug = sanitize_slug(task.task_slug)
    task_dir = Path(output_root) / slug
    env_dir = task_dir / "environment"
    sol_dir = task_dir / "solution"
    tests_dir = task_dir / "tests"

    env_dir.mkdir(parents=True, exist_ok=True)
    sol_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)

    feature_test_basename = Path(task.feature_test_filename).name
    if not feature_test_basename.startswith("test_"):
        feature_test_basename = f"test_{feature_test_basename}"

    _write_lf(task_dir / "instruction.md", task.instruction_md.strip() + "\n")
    _write_lf(task_dir / "task.toml", build_task_toml(task))
    _write_lf(env_dir / "Dockerfile", build_dockerfile(task))

    patch_content = task.solution_patch.rstrip("\n") + "\n"
    _write_lf(sol_dir / "solution.patch", patch_content)
    _write_lf(sol_dir / "solve.sh", build_solve_sh())

    _write_lf(tests_dir / "test.sh", build_test_sh(feature_test_basename))
    _write_lf(tests_dir / feature_test_basename, task.feature_test_code.strip() + "\n")
    _write_lf(tests_dir / "fail_to_pass.json", json.dumps(task.fail_to_pass, indent=2) + "\n")
    _write_lf(tests_dir / "pass_to_pass.json", json.dumps(task.pass_to_pass, indent=2) + "\n")

    return task_dir


def validate_harbor_package(task_dir: Path) -> Dict[str, Any]:
    """Validate a Harbor 0.25.x task package structure and lint rules."""
    task_path = Path(task_dir).resolve()
    required_files = [
        task_path / "instruction.md",
        task_path / "task.toml",
        task_path / "environment" / "Dockerfile",
        task_path / "solution" / "solve.sh",
        task_path / "solution" / "solution.patch",
        task_path / "tests" / "test.sh",
        task_path / "tests" / "fail_to_pass.json",
        task_path / "tests" / "pass_to_pass.json",
    ]
    missing = [str(p.relative_to(task_path).as_posix()) for p in required_files if not p.is_file()]
    if missing:
        return {"valid": False, "missing_files": missing, "harbor_checks": []}

    result: Dict[str, Any] = {
        "valid": True,
        "missing_files": [],
        "harbor_task_loaded": False,
        "base_commit_valid": False,
        "lint_findings": [],
    }

    try:
        from harbor.lint.models import DEFAULT_RULES, LintRule
        from harbor.lint.task import lint_task
        from harbor.models.task.task import Task

        htask = Task(task_path)
        result["harbor_task_loaded"] = Task.is_valid_dir(task_path)
        base_commit = str(htask.config.metadata.get("base_commit", ""))
        result["base_commit_valid"] = (
            len(base_commit) == 40
            and all(ch in "0123456789abcdef" for ch in base_commit.lower())
        )
        # Shared verifier is standard for single-container coding tasks where tests are uploaded post-agent.
        rules = set(DEFAULT_RULES) - {LintRule.SHARED_VERIFIER}
        findings = lint_task(task_path, selected_rules=rules)
        result["lint_findings"] = [
            {"rule": f.rule.value, "path": f.path, "message": f.message}
            for f in findings
        ]
        result["valid"] = (
            result["harbor_task_loaded"]
            and result["base_commit_valid"]
            and len(findings) == 0
        )
    except ImportError:
        # Fallback validation if harbor isn't installed in the active interpreter
        import tomllib

        raw = tomllib.loads((task_path / "task.toml").read_text(encoding="utf-8"))
        base_commit = str(raw.get("metadata", {}).get("base_commit", ""))
        result["base_commit_valid"] = (
            len(base_commit) == 40
            and all(ch in "0123456789abcdef" for ch in base_commit.lower())
        )
        result["valid"] = result["base_commit_valid"]

    return result
