# MDRAP Observer — Phase 5B Cross-Platform Matrix

**Audit Date:** 2026-11-25  
**Repository Baseline:** Branch `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (`maintenance/architecture-pruning-v608-clean` untouched @ `38ec051e0958c2199268a03afb54f6f24b89cd58`)  
**Phase 5B Governance:** Read-only triage and evidence closeout (zero source/test/config edits).

---

## 1. Required Platform & Mode Classification Matrix

| Scope / Platform / Mode | OS / Kernel / Arch / Toolchain | Exact Result | Verdict | Scope & Caveats |
| :--- | :--- | :--- | :---: | :--- |
| **Ubuntu WSL2 Native Observer** | Ubuntu 22.04.5 LTS, WSL2 Linux `6.18.58.1`, `x86_64`, Python `3.10.12`, GCC `11.4.0`, pytest `9.2.0` | `103 passed` (`0` failed, `0` skipped, `0` warnings, `36.93s`, `EXIT=0`) | **VERIFIED** | Verified `_fastpath_native.so` + `_fastpath_c` loaded (`HAS_FASTPATH=True`, `has_native_shm=True`), plus 3x concurrency + POSIX `/dev/shm` `0600` + `chmod 0400` + slow `fsync` + epoch + 61-source parity. WSL2 only (bare-metal Ubuntu unverified). |
| **Ubuntu WSL2 Genuine Fallback Observer** | Same Ubuntu WSL2 env + `/var/tmp` `sitecustomize` blocking `_fastpath_c` (`MDRAP_DISABLE_FASTPATH=1`) | `103 passed` (`0` failed, `0` skipped, `0` warnings, `38.15s`, `EXIT=0`) | **VERIFIED** *(under fallback hook)* | Proven `_NATIVE_LIB=None`, `_C_EXT=None`, `HAS_FASTPATH=False`, `has_native_shm=False`. Note: unmodified `src/mdrap/fastpath.py:30-34` leaves `_C_EXT` loaded under `MDRAP_DISABLE_FASTPATH=1` alone. |
| **Ubuntu WSL2 Native Core SHM** (`tests/test_shm*.py`, 6 files) | Ubuntu 22.04.5 LTS WSL2 `x86_64`, Python `3.10.12`, GCC `11.4.0` | `40 passed` (`0` failed, `0` skipped, `0` warnings, `1.41s`, `EXIT=0`) | **VERIFIED** | Real Linux `/dev/shm` tmpfs (`0o600`), seqlock, restart epochs, overruns, crash/watermark suites pass cleanly. |
| **Ubuntu WSL2 Genuine Fallback Core SHM** (`tests/test_shm*.py`, 6 files) | Same Ubuntu WSL2 env + `_fastpath_c` block hook (`MDRAP_DISABLE_FASTPATH=1`) | `39 passed, 1 skipped` (`0` failed, `0` warnings, `1.15s`, `EXIT=0`) | **VERIFIED** | `test_native_fastpath_read_consistency` skips cleanly via `if not fastpath.has_native_shm(): pytest.skip(...)`; all 39 pure-Python SHM tests pass. |
| **Ubuntu WSL2 Native Extended Suite** (9 files) | `6 test_shm*.py` + `test_fastpath.py` + `test_fastpath_differential.py` + `test_phase9_native_memory_safety.py` | `61 passed` (`0` failed, `0` skipped, `0` warnings, `2.00s`, `EXIT=0`) | **VERIFIED** | Full native C SBE, FastQualityEngine, differential parity, and memory safety verified on Linux ELF `.so`. |
| **Ubuntu WSL2 Genuine Fallback Extended Suite** (same 9 files) | Same 9 files with genuine pure-Python fallback (`_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm=False`) | `53 passed, 4 skipped, 4 errors` (`2.12s`, `EXIT=1`) | **PARTIALLY VERIFIED** | All `53` fallback-compatible tests pass and `4` native-guarded tests skip (`EXIT=0` for fallback-compatible scope); the `4` errors are exclusively the `tests/test_fastpath_differential.py` fixture asserting native `fastpath_is_available()`, which is incompatible by design with fallback mode. |
| **Ubuntu WSL2 Full Core Suite** (`tests/`) | Ubuntu 22.04.5 LTS WSL2 `x86_64`, Python `3.10.12`, OpenJDK `17.0.21.1` | `1519 passed, 4 failed, 54 skipped, 29 deselected, 2 warnings` (`339.25s`, `EXIT=1`) | **PARTIALLY VERIFIED** | `0` Observer/SHM/engine failures; `4` non-Observer failures triaged (`Python 3.10.12 < 3.11` preflight, stale JDK 20 `.class` reuse on OpenJDK 17, `filelock 4.1.0` `Python >=3.10` CVEs + Gate 8 `check.py` exit-1 reporting, and missing `wheel` under `--no-isolation`). |
| **macOS Native** | Unavailable on host | — | **NOT TESTED** | No local macOS hardware/VM available. |
| **macOS Fallback** | Unavailable on host | — | **NOT TESTED** | No local macOS hardware/VM available. |

---

## 2. Explicit Scope Statement

**Ubuntu 22.04 WSL2 verified only for the specific passing suites and backend modes. Bare-metal Ubuntu and macOS remain unverified unless independently tested.**
