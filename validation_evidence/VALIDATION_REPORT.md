# ForgeBench Validation Evidence Report

- **Target Repository:** `pallets/click` (`tag 8.1.8`)
- **Base Commit (40-char SHA):** `934813e4d421071a1b3db3973c02fe2721359a6e`
- **Harbor Package Version:** `harbor==0.25.0`
- **Validation Suite Status:** `6 / 6` Harbor task packages verified (`all_passed: true`)

---

## 1. Per-Task Validation Metrics

| Task Slug | Harbor Schema & Lint | `fail_to_pass` | `pass_to_pass` | Local `nop` Reward | Local `oracle` Reward | Mutants Killed |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `click-choice-suggest-closest` | Valid (0 lint findings) | 5 | 649 | `0.0` | `1.0` | 4 / 5 (80%) |
| `click-group-command-aliases` | Valid (0 lint findings) | 3 | 649 | `0.0` | `1.0` | 5 / 5 (100%) |
| `click-number-range-step` | Valid (0 lint findings) | 3 | 649 | `0.0` | `1.0` | 5 / 5 (100%) |
| `click-option-help-section-grouping` | Valid (0 lint findings) | 2 | 649 | `0.0` | `1.0` | 5 / 5 (100%) |
| `click-option-mutual-exclusion` | Valid (0 lint findings) | 3 | 649 | `0.0` | `1.0` | 5 / 5 (100%) |
| `click-prompt-max-retries` | Valid (0 lint findings) | 2 | 649 | `0.0` | `1.0` | 4 / 5 (80%) |

- **Total Mutants Killed:** `28 / 30` (`93.3%` overall kill rate)
- **Unit & Integration Test Suite (`pytest tests/test_forgebench.py`):** `6 / 6` passed in `66.53s` (offline, zero network or credential calls).

---

## 2. Failure Cases Caught & Manual Fix Notes

1. **`tests/test_info_dict.py` Regression Caught by Gate B (`oracle`):**
   - *Failure:* Adding new keys (`help_section`, `suggest_closest`, `step`, `conflicts_with`, `requires`) unconditionally to `to_info_dict()` broke upstream `click` `tests/test_info_dict.py` exact dictionary assertions.
   - *Fix:* Updated `to_info_dict()` across all affected tasks to emit new metadata keys only when non-default/configured, preserving 100% backward compatibility across all 649 upstream regression tests.
2. **Insufficient Mutation Kill Rate on `click-number-range-step` (`3/5`, 60%):**
   - *Failure:* Mutation testing revealed that two `_in_bounds` conditional branches inside `_snap_to_step` survived because initial tests did not cover `min_open=True`/`max_open=True`, `min=None`, or empty-intersection open ranges.
   - *Fix:* Added boundary-clamping and empty-step test cases in `test_int_range_step_clamping()`, raising mutation kill rate from `60%` to `100%` (`5/5`).
3. **Pytest Warning Line Leaking into `pass_to_pass.json`:**
   - *Failure:* Under `pytest 9.2.0`, `--collect-only -q` emitted a `Test: tests/test_basic.py::test_boolean_conversion, argvalues type: chain` warning line that was initially captured as a node ID.
   - *Fix:* Updated `engine/verifier.py::collect_pytest_nodeids()` to pass `--disable-warnings` and require `.py::` node IDs, then cleaned and re-exported all 6 `pass_to_pass.json` files (`649` valid node IDs).
4. **Host Environment Note (Windows Python 3.13 vs. Linux Harbor Container):**
   - `repos/click/tests/test_utils.py::test_filename_formatting` fails on Windows Python 3.13 (`ntpath.basename(b"/x/\xff.txt")` raises `UnicodeDecodeError`), and `pytest 9.2.0` triggers `PytestRemovedIn10Warning` on `test_basic.py` due to `click` 8.1.8's `filterwarnings = ["error"]`. Local Windows runs pass `-W default::pytest.PytestRemovedIn10Warning` and exclude only `test_filename_formatting`; inside each task's `environment/Dockerfile` (`python:3.12-slim` + `pytest==8.3.4`), the full upstream Linux suite runs unmodified.

---

## 3. Harbor `0.25.x` Docker Validation Status (`nop` & `oracle`)

Docker and `harbor` CLI runtime execution could not be completed in this environment (`docker` is not installed/running on this host, and full `harbor` CLI runtime dependencies such as `postgrest` were not installed). All Harbor packages have been verified against `harbor==0.25.0` `Task` and `lint_task`, and ready-to-execute scripts are provided in:
- [`harbor_commands.ps1`](harbor_commands.ps1) (Windows PowerShell)
- [`harbor_commands.sh`](harbor_commands.sh) (Linux/macOS Bash)

Per-task raw logs and mutation JSON files are saved under [`logs/`](logs/) and [`mutation_summary.json`](mutation_summary.json).
