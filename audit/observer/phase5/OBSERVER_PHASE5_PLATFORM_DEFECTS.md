# MDRAP Observer — Phase 5 Cross-Platform Differences & Platform Defects

**Audit Date:** 2026-11-25  
**Scope:** Strictly observed differences and defects during Phase 5 Ubuntu Linux `x86_64` verification (no fixes made; `macOS` `NOT TESTED`).

---

## 1. Platform-Specific Behavioral Differences (Ubuntu Linux x86_64 vs. Windows Baseline)

1. **Genuine Pure-Python Fallback Bypass (`src/mdrap/fastpath.py:30-34`):**
   - Setting `MDRAP_DISABLE_FASTPATH=1` disables ctypes `_NATIVE_LIB` (`HAS_FASTPATH=False`), **but leaves C-API extension `_fastpath_c._C_EXT` loaded** (`has_native_shm()` stays `True`).
   - Consequently, pure-Python SHM fallback tests only run genuine Python code if `mdrap._fastpath_c` is blocked (e.g., via our temporary `sitecustomize.py` `MetaPathFinder` hook) or `shm_mod.fastpath = None` is patched. Once truly blocked, `tests/test_fastpath_differential.py` fails setup (`4 errors`) because it expects `_C_EXT` rather than skipping when `MDRAP_DISABLE_FASTPATH=1`.

2. **Linux POSIX Futex `RLock` Reader Starvation vs. Windows Scheduling:**
   - Under `Python 3.10.12` on Linux (`WSL2` kernel `6.18.58.1`), zero-sleep tight reader spin loops (`while not stop.is_set(): snapshot_health()`) re-acquired `ObserverState._lock` `~197k–255k` times per `60s`, starving `writer` threads (`5,974–17,524 / 20,000` events finished within `30s` join).
   - That starvation pushed the existing pytest stress test `test_concurrent_ingestion_health_snapshots_throughput_and_channels` close to its `15.0s` timeout (`13.50s` and `14.12s` on runs 1–2 vs `8.16s` on run 3), whereas realistic paced readers (even at `2,000 Hz`, 200x faster than the dashboard's `10 Hz`) completed `20,000` events in `6.05s–6.59s` with `0` deadlocks/errors.

3. **POSIX `/dev/shm` Lifecycle & Permissions (`Linux` vs. `Windows`):**
   - On Ubuntu Linux, `SHMWriter` creates a tmpfs file in `/dev/shm/` with strict `0o600` permissions (verified `0o600`) and unlinks it immediately on `writer.close()`, whereas Windows uses kernel object handles that persist until the final reader closes.

4. **POSIX File Permissions & `fsync` Behavior:**
   - `os.chmod(..., 0o400)` cleanly triggers `[Errno 13] Permission denied` on Linux ext4, captured into `ObserverExporter.write_errors` and `failed_records` without thread leakage; `os.fsync` works reliably across `>5s` drains (`11.54s`, `51/51`).

5. **Ubuntu 22.04 Toolchain & Prebuilt Artifact Mismatches Found in Full Core Suite (`tests/`):**
   - `tests/test_phase5_pilot.py::test_deployment_preflight_automation` fails on Ubuntu 22.04 LTS system Python (`3.10.12 < 3.11`) despite `pyproject.toml` specifying `requires-python = ">=3.10"`.
   - `tests/test_phase3_sdk_conformance.py::test_java_consumer_sdk_execution` fails on Ubuntu OpenJDK `17.0.21.1` when a workspace already contains prebuilt Windows JDK 20 `sdk/java/build/*.class` files (`UnsupportedClassVersionError: class file version 64.0` vs max `61.0`) because the test skips `javac` recompilation if `sdk/java/build` exists.
   - `tests/test_gate8_dependency_audit.py::test_gate8_real_execution` (`RuntimeError` in `scripts/check.py:378`) and `tests/test_wheel_binary_exclusion.py::test_pure_wheel_contains_no_compiled_binaries` (missing `wheel` package in minimal venv) failed in the isolated Ubuntu test venv.

6. **macOS Considerations:**
   - Darwin `31`-character `shm_open` name limits, `.dylib`/Mach-O `clang` ABI offsets, `st_nlink` behavior, and BSD `fsync` / `F_FULLFSYNC` behavior remain **`NOT TESTED`**.

7. **WSL2 Virtualization Scope Note:**
   - Ubuntu x86_64 runs executed inside local `WSL2` (`6.18.58.1-microsoft-standard-WSL2` on ext4 `/var/tmp`) rather than native bare-metal Linux hardware.
