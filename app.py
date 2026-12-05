"""FastAPI backend for ForgeBench serving REST APIs and the web dashboard."""

import os
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine.ast_scanner import get_repo_metadata
from engine.evaluator import (
    EVALUATIONS_FILE,
    build_leaderboard_summary,
    evaluate_task,
    load_evaluations,
)
from engine.factory import (
    DEFAULT_REPO_PATH,
    TASKS_FILE,
    delete_task,
    generate_task_with_trace,
    load_tasks,
)
from engine.harbor_exporter import HARBOR_TASKS_DIR, export_harbor_task, validate_harbor_package
from engine.mutation import run_mutation_check

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="ForgeBench",
    description="Feature-Development Coding Task Factory & Harbor 0.25.x Exporter",
    version="2.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class GenerateTaskRequest(BaseModel):
    repo_path: str = DEFAULT_REPO_PATH
    feature_category: Optional[str] = None
    max_retries: int = Field(default=3, ge=1, le=10)


class EvaluateRequest(BaseModel):
    task_id: str
    models: List[str] = Field(
        default_factory=lambda: ["gemini-2.5-flash", "gemini-2.5-pro"]
    )


def _resolve_repo_path(repo_path: str) -> Path:
    repo = Path(repo_path)
    if not repo.is_absolute():
        repo = (BASE_DIR / repo).resolve()
    return repo


@app.get("/")
def serve_dashboard() -> FileResponse:
    """Serve the single-page Tailwind + Alpine.js + Chart.js dashboard."""
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Dashboard static/index.html not found.")
    return FileResponse(str(index_path))


@app.get("/api/health")
def health_check() -> dict:
    """Return service status, API key availability, repo metadata, and dataset counts."""
    load_dotenv(override=False)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_ready = bool(gemini_key and gemini_key != "your_gemini_api_key_here")
    openai_ready = bool(openai_key and openai_key != "your_optional_openai_api_key_here")

    repo_meta = None
    default_repo = _resolve_repo_path(DEFAULT_REPO_PATH)
    if default_repo.is_dir():
        try:
            repo_meta = get_repo_metadata(default_repo).model_dump()
        except Exception:
            repo_meta = None

    return {
        "status": "ok",
        "gemini_api_configured": gemini_ready,
        "openai_api_configured": openai_ready,
        "default_repo": DEFAULT_REPO_PATH,
        "repo_metadata": repo_meta,
        "tasks_count": len(load_tasks(TASKS_FILE)),
        "evaluations_count": len(load_evaluations(EVALUATIONS_FILE)),
    }


@app.get("/api/tasks")
def list_tasks() -> List[dict]:
    """Return all verified feature-development tasks."""
    return [t.model_dump() for t in load_tasks(TASKS_FILE)]


@app.post("/api/tasks/generate")
def api_generate_task(req: GenerateTaskRequest) -> dict:
    """Run AST scan + LLM feature synthesis + Feature Sanity Gate + Mutation Check + Harbor Export."""
    repo = _resolve_repo_path(req.repo_path)
    if not repo.is_dir():
        raise HTTPException(status_code=400, detail=f"Repository directory not found: {req.repo_path}")

    feat_cat = req.feature_category if req.feature_category and req.feature_category != "Auto" else None
    try:
        task, trace = generate_task_with_trace(
            repo_path=repo,
            feature_category=feat_cat,
            max_retries=req.max_retries,
        )
        return {
            "task": task.model_dump(),
            "verification_trace": trace,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/tasks/{task_id}/mutate")
def api_mutate_task(task_id: str) -> dict:
    """Run AST-guided mutation testing against a task's reference solution and feature tests."""
    tasks = load_tasks(TASKS_FILE)
    task = next((t for t in tasks if t.task_id == task_id), None)
    if task is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    repo = _resolve_repo_path(task.repo_path)
    report = run_mutation_check(
        repo_path=repo,
        solution_patch=task.solution_patch,
        feature_test_code=task.feature_test_code,
        task_slug=task.task_slug,
        feature_test_filename=task.feature_test_filename,
    )
    return report.model_dump()


@app.post("/api/tasks/{task_id}/export-harbor")
def api_export_harbor(task_id: str) -> dict:
    """Export and validate a Harbor 0.25.x package for the given task."""
    tasks = load_tasks(TASKS_FILE)
    task = next((t for t in tasks if t.task_id == task_id), None)
    if task is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    harbor_dir = export_harbor_task(task, output_root=HARBOR_TASKS_DIR)
    validation = validate_harbor_package(harbor_dir)
    return {
        "task_id": task_id,
        "harbor_dir": str(harbor_dir),
        "validation": validation,
    }


@app.delete("/api/tasks/{task_id}")
def api_delete_task(task_id: str) -> dict:
    """Delete a verified task by task_id."""
    removed = delete_task(task_id, tasks_file=TASKS_FILE)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return {"deleted": True, "task_id": task_id}


@app.post("/api/evaluate")
def api_evaluate_task(req: EvaluateRequest) -> dict:
    """Evaluate one or more models on a specific verified feature task."""
    tasks = load_tasks(TASKS_FILE)
    task = next((t for t in tasks if t.task_id == req.task_id), None)
    if task is None:
        raise HTTPException(status_code=404, detail=f"Task '{req.task_id}' not found.")
    if not req.models:
        raise HTTPException(status_code=400, detail="At least one model must be specified.")

    results = []
    errors = []
    for model_name in req.models:
        try:
            res = evaluate_task(task, model_name)
            results.append(res.model_dump())
        except Exception as exc:
            errors.append({"model_name": model_name, "error": str(exc)})

    if not results and errors:
        raise HTTPException(status_code=422, detail=errors[0]["error"])

    return {
        "task_id": req.task_id,
        "results": results,
        "errors": errors,
    }


@app.get("/api/leaderboard")
def api_leaderboard() -> dict:
    """Aggregate evaluation results into Pass@1 leaderboard and category breakdown."""
    return build_leaderboard_summary(tasks_file=TASKS_FILE, evals_file=EVALUATIONS_FILE)


@app.get("/api/export")
def api_export() -> JSONResponse:
    """Download the full benchmark dataset and leaderboard report as JSON."""
    payload = {
        "project": "ForgeBench",
        "track": "Innodata AI Hackathon — Track 1: Coding Task Factory",
        "tasks": [t.model_dump() for t in load_tasks(TASKS_FILE)],
        "evaluations": [e.model_dump() for e in load_evaluations(EVALUATIONS_FILE)],
        "leaderboard": build_leaderboard_summary(
            tasks_file=TASKS_FILE, evals_file=EVALUATIONS_FILE
        ),
    }
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="forgebench_export.json"'
        },
    )
