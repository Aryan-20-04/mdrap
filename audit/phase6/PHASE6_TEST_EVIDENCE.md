# MDRAP Phase 6 — Cross-Platform Test Evidence

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**macOS Status:** **NOT TESTED** (no macOS runner/hardware available locally; not claimed)

---

## 1. Environments Verified

### Windows 11 (Control Host)
- **OS / Arch:** Windows 11 `AMD64`
- **Python:** `C:\Python313\python.exe` (`Python 3.13.1`)
- **Backend Identity Check:**
  - Native: `fp._NATIVE_LIB is not None == True`, `fp._C_EXT is not None == True`, `fp.has_native_shm() == True`, `fp.is_available() == True`
  - Genuine Fallback (`MDRAP_DISABLE_FASTPATH=1`): `fp._NATIVE_LIB is None == True`, `fp._C_EXT is None == True`, `fp.has_native_shm() == False`, `fp.is_available() == False`

### Ubuntu `22.04.5 LTS` WSL2 (Linux `x86_64`)
- **Kernel / OS:** `Linux KIIT00001 6.18.58.1-microsoft-standard-WSL2 x86_64`, `Ubuntu 22.04.5 LTS`
- **Python / Compilers:** `Python 3.10.12`, `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`, `openjdk 17.0.21.1` / `javac 17.0.21.1`
- **Sandbox & Fresh Linux Native Build:** Staged in `/var/tmp/mdrap_p6_linux` + `/var/tmp/mdrap_p6_venv`, excluding pre-existing Windows/stale binaries; compiled fresh `_fastpath_native.so` (`69,456` bytes), `mdrap-core` (`25,672` bytes), `_fastpath_c.cpython-310-x86_64-linux-gnu.so` (`91,648` bytes). Removed `/var/tmp/mdrap_p6_*` after runs.
- **Backend Identity Check:**
  - Native: `True True True True`
  - Genuine Fallback (`MDRAP_DISABLE_FASTPATH=1`): `True True False False` (verified directly without external `sitecustomize` hooks)

---

## 2. Recorded Suite Matrix

| Suite / Command Scope | Windows 11 Result | Ubuntu 22.04 WSL2 Result |
| --- | --- | --- |
| `tests/test_gate8_dependency_audit.py` | **8 passed** (`58.16s`) | **8 passed** (`32.82s`) |
| `tests/test_phase5_pilot.py`, `tests/test_phase3_sdk_conformance.py`, `tests/test_wheel_binary_exclusion.py` | **10 passed** | **10 passed** (`6.39s`) |
| Observer suite (Native) (`external_sidecar/mdrap_observer/tests`) | **103 passed** (`31.24s`) | **103 passed** (`42.17s`) |
| Observer suite (Genuine Fallback `MDRAP_DISABLE_FASTPATH=1`) | **103 passed** (`34.12s`) | **103 passed** (`36.43s`) |
| Core SHM Native (`tests/test_shm*.py`) | Included in 9-file native (`61 passed`) & full suite | **40 passed** (`1.50s`) |
| Core SHM Genuine Fallback (`tests/test_shm*.py -m "not native"`) | Included in 9-file fallback (`73 passed`) | **39 passed, 1 deselected** (`1.39s`) |
| Extended 9-file Native (`test_shm*.py`, `test_fastpath.py`, `test_fastpath_differential.py`, `test_phase9_native_memory_safety.py`) | **61 passed** (`4.63s`) | **61 passed** (`1.84s`) |
| Extended 9-file Genuine Fallback (`-m "not slow and not network and not native"`, incl. `test_phase5_event_type_parity.py`) | **73 passed, 8 deselected** (`4.80s`) | **73 passed, 8 deselected** (`2.63s`) |
| Full Core Suite Native (`pytest tests/ -q --timeout=120 --tb=short`) | **1549 passed, 32 skipped, 29 deselected** (`338.29s`) | **1548 passed, 33 skipped, 29 deselected** (`407.61s`) |
| Full Core Suite Genuine Fallback (`MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 -m "not slow and not network and not native"`) | **1507 passed, 54 skipped, 46 deselected** (`339.33s`) | **1504 passed, 55 skipped, 46 deselected, 2 failed** (`359.08s`) — see notes below |

### Notes on the 2 Failures in the Ubuntu Fallback Full-Suite Run
1. `tests/test_phase8_enterprise_extensions.py::TestDualDistributionPackagingIsolation::test_git_check_ignore_packages_and_dist`: Initially failed with `git check-ignore dist/` exit status `128` solely because the first WSL2 `rsync` staging omitted `.git`. Once `.git` was synced into `/var/tmp/mdrap_p6_linux`, re-running this test **passed (`1 passed in 0.10s`)** (and it passed in the Ubuntu native full suite).
2. `tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility`: Failed in the WSL2 genuine-fallback full suite (`p50 run-to-run drift too high: 40.15%`, values `[19.3705, 18.3575, 33.0775]`) under virtualized WSL2 CPU scheduling variance in pure-Python mode; in the Ubuntu native full suite on the same host, it passed.

---

## 3. Git Hygiene Verification

- `git diff --check`: Exited `0` with no conflict markers or whitespace errors across all modified files.
- `git branch -v`: Confirmed `main` @ `04dba77` and `maintenance/architecture-pruning-v608-clean` @ `38ec051` unchanged; no commits, tags, pushes, or branch switches executed.
