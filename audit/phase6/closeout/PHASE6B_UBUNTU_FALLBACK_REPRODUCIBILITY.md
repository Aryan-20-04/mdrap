# MDRAP Phase 6B — Ubuntu Fallback Reproducibility & Full-Suite Triage

**Date:** 2026-11-26  
**Phase Type:** Read-Only Verification & Closeout  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Target Environment:** Ubuntu `22.04.5 LTS` WSL2 (`Linux KIIT00001 6.18.58.1-microsoft-standard-WSL2 x86_64`), Python `3.10.12`, `gcc 11.4.0`

---

## 1. Benchmark Inspection (`test_f01_benchmark_reproducibility`)

### Source & Workload Mechanics
- Inspected [tests/test_honest_benchmarks.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_honest_benchmarks.py) (`L1–L135`) and [src/mdrap/engine.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/engine.py).
- `test_f01_benchmark_reproducibility` instantiates `Engine()` and `SystemClock()`, warms up `1,000` `Engine.step()` calls, pre-allocates `3 x 400` `RawEvent` batches (`+ 100` preheat events), runs `3` outer iterations (`gc.collect()` before each), computes the median of 3 per-batch p50 latencies (`run_p50s`) and per-run p99 (`run_p99s`), verifies functional determinism, and asserts relative p50 drift from mean `<= 0.35` (`35%`).
- Search across `src/mdrap/engine.py` confirmed **zero references** to `fastpath`, `_fastpath_c`, `_NATIVE_LIB`, `FastQualityEngine`, or `MDRAP_DISABLE_FASTPATH`. Therefore `Engine.step()` executes identical pure-Python code regardless of whether native fastpath is enabled or disabled.

---

## 2. 10x Genuine Fallback Execution (`MDRAP_DISABLE_FASTPATH=1`)

Every iteration explicitly asserted `_NATIVE_LIB is None`, `_C_EXT is None`, `not fp.has_native_shm()`, and `not fp.is_available()` (`backend=(True,True)` below) in Python, recorded host `/proc/loadavg` and `vmstat 1 2` contention metrics, collected raw `run_p50s` / `max_drift` / `run_p99s`, and executed `MDRAP_DISABLE_FASTPATH=1 pytest tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility -q --tb=short`.

| Run | Loadavg (`1m 5m 15m`) | `vmstat` (`r`, `in`, `cs`, `us/sy/id/st`) | Backend Disabled (`_NATIVE_LIB is None`, `_C_EXT is None`) | `run_p50s` (us) | Mean p50 (us) | Max Drift | `run_p99s` (us) | Pytest Duration | Total Shell Time | Exit Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `0.59 0.18 0.06` | `0`, `282`, `135`, `0/0/100/0` | `(True, True)` | `[16.2985, 15.602, 14.943]` | `15.6145` | `4.3805%` | `[37.8718, 52.7842, 62.6268]` | `0.26s` | `0.792s` | `0` (PASS) |
| 2 | `0.59 0.18 0.06` | `0`, `266`, `256`, `0/0/100/0` | `(True, True)` | `[15.008, 18.586, 14.454]` | `16.0160` | `16.0465%` | `[47.6609, 53.8862, 44.2871]` | `0.26s` | `0.558s` | `0` (PASS) |
| 3 | `0.54 0.18 0.06` | `0`, `535`, `570`, `0/0/100/0` | `(True, True)` | `[16.0885, 17.295, 18.564]` | `17.3158` | `7.2082%` | `[41.7851, 40.6868, 43.6778]` | `0.26s` | `0.550s` | `0` (PASS) |
| 4 | `0.54 0.18 0.06` | `0`, `237`, `127`, `0/0/100/0` | `(True, True)` | `[16.466, 17.1685, 15.547]` | `16.3938` | `5.1656%` | `[45.9908, 56.7663, 34.0129]` | `0.25s` | `0.544s` | `0` (PASS) |
| 5 | `0.58 0.19 0.07` | `0`, `210`, `107`, `0/0/100/0` | `(True, True)` | `[18.1095, 16.835, 18.0835]` | `17.6760` | `4.7579%` | `[52.5672, 46.5853, 50.6001]` | `0.23s` | `0.549s` | `0` (PASS) |
| 6 | `0.58 0.19 0.07` | `0`, `224`, `139`, `0/0/100/0` | `(True, True)` | `[15.6315, 17.156, 17.979]` | `16.9222` | `7.6271%` | `[48.3201, 44.7993, 50.1169]` | `0.24s` | `0.539s` | `0` (PASS) |
| 7 | `0.58 0.19 0.07` | `0`, `274`, `257`, `0/0/100/0` | `(True, True)` | `[15.748, 16.6005, 14.6735]` | `15.6740` | `6.3832%` | `[37.3292, 40.7533, 42.347]` | `0.24s` | `0.622s` | `0` (PASS) |
| 8 | `0.53 0.19 0.07` | `0`, `165`, `93`, `0/0/100/0` | `(True, True)` | `[18.8495, 17.8715, 19.47]` | `18.7303` | `4.5853%` | `[68.7482, 76.6179, 66.3482]` | `0.27s` | `0.608s` | `0` (PASS) |
| 9 | `0.53 0.19 0.07` | `0`, `209`, `121`, `0/0/100/0` | `(True, True)` | `[14.75, 16.275, 13.986]` | `15.0037` | `8.4735%` | `[37.3196, 48.4631, 36.3949]` | `0.24s` | `0.538s` | `0` (PASS) |
| 10 | `0.53 0.19 0.07` | `0`, `189`, `94`, `0/0/100/0` | `(True, True)` | `[18.662, 15.1595, 15.0745]` | `16.2987` | `14.5002%` | `[48.2989, 39.6289, 49.3178]` | `0.24s` | `0.536s` | `0` (PASS) |

**Fallback Summary:** **10/10 passed** (`max_drift` range `4.38%`–`16.05%`, `mean p50` range `15.00`–`18.73 us`).

---

## 3. 10x Native Comparison Runs

Every iteration asserted `_NATIVE_LIB is not None`, `_C_EXT is not None`, `fp.has_native_shm() == True`, and `fp.is_available() == True` (`backend=(True,True)`).

| Run | Loadavg (`1m 5m 15m`) | `run_p50s` (us) | Mean p50 (us) | Max Drift | `run_p99s` (us) | Pytest Duration | Total Shell Time | Exit Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `0.57 0.20 0.07` | `[16.253, 17.6075, 19.715]` | `17.8585` | `10.3956%` | `[55.8249, 45.5761, 53.9017]` | `0.26s` | `0.595s` | `0` (PASS) |
| 2 | `0.57 0.20 0.07` | `[17.967, 17.5915, 16.4155]` | `17.3247` | `5.2478%` | `[51.1626, 45.9887, 93.2536]` | `0.33s` | `0.693s` | `0` (PASS) |
| 3 | `0.57 0.20 0.07` | `[16.663, 18.845, 17.347]` | `17.6183` | `6.9624%` | `[43.1972, 47.6881, 72.114]` | `0.26s` | `0.581s` | `0` (PASS) |
| 4 | `0.57 0.20 0.07` | `[17.0075, 15.43, 16.5925]` | `16.3433` | `5.5884%` | `[43.9994, 41.9267, 54.8999]` | `0.29s` | `0.613s` | `0` (PASS) |
| 5 | `0.60 0.21 0.08` | `[18.7565, 18.975, 19.3085]` | `19.0133` | `1.5524%` | `[50.2158, 50.1388, 54.9873]` | `0.26s` | `0.565s` | `0` (PASS) |
| 6 | `0.60 0.21 0.08` | `[20.4115, 20.4685, 17.952]` | `19.6107` | `8.4580%` | `[64.4327, 67.7448, 49.8517]` | `0.29s` | `0.673s` | `0` (PASS) |
| 7 | `0.60 0.21 0.08` | `[15.57, 15.418, 15.714]` | `15.5673` | `0.9593%` | `[49.2994, 38.4385, 39.1378]` | `0.31s` | `0.614s` | `0` (PASS) |
| 8 | `0.60 0.21 0.08` | `[17.394, 17.895, 15.9935]` | `17.0942` | `6.4388%` | `[45.9516, 41.6797, 36.8794]` | `0.24s` | `0.554s` | `0` (PASS) |
| 9 | `0.60 0.21 0.08` | `[16.8945, 18.4815, 19.5485]` | `18.3082` | `7.7215%` | `[67.1224, 69.7331, 50.2426]` | `0.25s` | `0.594s` | `0` (PASS) |
| 10 | `0.64 0.23 0.08` | `[16.294, 18.3985, 16.6185]` | `17.1037` | `7.5705%` | `[51.8704, 61.0467, 36.2651]` | `0.25s` | `0.558s` | `0` (PASS) |

**Native Summary:** **10/10 passed** (`max_drift` range `0.96%`–`10.40%`, `mean p50` range `15.57`–`19.61 us`).

### Causal Determination
1. `test_f01_benchmark_reproducibility` does not execute C fastpath code (`Engine.step()` has zero `fastpath`/`MDRAP_DISABLE_FASTPATH` dependencies), and standalone 10x fallback latency (`15.00–18.73 us`) matches standalone 10x native latency (`15.57–19.61 us`).
2. The single Phase 6 failure (`[19.3705, 18.3575, 33.0775]`, `40.15%` drift) during a 6-minute full suite run on WSL2 was caused by **transient virtualized WSL2 CPU scheduling variation**, not fallback-specific logic or code regression.
3. **Classification:** `ENVIRONMENTAL LIMITATION`.

---

## 4. Full Ubuntu Fallback Suite Rerun (Staged `.git` Present)

- **Command Executed:**
  ```bash
  MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 --tb=short -m "not slow and not network and not native" --junitxml=/tmp/p6b_fallback.xml
  ```
- **Pre-run Backend Assertion:** `FALLBACK_CHECK: True True False False` (`_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() == False`, `is_available() == False`).
- **Overall Result:** **`1 failed, 1505 passed, 55 skipped, 46 deselected, 2 warnings in 335.13s (0:05:35)`** (`FULL_FALLBACK_RC=1`; `JUNIT_TOTAL: 1561`).
- **Residual Phase 6 Items Inside This Full-Suite Run:**
  - `tests/test_phase8_enterprise_extensions.py::TestDualDistributionPackagingIsolation::test_git_check_ignore_packages_and_dist`: **PASSED** (`0.003s` in `/tmp/p6b_fallback.xml`) against actual repository `.git` metadata. Classification: **VERIFIED CLOSED**.
  - `tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility`: **PASSED** (`0.331s` in `/tmp/p6b_fallback.xml`).
- **New Residual Failure Encountered (Stop Condition Triggered):**
  - `tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking`: **FAILED**
    ```text
    tests/test_phase19_operability.py:49: in test_ops_02_prometheus_audit_verification_non_blocking
        assert elapsed < 0.05, f"render() blocked for {elapsed:.4f}s"
    E   AssertionError: render() blocked for 0.0839s
    ```
  - This test asserts that calling `PrometheusExporter(audit_check_interval_s=1.0).render(state)` while spawning a background thread running a mocked `0.1s` audit check returns in `< 0.05s`; during the 5.5-minute WSL2 fallback suite run it completed in `0.0839s`.
  - Per Phase 6B read-only governance and Section 6 stop conditions, no code/test edits or ad-hoc retries were made; the Ubuntu full fallback suite is classified **STILL FAILED**.
