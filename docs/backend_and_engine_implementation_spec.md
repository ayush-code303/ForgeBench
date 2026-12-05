# 03. Backend & Engine Implementation Specification

## 1. Dependencies (`requirements.txt`)
```text
fastapi>=0.115.0
uvicorn>=0.32.0
pydantic>=2.9.0
google-genai>=1.0.0
pytest>=8.3.0
python-dotenv>=1.0.0
```

## 2. Bundled Seed Repository (`seed_repos/taskflow/`)
To guarantee instant, reliable demos and batch generation, create a clean, realistic multi-file Python package `seed_repos/taskflow/` representing a task-scheduling & SLA engine:
* `models.py`: Dataclasses for `Task`, `Priority`, `DependencyGraph`.
* `validator.py`: Functions validating circular dependencies, deadline constraints, and priority weights.
* `scheduler.py`: Topological sort scheduler, weighted priority queue, retry backoff calculator, and SLA breach detector (calls `validator.py` and `models.py`).
* `analytics.py`: Computes throughput, p95 latency, SLA compliance rate, and bottleneck detection (calls `scheduler.py`).
* `tests/test_taskflow.py`: Comprehensive `pytest` suite (at least 15 unit tests covering all 4 modules) that passes 100% out of the box.

## 3. Engine Modules

### A. `engine/ast_scanner.py`
* `scan_repository(repo_path: Path) -> list[CandidateFunction]`
* Walks all `.py` files (excluding `tests/`, `test_*.py`, `__pycache__`, `.venv`).
* Uses `ast.parse` to extract top-level functions and class methods between **8 and 65 lines**.
* Performs a second pass across all other `.py` files to find references/calls to each function name (`ast.Call` / `ast.Name` / `ast.Attribute`) and populates `caller_files` and `caller_snippets`.
* Sorts candidates so functions with cross-file callers rank highest.

### B. `engine/verifier.py`
* `run_pytest(workdir: Path, timeout: int = 20) -> tuple[bool, str]`
  * Runs `sys.executable -m pytest -q --tb=short` inside `workdir` with `PYTHONPATH=workdir`.
  * Returns `(returncode == 0, combined_stdout_stderr)`.
* `verify_task_candidate(repo_path: Path, candidate: CandidateFunction, fault: LLMFaultOutput) -> tuple[bool, str, str]`
  * Copies `repo_path` into a `tempfile.TemporaryDirectory()`.
  * Locates the primary test file (e.g., `tests/test_*.py`).
  * **Gate A (Gold Check):** Appends `fault.new_edge_case_test` to the test file. Runs `pytest`. If it FAILS, return `(False, "Gate A failed: new test failed on original code", log)`.
  * **Gate B (Fault Check):** Replaces `candidate.code` with `fault.buggy_code` in `candidate.file_path`. Runs `pytest`. If it PASSES, return `(False, "Gate B failed: bug was not caught by tests", log)`.
  * If Gate A passes AND Gate B fails, return `(True, "Verified", fail_log)`.

### C. `engine/factory.py`
* Uses `google.genai.Client()` (reads `GEMINI_API_KEY` from `.env`).
* `generate_task(repo_path: Path, bug_category: Optional[str] = None, max_retries: int = 3) -> BenchmarkTask`
  * Scans repo, picks a candidate function (avoiding duplicates already in `data/tasks.json` when possible).
  * Prompts `gemini-2.5-flash` with structured output (`response_schema=LLMFaultOutput`, `temperature=0.75`).
  * Prompt must instruct the LLM:
    1. Inject a subtle, realistic production bug (no syntax errors, no obvious `# BUG` comments).
    2. Write a realistic GitHub Issue describing the observed symptom and reproduction context WITHOUT mentioning the exact line or fix.
    3. Write a valid standalone `pytest` function (`def test_edge_case_<unique>():`) that imports from the repo and passes on the original code but fails on the buggy code.
  * Passes output to `verifier.verify_task_candidate`. Retries up to `max_retries` if verification fails.
  * Saves verified `BenchmarkTask` to `data/tasks.json`.

### D. `engine/evaluator.py`
* `evaluate_task(task: BenchmarkTask, model_name: str) -> EvaluationResult`
  * Creates isolated temp workspace with `buggy_code` applied and `verification_test` appended to the test suite.
  * Builds a realistic SWE prompt containing:
    * `issue_title` and `issue_description`
    * Full content of the buggy `file_path`
    * Read-only snippets of `caller_files` (if any)
  * Calls the target model (`gemini-2.5-flash`, `gemini-2.5-pro`, or `gemini-2.0-flash`) and measures `latency_sec`.
  * Extracts the returned Python file content (stripping markdown fences if present), writes it to `file_path`, and runs `pytest`.
  * Persists `EvaluationResult` to `data/evaluations.json`.
  * **Difficulty Calibration:** If `gemini-2.5-flash` fails a task, automatically upgrade its `difficulty` to `"Hard"` in `data/tasks.json`.

## 4. FastAPI Endpoints (`app.py`)
Serve `static/index.html` at `GET /`.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check + API key status |
| `GET` | `/api/tasks` | Return all verified tasks from `data/tasks.json` |
| `POST` | `/api/tasks/generate` | Body: `{ "repo_path": "seed_repos/taskflow", "bug_category": null }`. Runs factory & returns verified `BenchmarkTask` + verification trace |
| `DELETE` | `/api/tasks/{task_id}` | Delete a task |
| `POST` | `/api/evaluate` | Body: `{ "task_id": "...", "models": ["gemini-2.5-flash", "gemini-2.5-pro"] }`. Runs evaluation & returns results |
| `GET` | `/api/leaderboard` | Aggregates `data/evaluations.json` into per-model `Pass@1`, average latency, and pass rate by `bug_category` |
| `GET` | `/api/export` | Downloads full benchmark dataset + evaluation report as JSON |