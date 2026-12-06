# MDRAP Phase 6C — `OPS-02` Timing Failure Analysis

**Date:** 2026-11-26  
**Phase Type:** Read-Only Timing Investigation  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Subject:** `tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking` (`assert elapsed < 0.05`)

---

## 1. Test Contract & Call Graph Inspection

### Test Contract (`tests/test_phase19_operability.py:24-62`)
- `test_ops_02_prometheus_audit_verification_non_blocking` mocks `store.verify_audit_integrity` (`L29-L33`) to sleep `0.1s` (`100 ms`), attaches it to `state = MagicMock()` (`L35-L40`, explicitly setting only `start_time`, `store`, `pipeline=None`, `reliability=None`, `kafka_sink=None`), instantiates `PrometheusExporter(audit_check_interval_s=1.0)` (`L42`), and asserts that Scrape 1 (`exporter.render(state)`, `L45-L49`) completes in `elapsed < 0.05` (`50 ms`) and Scrape 2 (`L53-L56`) completes in `elapsed_2 < 0.01` (`10 ms`).
- **Intent of the `50 ms` guarantee:** Verify that `/metrics` scraping does **not** synchronously invoke or block waiting on the `100 ms` `store.verify_audit_integrity()` audit scan.

### Complete Call Graph of `PrometheusExporter.render(state)` (`src/mdrap/prometheus.py:145-484`)
1. `PrometheusExporter.__init__` (`L44-L50`) pre-allocates `self._audit_queue = queue.Queue(maxsize=1)` and starts daemon thread `prometheus-audit-worker` (`_audit_worker_loop`, `L52-L85`) **before** `t0 = time.perf_counter()`.
2. Inside `render(state)`:
   - Reads custom counters/gauges and state attributes (`engine`, `pipeline`, `start_time`, `watchdog`, `reliability`, `store`, `kafka_sink`, `alert_engine`, `quality_eng`).
   - Section 3 (`L324-L333`): Reads `now = time.time()`, acquires `self._audit_lock`, checks `_audit_check_in_progress` and staleness interval, sets `self._audit_check_in_progress = True`, calls `self._run_audit_check_async(store)` (`L87-L92` -> `self._audit_queue.put_nowait(store)`), and immediately reads cached `self._last_audit_status`.
   - Formats Prometheus 0.0.4 text lines (`"\n".join(lines) + "\n"`).
3. **Zero Blocking Operations Identified in Production Code:**
   - **0** filesystem / network / OS blocking syscalls inside `render()`.
   - **0** per-scrape OS thread creation (`_audit_worker_thread` is pre-started in `__init__`).
   - **0** calls to `fastpath`, `_NATIVE_LIB`, or `_C_EXT`.
   - `_audit_lock` acquisition/release overhead measured `1–4 microseconds` (`0.000001s`–`0.000004s`) across all instrumented runs on both Linux and Windows.

---

## 2. Fine-Grained Timing & `cProfile` Diagnosis

### Async Verification & Non-Blocking Confirmation
Across all `80` clean Ubuntu probe runs (`20` fallback ordinary, `20` native ordinary, `20` fallback contention, `20` native contention) plus `40` Windows runs (`20` fallback, `20` native):
- `verify_thread == "prometheus-audit-worker"` and `render_before_verify_end == True` on **100%** of runs (`120/120`).
- Caller `render(state)` consistently returned **before** `slow_verify()` (`time.sleep(0.1)`) finished on the background daemon thread.

### Discovery: Synchronous `MagicMock` Overhead Inside Scrape 1 (`cProfile` on Ubuntu `Python 3.10.12`)
Why did Scrape 1 spend **`8.5–21 ms` CPU time uncontended** while Scrape 2 spent only **`0.5 ms`**?
In `test_phase19_operability.py:35-40`, `state = MagicMock()` leaves `engine`, `watchdog`, `alert_engine`, `quality_engine`, `store.conflicts`, and nested attributes unset. Profiling identical `render(st)` calls under `MDRAP_DISABLE_FASTPATH=1`:

| Fixture Variant | Scrape 1 Wall Time | Python Calls (Scrape 1) | Scrape 2 Wall Time | Primary Bottleneck Observed in `cProfile` |
| --- | --- | --- | --- | --- |
| `simple=False` (`test_phase19` `MagicMock()` state) | **`20.590 ms`** (`0.020590s`) | **`34,355`** (`31,844` primitive) | `0.547 ms` (`0.000547s`) | **`43` lazy `MagicMock` instantiations** (`_mock_add_spec`, `86` `_mock_set_magics`, `3,440` `__init__`, `1,032` `asyncio.coroutines.iscoroutinefunction` / `inspect._has_code_flag` checks) |
| `simple=True` (`SimpleNamespace` with concrete `None` attrs) | **`1.380 ms`** (`0.001380s`) | **`971`** (`968` primitive) | `0.100 ms` (`0.000100s`) | Concrete `None` checks; `render()` itself completes in **`~1.4 ms`** |

- On Scrape 1 with `state = MagicMock()`, **~87–93% of uncontended CPU time** (`8–20 ms` vs `1.38 ms`) is spent lazily building `MagicMock` proxy trees (`_mock_children`) inside the measured `t0..t1` window. Scrape 2 reuses those already-created children and finishes in `~0.5 ms`.
- Under 12-worker CPU contention on WSL2 (`nproc=12`, loadavg `0.89–7.29`), **`thread_cpu`** on Scrape 1 rose to **`13.3–63.7 ms`** and **`wall`** rose to **`50.3–75.6 ms`**, failing `assert elapsed < 0.05` **both in Genuine Fallback (`0.059950s` probe) and Native mode (`0.0503s`, `0.0509s`, `0.0549s`, `0.0756s` real pytest failures)**.
- Under long-running WSL2 full fallback suite execution, Scrape 1 reached **`0.0839s` (Phase 6B)** and **`0.1385s` (Phase 6C)** (coinciding in Phase 6C with `test_f01_benchmark_reproducibility` CPU scheduling drift `36.19%`).

---

## 3. Causal Attribution Summary

| Component | Contribution | Evidence |
| --- | --- | --- |
| Actual blocking work in `render()` | **None (`0 ms`)** | `render_before_verify_end=True` (`120/120`), `_run_audit_check_async` uses non-blocking `put_nowait` |
| Lock contention (`_audit_lock`) | **Negligible (`1–4 us`)** | `lock_probe=0.000001s..0.000004s` across all batches |
| Fallback mode (`MDRAP_DISABLE_FASTPATH=1`) | **None (`0 ms` difference)** | `prometheus.py` never calls `fastpath`; native fails more (`3/20`) than fallback (`0/20`) under CPU contention |
| Measurement / fixture overhead | **~`8–20 ms` CPU** | Lazy `MagicMock` synthesis (`34,355` calls vs `971` calls for `SimpleNamespace` `1.38 ms`) leaves tight slack vs `50 ms` limit |
| WSL2 VM CPU contention / scheduling preemption | **`+20–120 ms` tail spikes** | Proven via controlled 12-worker CPU load tests (`native` pytest `0.0756s`, `fallback` probe `0.0600s`) and full-suite co-failure (`0.1385s`) |

**Classification of Timing Failure Mechanism:** **`VERIFIED ENVIRONMENTAL TIMING VARIATION`** (amplified by synchronous lazy `MagicMock` fixture overhead inside the measured window; **not** a non-blocking contract violation and **not** a fallback-specific defect).
