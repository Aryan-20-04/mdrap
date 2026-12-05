# MDRAP Phase 6 — Remaining Limitations

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772`

---

## 1. Platform Verification Gaps
- **macOS NOT TESTED:** No macOS runner or Apple Silicon / x86_64 Darwin host was available locally during Phase 6. CI workflows on `macos-latest` (`Python 3.10`–`3.13`) must execute independently in GitHub Actions.
- **Python 3.11+ on Ubuntu Linux:** The local WSL2 Ubuntu `22.04.5 LTS` image has only `Python 3.10.12` installed (`NO_PY311_PLUS`), so Ubuntu verification of Python `3.11`–`3.13` and passing `deploy_pilot.py` without version refusal remains unexecuted locally (covered on Windows 11 `Python 3.13.1` only).

## 2. Scanner Toolchain Constraint on Python 3.10
- On any `Python 3.10` environment where the optional `[audit]` / `requirements-audit.txt` tooling (`pip-audit>=2.7.0,<3.0.0`) is installed, `CacheControl[filecache]` resolves `filelock==4.1.0` because fixed `filelock>=4.2.1` requires `Python >=3.11`.
- MDRAP keeps `filelock` strictly out of runtime, optional app extras, Observer sidecar, and test dependencies (`requirements.txt`), and transparently reports scanner-only `audit_tool_environment` exposure in `DEPENDENCY_AUDIT.json`. Eliminating the advisory finding inside the scanner virtualenv itself requires running Gate 8 security scans under `Python >=3.11`.

## 3. WSL2 Benchmark Timing Sensitivity Under Pure-Python Fallback
- On virtualized WSL2 under `MDRAP_DISABLE_FASTPATH=1`, `tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility` exhibited one p50 drift outlier (`40.15% > 35%` threshold at `[19.3705, 18.3575, 33.0775]`) during the 6-minute full-suite fallback run, whereas native mode passed (`1548 passed`) and Windows 11 fallback passed (`1507 passed`).

## 4. Untouched Working-Tree Artifacts Outside Phase 6
- Pre-existing Observer Phase 1–4 working-tree changes, `audit/observer/`, benchmark raw outputs, and untracked benchmark artifacts in `benchmarks/stage_c/` remain preserved in the working tree without commits as governed.
