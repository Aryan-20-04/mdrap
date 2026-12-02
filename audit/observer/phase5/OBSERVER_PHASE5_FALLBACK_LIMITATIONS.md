# MDRAP Observer — Phase 5B Fallback Contract & Concurrency Contention Analysis

**Audit Date:** 2026-11-25  
**Scope:** Genuine pure-Python fallback behavior, 9-file extended fallback triage (`53 passed, 4 skipped, 4 errors`), and Linux `RLock` contention behavior.

---

## 1. Extended Fallback Suite Investigation (`tests/test_fastpath_differential.py` 4 Errors)

When running the 9-file Extended SHM/Fastpath/Memory suite on Ubuntu 22.04.5 LTS x86_64 with genuine pure-Python fallback (`MDRAP_DISABLE_FASTPATH=1` + `sitecustomize` blocking `mdrap._fastpath_c`, verified `_NATIVE_LIB=None`, `_C_EXT=None`, `HAS_FASTPATH=False`, `has_native_shm()=False`), pytest returned **`53 passed, 4 skipped, 4 errors`** (`EXIT=1`).

### 1.1 Inspection of All Four Errors
Every one of the four errors originates from the shared fixture `engines()` at `tests/test_fastpath_differential.py:22-28`:
```python
@pytest.fixture
def engines():
    assert fastpath_is_available(), "Native C fastpath extension must be compiled and available"
    py_eng = QualityEngine()
    c_eng = FastQualityEngine()
    return py_eng, c_eng
```
1. `tests/test_fastpath_differential.py::test_differential_standard_stream_bit_exact` (`ERROR at setup`): `assert fastpath_is_available()` -> `AssertionError`
2. `tests/test_fastpath_differential.py::test_differential_halt_and_status_events` (`ERROR at setup`): `assert fastpath_is_available()` -> `AssertionError`
3. `tests/test_fastpath_differential.py::test_differential_boundary_values` (`ERROR at setup`): `assert fastpath_is_available()` -> `AssertionError`
4. `tests/test_fastpath_differential.py::test_differential_sequence_gaps_and_clock_skew` (`ERROR at setup`): `assert fastpath_is_available()` -> `AssertionError`

### 1.2 Classification & Fallback Scope Split
- **Do these errors indicate a pure-Python fallback defect?** **No.** Their sole purpose is bit-exact differential comparison between compiled C `FastQualityEngine` and pure-Python `QualityEngine`. By design they forbid running without compiled C (`assert fastpath_is_available()`) so CI cannot silently skip C-vs-Python differential proof when native compilation fails.
- **Why did Windows Phase 4 pass `58 passed, 3 skipped` under `MDRAP_DISABLE_FASTPATH=1`?** Because unmodified `src/mdrap/fastpath.py:30-34` imports `_fastpath_c as _C_EXT` without checking `MDRAP_DISABLE_FASTPATH`, so `fastpath_is_available()` returned `True` (`_C_EXT` active) on Windows! Blocking `_C_EXT` genuinely on Ubuntu exposed that latent `fastpath.py` behavior and caused these 4 C-only differential tests to error cleanly at setup.
- **Fallback-Compatible vs. Native-Only Test Partition (Extended 9-File Selection):**
  - **Fallback-Compatible Scope (`53 passed, 4 skipped`, `EXIT=0` if native-only tests excluded):**
    - `tests/test_shm.py` (9), `tests/test_shm_decoupled.py` (8 pass + 1 skip `test_native_fastpath_read_consistency`), `tests/test_shm_drainer.py` (2), `tests/test_shm_fuzz.py` (12), `tests/test_shm_publisher_crash.py` (4), `tests/test_shm_watermark.py` (5), `tests/test_fastpath.py` (12 pass + 1 skip `test_fastpath_evaluate_batch_scratch_reuse`), `tests/test_phase9_native_memory_safety.py` (2 pass + 2 skips `test_native_c_library_loaded`, `test_sbe_bounds_checking_truncated_and_corrupt`).
  - **Native-Only Mandatory Differential Scope (`4` tests):**
    - All 4 tests in `tests/test_fastpath_differential.py`.
- **Verdict for 9-File Extended Fallback Suite:** Remains **`PARTIALLY VERIFIED`** as a 9-file aggregate (all `53` fallback-compatible tests pass and `4` native-guarded tests skip cleanly; the `4` setup errors are strictly native-only differential assertions incompatible with pure-Python fallback).

---

## 2. Linux Concurrency Contention & `RLock` Fairness Investigation

### 2.1 Observed Behavior Under Test
1. **Zero-sleep tight reader spin probe (`task-105281`):**
   - When 3 reader threads executed `while not stop.is_set(): snapshot_health() / snapshot_dashboard_data() / nbbo` with `0` sleep, POSIX `RLock` (`futex`) + Python 3.10 GIL allowed readers to acquire `_lock` `~197,252`–`255,053` times over `60s`, holding writer progress down to `5,974`–`17,524 / 20,000` events within `30s` join.
2. **Bounded per-second writer progression check (`task-105360`, 3 zero-sleep readers + 1 writer over 5s):**
   - Observed per-second writer counts: **`[(1, 471), (2, 559), (3, 683), (4, 830), (5, 903)]`**.
   - **Proves zero deadlock:** writer progresses monotonically every second even under pathological 100% spin-reader saturation.
3. **Existing pytest regression (`test_concurrent_ingestion_health_snapshots_throughput_and_channels`, run 3x on Ubuntu):**
   - `reader_worker()` has no `sleep()` inside `while not stop_flag.is_set()`, so under Linux `RLock` scheduling Run 1 took `13.50s` and Run 2 took `14.12s` (close to the test's `15.0s` writer join timeout), while Run 3 took `8.16s` — all `3/3` passed.
4. **Paced 2,000 Hz readers (`task-105291`, 3 iterations x 20,000 events across 6 threads):**
   - Completed all `20,000` events cleanly in **`6.069s`, `6.592s`, `6.052s`** with `0` deadlocks, `0` errors, and `accepted_stream == venue_sum == 20,000`.

### 2.2 Operational Assessment
- **Does `ObserverState._lock` (`threading.RLock`) promise FIFO fairness?** **No.** Python's `threading.RLock` delegates to OS futex/mutex primitives without reader-writer fairness guarantees; continuous zero-yield lock reacquisition by a tight reader loop can delay writers cleanly without deadlocking.
- **Can real Observer workflows produce an equivalent pattern?** **No.** `observer/cli.py` and `observer/dashboard.py` refresh at `--refresh` (`0.5s` / `2 Hz`, or UI max `10 Hz` = `0.1s` sleep) and perform `snapshot_health()` / `snapshot_dashboard_data()` once per refresh tick (200x slower than our `2,000 Hz` paced stress test which completed `20,000` events in `~6s`).
- **Classification:** **Operational Contention Limitation under Unbounded Zero-Sleep Spin-Reading** (not a correctness or deadlock bug under supported Observer usage; however, zero-sleep tests like `test_concurrent_ingestion_health_snapshots_throughput_and_channels` carry timing headroom risk near `15s` on busy Linux runners).
