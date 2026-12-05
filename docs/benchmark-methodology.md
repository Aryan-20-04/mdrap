# MDRAP Benchmark Methodology & Performance Audit

This document defines the official benchmark methodology, measurement tiers, and reproducible performance numbers for the **Market Data Reliability & Acceleration Platform (MDRAP)** as of **v2.2.0**.

All performance claims in the documentation trace directly to committed JSON benchmark reports generated with fixed random seeds (`seed=42`).

---

## 1. Measured Performance Summary

The table below reconciles all latency and throughput metrics reported across the repository. Every row maps to an exact committed benchmark report, execution command, and architectural tier:

| Tier | Component / Pipeline Stage | Throughput (eps) | Latency p50 | Latency p95 | Latency p99 | Source Report / Command |
|---|---|---|---|---|---|---|
| **Tier 1A** | Native C Kernel (Batch L1) | **41,000,410 eps** | **24.4 ns** (0.024 µs) | 24.4 ns | 24.4 ns | `benchmarks/stage_breakdown.json` (`stage_breakdown.py`) |
| **Tier 1B** | Native C Kernel (Single Call) | **18,669,082 eps** | **50.0 ns** (0.050 µs) | 55.0 ns | 72.0 ns | `benchmarks/micro_ffi.py --iterations 100000` |
| **Tier 1C** | ctypes FFI Overhead (Scalar) | — | **~1.7 µs** | ~2.5 µs | ~3.8 µs | `benchmarks/micro_ffi.py` |
| **Tier 1D** | ctypes FFI Overhead (Batch) | — | **~0.35 µs/event** | ~0.50 µs | ~0.80 µs | `benchmarks/micro_ffi.py` (5.2x faster than scalar FFI) |
| **Tier 1E** | Standalone Native Core (`mdrap-core`) | **22,573,023–25,982,149 eps** | **38.5–44.3 ns** (0.04 µs) | 44.3 ns | 44.3 ns | `benchmarks/mdrap_core_bench.json` (`bench_mdrap_core.py`) |
| **Tier 2A** | SBE Binary Frame Decoder | **1,311,847 eps** | **600 ns** (0.60 µs) | 900 ns | 1,100 ns | `benchmarks/stage_breakdown.json` (vs Python JSON 2,800 ns) |
| **Tier 2B** | Contiguous Event Allocation | **1,096,753 eps** | **700 ns** (0.70 µs) | 1,200 ns | 1,500 ns | `benchmarks/stage_breakdown.json` (vs Dataclass 2,100 ns) |
| **Tier 2C** | V4 In-Memory Hot Path (Batch C) | **34,241 eps** | **15.30 µs** (0.015 ms) | 28.40 µs | 45.10 µs | `benchmarks/baseline_*.json` (`cli.py compare -e 100000`) |
| **Tier 2D** | V1 In-Memory Baseline (Pure Py) | **28,562 eps** | **21.00 µs** (0.021 ms) | 38.20 µs | 58.90 µs | `benchmarks/baseline_v1_*.json` (`cli.py compare -e 100000`) |
| **Tier 3A** | SHM Broadcast Ring Publish | **208,479 eps** | **4.10 µs** (0.004 ms) | 5.30 µs | 8.10 µs | `benchmarks/stage_breakdown.json` |
| **Tier 3B** | SQLite WAL Batched Flush (Sync) | **595,073 eps** | **1.32 µs** (in-memory) | 4.15 µs | 8.88 µs | `benchmarks/stage_breakdown.json` |
| **Tier 4** | End-to-End Durable Ingest-to-Disk | **19,955 eps** | **795.1 µs** (0.80 ms) | 1,787 µs | 2,185 µs | `benchmarks/results/v1.0.0.json` (with SQLite WAL batched commits) |

---

## 2. Methodology & Test Setup

### 2.1 Hardware and Runtime Baseline
- **Operating Systems**: Windows 11 Enterprise x86_64 (verified local baseline); Linux (Ubuntu 22.04 LTS / 24.04 LTS x86_64) and macOS verification pending CI.
- **Python**: 3.11, 3.12, 3.13 (pure stdlib + `rich`, zero ORM, zero heavy frameworks).
- **C Compiler**: GCC 11+ or MSVC with flags `-O3 -fPIC -Wall -Wextra -std=c17` (Linux) / `/O2 /W4 /std:c17` (Windows).
- **Clock Source**: `time.perf_counter_ns()` with platform-native high-resolution timer (QPC on Windows, `CLOCK_MONOTONIC_RAW` on Linux).

### 2.2 Reconciling Claims
- **50.0 ns vs 24.4 ns vs 37.5 ns**:
  - `24.4 ns – 37.5 ns`: Pure C accelerator execution time per event when evaluating contiguous pre-allocated batches inside CPU L1 cache (`fastpath_evaluate_batch`).
  - `50.0 ns`: Pure C accelerator execution time per event when evaluating single events sequentially in C (`fastpath_evaluate`).
- **14.90 µs vs 15.30 µs vs 16.00 µs**:
  - Measures the entire Python pipeline compute loop without disk I/O: gateway normalization + C-fastpath 7-rule quality scoring + cross-feed reconciliation + NBBO book state tracking.
- **783.6 µs**:
  - Full end-to-end durable processing time including batched SQLite disk writes, WAL write locks, and cryptographic audit hash-chain calculation.

---

## 3. How to Reproduce Benchmarks

### 3.1 Stage-by-Stage Breakdown
Measures feed decoding, object allocation, execution scheduling, and persistence isolation:
```bash
python benchmarks/stage_breakdown.py --events 100000 --seed 42 --json benchmarks/stage_breakdown.json
```

### 3.2 Micro-FFI & C-Kernel Latency
Measures raw C kernel latency, ctypes scalar argument overhead, and batch pointer invocation:
```bash
python benchmarks/micro_ffi.py --iterations 100000 --runs 3
```

### 3.3 End-to-End Pipeline Comparison (V1 vs V4)
Compares pure Python synchronous execution against GCC `-O3` ctypes batch acceleration:
```bash
python cli.py compare -e 100000 -s 42
```

### 3.4 Durable Persistence Benchmark
Runs a full 100k event ingestion run with SQLite WAL persistence and reports throughput and latency:
```bash
python cli.py benchmark -e 100000 -s 42
```

### 3.5 Standalone Native Core Benchmark (T1 Hot Path)
Measures out-of-process stream-to-SHM execution (synthetic stream to seqlock SHM ring buffer) with zero Python interpreter frames:
```bash
python benchmarks/bench_mdrap_core.py
```

### 3.6 Phase 6 Comprehensive Multi-Layer Benchmark & Soak Load Test
Measures all three architectural layers (Native Core hot path, Python C-API compute loop, decoupled binary persistence) and compares directly against baseline:
```bash
# Run comprehensive multi-layer benchmark (1M & 10M events on Core 2)
python benchmarks/measure_phase6_optimized.py

# Run 1,000,000-event multi-venue soak load test (zero-drop verification)
python benchmarks/run_soak_test.py --events 1000000
```

---

## 4. Phase 6 Multi-Layer Post-Optimization Scorecard

Empirical measurements from `benchmarks/results/optimized_phase6.json` pinned to CPU Core 2 with seed 42:

| Layer / Measurement Tier | Baseline (Phase 0) | Optimized (Phase 6) | Speedup / Improvement Delta | Verification |
| :--- | :--- | :--- | :--- | :--- |
| **Layer 1: Native Hotpath EPS (1M)** | 19,513,680 eps | **21,296,184 eps** | **+1.09x (+9.1%)** | `mdrap-core.exe` (AVX2 + RDTSC) |
| **Layer 1: Per-Tick Latency (1M)** | 51.20 ns | **47.00 ns** | **+8.2% faster** (Sub-50ns scale) | Invariant RDTSC |
| **Layer 1: Sustained Run EPS (10M)** | *(unscaled)* | **21,096,231 eps** | **Sustained >21M eps** | 10M events in 0.537 s |
| **Layer 1: Latency per Tick (10M)** | *(unscaled)* | **47.40 ns** | **Sub-50ns class** | Zero drift |
| **Layer 2: Python Compute Loop EPS** | 198,912 eps | **415,581 eps** | **+2.09x (+108.9% speedup)** | `_fastpath_c.pyd` C-API |
| **Layer 2: Compute Latency p50** | 4.60 µs | **1.90 µs** | **+58.7% faster** | Zero ctypes boxing |
| **Layer 2: Compute Latency p95** | 4.90 µs | **2.10 µs** | **+57.1% faster** | Fastcall registers |
| **Layer 2: Compute Latency p99** | 6.70 µs | **2.70 µs** | **+59.7% faster** | Tail suppression |
| **Layer 3: Durable Persistence EPS** | 17,702 eps | **332,871 eps** | **+18.80x (+1,780.4% speedup)** | `BinaryJournal` (.dbn) |
| **Layer 3: Persistence Latency p50** | 795.10 µs | **2.50 µs** | **+99.7% latency reduction** | Decoupled SHM drainer |
| **Layer 3: Persistence Latency p95** | *(unscaled)* | **4.50 µs** | **High percentile** | Low queue lag |
| **Layer 3: Persistence Latency p99** | *(unscaled)* | **5.80 µs** | **Tail bound** | Zero SQL contention |
| **Layer 3: Multi-Venue Soak (1M)** | *(unscaled)* | **1,000,000 events** | **0 dropped events / 0 laps** | `run_soak_test.py` |

