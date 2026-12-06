# MDRAP Phase 6D — Full Fallback & Regression Test Evidence

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Preserved Evidence:** [audit/phase6/phase6d/evidence/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence)

---

## 1. Mandatory Final Ubuntu `22.04.5 LTS` WSL2 Full Fallback Execution

- **Backend Assertions Executed Immediately Prior:**
  `fp._NATIVE_LIB is None`, `fp._C_EXT is None`, `fp.has_native_shm() is False`, `fp.is_available() is False` -> Printed `FALLBACK_BACKEND_OK: True True False False`.
- **Exact Command Executed:**
  ```bash
  MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 --tb=short -m "not slow and not network and not native" --junitxml=/var/tmp/mdrap_p6d_ev/ubu_final_fallback.xml
  ```
- **Exit Code:** **`0`** (`UBU_FINAL_FALLBACK_RC=0`)
- **Totals & Timing:** **`1506 passed, 55 skipped, 46 deselected, 2 warnings in 422.95s (0:07:02)`** (`1561` JUnit testcases)
- **Warnings (`2`):**
  1. `tests/test_api_auth.py:22`: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
  2. `fastapi/routing.py:372`: `StarletteDeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated.`
- **Critical Test Results Inside Same Full-Suite XML ([ubu_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.xml)):**
  - `test_ops_02_prometheus_audit_verification_non_blocking`: **`passed`** (`0.002s`)
  - `test_f01_benchmark_reproducibility`: **`passed`** (`0.347s`)
  - `test_gate8_real_execution`: **`passed`** (`20.396s`)
  - `test_git_check_ignore_packages_and_dist`: **`passed`** (`0.003s`)
- **Log & XML:** [ubu_final_fallback.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.log), [ubu_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.xml)

---

## 2. Complete Post-Edit Regression Matrix (Windows 11 & Ubuntu `22.04.5 LTS` WSL2)

| Suite / Command | Ubuntu `22.04.5` WSL2 (`Python 3.10.12`) | Windows 11 (`Python 3.13.1`) |
| --- | --- | --- |
| **Full Core Genuine Fallback** (`MDRAP_DISABLE_FASTPATH=1 ... -m "not slow and not network and not native"`) | **`1506 passed, 55 skipped, 46 deselected`** (`422.95s`, rc=`0`, 2 warnings) | **`1507 passed, 54 skipped, 46 deselected`** (`434.11s`, rc=`0`, 3 warnings) |
| **Full Core Native** (`pytest tests/ -q --timeout=120 --tb=short`) | **`1548 passed, 33 skipped, 29 deselected`** (`408.25s`, rc=`0`, 2 warnings) | **`1549 passed, 32 skipped, 29 deselected`** (`458.04s`, rc=`0`, 3 warnings) |
| **Observer Genuine Fallback** (`MDRAP_DISABLE_FASTPATH=1 pytest external_sidecar/mdrap_observer/tests -q --tb=short`) | **`103 passed`** (`41.90s`, rc=`0`) | **`103 passed`** (`41.41s`, rc=`0`) |
| **Observer Native** (`pytest external_sidecar/mdrap_observer/tests -q --tb=short`) | **`103 passed`** (`44.00s`, rc=`0`) | **`103 passed`** (`40.21s`, rc=`0`) |
| **Phase 19 Operability File** (`pytest tests/test_phase19_operability.py -v --tb=short` — Fallback / Native) | **`3 passed`** (`0.29s`) / **`3 passed`** (`0.33s`) | **`3 passed`** (`1.56s`) / **`3 passed`** (`1.78s`) |
| **OPS-02 `20x` Isolated** (Fallback / Native) | **`20/20 passed`** / **`20/20 passed`** | **`20/20 passed`** / **`20/20 passed`** |
| **Gate 8 Dependency Audit** (`pytest tests/test_gate8_dependency_audit.py -v --tb=short`) | **`8 passed`** (`25.32s`, rc=`0`) | **`8 passed`** (`125.01s`, rc=`0`) |

- Temporary WSL2 staging directories (`/var/tmp/mdrap_p6d_*`) cleaned cleanly (`CLEANUP_OK`).
- `git diff -- src/mdrap/prometheus.py` is empty; `git diff --check` exited `0`; `maintenance/architecture-pruning-v608-clean` untouched.
