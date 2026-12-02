# MDRAP Phase 6C — Reproduction & Full-Suite Evidence Log

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Evidence Artifacts:** Stored under `audit/phase6/phase6c/evidence/` (JUnit XMLs and full pytest logs).

---

## 1. Ubuntu `22.04.5 LTS` WSL2 Contention Contravention Failures (Reproduced `pytest` Failures)

Real `pytest tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking` failures captured in JUnit XMLs under controlled 12-worker CPU contention:

1. `ubuntu_native_contention_run13.xml`: `AssertionError: render() blocked for 0.0509s` (`0.05091725199997654 < 0.05`)
2. `native_cont_r1.xml`: `AssertionError: render() blocked for 0.0756s` (`0.07559104499999947 < 0.05`)
3. `native_cont_r2.xml`: `AssertionError: render() blocked for 0.0549s` (`0.05492346399999981 < 0.05`)
4. `native_cont_r17.xml`: `AssertionError: render() blocked for 0.0503s` (`0.05031921899999503 < 0.05`)

Instrumented probe exceedances (`wall >= 0.05s`) captured alongside pytest:
- `ubuntu_fallback_contention run=18`: `wall=0.059950s`, `proc_cpu=0.040176s`, `thread_cpu=0.040012s`, `render_before_verify_end=True`
- `ubuntu_native_contention (early) run=05`: `wall=0.065936s`, `proc_cpu=0.063988s`, `render_before_verify_end=True`
- `ubuntu_native_contention (early) run=10`: `wall=0.051745s`, `proc_cpu=0.025181s`, `render_before_verify_end=True`
- `ubuntu_native_contention (clean) run=18`: `wall=0.072989s`, `proc_cpu=0.037722s`, `render_before_verify_end=True`
- `ubuntu_native_contention (clean) run=19`: `wall=0.057040s`, `proc_cpu=0.029554s`, `render_before_verify_end=True`

---

## 2. Raw Sample Series (Wall-Clock Seconds)

### Windows 11 (`Python 3.13.1`, Ordinary Host Load)
- **Fallback (`n=20`, `0` fails):** `[0.004953, 0.006045, 0.006404, 0.006345, 0.012395, 0.006364, 0.007525, 0.007519, 0.007955, 0.012295, 0.007656, 0.017830, 0.007746, 0.007211, 0.010655, 0.005982, 0.013166, 0.007266, 0.013638, 0.016961]`
- **Native (`n=20`, `0` fails):** `[0.004980, 0.007168, 0.007030, 0.004487, 0.011227, 0.007271, 0.008306, 0.006712, 0.006534, 0.011899, 0.007324, 0.004184, 0.006876, 0.007010, 0.014576, 0.006841, 0.006808, 0.004094, 0.009158, 0.012629]`

### Ubuntu `22.04.5 LTS` WSL2 (`Python 3.10.12`)
- **Fallback Ordinary (`n=20`, `0` fails, loadavg `1.02`):** range `0.008488s`–`0.018277s`
- **Native Ordinary (`n=20`, `0` fails, loadavg `0.93`):** range `0.008544s`–`0.012644s`
- **Fallback Contention (`n=20`, `vmstat r=12, us=100%`):** range `0.013275s`–`0.059950s` (`probe run 18 = 0.059950s`; pytest `20/20` passed)
- **Native Contention Clean (`n=20`, `vmstat r=13, us=98%`):** range `0.009228s`–`0.072989s` (`probe run 18 = 0.072989s`, `run 19 = 0.057040s`; pytest failed `3/20`: `0.0756s`, `0.0549s`, `0.0503s`)

---

## 3. Additional Full Ubuntu Fallback Suite Run (Section 6)

- **Backend Pre-Run Assertion:**
  `FALLBACK_VERIFIED: True True False False` (`_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() == False`, `is_available() == False`)
- **Exact Command Executed:**
  ```bash
  MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 --tb=short -m "not slow and not network and not native" --junitxml=/var/tmp/mdrap_p6c_ev/ubuntu_full_fallback_p6c.xml
  ```
- **Outcome:** `FULL_FALLBACK_P6C_RC=1`
- **Totals:** **`3 failed, 1503 passed, 55 skipped, 46 deselected, 2 warnings in 434.09s (0:07:14)`** (`JUNIT_TOTAL: 1561`)
- **Warnings (`2`):**
  1. `tests/test_api_auth.py:22`: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
  2. `fastapi/routing.py:372`: `StarletteDeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated.`
- **Failures (`3`):**
  1. `tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking`: **`render() blocked for 0.1385s`** (`assert 0.13854506500001662 < 0.05`; JUnit duration `0.141s`).
  2. `tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility`: **`p50 run-to-run drift too high: 36.19%`** (`values: [20.307, 33.1905, 19.615]`; JUnit duration `0.459s`).
  3. `tests/test_gate8_dependency_audit.py::test_gate8_real_execution`: **`RuntimeError` from transient PyPI disconnect** (`urllib3.exceptions.ProtocolError` / `RemoteDisconnected` inside `pip-audit`).
- **Notable Pass:** `tests/test_phase8_enterprise_extensions.py::TestDualDistributionPackagingIsolation::test_git_check_ignore_packages_and_dist` **PASSED** (`0.004s`).
- **Evidence Files Saved:** [ubuntu_full_fallback_p6c.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/evidence/ubuntu_full_fallback_p6c.log) and [ubuntu_full_fallback_p6c.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/evidence/ubuntu_full_fallback_p6c.xml).
