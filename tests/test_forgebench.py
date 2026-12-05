"""Offline unit & compliance test suite for ForgeBench (zero network/credential calls)."""

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from engine.ast_scanner import ALLOWED_REPOS, get_repo_metadata, scan_repository
from engine.harbor_exporter import HARBOR_TASKS_DIR, validate_harbor_package
from engine.mutation import run_mutation_check
from engine.schemas import FileEdit, RepoMetadata
from engine.verifier import verify_feature_candidate

ROOT_DIR = Path(__file__).resolve().parent.parent
CLICK_REPO = ROOT_DIR / "repos" / "click"


def test_repo_metadata_pinned_click():
    meta = get_repo_metadata(CLICK_REPO)
    assert meta.repo_name == "pallets/click"
    assert meta.repo_name in ALLOWED_REPOS
    assert len(meta.base_commit) == 40
    assert meta.base_commit == "934813e4d421071a1b3db3973c02fe2721359a6e"
    assert meta.release_tag == "8.1.8"
    assert meta.license == "BSD-3-Clause"


def test_repo_metadata_rejects_disallowed_repo(tmp_path):
    fake_repo = tmp_path / "taskflow"
    fake_repo.mkdir()
    subprocess.run(["git", "init"], cwd=str(fake_repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=str(fake_repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=str(fake_repo),
        check=True,
        capture_output=True,
    )
    (fake_repo / "app.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(fake_repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=str(fake_repo), check=True, capture_output=True
    )
    with pytest.raises(ValueError, match="not an allowed Track 1 starter repo"):
        get_repo_metadata(fake_repo)


def test_ast_scanner_click_src_layout():
    candidates = scan_repository(CLICK_REPO)
    assert len(candidates) >= 20
    files = {c.file_path for c in candidates}
    assert all(f.startswith("src/click/") for f in files)
    assert not any(f.startswith("tests/") for f in files)
    assert any(len(c.caller_files) > 0 for c in candidates)


def test_feature_sanity_gate_and_mutation_offline(tmp_path):
    # Create a miniature local git repo to test Feature Sanity Gate + Mutation Engine deterministically
    repo = tmp_path / "mini_click"
    (repo / "src" / "mini").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "mini" / "__init__.py").write_text(
        "def greet(name, excited=False):\n"
        "    if excited:\n"
        "        return f'Hello, {name}!'\n"
        "    return f'Hello, {name}.'\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_mini.py").write_text(
        "from mini import greet\n\n"
        "def test_basic_greet():\n"
        "    assert greet('World') == 'Hello, World.'\n",
        encoding="utf-8",
    )

    # Gate rejects when new feature test already passes on base commit
    trivial_edits = [
        FileEdit(
            file_path="src/mini/__init__.py",
            original_snippet="    return f'Hello, {name}.'",
            updated_snippet="    return f'Hello, {name}.' # unchanged behavior",
        )
    ]
    ok_trivial, reason_trivial, _ = verify_feature_candidate(
        repo_path=repo,
        edits=trivial_edits,
        feature_test_code="from mini import greet\n\ndef test_already_passes():\n    assert greet('A') == 'Hello, A.'\n",
        feature_test_filename="tests/test_feature_trivial.py",
    )
    assert not ok_trivial
    assert "passed on unmodified base commit" in reason_trivial

    # Gate passes for genuine new feature (uppercase option) + mutation kills broken mutant
    real_edits = [
        FileEdit(
            file_path="src/mini/__init__.py",
            original_snippet=(
                "def greet(name, excited=False):\n"
                "    if excited:\n"
                "        return f'Hello, {name}!'\n"
                "    return f'Hello, {name}.'"
            ),
            updated_snippet=(
                "def greet(name, excited=False, shout=False):\n"
                "    msg = f'Hello, {name}!' if excited else f'Hello, {name}.'\n"
                "    if shout:\n"
                "        return msg.upper()\n"
                "    return msg"
            ),
        )
    ]
    feat_test = (
        "from mini import greet\n\n"
        "def test_greet_shout_feature():\n"
        "    assert greet('Alice', shout=True) == 'HELLO, ALICE.'\n"
        "    assert greet('Alice', excited=True, shout=True) == 'HELLO, ALICE!'\n"
        "    assert greet('Alice', shout=False) == 'Hello, Alice.'\n"
    )
    ok_real, _, details = verify_feature_candidate(
        repo_path=repo,
        edits=real_edits,
        feature_test_code=feat_test,
        feature_test_filename="tests/test_feature_shout.py",
    )
    assert ok_real
    assert details["fail_to_pass"] == ["tests/test_feature_shout.py::test_greet_shout_feature"]
    assert details["pass_to_pass"] == ["tests/test_mini.py::test_basic_greet"]

    mut_report = run_mutation_check(
        repo_path=repo,
        solution_patch=details["solution_patch"],
        feature_test_code=feat_test,
        task_slug="mini-shout",
        feature_test_filename="tests/test_feature_shout.py",
    )
    assert mut_report.passed
    assert mut_report.killed_mutants >= 1


def test_harbor_packages_compliance():
    if not HARBOR_TASKS_DIR.is_dir():
        pytest.skip("harbor_tasks directory not generated yet")

    task_dirs = sorted(
        d for d in HARBOR_TASKS_DIR.iterdir() if d.is_dir() and (d / "task.toml").is_file()
    )
    assert len(task_dirs) >= 5

    for task_dir in task_dirs:
        validation = validate_harbor_package(task_dir)
        assert validation["valid"], f"{task_dir.name} failed validation: {validation}"
        assert validation["base_commit_valid"]

        cfg = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
        assert cfg["metadata"]["repo"] == "pallets/click"
        assert cfg["metadata"]["base_commit"] == "934813e4d421071a1b3db3973c02fe2721359a6e"
        assert cfg["metadata"]["task_type"] == "feature_development"

        f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
        p2p = json.loads((task_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
        assert len(f2p) >= 2
        assert len(p2p) >= 10

        dockerfile = (task_dir / "environment" / "Dockerfile").read_text(encoding="utf-8")
        assert "934813e4d421071a1b3db3973c02fe2721359a6e" in dockerfile

        test_sh = (task_dir / "tests" / "test.sh").read_text(encoding="utf-8")
        assert "junitxml" in test_sh
        assert "/logs/verifier/reward.txt" in test_sh


def test_partial_reward_junit_logic(tmp_path):
    import xml.etree.ElementTree as ET

    xml_file = tmp_path / "feature_results.xml"
    xml_file.write_text(
        '<testsuites><testsuite name="pytest" tests="4" errors="0" failures="1" skipped="0"></testsuite></testsuites>',
        encoding="utf-8",
    )
    root = ET.parse(xml_file).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    total = sum(int(s.attrib.get("tests", 0)) for s in suites)
    failed = sum(
        int(s.attrib.get("failures", 0))
        + int(s.attrib.get("errors", 0))
        + int(s.attrib.get("skipped", 0))
        for s in suites
    )
    passed = max(0, total - failed)
    assert round(passed / total, 4) == 0.75


def test_automated_factory_pipeline_with_mock_llm(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import engine.factory as factory_mod
    from engine.schemas import LLMFeatureOutput

    repo = tmp_path / "click"
    (repo / "src" / "click").mkdir(parents=True)
    (repo / "src" / "click" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "tests").mkdir(parents=True)
    (repo / "LICENSE.txt").write_text(
        "Redistribution and use in source and binary forms, with or without modification, are permitted.\n"
        "Neither the name of the copyright holder may be used to endorse",
        encoding="utf-8",
    )
    (repo / "src" / "click" / "helper.py").write_text(
        "def format_banner(title, width=40):\n"
        "    \"\"\"Format a centered banner line.\"\"\"\n"
        "    if width < 0:\n"
        "        raise ValueError('width must be non-negative')\n"
        "    pad = max(0, width - len(title))\n"
        "    left = pad // 2\n"
        "    right = pad - left\n"
        "    if not title:\n"
        "        return '-' * width\n"
        "    return ('-' * left) + title + ('-' * right)\n",
        encoding="utf-8",
    )
    (repo / "src" / "click" / "caller.py").write_text(
        "from click.helper import format_banner\n\n"
        "def show_header():\n"
        "    return format_banner('APP')\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_helper.py").write_text(
        "from click.helper import format_banner\n\n"
        "def test_banner_default():\n"
        "    assert len(format_banner('Hi', width=10)) == 10\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "CI"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/pallets/click.git"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=str(repo), check=True, capture_output=True)

    mock_payload = LLMFeatureOutput(
        feature_title="Add fill_char parameter to format_banner",
        feature_slug="mock-banner-fill-char",
        feature_category="help_formatting",
        estimated_difficulty="Easy",
        instruction_md="Add optional `fill_char: str = '-'` to `format_banner`.",
        file_edits=[
            FileEdit(
                file_path="src/click/helper.py",
                original_snippet=(
                    "def format_banner(title, width=40):\n"
                    "    \"\"\"Format a centered banner line.\"\"\"\n"
                    "    if width < 0:\n"
                    "        raise ValueError('width must be non-negative')\n"
                    "    pad = max(0, width - len(title))\n"
                    "    left = pad // 2\n"
                    "    right = pad - left\n"
                    "    if not title:\n"
                    "        return '-' * width\n"
                    "    return ('-' * left) + title + ('-' * right)"
                ),
                updated_snippet=(
                    "def format_banner(title, width=40, fill_char='-'):\n"
                    "    \"\"\"Format a centered banner line.\"\"\"\n"
                    "    if width < 0:\n"
                    "        raise ValueError('width must be non-negative')\n"
                    "    if len(fill_char) != 1:\n"
                    "        raise ValueError('fill_char must be a single character')\n"
                    "    pad = max(0, width - len(title))\n"
                    "    left = pad // 2\n"
                    "    right = pad - left\n"
                    "    if not title:\n"
                    "        return fill_char * width\n"
                    "    return (fill_char * left) + title + (fill_char * right)"
                ),
            )
        ],
        feature_test_code=(
            "import pytest\n"
            "from click.helper import format_banner\n\n"
            "def test_banner_custom_fill_char():\n"
            "    assert format_banner('Hi', width=6, fill_char='=') == '==Hi=='\n"
            "    assert format_banner('', width=4, fill_char='*') == '****'\n"
            "    with pytest.raises(ValueError):\n"
            "        format_banner('Hi', fill_char='==')\n"
        ),
        fail_to_pass_tests=["test_banner_custom_fill_char"],
    )

    class _MockClient:
        class models:
            @staticmethod
            def generate_content(**kwargs):
                return SimpleNamespace(text=mock_payload.model_dump_json())

    monkeypatch.setattr(factory_mod, "_get_genai_client", lambda: _MockClient())

    tasks_json = tmp_path / "tasks.json"
    harbor_out = tmp_path / "harbor_out"
    task, trace = factory_mod.generate_task_with_trace(
        repo_path=repo,
        max_retries=1,
        tasks_file=tasks_json,
        harbor_output_root=harbor_out,
    )
    assert task.task_slug == "mock-banner-fill-char"
    assert task.mutation_passed is True
    assert trace["nop_passed_expected_zero"] is True
    assert trace["oracle_passed_expected_one"] is True
    assert (harbor_out / "mock-banner-fill-char" / "task.toml").is_file()
    assert (harbor_out / "mock-banner-fill-char" / "tests" / "fail_to_pass.json").is_file()


def test_fastapi_endpoints_offline():
    client = TestClient(app)
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "ForgeBench" in r_root.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    health_data = r_health.json()
    assert health_data["status"] == "ok"
    assert health_data["default_repo"] == "repos/click"
    assert health_data["repo_metadata"]["repo_name"] == "pallets/click"

    r_tasks = client.get("/api/tasks")
    assert r_tasks.status_code == 200
    assert isinstance(r_tasks.json(), list)

    r_lb = client.get("/api/leaderboard")
    assert r_lb.status_code == 200
    assert "total_tasks" in r_lb.json()

    r_exp = client.get("/api/export")
    assert r_exp.status_code == 200
    assert r_exp.json()["project"] == "ForgeBench"
