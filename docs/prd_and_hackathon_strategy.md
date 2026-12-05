# 01. Product Requirements Document (PRD) & Hackathon Strategy

## 1. Project Overview
* **Project Name:** **ForgeBench** — Automated Coding Task Factory
* **Event:** Innodata AI Hackathon 2026 (Track 01: Coding Task Factory)
* **Submission Deadline:** December 6, 2026, 11:59 PM IST
* **Core Mission:** Build an automated, contamination-free synthetic benchmark factory that manufactures realistic, repository-level Python software engineering tasks, deterministically verifies them using `pytest`, and benchmarks frontier LLMs (`Pass@1`) in real time.

## 2. Problem Statement & Value Proposition
Frontier LLMs have memorized public coding benchmarks (HumanEval, MBPP, SWE-bench). AI labs and data companies need **Task Factories**—automated engines that continuously generate fresh, hard, verifiable coding tasks on demand.

**ForgeBench solves this via AST-Guided Semantic Fault Injection:**
1. Scans real Python repositories using Python's `ast` module to map cross-file function dependencies.
2. Uses an LLM (Gemini 2.5 Flash) to inject subtle, realistic production bugs (logic errors, state mutations, edge-case failures, boundary bugs) and generate realistic GitHub Issue descriptions without leaking the fix.
3. Synthesizes an additional edge-case `pytest` unit test.
4. Enforces a **Dual Sanity Verification Gate**:
   * **Gate A (Gold Check):** Original codebase + new edge-case test MUST **PASS** `pytest`.
   * **Gate B (Fault Check):** Mutated codebase + test suite MUST **FAIL** `pytest`.
5. Benchmarks 2–3 frontier models on the generated tasks and produces a `Pass@1` leaderboard and failure analytics.

## 3. Alignment with Innodata Evaluation Rubric
| Criterion | Weight | How ForgeBench Maximizes Score |
| :--- | :--- | :--- |
| **Methodology & Architecture** | ~25% | Modular pipeline: AST Dependency Scanner → Fault Injector → Dual Sanity Gate → Isolated Evaluation Harness. |
| **Accuracy & Validation** | ~25% | 100% deterministic `pytest` verification in isolated temp workspaces; rejects any task that fails Gate A or passes Gate B. |
| **Meaningful Validation** | ~20% | Built-in Difficulty Calibrator & Model Leaderboard comparing 2–3 LLMs across 20+ generated tasks to prove non-trivial failure rates. |
| **Originality & Innovation** | ~15% | Zero-contamination on-the-fly mutation + cross-file context awareness + automated difficulty tagging (`Easy`/`Medium`/`Hard`). |
| **Productization & Clarity** | ~15% | Interactive FastAPI + Tailwind dashboard with live task generation, side-by-side code diff inspector, and JSON/CSV benchmark export. |

## 4. MVP Scope (Strict 24-Hour Build)
### In Scope
* Bundled sample multi-file Python seed repository (`seed_repos/taskflow_api`) with clean `pytest` suite so the demo works 100% offline/locally with zero flaky Git/Docker issues.
* Support for pointing the factory at any local Python repo path.
* Cross-file AST scanner to extract functions + their callers in other files.
* Automated Task Generator with Dual Sanity Gate.
* Automated Multi-Model Evaluation Harness (Gemini 2.5 Flash, Gemini 2.5 Pro, and optional OpenAI/OpenRouter/Groq model via OpenAI-compatible client).
* Web Dashboard (3 tabs: Live Factory, Task Inspector, Model Leaderboard).
* CLI script to batch-generate 20+ tasks and run benchmarks into `data/benchmark_report.json`.

### Out of Scope (Do Not Build for MVP)
* Complex Docker-in-Docker orchestration (use isolated `tempfile.TemporaryDirectory` + local `venv` `pytest` for speed and reliability).
* User authentication / databases (use clean JSON files in `data/`).
* Multi-language support beyond Python.