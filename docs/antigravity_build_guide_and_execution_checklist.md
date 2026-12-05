# 05. Antigravity Build Guide & Execution Checklist

## 1. Master Prompt for Google Antigravity
Copy and paste this exact prompt into Antigravity after placing all 5 `.md` files into `docs/`:

> "Read all 5 specification files in `docs/` in order (`01` through `05`). Build the complete **ForgeBench** project exactly as specified:
> 1. Create `requirements.txt`, `.env.example`, and the bundled multi-file Python repository `seed_repos/taskflow/` with at least 15 passing `pytest` unit tests.
> 2. Run `pytest` on `seed_repos/taskflow` to verify 100% pass rate.
> 3. Implement `engine/schemas.py`, `engine/ast_scanner.py`, `engine/verifier.py`, `engine/factory.py`, and `engine/evaluator.py`.
> 4. Implement `app.py` (FastAPI) and `static/index.html` (Tailwind + Alpine.js + Chart.js dashboard).
> 5. Implement `cli.py` for batch generation (`--generate N`) and batch benchmarking (`--benchmark`).
> 6. Write a clean `README.md` documenting the architecture, setup, and benchmark results.
> After building, run an end-to-end verification test: generate 2 tasks using `cli.py`, verify both pass the Dual Sanity Gate, and confirm `uvicorn app:app` starts cleanly."

## 2. Step-by-Step Verification Commands
Run these in your terminal after Antigravity finishes building:

```bash
# 1. Setup virtual environment
python -m venv .venv
# Windows: .venv\Scripts\activate | Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. Add your API key
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=your_key_here

# 3. Verify seed repo tests pass
pytest seed_repos/taskflow

# 4. Batch-generate 20 verified benchmark tasks
python cli.py --generate 20 --repo seed_repos/taskflow

# 5. Benchmark 2-3 models across the generated tasks
python cli.py --benchmark --models gemini-2.5-flash gemini-2.5-pro

# 6. Launch the web dashboard
uvicorn app:app --reload --port 8000
```

## 3. Final Hackathon Submission Checklist (Before Dec 6, 11:59 PM IST)
- [ ] **GitHub Repo:** Public repository with clean code, `docs/`, `data/tasks.json` (20+ verified tasks), and `data/evaluations.json`.
- [ ] **README.md:** Includes architecture diagram, setup instructions, and a **real benchmark table** showing `Pass@1` scores for 2–3 models.
- [ ] **2-Minute Demo Video:** Screen recording showing:
  1. Clicking **"Generate & Verify Task"** live in the dashboard (showing AST scan → Dual Sanity Gate pass/fail).
  2. Inspecting the Side-by-Side Diff + GitHub Issue + Hidden `pytest` test.
  3. Viewing the **Model Leaderboard** chart proving frontier models fail on a meaningful percentage of generated tasks.
- [ ] **Hack2skill Submission:** Upload GitHub link, demo video link, and short pitch deck/summary before 11:59 PM IST on Dec 6.