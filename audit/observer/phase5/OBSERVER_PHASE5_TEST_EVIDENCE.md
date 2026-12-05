# MDRAP Observer — Phase 5 Test Execution & Adversarial Evidence

**Audit Date:** 2026-11-25  
**Platform Tested:** **Ubuntu 22.04.5 LTS (`x86_64`, Linux `6.18.58.1-microsoft-standard-WSL2`, Python `3.10.12`, `gcc 11.4.0`, `pytest 9.2.0`)**  
**Untested Platform:** **macOS (`NOT TESTED`)**  
**Note:** Windows 11 Phase 4 evidence is excluded from Phase 5 execution counts.

---

## 1. Ubuntu Linux x86_64 Suite Executions

### 1.1 Suite Results Summary

| Suite / Scope | Mode & Actual Backend | Exact Command | Exit Code | Passed | Failed | Skipped | Deselected / Errors | Warnings | Duration |
| :--- | :--- | :--- | :---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **Observer** (`external_sidecar/mdrap_observer/tests/`, 9 files) | Native C (`_fastpath_native.so` + `_fastpath_c`) | `/var/tmp/mdrap_u_venv/bin/pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` | `0` | **103** | 0 | 0 | 0 | `0` *(pytest.ini notice only)* | `36.93s` |
| **Observer** (`external_sidecar/mdrap_observer/tests/`, 9 files) | **Genuine Fallback** (`_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm=False` via `/var/tmp/mdrap_pyonly_hook`) | `MDRAP_DISABLE_FASTPATH=1 PYTHONPATH=/var/tmp/mdrap_pyonly_hook /var/tmp/mdrap_u_venv/bin/pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` | `0` | **103** | 0 | 0 | 0 | `0` *(pytest.ini notice only)* | `38.15s` |
| **Core SHM** (`tests/test_shm*.py`, 6 files) | Native C (`_fastpath_native.so` + `_fastpath_c`) | `/var/tmp/mdrap_u_venv/bin/pytest tests/test_shm*.py -v --tb=short` | `0` | **40** | 0 | 0 | 0 | `0` | `1.41s` |
| **Core SHM** (`tests/test_shm*.py`, 6 files) | **Genuine Fallback** (`_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm=False`) | `MDRAP_DISABLE_FASTPATH=1 PYTHONPATH=/var/tmp/mdrap_pyonly_hook /var/tmp/mdrap_u_venv/bin/pytest tests/test_shm*.py -v --tb=short` | `0` | **39** | 0 | **1** | 0 | `0` | `1.15s` |
| **Extended 9-File** (`6 test_shm*.py`, `test_fastpath.py`, `test_fastpath_differential.py`, `test_phase9_native_memory_safety.py`) | Native C (`_fastpath_native.so` + `_fastpath_c`) | `/var/tmp/mdrap_u_venv/bin/pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_fastpath.py tests/test_fastpath_differential.py tests/test_phase9_native_memory_safety.py -v --tb=short` | `0` | **61** | 0 | 0 | 0 | `0` | `2.00s` |
| **Extended 9-File** *(same 9 files)* | **Genuine Fallback** (`_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm=False`) | `MDRAP_DISABLE_FASTPATH=1 PYTHONPATH=/var/tmp/mdrap_pyonly_hook /var/tmp/mdrap_u_venv/bin/pytest tests/test_shm.py ... tests/test_phase9_native_memory_safety.py -v --tb=short` | `1` | **53** | 0 | **4** | **4 errors** | `0` | `2.12s` |
| **Full Core Suite** (`tests/`) | Native C (`_fastpath_native.so` + `_fastpath_c`) | `/var/tmp/mdrap_u_venv/bin/pytest tests/ -q --timeout=120 --tb=short` | `1` | **1519** | **4** | **54** | `29 deselected` | `2` | `339.25s` |

### 1.2 Exact Explanation of Count, Error & Skip Differences vs. Historical Windows Baseline

1. **Why Core SHM Fallback Skipped `1` Test on Ubuntu (`39 passed, 1 skipped`) vs. `40 passed` in Windows Phase 4:**
   - On Windows Phase 4, `MDRAP_DISABLE_FASTPATH=1` disabled `_NATIVE_LIB` but left `_fastpath_c._C_EXT` active, so `fastpath.has_native_shm()` remained `True`.
   - With Ubuntu's genuine fallback hook (`_C_EXT=None`, `_NATIVE_LIB=None`), `tests/test_shm_decoupled.py::test_native_fastpath_read_consistency` genuinely skips because `has_native_shm()` is `False`.
2. **Why Extended 9-File Genuine Fallback Had `4 skipped, 4 errors` (`EXIT=1`):**
   - Skips (`4`): `test_native_fastpath_read_consistency`, `test_fastpath_evaluate_batch_scratch_reuse`, `test_native_c_library_loaded`, `test_sbe_bounds_checking_truncated_and_corrupt`.
   - Errors (`4`): `tests/test_fastpath_differential.py` (`test_differential_standard_stream_bit_exact`, `test_differential_halt_and_status_events`, `test_differential_boundary_values`, `test_differential_sequence_gaps_and_clock_skew`) explicitly assert at fixture setup (`line 25`): `assert fastpath_is_available(), "Native C fastpath extension must be compiled and available"`. Because genuine fallback disables `_C_EXT`, those 4 C-vs-Python differential tests fail setup as designed (exposed because `_C_EXT` was previously left enabled under `MDRAP_DISABLE_FASTPATH=1`).
3. **Why Full Core Suite on Ubuntu Had `4 failed` (`1519 passed, 54 skipped, 29 deselected`, `EXIT=1`):**
   - **Zero** Observer, SHM, fastpath, SBE, SQLite, quality, or API core tests failed (`1519 passed`).
   - `test_phase5_pilot.py::test_deployment_preflight_automation`: `assert checks["python_version_ge_3_11"] is True` failed because Ubuntu 22.04 LTS runs system `Python 3.10.12` (even though `pyproject.toml` declares `requires-python = ">=3.10"`).
   - `test_phase3_sdk_conformance.py::test_java_consumer_sdk_execution`: Workspace already contained prebuilt `sdk/java/build/*.class` from Windows JDK 20 (`class file version 64.0`), failing on Ubuntu OpenJDK `17.0.21.1` (max class file `61.0`) with `UnsupportedClassVersionError`.
   - `test_gate8_dependency_audit.py::test_gate8_real_execution`: Failed in isolated `/var/tmp/mdrap_u_venv` (`scripts/check.py:378: pip-audit found 0 known vulnerabilities in dependencies`).
   - `test_wheel_binary_exclusion.py::test_pure_wheel_contains_no_compiled_binaries`: Failed because `wheel>=0.40.0` was not installed in `/var/tmp/mdrap_u_venv` when running `python -m build --wheel`.
   - `+22` extra skips (`54` vs `32` historical Windows) reflect Windows-only tests and optional packages (`duckdb`, `pyarrow`, etc.) not installed in the minimal Linux test venv.
   - `29 deselected`: `pytest.ini` `addopts = -m "not slow and not network"`.
4. **All Observed Warnings (Ubuntu):**
   - Every pytest run emitted startup config line: `configfile: pytest.ini (WARNING: ignoring pytest config in pyproject.toml!)`.
   - Full core suite (`pytest tests/`) emitted `2` warnings:
     1. `tests/test_api_auth.py:22`: `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead.`
     2. `tests/test_phase3_security.py::test_request_body_size_limits`: `StarletteDeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated. Use 'HTTP_413_CONTENT_TOO_LARGE' instead.`

---

## 2. Ubuntu 3x Concurrency & Adversarial Verification Evidence

### 2.1 Pytest Concurrency Test Executed 3 Consecutive Times (`task-105291`)
Command: `for run in 1 2 3; do pytest external_sidecar/mdrap_observer/tests/test_observer_state.py -k test_concurrent_ingestion_health_snapshots_throughput_and_channels -v --tb=short; done`
- **Run 1:** `1 passed, 10 deselected in 13.50s` (`EXIT=0`)
- **Run 2:** `1 passed, 10 deselected in 14.12s` (`EXIT=0`)
- **Run 3:** `1 passed, 10 deselected in 8.16s` (`EXIT=0`)

### 2.2 Independent Heavy 6-Thread Stress Test (3 Iterations, Linux Futex Timing Difference Documented)
- **Tight zero-sleep reader spin stress (`task-105281`):** On Ubuntu Python `3.10.12`, tight zero-sleep reader threads acquired `_lock` `~197k–255k` times over `60s`, starving the 2 writer threads past their `30s` join (`5,974`, `12,562`, `17,524` events ingested before join timeout; `0` exceptions; `accepted_stream == venue_sum` preserved on every check).
- **Paced 2,000 Hz reader stress (`task-105291`, 200x faster than 10 Hz dashboard):**

| Iteration | Threads | Events | `health` Snaps | `dash` Snaps | NBBO+EPS | Stale Checks | Duration | Deadlocks / Errors | Accepted Stream / Venue Sum |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **1** | `6` (`2W+4R`) | `20,000` | `3,604` | `3,555` | `3,312` | `1,839` | `6.069s` | `False` / `[]` | `20,000` / `20,000` |
| **2** | `6` (`2W+4R`) | `20,000` | `3,656` | `3,586` | `3,321` | `1,940` | `6.592s` | `False` / `[]` | `20,000` / `20,000` |
| **3** | `6` (`2W+4R`) | `20,000` | `3,325` | `3,337` | `3,062` | `1,755` | `6.052s` | `False` / `[]` | `20,000` / `20,000` |

### 2.3 Ubuntu POSIX-Sensitive Adversarial Probes (`task-105281`)
- **POSIX `/dev/shm` `0600` & Unlink:** `SHMWriter("p5_lin_...")` created `/dev/shm/p5_lin_...` with exact mode `0o600`; `61/61` Python vs C `SHM3_SOURCE_MAP` matched; `"BTC€"` + `"EQUITIES (SIM)"` / `"DATABENTO"` round-tripped; `>16B` / codepoint-splitting `"AAAAAAAAAAAAAA€"` raised `ValueError`; `/dev/shm/p5_lin_...` unlinked on `writer.close()`.
- **Epoch & Rejected Isolation:** `STALE` venue (`COINBASE`) with `nan` + `ep=99` and `ep=1` (`feed_seq=None`) remained `STALE` with live quote untouched at `60000.0`.
- **POSIX `chmod 0o400` Write Permission Error:** Exporter failed open cleanly without hang (`drained=True, failed_records=4, write_errors=1`).
- **Slow `os.fsync` > 5s:** Drained `51/51` records cleanly in `11.54s` (`written=51, fsynced=51, abandoned_on_timeout=0`).
- **Rich & Plain Dashboard Render:** Both rendered cleanly with `Stream Gaps:` on Linux terminal console.

---

## 3. macOS Test Evidence
- **Status:** **`NOT TESTED`** (no macOS execution occurred).
