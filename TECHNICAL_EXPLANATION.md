# ForgeBench Technical Explanation — Track 1: Coding Task Factory

## 1. Executive Summary
**ForgeBench** is an automated **Feature-Development Coding Task Factory** built for the **Innodata AI Hackathon 2026 (Track 1: Coding Task Factory)**. Starting from an unmodified, pinned release commit of an allowed open-source repository (`pallets/click`, tag `8.1.8`, full 40-character SHA `934813e4d421071a1b3db3973c02fe2721359a6e`), ForgeBench discovers architectural extension points via Python AST dependency analysis, synthesizes substantively distinct feature-development specifications and tests, enforces a deterministic **Feature Sanity Verification Gate** (`nop` reward `0.0` vs. `oracle` reward `1.0`), validates test sensitivity via **AST-guided Mutation Testing**, and exports compliant **Harbor `0.25.x`** task packages.

---

## 2. Design Decisions & Architectural Shift

### 2.1 Feature Development Only (Replacing Bug-Fix Injection)
Earlier iterations of ForgeBench focused on injecting faults into existing functions. To comply strictly with Track 1's requirement that tasks represent **new feature development or changes to existing behavior starting from an unmodified base commit**, the core engine was completely refactored:
- **`engine/schemas.py`**: Replaced fault-injection schemas (`LLMFaultOutput`, `buggy_code`) with `LLMFeatureOutput`, `FileEdit`, `FeatureTask`, `RepoMetadata`, `MutationReport`, and `MutationCaseResult`. Every `FeatureTask` enforces a 40-character hexadecimal `base_commit` validator.
- **`engine/factory.py`**: Replaced fault-injection prompts with feature-synthesis prompts that supply full target-file context, cross-file caller snippets, pinned `base_commit` metadata, and the list of previously generated task titles/slugs to enforce behavioral diversity and prevent upstream duplication.
- **`engine/verifier.py`**: Replaced bug-fix gates with the **Feature Sanity Verification Gate**:
  1. **Gate A (`nop` / Base Commit Check):** On the unmodified `base_commit`, existing upstream regression tests (`pass_to_pass`) **must pass**, while the newly synthesized feature tests (`fail_to_pass`) **must fail** (proving the feature does not already exist upstream and the tests are non-trivial).
  2. **Gate B (`oracle` / Reference Solution Check):** After applying the generated `solution/solution.patch` via `git apply`, both the existing regression tests (`pass_to_pass`) and the new feature tests (`fail_to_pass`) **must pass**.
- **`engine/evaluator.py`**: Evaluates candidate LLMs (`gemini-2.5-flash`, `gemini-2.5-pro`, or OpenAI-compatible endpoints) starting from the **unmodified base commit**, providing only `instruction.md` and the base source files (with zero test or patch leakage), then grades the generated implementation against both `fail_to_pass` and `pass_to_pass` suites.

### 2.2 Allowed Target Repository Selection & Pinning
- **Selected Repository:** `pallets/click` (`repos/click`), tested with `pytest`.
- **Base Commit:** `934813e4d421071a1b3db3973c02fe2721359a6e` (official release tag `8.1.8`, BSD-3-Clause license).
- **Enforcement in Code:** `engine/ast_scanner.py::get_repo_metadata()` inspects `git rev-parse HEAD`, `git remote get-url origin`, and `git describe --tags --exact-match`, explicitly rejecting any repository outside `{pallets/click, colinhacks/zod, open-source-parsers/jsoncpp}`. Non-permitted sample repositories (`seed_repos/taskflow`) were removed.
- **Assumption & Environment Note:** On Windows hosts running Python 3.13 (`ntpath`), upstream `click 8.1.8`'s `tests/test_utils.py::test_filename_formatting` raises a `UnicodeDecodeError` due to Python 3.13's Windows `ntpath.basename(bytes)` handling of invalid UTF-8 bytes (`b"/x/\xff.txt"`), and `pytest>=9` emits `PytestRemovedIn10Warning` against `click`'s `filterwarnings = ["error"]`. Local Windows verification therefore passes `-W default::pytest.PytestRemovedIn10Warning` and excludes only `test_filename_formatting` on `os.name == "nt"`. Inside the Harbor `environment/Dockerfile` (`python:3.12-slim` with `pytest==8.3.4`), the full upstream suite runs unmodified on Linux.

### 2.3 Harbor `0.25.x` Task Packaging & Validation
`engine/harbor_exporter.py` exports every verified task into a self-contained Harbor `0.25.x` directory under `harbor_tasks/<task_slug>/`:
- **`instruction.md`**: Self-contained feature specification visible to the evaluated coding agent (zero solution or test leakage).
- **`task.toml`**: Validated against `harbor==0.25.0` `TaskConfig` (`schema_version = "1.4"`). Includes `[task]`, `[metadata]` (storing `repo`, `repo_url`, `base_commit` 40-char SHA, `release_tag`, `license`, `task_type = "feature_development"`, `feature_category`, `difficulty`, `target_files`), `[verifier]`, `[agent]`, and `[environment]`.
- **`environment/Dockerfile`**: Uses `python:3.12-slim`, clones `https://github.com/pallets/click.git`, checks out `934813e4d421071a1b3db3973c02fe2721359a6e`, and installs `flit-core==3.10.1`, `pytest==8.3.4`, and editable `click` (`pip install --no-build-isolation -e .`). All Python installs in the Dockerfile are pinned to satisfy Harbor's `UNPINNED_PYTHON_DEPENDENCY` lint rule, and no `tests/` or `solution/` files are copied into the agent image (`AGENT_IMAGE_TEST_LEAK` clean).
- **`solution/solve.sh` & `solution/solution.patch`**: `solve.sh` applies `solution.patch` cleanly with `git apply` inside `/app` (written with Unix LF line endings).
- **`tests/`**: Contains `test_feature_<slug>.py` (new feature tests), `fail_to_pass.json`, `pass_to_pass.json`, and `test.sh`. `test.sh` first runs `/app/tests/` (upstream regression suite): if any regression test fails, it writes `0.0` to `/logs/verifier/reward.txt`; otherwise it runs `/tests/test_feature_*.py --junitxml=/tmp/feature_results.xml` and writes `1.0` if all feature tests pass or the exact passing share (`passed / total`) otherwise (ensuring `nop` yields `0.0` and `oracle` yields `1.0`).
- **Automated Harbor Validation:** `validate_harbor_package()` directly invokes `harbor.models.task.task.Task.is_valid_dir()` and `harbor.lint.task.lint_task()` (from `harbor==0.25.0`) to guarantee schema and lint compliance.

---

## 3. Task Variation Strategy (6 Substantively Different Tasks)
Rather than rewording or tweaking a single parameter across tasks, ForgeBench varies tasks across **module boundaries, control-flow mechanisms, parameter interactions, and error/rendering rules**. All 6 sample tasks target `pallets/click` `8.1.8` (`934813e4d421071a1b3db3973c02fe2721359a6e`) and do not exist upstream:

| # | Task Slug | Target Module(s) | Category | Behavioral Mechanism & Interactions |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `click-choice-suggest-closest` | `src/click/types.py` | `type_conversion` | Adds `suggest_closest` & `suggestion_cutoff` to `Choice`, integrating `difflib.get_close_matches` with `case_sensitive`, `token_normalize_func`, `BadParameter` formatting, and `to_info_dict()`. |
| 2 | `click-group-command-aliases` | `src/click/core.py` | `context_lifecycle` | Adds `aliases` registration to `Group.add_command`, `@group.command`, and `@group.group`; resolves aliases in `get_command`, rejects name/alias collisions, and formats `name (a1, a2)` once in `format_commands`. |
| 3 | `click-option-mutual-exclusion` | `src/click/core.py` | `parameter_validation` | Adds `conflicts_with` & `requires` on `Option`, enforced order-independently in `Command.parse_args` using `ParameterSource` so defaults do not trigger false errors while CLI/envvar/prompt values do. |
| 4 | `click-number-range-step` | `src/click/types.py` | `parameter_validation` | Adds positive `step` quantization to `_NumberRangeBase`, `IntRange`, and `FloatRange`, including float tolerance, step-aware `clamp=True` snapping to grid points, `_describe_range()`, and `to_info_dict()`. |
| 5 | `click-prompt-max-retries` | `src/click/termui.py`, `src/click/core.py` | `interactive_prompt` | Adds bounded `max_retries` to `click.prompt`, `click.confirm`, and `Option(prompt_max_retries=...)`, covering type errors and confirmation mismatches before raising `UsageError`. |
| 6 | `click-option-help-section-grouping` | `src/click/core.py` | `help_formatting` | Adds `help_section` on `Option` and rewrites `Command.format_options` to partition options into `"Options"` followed by custom sections in declaration order while omitting hidden-only sections. |

---

## 4. Mutation Testing Methodology (`engine/mutation.py`)
To prove that new feature tests actually detect broken implementations (and do not pass vacuously), `engine/mutation.py` parses each task's `solution.patch` to locate modified lines and generates **AST-guided mutants** strictly within those changed regions:
- **Mutation Operators:**
  - `comparison_inversion` (`==` ↔ `!=`, `<` ↔ `>=`, `>` ↔ `<=`, `in` ↔ `not in`, `is` ↔ `is not`)
  - `condition_negation` (wrapping `if` test in `not (...)`)
  - `boolean_flip` (`True` ↔ `False`)
  - `raise_removal` (replacing `raise` statements in validation branches with `pass`)
  - `boolop_flip` (`and` ↔ `or`)
  - `return_none` (replacing non-trivial return values with `None`)
  - `arithmetic_perturbation` (`+` ↔ `-`, `%` ↔ `*`)
- Each mutant is applied in an isolated `TemporaryDirectory` copy of `repos/click` and executed against `tests/test_feature_<slug>.py`. A task passes mutation testing when mutants are generated and killed at or above the configured threshold (`>= 80%`).

---

## 5. Reused Components, Models, Tools, and Agents

### 5.1 Reused Open-Source Components
- **`pallets/click` (`8.1.8`)**: Target Python CLI library (`BSD-3-Clause`) with `pytest` suite.
- **`harbor==0.25.*`**: Task config schemas (`TaskConfig`), `Task` loader, `lint_task` compliance rules, and `nop`/`oracle` validation runners.
- **`FastAPI` + `Uvicorn` + `Pydantic v2`**: Backend REST API (`/api/health`, `/api/tasks`, `/api/tasks/generate`, `/api/tasks/{id}/mutate`, `/api/tasks/{id}/export-harbor`, `/api/evaluate`, `/api/leaderboard`, `/api/export`) and typed validation.
- **`Tailwind CSS`, `Alpine.js`, `Chart.js`**: Single-file web dashboard (`static/index.html`) requiring no frontend build pipeline.

### 5.2 Models, Tools, and Agents Used
- **Antigravity (Google DeepMind Agentic Coding Environment)** powered by **Gemini 4 Hydrogen (High)**: Used for codebase inspection, refactoring `ForgeBench` from bug-fix injection to feature-development synthesis, implementing the Harbor `0.25.x` exporter and AST-guided mutation engine, authoring and verifying the 6 `pallets/click` feature tasks, running local test/validation suites, and authoring documentation.
- **Gemini 2.5 Flash (`gemini-2.5-flash`)** & **Gemini 2.5 Pro (`gemini-2.5-pro`)** via `google-genai`: Configured inside `engine/factory.py` (structured JSON synthesis of `LLMFeatureOutput`) and `engine/evaluator.py` (multi-model benchmarking and automatic difficulty calibration).
- **Harbor Built-in Agents (`nop` & `oracle`)**: Used via `harbor run -p <task_dir> -a nop|oracle` (and mirrored locally in `scripts/validate_harbor_tasks.py`) to verify reward `0.0` on base commit and reward `1.0` with `solution/solve.sh`.
- **Developer Tools**: Python `3.13.17`, `ast` standard library, `difflib`, `pytest`, `git`, and `FastAPI TestClient`.
