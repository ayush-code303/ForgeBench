"""AST-guided mutation testing engine for validating feature test sensitivity."""

import ast
import copy
import re
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .schemas import MutationCaseResult, MutationReport
from .verifier import _ignore_copy_patterns, apply_unified_patch, run_pytest


def parse_patch_changed_lines(patch_text: str) -> Dict[str, Set[int]]:
    """Parse a unified diff and map each modified file path to added/changed 1-based line numbers."""
    changed: Dict[str, Set[int]] = {}
    current_file: Optional[str] = None
    new_line_no = 0

    for raw_line in patch_text.splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target.startswith("b/"):
                target = target[2:]
            current_file = None if target == "/dev/null" else target
            if current_file:
                changed.setdefault(current_file, set())
        elif raw_line.startswith("@@ ") and current_file:
            match = re.search(r"\+(\d+)(?:,(\d+))?", raw_line)
            if match:
                new_line_no = int(match.group(1))
        elif current_file is not None:
            if raw_line.startswith("+") and not raw_line.startswith("+++"):
                changed[current_file].add(new_line_no)
                new_line_no += 1
            elif raw_line.startswith("-") and not raw_line.startswith("---"):
                # Deletions affect the current position in the new file
                changed[current_file].add(max(1, new_line_no))
            elif raw_line.startswith(" "):
                new_line_no += 1

    return changed


class _MutantSpec:
    def __init__(self, mutation_type: str, description: str, source: str) -> None:
        self.mutation_type = mutation_type
        self.description = description
        self.source = source


def _node_intersects_lines(node: ast.AST, target_lines: Set[int]) -> bool:
    start = getattr(node, "lineno", None)
    end = getattr(node, "end_lineno", start)
    if start is None or end is None:
        return False
    return any(start <= ln <= end for ln in target_lines)


def _generate_ast_mutants_for_file(
    source: str,
    target_lines: Set[int],
    max_mutants: int = 6,
) -> List[_MutantSpec]:
    """Generate syntax-valid AST mutants targeting only the modified lines in `source`."""
    tree = ast.parse(source)
    mutants: List[_MutantSpec] = []
    seen_sources: Set[str] = {source}

    def _try_record(mutated_tree: ast.AST, mtype: str, desc: str) -> None:
        if len(mutants) >= max_mutants:
            return
        try:
            ast.fix_missing_locations(mutated_tree)
            mutated_src = ast.unparse(mutated_tree) + "\n"
            ast.parse(mutated_src)
        except Exception:
            return
        if mutated_src not in seen_sources:
            seen_sources.add(mutated_src)
            mutants.append(_MutantSpec(mtype, desc, mutated_src))

    # Collect candidate AST nodes on modified lines
    compare_ops = {
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.Lt: ast.GtE,
        ast.LtE: ast.Gt,
        ast.Gt: ast.LtE,
        ast.GtE: ast.Lt,
        ast.In: ast.NotIn,
        ast.NotIn: ast.In,
        ast.Is: ast.IsNot,
        ast.IsNot: ast.Is,
    }

    # Walk indices of nodes so we can mutate a deep copy deterministically
    nodes = [
        (idx, node)
        for idx, node in enumerate(ast.walk(tree))
        if getattr(node, "lineno", None) in target_lines
    ]

    for idx, node in nodes:
        if len(mutants) >= max_mutants:
            break

        # 1. Flip comparison operator
        if isinstance(node, ast.Compare) and node.ops and type(node.ops[0]) in compare_ops:
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.Compare):
                old_op = type(target.ops[0])
                target.ops[0] = compare_ops[old_op]()
                _try_record(
                    cloned,
                    "comparison_inversion",
                    f"Line {node.lineno}: inverted {old_op.__name__} comparison",
                )

        # 2. Invert boolean `if` condition
        elif isinstance(node, ast.If):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.If):
                target.test = ast.UnaryOp(op=ast.Not(), operand=target.test)
                _try_record(
                    cloned,
                    "condition_negation",
                    f"Line {node.lineno}: negated `if` branch condition",
                )

        # 3. Flip boolean literal (True <-> False)
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.Constant):
                target.value = not target.value
                _try_record(
                    cloned,
                    "boolean_flip",
                    f"Line {node.lineno}: flipped boolean constant {node.value} -> {not node.value}",
                )

        # 4. Suppress raise statement (replace with pass)
        elif isinstance(node, ast.Raise):
            for parent_idx, parent in enumerate(ast.walk(tree)):
                if isinstance(parent, (ast.If, ast.For, ast.While, ast.FunctionDef, ast.AsyncFunctionDef, ast.ExceptHandler)):
                    if any(stmt is node for stmt in getattr(parent, "body", [])):
                        cloned = copy.deepcopy(tree)
                        cloned_parent = list(ast.walk(cloned))[parent_idx]
                        cloned_parent.body = [
                            ast.Pass() if getattr(s, "lineno", None) == node.lineno and isinstance(s, ast.Raise) else s
                            for s in cloned_parent.body
                        ]
                        _try_record(
                            cloned,
                            "raise_removal",
                            f"Line {node.lineno}: suppressed exception raise",
                        )
                        break

        # 5. Flip BoolOp (and <-> or)
        elif isinstance(node, ast.BoolOp):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.BoolOp):
                new_op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
                target.op = new_op
                _try_record(
                    cloned,
                    "boolop_flip",
                    f"Line {node.lineno}: swapped boolean operator and/or",
                )

        # 6. Return None mutation
        elif isinstance(node, ast.Return) and node.value is not None:
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.Return):
                target.value = ast.Constant(value=None)
                _try_record(
                    cloned,
                    "return_none",
                    f"Line {node.lineno}: replaced return expression with None",
                )

        # 7. BinOp perturbation (+ <-> -, % <-> *)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mod, ast.Mult)):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            if isinstance(target, ast.BinOp):
                swap = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mod: ast.Mult, ast.Mult: ast.Mod}
                target.op = swap[type(target.op)]()
                _try_record(
                    cloned,
                    "arithmetic_perturbation",
                    f"Line {node.lineno}: perturbed arithmetic operator",
                )

    # Fallback: if fewer than 2 AST mutants matched exact lines, inspect enclosing functions
    if len(mutants) < 2:
        func_nodes = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and _node_intersects_lines(node, target_lines)
        ]
        if func_nodes:
            # Find any If/Return/Compare inside the enclosing modified function
            fn = func_nodes[0]
            all_walk = list(ast.walk(tree))
            for idx, node in enumerate(all_walk):
                if len(mutants) >= max_mutants:
                    break
                if getattr(node, "lineno", 0) < fn.lineno or getattr(node, "end_lineno", 0) > (fn.end_lineno or 0):
                    continue
                if isinstance(node, ast.If):
                    cloned = copy.deepcopy(tree)
                    target = list(ast.walk(cloned))[idx]
                    if isinstance(target, ast.If):
                        target.test = ast.UnaryOp(op=ast.Not(), operand=target.test)
                        _try_record(
                            cloned,
                            "enclosing_condition_negation",
                            f"Line {node.lineno}: negated condition inside {fn.name}()",
                        )

    return mutants[:max_mutants]


def run_mutation_check(
    repo_path: Path,
    solution_patch: str,
    feature_test_code: str,
    task_slug: str,
    feature_test_filename: str = "tests/test_feature_mutation.py",
    max_mutants: int = 5,
    min_kill_rate: float = 0.8,
) -> MutationReport:
    """Apply reference solution, generate deliberate mutants, and verify feature tests kill them."""
    src_repo = Path(repo_path).resolve()
    changed_lines_map = parse_patch_changed_lines(solution_patch)

    with tempfile.TemporaryDirectory(prefix="forgebench_mutate_") as tmpdir:
        workdir = Path(tmpdir) / src_repo.name
        shutil.copytree(src_repo, workdir, ignore=_ignore_copy_patterns)

        rel_test_path = feature_test_filename.replace("\\", "/")
        test_path = workdir / rel_test_path
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(feature_test_code.strip() + "\n", encoding="utf-8")

        ok, msg = apply_unified_patch(workdir, solution_patch)
        if not ok:
            raise RuntimeError(f"Failed to apply reference patch for mutation check: {msg}")

        # Sanity check: unmutated reference solution must pass feature tests
        ref_ok, ref_log = run_pytest(workdir, test_targets=[rel_test_path])
        if not ref_ok:
            raise RuntimeError(
                f"Reference solution failed feature tests before mutation:\n{ref_log}"
            )

        mutant_specs: List[Tuple[str, _MutantSpec]] = []
        original_file_texts: Dict[str, str] = {}

        for rel_file, line_set in changed_lines_map.items():
            target_file = workdir / rel_file
            if not target_file.is_file() or not rel_file.endswith(".py"):
                continue
            orig_text = target_file.read_text(encoding="utf-8")
            original_file_texts[rel_file] = orig_text
            file_mutants = _generate_ast_mutants_for_file(
                orig_text, line_set, max_mutants=max_mutants
            )
            for spec in file_mutants:
                mutant_specs.append((rel_file, spec))

        mutant_specs = mutant_specs[:max_mutants]
        cases: List[MutationCaseResult] = []

        for idx, (rel_file, spec) in enumerate(mutant_specs, start=1):
            target_file = workdir / rel_file
            target_file.write_text(spec.source, encoding="utf-8")
            passed_tests, test_out = run_pytest(workdir, test_targets=[rel_test_path])
            target_file.write_text(original_file_texts[rel_file], encoding="utf-8")

            killed = not passed_tests
            cases.append(
                MutationCaseResult(
                    mutant_id=f"M{idx}",
                    file_path=rel_file,
                    mutation_type=spec.mutation_type,
                    description=spec.description,
                    killed=killed,
                    test_output=test_out,
                )
            )

    total = len(cases)
    killed_count = sum(1 for c in cases if c.killed)
    survived_count = total - killed_count
    kill_rate = round((killed_count / total), 4) if total else 0.0
    passed = total > 0 and kill_rate >= min_kill_rate

    return MutationReport(
        task_slug=task_slug,
        total_mutants=total,
        killed_mutants=killed_count,
        survived_mutants=survived_count,
        kill_rate=kill_rate,
        passed=passed,
        cases=cases,
    )
