# MDRAP Observer — Phase 5B Final Cross-Platform Verdict

**Audit Date:** 2026-11-25  
**Audited Revision:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (`maintenance/architecture-pruning-v608-clean` intact @ `38ec051e0958c2199268a03afb54f6f24b89cd58`)  
**Phase Scope:** Read-only triage and evidence closeout (`0` source/test/config edits, `0` commits/pushes/deployments)

---

## 1. Granular Verdict Classifications

| Target Scope | Verdict | Summary Justification |
| :--- | :---: | :--- |
| **Ubuntu WSL2 Native Observer** | **VERIFIED** | `103 passed, 0 failed, 0 skipped` (`36.93s`, `EXIT=0`) with `_fastpath_native.so` + `_fastpath_c` active + 3x concurrency (`0` deadlocks/errors) & POSIX `/dev/shm` `0600`, `chmod 0400`, slow `fsync`, 61-source parity. *(Contentious `RLock` zero-yield reader starvation noted as an operational limitation, non-reproducible under 2–10 Hz Observer refresh.)* |
| **Ubuntu WSL2 Genuine Fallback Observer** | **VERIFIED** *(with `_C_EXT` block hook)* | `103 passed, 0 failed, 0 skipped` (`38.15s`, `EXIT=0`) with verified `_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm()=False`. Unmodified `MDRAP_DISABLE_FASTPATH=1` alone leaves `_C_EXT` loaded (`fastpath.py:30-34`). |
| **Ubuntu WSL2 Native Core SHM** | **VERIFIED** | `40 passed, 0 failed` (`1.41s`, `EXIT=0`) across all 6 `tests/test_shm*.py` files on real Linux `/dev/shm`. |
| **Ubuntu WSL2 Genuine Fallback Core SHM** | **VERIFIED** | `39 passed, 1 skipped` (`1.15s`, `EXIT=0`); `test_native_fastpath_read_consistency` skips cleanly via `has_native_shm() == False`. |
| **Ubuntu WSL2 Native Extended Suite** | **VERIFIED** | `61 passed, 0 failed` (`2.00s`, `EXIT=0`) across the exact 9-file Phase 4 selection. |
| **Ubuntu WSL2 Genuine Fallback Extended Suite** | **PARTIALLY VERIFIED** | `53 passed, 4 skipped, 4 errors` (`2.12s`, `EXIT=1`). All `53` fallback-compatible tests pass and `4` native-guarded tests skip; all `4` errors occur solely at setup in `tests/test_fastpath_differential.py` which asserts native `fastpath_is_available()` by design. |
| **Ubuntu WSL2 Full Core Suite** (`tests/`) | **PARTIALLY VERIFIED** | `1519 passed, 4 failed, 54 skipped, 29 deselected, 2 warnings` (`339.25s`, `EXIT=1`). Zero Observer/SHM/core-engine failures. All 4 failures are completely triaged: (A) Python `3.10.12 < 3.11` deployment preflight mismatch, (B) stale Windows JDK 20 `.class` reuse on OpenJDK 17 (clean source compiles & passes on OpenJDK 17), (C) `filelock 4.1.0` `>=3.10` resolving with 17 CVEs vs `4.2.1+` requiring `>=3.11` + `scripts/check.py` stale-JSON exit-1 bug, and (D) missing `wheel` under `--no-isolation`. |
| **macOS Native** | **NOT TESTED** | Local macOS host unavailable; zero claims made. |
| **macOS Fallback** | **NOT TESTED** | Local macOS host unavailable; zero claims made. |

---

## 2. Mandatory Platform Scope Statement

**Ubuntu 22.04 WSL2 verified only for the specific passing suites and backend modes. Bare-metal Ubuntu and macOS remain unverified unless independently tested.**
