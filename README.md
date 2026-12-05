# ForgeBench — Automated Feature-Development Coding Task Factory

**ForgeBench** is an automated **Feature-Development Coding Task Factory** built for the **Innodata AI Hackathon 2026 (Track 1: Coding Task Factory)**. Starting from an unmodified, pinned release commit of an allowed open-source repository (`pallets/click`, tag `8.1.8`, `base_commit = 934813e4d421071a1b3db3973c02fe2721359a6e`), ForgeBench scans architectural extension points via Python AST analysis, synthesizes substantively distinct feature-development tasks, verifies them with deterministic `nop` (`0.0`) and `oracle` (`1.0`) sanity gates plus **AST-guided mutation testing**, and exports compliant **Harbor `0.25.x`** task packages.

---

## Architecture

```text
[Pinned Base Repo: pallets/click @ 934813e4d421071a1b3db3973c02fe2721359a6e]
        │
        ▼
┌──────────────────────────────────────────────────────────┐
│ 1. AST & Git Metadata Scanner (engine/ast_scanner.py)    │
│    - Enforces Track 1 allowed repos & 40-char SHA        │
│    - Extracts src/ functions/methods + cross-file callers│
└───────────────────────┬──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│ 2. Feature Synthesizer (engine/factory.py)               │
│    - Gemini structured JSON (LLMFeatureOutput)           │
│    - New features only (no bug fixes, no upstream dupes) │
└───────────────────────┬──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│ 3. Feature Sanity Gate (engine/verifier.py)              │
│    - Gate A (nop):    base regression PASS, feature FAIL │
│    - Gate B (oracle): patch + regression + feature PASS  │
└───────────────────────┬──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│ 4. AST-Guided Mutation Engine (engine/mutation.py)       │
│    - Mutates reference patch (conditions, ops, raises)   │
│    - Verifies new feature tests kill broken mutants      │
└───────────────────────┬──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│ 5. Harbor 0.25.x Exporter (engine/harbor_exporter.py)    │
│    - instruction.md, task.toml, environment/Dockerfile   │
│    - solution/solve.sh + .patch, tests/ (f2p, p2p, .sh)  │
└───────────────────────┬──────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────┐
│ 6. Evaluator & FastAPI Dashboard (evaluator.py, app.py)  │
│    - Benchmarks models from unmodified base_commit       │
│    - Live Factory, Harbor Inspector, Pass@1 Leaderboard  │
└──────────────────────────────────────────────────────────┘
```

---

## Project Structure

```text
ForgeBench/
├── engine/
│   ├── __init__.py
│   ├── schemas.py           # Pydantic v2 models (FeatureTask, RepoMetadata, MutationReport)
│   ├── ast_scanner.py       # Allowed-repo git metadata + src/ AST cross-file scanner
│   ├── verifier.py          # Isolated temp-dir pytest runner & Feature Sanity Gate
│   ├── mutation.py          # AST-guided mutation testing engine
│   ├── harbor_exporter.py   # Harbor 0.25.x task package exporter & lint validator
│   ├── factory.py           # Gemini feature synthesis + verification + Harbor export
│   └── evaluator.py         # Multi-model feature-implementation benchmark harness
├── repos/
│   └── click/               # Local clone of pallets/click @ tag 8.1.8 (934813e4...)
├── harbor_tasks/            # Sample generated Harbor 0.25.x feature task packages (6 tasks)
├── validation_evidence/     # Validation logs, mutation reports, and Harbor CLI scripts
├── scripts/
│   ├── build_sample_tasks.py    # Build & verify 6 distinct pallets/click feature tasks
│   ├── mutate_check.py          # Standalone mutation check script
│   └── validate_harbor_tasks.py # Full Harbor schema + nop/oracle + mutation validator
├── tests/
│   └── test_forgebench.py   # Offline unit & compliance test suite (no network/secrets)
├── static/
│   └── index.html           # Tailwind CSS + Alpine.js + Chart.js dashboard
├── data/                    # Persisted tasks.json, evaluations.json, benchmark_report.json
├── app.py                   # FastAPI backend & UI server
├── cli.py                   # CLI for generation, Harbor export, mutation check, benchmark
├── TECHNICAL_EXPLANATION.md # Detailed design decisions, models, tools, & task variation
├── requirements.txt         # Includes harbor==0.25.*
└── .env.example
```

---

## Setup & Quickstart

### 1. Clone Starter Target & Install Dependencies
```bash
# If repos/click is not yet cloned locally, clone pallets/click at the pinned release commit:
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout 934813e4d421071a1b3db3973c02fe2721359a6e

python -m venv .venv
# Windows: .venv\Scripts\activate | Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure API Keys (Required for Live LLM Generation & Benchmarking)
```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=your_gemini_api_key_here
```

### 3. Run Offline ForgeBench Tests
```bash
pytest tests/test_forgebench.py -v
```

### 4. Validate Harbor Packages & Run Mutation Testing
```bash
# Run local nop (0.0), oracle (1.0), Harbor lint, and mutation checks across all tasks:
python scripts/validate_harbor_tasks.py

# Run standalone mutation testing on a specific task or all tasks:
python scripts/mutate_check.py --all
python scripts/mutate_check.py --task-dir harbor_tasks/click-choice-suggest-closest
```

### 5. Run Harbor `0.25.x` Validation Passes (`nop` & `oracle` via Docker)
With Docker running and `harbor==0.25.*` installed:
```bash
# Expected reward 0.0 (feature tests fail, regression tests pass)
harbor run -p harbor_tasks/click-choice-suggest-closest -a nop -k 1 -o validation_evidence/harbor_runs/click-choice-suggest-closest_nop --no-delete -y

# Expected reward 1.0 (all feature and regression tests pass)
harbor run -p harbor_tasks/click-choice-suggest-closest -a oracle -k 1 -o validation_evidence/harbor_runs/click-choice-suggest-closest_oracle --no-delete -y
```
Pre-generated batch scripts for all 6 tasks are saved in `validation_evidence/harbor_commands.ps1` and `validation_evidence/harbor_commands.sh`.

### 6. Generate New Feature Tasks & Benchmark Models (Requires `GEMINI_API_KEY`)
```bash
# Generate and verify 5 new feature tasks on pallets/click
python cli.py --generate 5 --repo repos/click

# Benchmark models starting from unmodified base_commit
python cli.py --benchmark --models gemini-2.5-flash gemini-2.5-pro
```

### 7. Launch the Web Dashboard
```bash
uvicorn app:app --reload --port 8000
```
Open `http://127.0.0.1:8000` to inspect Harbor packages, trigger live feature synthesis, run mutation checks, and view the `Pass@1` leaderboard.

---

## Sample Generated Harbor `0.25.x` Tasks (`pallets/click` @ `934813e4d421071a1b3db3973c02fe2721359a6e`)

All 6 sample tasks live in `harbor_tasks/<task_slug>/` with `instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/solve.sh` + `solution.patch`, and `tests/` (`test.sh`, `test_feature_*.py`, `fail_to_pass.json`, `pass_to_pass.json`).

| Task Slug | Category | Difficulty | Target File(s) | Harbor Package |
| :--- | :--- | :---: | :--- | :--- |
| `click-choice-suggest-closest` | `type_conversion` | Medium | `src/click/types.py` | `harbor_tasks/click-choice-suggest-closest` |
| `click-group-command-aliases` | `context_lifecycle` | Hard | `src/click/core.py` | `harbor_tasks/click-group-command-aliases` |
| `click-option-mutual-exclusion` | `parameter_validation` | Hard | `src/click/core.py` | `harbor_tasks/click-option-mutual-exclusion` |
| `click-number-range-step` | `parameter_validation` | Medium | `src/click/types.py` | `harbor_tasks/click-number-range-step` |
| `click-prompt-max-retries` | `interactive_prompt` | Medium | `src/click/termui.py`, `src/click/core.py` | `harbor_tasks/click-prompt-max-retries` |
| `click-option-help-section-grouping` | `help_formatting` | Medium | `src/click/core.py` | `harbor_tasks/click-option-help-section-grouping` |

See [`TECHNICAL_EXPLANATION.md`](TECHNICAL_EXPLANATION.md) for architecture details and [`validation_evidence/validation_summary.json`](validation_evidence/validation_summary.json) for validation logs and mutation metrics.
