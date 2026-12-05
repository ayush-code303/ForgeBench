"""Isolated workspace pytest runner, patch generator, and Feature Sanity Verification Gate."""

import ast
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .schemas import FileEdit


def _ignore_copy_patterns(_dir: str, names: List[str]) -> set[str]:
    ignored = {"__pycache__", ".pytest_cache", ".venv", "venv", "dist", "build"}
    return {n for n in names if n in ignored}


def build_pytest_env(workdir: Path) -> Dict[str, str]:
    """Construct an isolated environment preferring `workdir/src` and `workdir`."""
    env = os.environ.copy()
    paths: List[str] = []
    src_dir = workdir / "src"
    if src_dir.is_dir():
        paths.append(str(src_dir))
    paths.append(str(workdir))
    existing_pp = env.get("PYTHONPATH", "")
    if existing_pp:
        paths.append(existing_pp)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONUTF8"] = "1"
    return env


def run_pytest(
    workdir: Path,
    test_targets: Optional[List[str]] = None,
    extra_args: Optional[List[str]] = None,
    timeout: int = 120,
) -> Tuple[bool, str]:
    """Execute pytest inside `workdir` with isolated PYTHONPATH and timeout."""
    env = build_pytest_env(workdir)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "-p",
        "no:cacheprovider",
        "-W",
        "default::pytest.PytestRemovedIn10Warning",
    ]
    if extra_args:
        cmd.extend(extra_args)
    if test_targets:
        cmd.extend(test_targets)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = "\n".join(
            part for part in (proc.stdout.strip(), proc.stderr.strip()) if part
        )
        return proc.returncode == 0, output
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        combined = f"pytest timed out after {timeout}s.\n{out}\n{err}".strip()
        return False, combined


def collect_pytest_nodeids(
    workdir: Path,
    test_targets: List[str],
    extra_args: Optional[List[str]] = None,
    timeout: int = 60,
) -> List[str]:
    """Collect exact pytest node IDs for `fail_to_pass.json` / `pass_to_pass.json`."""
    env = build_pytest_env(workdir)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "--collect-only",
        "-q",
        "--disable-warnings",
        "-p",
        "no:cacheprovider",
        "-W",
        "ignore::pytest.PytestRemovedIn10Warning",
    ]
    if extra_args:
        cmd.extend(extra_args)
    cmd.extend(test_targets)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    nodeids: List[str] = []
    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("=", "-", "no tests", "WARNING", "Test:")):
            continue
        file_part = line.split("::", 1)[0]
        if "::" in line and file_part.endswith(".py") and not line.startswith("<"):
            nodeids.append(line)
    return nodeids


def align_indentation(original_code: str, replacement_code: str) -> str:
    """Match indentation of `replacement_code` to `original_code` if needed."""
    orig_lines = [line for line in original_code.splitlines() if line.strip()]
    repl_lines = [line for line in replacement_code.splitlines() if line.strip()]
    if not orig_lines or not repl_lines:
        return replacement_code

    orig_indent = len(orig_lines[0]) - len(orig_lines[0].lstrip(" "))
    repl_indent = len(repl_lines[0]) - len(repl_lines[0].lstrip(" "))
    if orig_indent == repl_indent:
        return replacement_code

    dedented = textwrap.dedent(replacement_code)
    prefix = " " * orig_indent
    return "\n".join(
        f"{prefix}{line}" if line.strip() else "" for line in dedented.splitlines()
    )


def find_primary_test_file(workdir: Path) -> Optional[Path]:
    """Locate a representative pytest file inside `workdir`."""
    tests_dir = workdir / "tests"
    if tests_dir.is_dir():
        candidates = sorted(tests_dir.glob("test_*.py"))
        if candidates:
            return candidates[0]
    root_candidates = sorted(workdir.glob("test_*.py"))
    if root_candidates:
        return root_candidates[0]
    all_candidates = sorted(workdir.rglob("test_*.py"))
    return all_candidates[0] if all_candidates else None


def find_default_regression_targets(workdir: Path) -> List[str]:
    """Discover existing pytest files in `workdir/tests/`."""
    tests_dir = workdir / "tests"
    if tests_dir.is_dir():
        files = sorted(
            p.relative_to(workdir).as_posix()
            for p in tests_dir.glob("test_*.py")
            if not p.name.startswith("test_feature_")
        )
        if files:
            return files
    return []


def apply_file_edits(workdir: Path, edits: List[FileEdit]) -> Tuple[bool, str]:
    """Apply FileEdit replacements inside `workdir` and return (ok, message)."""
    for edit in edits:
        target_file = workdir / edit.file_path
        if not target_file.is_file():
            return False, f"Target file missing: {edit.file_path}"

        source = target_file.read_text(encoding="utf-8")
        if edit.original_snippet not in source:
            return (
                False,
                f"Could not locate original_snippet in {edit.file_path}",
            )
        aligned = align_indentation(edit.original_snippet, edit.updated_snippet)
        updated = source.replace(edit.original_snippet, aligned, 1)
        try:
            ast.parse(updated, filename=edit.file_path)
        except SyntaxError as exc:
            return False, f"SyntaxError after editing {edit.file_path}: {exc}"
        target_file.write_text(updated, encoding="utf-8")
    return True, "Edits applied cleanly"


def build_unified_diff(repo_root: Path, edits: List[FileEdit]) -> str:
    """Generate a git-apply-compatible unified diff for a list of FileEdits."""
    file_contents: Dict[str, str] = {}
    original_contents: Dict[str, str] = {}

    for edit in edits:
        rel = edit.file_path.replace("\\", "/")
        if rel not in original_contents:
            path = repo_root / rel
            if not path.is_file():
                raise FileNotFoundError(f"Target file missing: {rel}")
            text = path.read_text(encoding="utf-8")
            original_contents[rel] = text
            file_contents[rel] = text

        current = file_contents[rel]
        if edit.original_snippet not in current:
            raise ValueError(f"original_snippet not found in {rel}")
        aligned = align_indentation(edit.original_snippet, edit.updated_snippet)
        file_contents[rel] = current.replace(edit.original_snippet, aligned, 1)

    diff_chunks: List[str] = []
    for rel, orig_text in original_contents.items():
        new_text = file_contents[rel]
        orig_lines = orig_text.splitlines(keepends=True)
        new_lines = new_text.splitlines(keepends=True)
        diff = difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
        chunk = "".join(diff)
        if chunk:
            diff_chunks.append(chunk)
    return "".join(diff_chunks)


def apply_unified_patch(workdir: Path, patch_text: str) -> Tuple[bool, str]:
    """Apply a unified diff patch inside `workdir` using `git apply`."""
    if not patch_text.strip():
        return False, "Empty patch text"
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".patch", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(patch_text)
        patch_path = Path(tmp.name)

    try:
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_path)],
            cwd=str(workdir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            err = "\n".join(p for p in (proc.stdout.strip(), proc.stderr.strip()) if p)
            return False, f"git apply failed: {err}"
        return True, "Patch applied cleanly"
    finally:
        patch_path.unlink(missing_ok=True)


def _extract_test_names(test_code: str) -> List[str]:
    return re.findall(r"^def\s+(test_[A-Za-z0-9_]+)\s*\(", test_code, flags=re.MULTILINE)


def verify_feature_candidate(
    repo_path: Path,
    edits: List[FileEdit],
    feature_test_code: str,
    feature_test_filename: str = "tests/test_feature_generated.py",
    regression_targets: Optional[List[str]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Enforce the Feature Sanity Verification Gate in an isolated TemporaryDirectory.

    Gate A (nop / Base Commit Check):
      1. Existing regression tests MUST PASS on unmodified base commit.
      2. New feature tests MUST FAIL on unmodified base commit.

    Gate B (oracle / Reference Solution Check):
      1. Reference solution edits/patch applies cleanly to base commit.
      2. Existing regression tests MUST PASS after reference solution.
      3. New feature tests MUST PASS after reference solution.
    """
    src_repo = Path(repo_path).resolve()
    if not src_repo.is_dir():
        return False, f"Repository path not found: {repo_path}", {}

    if not edits:
        return False, "No file_edits provided for feature implementation.", {}

    # Syntax validation of feature tests
    clean_test_code = textwrap.dedent(feature_test_code).strip() + "\n"
    try:
        ast.parse(clean_test_code)
    except SyntaxError as exc:
        return False, f"Invalid syntax in feature_test_code: {exc}", {"error": str(exc)}

    if not _extract_test_names(clean_test_code):
        return False, "feature_test_code must define at least one test_* function.", {}

    # Build unified patch from clean source repo
    try:
        solution_patch = build_unified_diff(src_repo, edits)
    except Exception as exc:
        return False, f"Failed to construct unified diff: {exc}", {"error": str(exc)}

    if not solution_patch.strip():
        return False, "Reference solution produces an empty diff.", {}

    with tempfile.TemporaryDirectory(prefix="forgebench_feature_verify_") as tmpdir:
        workdir = Path(tmpdir) / src_repo.name
        shutil.copytree(src_repo, workdir, ignore=_ignore_copy_patterns)

        # Write new feature test file
        rel_test_path = feature_test_filename.replace("\\", "/")
        feature_test_path = workdir / rel_test_path
        feature_test_path.parent.mkdir(parents=True, exist_ok=True)
        feature_test_path.write_text(clean_test_code, encoding="utf-8")

        reg_targets = regression_targets or find_default_regression_targets(workdir)
        if not reg_targets:
            return False, "No existing pytest regression tests found in repository.", {}

        # On Windows Python 3.13, click 8.1.8's test_filename_formatting fails due to ntpath bytes decoding;
        # exclude only that Windows-specific host quirk when running full local regression.
        reg_extra_args = (
            ["-k", "not test_filename_formatting"]
            if os.name == "nt" and src_repo.name == "click"
            else None
        )

        # Gate A.1: Regression tests on unmodified base commit MUST PASS
        reg_base_ok, reg_base_log = run_pytest(
            workdir, test_targets=reg_targets, extra_args=reg_extra_args
        )
        if not reg_base_ok:
            return (
                False,
                "Gate A (nop) failed: baseline regression tests failed on base commit.",
                {"nop_trace": reg_base_log},
            )

        # Gate A.2: New feature tests on unmodified base commit MUST FAIL
        feat_base_ok, feat_base_log = run_pytest(workdir, test_targets=[rel_test_path])
        if feat_base_ok:
            return (
                False,
                "Gate A (nop) failed: new feature tests passed on unmodified base commit (feature may already exist or tests are trivial).",
                {"nop_trace": feat_base_log},
            )

        fail_to_pass = collect_pytest_nodeids(workdir, [rel_test_path])
        pass_to_pass = collect_pytest_nodeids(
            workdir, reg_targets, extra_args=reg_extra_args
        )

        # Gate B.1: Apply reference patch cleanly
        patch_ok, patch_msg = apply_unified_patch(workdir, solution_patch)
        if not patch_ok:
            return False, f"Gate B (oracle) failed: {patch_msg}", {"nop_trace": feat_base_log}

        # Gate B.2: New feature tests MUST PASS after reference solution
        feat_sol_ok, feat_sol_log = run_pytest(workdir, test_targets=[rel_test_path])
        if not feat_sol_ok:
            return (
                False,
                "Gate B (oracle) failed: new feature tests failed after applying reference solution.",
                {"nop_trace": feat_base_log, "oracle_trace": feat_sol_log},
            )

        # Gate B.3: Regression tests MUST STILL PASS after reference solution
        reg_sol_ok, reg_sol_log = run_pytest(
            workdir, test_targets=reg_targets, extra_args=reg_extra_args
        )
        if not reg_sol_ok:
            return (
                False,
                "Gate B (oracle) failed: regression tests broke after applying reference solution.",
                {"nop_trace": feat_base_log, "oracle_trace": reg_sol_log},
            )

        nop_trace = f"=== REGRESSION (BASE) PASS ===\n{reg_base_log}\n\n=== FEATURE TESTS (BASE / NOP) FAIL AS EXPECTED ===\n{feat_base_log}"
        oracle_trace = f"=== FEATURE TESTS (ORACLE) PASS ===\n{feat_sol_log}\n\n=== REGRESSION (ORACLE) PASS ===\n{reg_sol_log}"

        return (
            True,
            "Verified (nop=0.0, oracle=1.0)",
            {
                "solution_patch": solution_patch,
                "fail_to_pass": fail_to_pass,
                "pass_to_pass": pass_to_pass,
                "nop_trace": nop_trace,
                "oracle_trace": oracle_trace,
            },
        )
