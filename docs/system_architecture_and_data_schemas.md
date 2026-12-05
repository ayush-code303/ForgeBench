# 02. System Architecture & Data Schemas

## 1. High-Level Architecture

```text
[Target Python Repo]
        │
        ▼
┌───────────────────────────────────────────────────┐
│ 1. AST Dependency Scanner (engine/ast_scanner.py) │
│    - Parses all .py files                         │
│    - Finds non-trivial functions (8-60 lines)     │
│    - Maps cross-file callers for multi-file tasks │
└───────────────────────┬───────────────────────────┘
                        │
                        ▼
┌───────────────────────────────────────────────────┐
│ 2. Fault Injector & Issue Writer (engine/factory) │
│    - Calls Gemini 2.5 Flash (Structured JSON)     │
│    - Produces: buggy_code, issue_prompt, new_test │
└───────────────────────┬───────────────────────────┘
                        │
                        ▼
┌───────────────────────────────────────────────────┐
│ 3. Dual Sanity Gate (engine/verifier.py)          │
│    - Copies repo to isolated TemporaryDirectory   │
│    - Gate A: Original + new_test -> MUST PASS     │
│    - Gate B: Buggy + tests       -> MUST FAIL     │
└───────────────────────┬───────────────────────────┘
                        │ (Verified Task JSON)
                        ▼
┌───────────────────────────────────────────────────┐
│ 4. Benchmark Harness (engine/evaluator.py)        │
│    - Sends issue + buggy file + caller context    │
│    - Applies LLM patch in isolated temp workspace │
│    - Runs pytest -> Records PASS/FAIL + latency   │
└───────────────────────┬───────────────────────────┘
                        │
                        ▼
┌───────────────────────────────────────────────────┐
│ 5. FastAPI Server + Tailwind UI (app.py + static) │
│    - REST API + Live Generation + Leaderboard     │
└───────────────────────────────────────────────────┘
```

## 2. Exact Project Directory Structure

```text
forgebench/
├── docs/
│   ├── 01_PRD_AND_STRATEGY.md
│   ├── 02_ARCHITECTURE_AND_SCHEMAS.md
│   ├── 03_BACKEND_AND_ENGINE_SPEC.md
│   ├── 04_FRONTEND_DASHBOARD_SPEC.md
│   └── 05_ANTIGRAVITY_BUILD_GUIDE.md
├── engine/
│   ├── __init__.py
│   ├── schemas.py          # Pydantic v2 models for tasks, evaluations, reports
│   ├── ast_scanner.py      # Cross-file Python AST dependency scanner
│   ├── verifier.py         # Isolated workspace pytest runner & Dual Sanity Gate
│   ├── factory.py          # LLM fault injection + task synthesis pipeline
│   └── evaluator.py        # Multi-model LLM benchmarking & difficulty calibrator
├── seed_repos/
│   └── taskflow/           # Bundled multi-file Python repo with 15+ pytest tests
│       ├── __init__.py
│       ├── models.py
│       ├── validator.py
│       ├── scheduler.py
│       ├── analytics.py
│       └── tests/
│           └── test_taskflow.py
├── static/
│   └── index.html          # Single-page Tailwind CSS + Alpine.js dashboard
├── data/
│   ├── tasks.json          # Persisted verified benchmark tasks
│   └── evaluations.json    # Persisted model evaluation results
├── app.py                  # FastAPI backend serving API + static/index.html
├── cli.py                  # CLI for batch task generation & benchmarking
├── requirements.txt        # Python dependencies
├── .env.example            # GEMINI_API_KEY, optional OPENAI_API_KEY
└── README.md               # Hackathon-ready documentation with results table
```

## 3. Core Pydantic Data Schemas (`engine/schemas.py`)

```python
from pydantic import BaseModel, Field
from typing import Literal, Optional
from datetime import datetime

class CandidateFunction(BaseModel):
    file_path: str                # Relative path, e.g., "scheduler.py"
    func_name: str
    start_line: int
    end_line: int
    code: str
    caller_files: list[str] = []  # Other files in repo that call this function
    caller_snippets: dict[str, str] = {}

class LLMFaultOutput(BaseModel):
    buggy_code: str
    issue_title: str
    issue_description: str
    bug_category: Literal[
        "logic_error",
        "edge_case",
        "state_mutation",
        "boundary_condition",
        "type_handling"
    ]
    estimated_difficulty: Literal["Easy", "Medium", "Hard"]
    new_edge_case_test: str       # Valid standalone pytest function

class BenchmarkTask(BaseModel):
    task_id: str
    repo_name: str
    repo_path: str
    file_path: str
    func_name: str
    caller_files: list[str]
    issue_title: str
    issue_description: str
    bug_category: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    original_code: str
    buggy_code: str
    verification_test: str
    failure_trace: str
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class EvaluationResult(BaseModel):
    eval_id: str
    task_id: str
    model_name: str
    passed: bool
    latency_sec: float
    generated_patch: str
    test_output: str
    evaluated_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
```