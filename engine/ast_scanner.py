"""Cross-file Python AST dependency scanner and Git metadata inspector for ForgeBench."""

import ast
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .schemas import CandidateFunction, RepoMetadata

ALLOWED_REPOS = {
    "pallets/click",
    "colinhacks/zod",
    "open-source-parsers/jsoncpp",
}

EXCLUDED_DIRS = {
    "tests",
    "test",
    "docs",
    "examples",
    "build",
    "dist",
    "__pycache__",
    ".venv",
    "venv",
    ".git",
    "node_modules",
    ".pytest_cache",
}


def _should_skip(path: Path, repo_root: Path) -> bool:
    rel_parts = path.relative_to(repo_root).parts
    for part in rel_parts[:-1]:
        if part in EXCLUDED_DIRS or part.startswith("."):
            return True
    name = path.name
    if name.startswith("test_") or name in {"__init__.py", "conftest.py", "setup.py"}:
        return True
    return False


def _run_git(repo_root: Path, *args: str) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _normalize_repo_url(remote_url: Optional[str], fallback_name: str) -> Tuple[str, str]:
    if not remote_url:
        if fallback_name == "click":
            return "pallets/click", "https://github.com/pallets/click"
        return fallback_name, f"https://github.com/{fallback_name}"

    cleaned = remote_url.strip()
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if cleaned.startswith("git@github.com:"):
        slug = cleaned.split("git@github.com:", 1)[1]
        return slug, f"https://github.com/{slug}"
    if "github.com/" in cleaned:
        slug = cleaned.split("github.com/", 1)[1].strip("/")
        return slug, f"https://github.com/{slug}"
    return fallback_name, cleaned


def _detect_license(repo_root: Path) -> str:
    for candidate in ("LICENSE.txt", "LICENSE.rst", "LICENSE", "LICENSE.md"):
        license_path = repo_root / candidate
        if license_path.is_file():
            text = license_path.read_text(encoding="utf-8", errors="replace")
            if "Redistribution and use in source and binary forms" in text:
                if "Neither the name of" in text or "may not be used to endorse" in text:
                    return "BSD-3-Clause"
                return "BSD-2-Clause"
            if "MIT License" in text:
                return "MIT"
            if "Apache License" in text:
                return "Apache-2.0"
    return "BSD-3-Clause"


def get_repo_metadata(repo_path: Path) -> RepoMetadata:
    """Inspect a local git clone and return verified RepoMetadata with 40-char SHA."""
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {repo_path}")

    base_commit = _run_git(root, "rev-parse", "HEAD")
    if not base_commit:
        raise RuntimeError(
            f"Target repository at {repo_path} is not a valid git repository with a HEAD commit."
        )

    remote_url = _run_git(root, "remote", "get-url", "origin")
    repo_name, repo_url = _normalize_repo_url(remote_url, root.name)
    if repo_name not in ALLOWED_REPOS:
        raise ValueError(
            f"Repository '{repo_name}' is not an allowed Track 1 starter repo. "
            f"Allowed repositories: {sorted(ALLOWED_REPOS)}."
        )

    release_tag = _run_git(root, "describe", "--tags", "--exact-match")
    license_name = _detect_license(root)
    try:
        rel_path = root.relative_to(Path(__file__).resolve().parent.parent).as_posix()
    except ValueError:
        rel_path = root.as_posix()

    return RepoMetadata(
        repo_name=repo_name,
        repo_url=repo_url,
        repo_path=rel_path,
        base_commit=base_commit,
        release_tag=release_tag,
        license=license_name,
        test_framework="pytest" if repo_name == "pallets/click" else "unknown",
    )


def _extract_functions_from_file(
    file_path: Path,
    repo_root: Path,
    min_lines: int = 8,
    max_lines: int = 85,
) -> Tuple[List[CandidateFunction], str, List[str]]:
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))
    lines = source.splitlines()
    rel_path = file_path.relative_to(repo_root).as_posix()

    candidates: List[CandidateFunction] = []
    target_items: List[Tuple[Optional[str], ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            target_items.append((None, node))
        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    target_items.append((node.name, child))

    for class_name, node in target_items:
        if node.name.startswith("__") and node.name.endswith("__") and node.name != "__init__":
            continue
        start = node.lineno
        end = node.end_lineno or node.lineno
        length = end - start + 1
        if min_lines <= length <= max_lines:
            code = "\n".join(lines[start - 1 : end])
            candidates.append(
                CandidateFunction(
                    file_path=rel_path,
                    func_name=node.name,
                    class_name=class_name,
                    start_line=start,
                    end_line=end,
                    code=code,
                )
            )
    return candidates, source, lines


def _collect_symbol_references(tree: ast.AST) -> Dict[str, List[int]]:
    """Map referenced function/method/class names to the line numbers where they appear."""
    refs: Dict[str, List[int]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                refs.setdefault(node.func.id, []).append(node.lineno)
            elif isinstance(node.func, ast.Attribute):
                refs.setdefault(node.func.attr, []).append(node.lineno)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            refs.setdefault(node.id, []).append(node.lineno)
        elif isinstance(node, ast.Attribute):
            refs.setdefault(node.attr, []).append(node.lineno)
    return refs


def _build_snippet(lines: List[str], line_numbers: List[int], context: int = 4) -> str:
    if not line_numbers:
        return ""
    target = line_numbers[0]
    start = max(1, target - context)
    end = min(len(lines), target + context)
    numbered = [f"{idx}: {lines[idx - 1]}" for idx in range(start, end + 1)]
    return "\n".join(numbered)


def scan_repository(
    repo_path: Path,
    min_lines: int = 8,
    max_lines: int = 85,
) -> List[CandidateFunction]:
    """Scan a Python repository for non-trivial extension points and map cross-file callers."""
    root = Path(repo_path).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {repo_path}")

    py_files = sorted(
        p for p in root.rglob("*.py") if not _should_skip(p, root)
    )

    all_candidates: List[CandidateFunction] = []
    parsed_files: Dict[str, Tuple[ast.AST, List[str]]] = {}

    for py_file in py_files:
        try:
            candidates, source, lines = _extract_functions_from_file(
                py_file, root, min_lines=min_lines, max_lines=max_lines
            )
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError:
            continue
        rel_path = py_file.relative_to(root).as_posix()
        parsed_files[rel_path] = (tree, lines)
        all_candidates.extend(candidates)

    file_refs: Dict[str, Dict[str, List[int]]] = {
        rel: _collect_symbol_references(tree)
        for rel, (tree, _) in parsed_files.items()
    }

    for candidate in all_candidates:
        caller_files: Set[str] = set()
        caller_snippets: Dict[str, str] = {}
        lookup_symbol = candidate.class_name if candidate.func_name == "__init__" and candidate.class_name else candidate.func_name
        for rel_path, refs in file_refs.items():
            if rel_path == candidate.file_path:
                continue
            hit_lines = refs.get(lookup_symbol)
            if hit_lines:
                caller_files.add(rel_path)
                _, lines = parsed_files[rel_path]
                caller_snippets[rel_path] = _build_snippet(lines, hit_lines)
        candidate.caller_files = sorted(caller_files)
        candidate.caller_snippets = caller_snippets

    all_candidates.sort(
        key=lambda c: (
            -len(c.caller_files),
            -(c.end_line - c.start_line + 1),
            c.file_path,
            c.start_line,
        )
    )
    return all_candidates
