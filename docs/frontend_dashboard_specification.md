# 04. Frontend Dashboard Specification (`static/index.html`)

## 1. Tech Stack & Aesthetic
* **Single-File Frontend:** `static/index.html` served directly by FastAPI (zero Node/npm build step required).
* **Libraries via CDN:**
  * Tailwind CSS (`https://cdn.tailwindcss.com`)
  * Alpine.js (`https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js`)
  * Chart.js (`https://cdn.jsdelivr.net/npm/chart.js`) for the Model Leaderboard bar chart.
* **Theme:** Clean, dark-mode developer aesthetic (`bg-slate-950`, `bg-slate-900` cards, `border-slate-800`, emerald/blue/rose status badges).

## 2. Layout & Navigation
* **Top Header:**
  * Logo/Title: **ForgeBench** — *Automated Coding Task Factory*
  * Live Stats Pills: Total Verified Tasks | Total Evaluations | Active Repo
  * Export Dataset JSON button (`GET /api/export`)
* **3 Primary Tabs:**
  1. **Live Factory** (Generate & Verify)
  2. **Task Inspector** (Browse & Diff)
  3. **Model Leaderboard** (Benchmark Results)

## 3. Tab Specifications

### Tab 1: Live Factory
* **Control Panel:**
  * Repo Path input (default: `seed_repos/taskflow`)
  * Bug Category selector (`Auto`, `logic_error`, `edge_case`, `state_mutation`, `boundary_condition`, `type_handling`)
  * **"Generate & Verify Task"** primary button with loading spinner.
* **Live Pipeline Stepper (Visual Proof for Judges):**
  * Displays 4 visual steps: `1. AST Scan` → `2. Fault Injection` → `3. Gate A (Gold Pass)` → `4. Gate B (Bug Fail)`.
* **Latest Generated Task Card:**
  * Shows Issue Title, Issue Description, Target File, Caller Files, Difficulty Badge, and the `pytest` failure trace proving the bug is real.

### Tab 2: Task Inspector
* **Left Sidebar:** List of all verified tasks (`task_id`, `func_name`, `bug_category`, `difficulty` badge).
* **Right Detail View:**
  * GitHub-style Issue Card (`issue_title` + `issue_description`).
  * **Side-by-Side Code Comparison:** Original Code (left, green tint header) vs. Buggy Code (right, red tint header) in monospace `<pre>` blocks.
  * **Hidden Verification Test:** Collapsible code block showing `verification_test`.
  * **Quick Benchmark Action:** Checkboxes for models (`gemini-2.5-flash`, `gemini-2.5-pro`) + **"Run Benchmark on This Task"** button.

### Tab 3: Model Leaderboard
* **KPI Summary Cards:** Best Model `Pass@1`, Hardest Bug Category, Total Verified Runs.
* **Chart.js Bar Chart:** `Pass@1 (%)` comparison across evaluated models.
* **Leaderboard Table:** Model Name | Tasks Evaluated | Passed | Pass@1 (%) | Avg Latency (s).
* **Recent Evaluation Logs Table:** Task ID | Model | Status (`PASS` green / `FAIL` red) | Latency | Expandable `pytest` output.