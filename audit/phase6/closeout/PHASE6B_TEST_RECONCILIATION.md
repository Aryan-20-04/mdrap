# MDRAP Phase 6B — Cross-Platform Test Evidence Reconciliation

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Scope Boundary:** Windows 11 (`AMD64`, Python `3.13.1`) and Ubuntu `22.04.5 LTS` WSL2 (`x86_64`, Python `3.10.12`) only. **macOS = NOT TESTED; Bare-Metal Ubuntu = NOT TESTED.**

---

## 1. Marker Selection & Backend Enforcement Contract

- [pytest.ini](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pytest.ini) configures `addopts = -m "not slow and not network"` and defines markers `slow`, `network`, and `native`.
- When passing `-m` explicitly on CLI for fallback runs, passing **`-m "not slow and not network and not native"`** is required for whole-directory runs so CLI `-m` does not accidentally re-include `slow`/`network` tests by overriding `pytest.ini` `addopts`.
- [src/mdrap/fastpath.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/fastpath.py) `_is_fastpath_disabled()` gates both `_C_EXT` (`_fastpath_c`) and `_NATIVE_LIB` (`_fastpath_native`). Verified programmatically on both OSes before runs:
  - Native: `_NATIVE_LIB is not None == True`, `_C_EXT is not None == True`, `has_native_shm() == True`, `is_available() == True`.
  - Genuine Fallback (`MDRAP_DISABLE_FASTPATH=1`): `_NATIVE_LIB is None == True`, `_C_EXT is None == True`, `has_native_shm() == False`, `is_available() == False`.

---

## 2. Reconciled Suite Ledger

| Suite | Exact Command / Marker Selection | Windows 11 (`Python 3.13.1`) | Ubuntu `22.04.5 LTS` WSL2 (`Python 3.10.12`) | Reconciliation & Classification |
| --- | --- | --- | --- | --- |
| **Gate 8 Dependency Audit** | `pytest tests/test_gate8_dependency_audit.py -v --tb=short` | `8 passed` (`58.16s`, 1 warning, rc=`0`) | `8 passed` (`32.82s`, 0 warnings, rc=`0`) | **VERIFIED CLOSED** (`requirements.txt` 0 vulns; `filelock` isolated) |
| **Preflight, Java SDK, Isolated Wheel** | `pytest tests/test_phase5_pilot.py tests/test_phase3_sdk_conformance.py tests/test_wheel_binary_exclusion.py -v --tb=short` | `10 passed` (incl. inside targeted batch, rc=`0`) | `10 passed` (`6.39s`, rc=`0`) | **VERIFIED CLOSED** (Py3.10 refusal & OpenJDK 17 & PEP 517 build verified) |
| **Observer (Native)** | `pytest external_sidecar/mdrap_observer/tests -q --tb=short` | `103 passed` (`31.24s`, 1 warning, rc=`0`) | `103 passed` (`42.17s`, rc=`0`) | **VERIFIED CLOSED** |
| **Observer (Fallback)** | `MDRAP_DISABLE_FASTPATH=1 pytest external_sidecar/mdrap_observer/tests -q --tb=short` | `103 passed` (`34.12s`, 1 warning, rc=`0`) | `103 passed` (`36.43s`, rc=`0`) | **VERIFIED CLOSED** |
| **SHM (Native / Fallback)** | `pytest tests/test_shm*.py -q --tb=short` / `MDRAP_DISABLE_FASTPATH=1 ... -m "not native"` | Covered inside extended 9-file (`61 passed`) and fallback (`73 passed`) | `40 passed` (`1.50s`, rc=`0`) / `39 passed, 1 deselected` (`1.39s`, rc=`0`) | **VERIFIED CLOSED** (`test_native_fastpath_read_consistency` cleanly deselected in fallback) |
| **Extended 9-File (Native)** | `pytest tests/test_shm*.py tests/test_fastpath.py tests/test_fastpath_differential.py tests/test_phase9_native_memory_safety.py -q --tb=short` | `61 passed` (`4.63s`, 1 warning, rc=`0`) | `61 passed` (`1.84s`, rc=`0`) | **VERIFIED CLOSED** |
| **Extended 9-File + Event Parity (Fallback)** | `MDRAP_DISABLE_FASTPATH=1 pytest tests/test_shm*.py tests/test_fastpath.py tests/test_fastpath_differential.py tests/test_phase9_native_memory_safety.py tests/test_phase5_event_type_parity.py -m "not slow and not network and not native" -q --tb=short` | `73 passed, 8 deselected` (`4.80s`, 1 warning, rc=`0`) | `73 passed, 8 deselected` (`2.63s`, rc=`0`) | **VERIFIED CLOSED** (8 `@pytest.mark.native` tests cleanly deselected) |
| **Full Core Suite (Native)** | `pytest tests/ -q --timeout=120 --tb=short` | `1549 passed, 32 skipped, 29 deselected` (`338.29s`, 3 warnings, rc=`0`) | `1548 passed, 33 skipped, 29 deselected` (`407.61s`, 2 warnings, rc=`0`) | **VERIFIED CLOSED** (Windows has 1 extra non-skipped OS/platform check vs Ubuntu) |
| **Full Core Suite (Fallback) — Phase 6** | `MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 -m "not slow and not network and not native" --tb=short` | `1507 passed, 54 skipped, 46 deselected` (`339.33s`, 3 warnings, rc=`0`) | `2 failed, 1504 passed, 55 skipped, 46 deselected` (`359.08s`, 2 warnings, rc=`1`: `test_git_check_ignore_packages_and_dist`, `test_f01_benchmark_reproducibility`) | **Windows: VERIFIED CLOSED**; Ubuntu Phase 6 failures triaged in Phase 6B below |
| **Full Core Suite (Fallback) — Phase 6B Rerun (`.git` Present)** | `MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 -m "not slow and not network and not native" --junitxml=/tmp/p6b_fallback.xml` | *N/A (already 0-fail in Phase 6)* | `1 failed, 1505 passed, 55 skipped, 46 deselected` (`335.13s`, 2 warnings, rc=`1`; `test_git_check_ignore` & `test_f01` **PASSED**; `test_ops_02_prometheus_audit_verification_non_blocking` **FAILED** `0.0839s >= 0.05s`) | **Ubuntu Fallback Full Suite: STILL FAILED** |

---

## 3. Observed Warnings (Unchanged Across Runs)

- **Windows 11 (`3` warnings):**
  1. `anyio/pytest_plugin.py:14` (`PytestRemovedIn10Warning: CallSpec2` -> `CallSpec`)
  2. `websockets/legacy/__init__.py:6` (`DeprecationWarning: websockets.legacy`)
  3. `uvicorn/protocols/websockets/websockets_impl.py:16` (`DeprecationWarning: WebSocketServerProtocol`)
- **Ubuntu `22.04.5 LTS` (`2` warnings):**
  1. `tests/test_api_auth.py:22` (`StarletteDeprecationWarning: Using httpx with starlette.testclient`)
  2. `fastapi/routing.py:372` (`StarletteDeprecationWarning: HTTP_413_REQUEST_ENTITY_TOO_LARGE`)

---

## 4. Untested Environments

- **macOS (`darwin`, arm64 / x86_64):** **NOT TESTED** (no macOS host available locally).
- **Bare-Metal Ubuntu Linux:** **NOT TESTED** (all Ubuntu `22.04.5 LTS` tests executed inside WSL2 VM).
- **Ubuntu Linux Python `3.11+`:** **NOT TESTED** (local WSL2 host contains Python `3.10.12` only).
