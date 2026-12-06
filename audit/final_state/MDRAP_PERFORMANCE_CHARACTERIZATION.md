# MDRAP — Performance Characterization & Benchmark Boundaries

**Date:** 2026-11-26  
**Governance Basis:** Synthetic & local loopback telemetry only; **no real-exchange feed performance, zero-loss guarantee, or HFT certification is claimed**.

---

## 1. Retained Benchmark Evidence Summary

All measurements below trace directly to retained artifacts and reports under [audit/benchmark/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark), [audit/observer/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer), and [benchmarks/results/honest_benchmarks.json](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/benchmarks/results/honest_benchmarks.json).

| Tier / Category | Workload & Methodology | Environment | Sample Size / Duration | Key Percentiles & Rates | Known Limitations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Unit / Microbenchmarks** (`honest_benchmarks.json`) | In-memory `Engine.step()` (`SystemClock`), pre-allocated `RawEvent` | Windows 11 `AMD64`, Intel 12 CPUs, Py `3.13.1`, commit `3c91964e` | `30` reps x `300` events (`9,000` samples) | `p50 = 13.9 µs`, `p95 = 21.7 µs`, `p99 = 67.7 µs`, `max = 2,363.3 µs` | Synthetic single-process CPU timing; no network/exchange wire I/O |
| **Core Boundary Harness & C Parity** (`CORE_RESULTS.md`) | Deterministic synthetic frames (`seed=42`); Native C `_fastpath_native.dll` vs Pure Python | Windows 11 `AMD64`, Py `3.13.1`, commit `51f99e8e` | `500,000` frames (§8 boundaries); `50,000` C vs Python parity | Quality C: `6.3 µs` (`p50`) / `13.8 µs` (`p95`); Quality Py: `14.6 µs` (`p50`) / `28.1 µs` (`p95`); SBE decode: `3.6 µs` (`230,537.4 EPS`); Pure pipeline `14,901.8 EPS` (`62.8 µs p50`) | Pre-Phase-4 baseline (`51f99e8e`); parity counts matched (`3,037` VALID, `41,849` SUSPICIOUS, `114` INVALID) |
| **SQLite WAL Persistence** (`honest_benchmarks.json`) | `always` vs `grouped_by_time` fsync batch writes | Windows 11 `AMD64`, Py `3.13.1`, commit `3c91964e` | `900` ev (`100`/batch) `always`; `1,800` ev (`200`/batch) `grouped` | `always`: `14,174.2 EPS` (`p50 = 6.848 ms`, `p99 = 9.514 ms`); `grouped`: `19,455.8 EPS` (`p50 = 8.489 ms`, `p99 = 17.814 ms`) | Local SSD cache behavior varies by OS/NVMe; abrupt `SIGKILL` can lose un-flushed grouped batches |
| **TCP vs SHM v3 Multi-Consumer** (`BENCHMARK_REPORT.md` §3.2) | Synthetic `MarketDataDaemon` loopback (`127.0.0.1`) TCP vs SHM v3 | Windows 11 `AMD64`, Py `3.13.1`, commit `51f99e8e` | `50k` events (`1` & `4` consumers; `200k` total deliveries) | SHM 4-consumer: `271,413.7 EPS`, uncontended RTT `p50 = 4.8 µs`, `p99 = 9.9 µs`; TCP 1-consumer: `20,678.1 EPS`, `p50 = 46.5 µs`, `p99 = 168.0 µs` | Loopback only (no WAN/NIC hardware latency); pre-Phase-4 commit; bounded SHM slots (`65,536`) overwrite slow readers |
| **Observer Controlled Soaks (Post-Correction)** (`OBSERVER_PERFORMANCE_AND_MEMORY_REPORT.md`) | Monotonic `perf_counter_ns()`, `ReservoirSampler(50000)` TCP (`5.5s`/`20.5s`/`45.5s`) & SHM (`10k`) | Windows 11 `AMD64`, Py `3.13.1` (Phase 2/4 `main`) | `3,950` / `17,250` / `40,200` TCP ev; `10,000` SHM ev | `45.51s` TCP (`883.4 EPS`): Obs proc `p50 = 40.7 µs`, `p99 = 126.9 µs`; E2E `p50 = 1,415.7 µs`, `p99 = 3,722.2 µs`, RSS `38.28 -> 69.18 -> 50.69 MiB`. Clean `<=8B` SHM: `10,416 EPS`, Obs `p50 = 12.7 µs`, `stream_gaps=0` | Producer capped by in-process `MarketDataDaemon`; E2E SHM batch-paced (`5 ms`/100 ticks); `VenueHealth.channels` `O(C)` growth (`5,000` distinct pairs = `5,000` objects, `+0.59 MiB`) |
| **F-01 Reproducibility Runs (Phase 6D)** | `Engine.step()` `3` batches x `400` events (`<=35%` drift gate) | Ubuntu `22.04.5` WSL2, Py `3.10.12` | `10x` fallback + `10x` native + full suites | Fallback `10/10`: `mean p50 17.96–20.97 µs`, drift `3.47%–18.07%`; Native `10/10`: `mean p50 17.65–21.85 µs`, drift `0.60%–12.91%` | Prior Phase 6 (`40.15%`) and 6C (`36.19%`) WSL2 full-suite runs hit VM scheduler drift spikes (`~33 µs`) |

---

## 2. Methodological & Historical Discrepancies Explicitly Documented

1. **Historical Scorecard Contradiction (`BENCHMARK_REPORT.md` vs `END_TO_END_RESULTS.md`):**
   - `audit/benchmark/BENCHMARK_REPORT.md` Section 1 claimed *"2-hour soak (6,984,800 events) and 30-minute soak (1,768,720 events) passed"* and *"CERTIFIED (SIDE-CAR ONLY)"*, whereas Section 5 of that same document and `audit/benchmark/END_TO_END_RESULTS.md` Section 4 both explicitly record **30-minute and 2-hour soak tests as `NOT RUN`** (only a `301.096s` / `293,120`-event run executed). **Verdict:** 30-minute and 2-hour soaks are **NOT VERIFIED / NOT RUN** in retained local evidence.
2. **Historical `run_soak.py` Measurement Flaw (`OBSERVER_PERFORMANCE_AND_MEMORY_REPORT.md`):**
   - Earlier `run_soak.py` runs used `time.time()` and accumulated all latencies in an unbounded Python `list`, conflating benchmark harness RSS (`~103.5 MB`) with Observer memory. Post-Phase-2 harnesses fixed this via `perf_counter_ns()` and `ReservoirSampler(50000)`.
3. **Measured Transport Events vs Verified External Feed Continuity (`ACCEPTANCE_REPORT.md`):**
   - Measuring `100%` delivery over local loopback (`StreamHealth` monotonic daemon sequence `seq`) proves transport continuity between `MarketDataDaemon` and `ObserverClient`, **not** upstream live-exchange packet continuity. Interleaved daemon global `seq` previously caused `114,777` phantom venue-gap counts until `StreamHealth` (transport `seq`), `VenueHealth` (`feed_seq` / `epoch_id`), and `SymbolHealth` (`sym_seq`) domains were decoupled.
4. **Synthetic Benchmark Limits:**
   - Pre-Phase-4 F-01 benchmarks using `gc.disable()` caused artificial `mmap` page-fault drift up to `78.62%` on macOS CI (`MACOS_BENCHMARK_REPRODUCIBILITY_REPORT.md`). Fixed via `gc.collect()` between runs and 3x400 batch medians, yet hypervisor scheduling preemption on WSL2 or shared runners still introduces occasional variance.
