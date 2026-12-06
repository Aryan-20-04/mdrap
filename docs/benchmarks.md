# MDRAP Performance & Per-OS Benchmarks

> [!NOTE]
> **Windows-only baseline**: Current committed benchmark data in-repo was measured exclusively on **Windows 11 AMD64** (`seed=42`). **Linux and macOS benchmarks are pending CI**; `benchmarks/run_benchmarks.py` writes platform-tagged outputs to [`benchmarks/results/linux/`](../benchmarks/results/linux/) and [`benchmarks/results/macos/`](../benchmarks/results/macos/) once executed on those operating systems.

All benchmark figures below trace directly to deterministic, seeded (`seed=42`) runs committed in repository JSON artifacts and state both the host OS and exact pipeline boundary next to every figure.

---

## 1. Current Core Benchmark Results (`v6.0.8`, Windows-Only Baseline)

Measured via `python benchmarks/run_benchmarks.py --events 10000 --seed 42` and recorded in [`benchmarks/results/windows/core_benchmarks.json`](../benchmarks/results/windows/core_benchmarks.json):

| Boundary / Component | Host OS | Scope Tag | Throughput (EPS) | p50 Latency | p95 Latency | p99 Latency | p99.9 Latency | Source |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Native C Fastpath (`FastQualityEngine`)** | Windows 11 AMD64 | `quality-engine-only` (in-memory validation; no ingest/WAL/SQLite) | **444,569.0** | 1.90 µs | 2.42 µs | 4.50 µs | 12.41 µs | `benchmarks/results/windows/core_benchmarks.json` |
| **Pure-Python Fallback (`force_pure=True`)** | Windows 11 AMD64 | `quality-engine-only` (pure-Python validation; no ingest/WAL/SQLite) | **107,459.0** | 6.20 µs | 19.90 µs | 28.60 µs | 161.10 µs | `benchmarks/results/windows/core_benchmarks.json` |
| **Pure-Python State Fold (`Engine.step`)** | Windows 11 AMD64 | `engine-fold-only` (in-memory state fold; no WAL/SQLite) | **18,863.9** | 34.90 µs | 59.40 µs | 121.60 µs | 264.10 µs | `benchmarks/results/windows/core_benchmarks.json` |
| **IngestLog WAL Append (`grouped_by_time`)** | Windows 11 AMD64 | `wal-append-only` | **34,668.4** | — | — | — | — | `benchmarks/results/windows/core_benchmarks.json` |
| **IngestLog WAL Crash Recovery** | Windows 11 AMD64 | `wal-recovery-only` | **71,048.3** | — | — | — | — | `benchmarks/results/windows/core_benchmarks.json` |
| **SQLite Projection (`batch_size=500`)** | Windows 11 AMD64 | `sqlite-projection-only` | **55,610.8** | — | — | — | — | `benchmarks/results/windows/core_benchmarks.json` |
| **Full Stateful E2E Engine** | Windows 11 AMD64 | `full E2E: Engine + WAL + SQLite` | **9,051.9** | — | — | — | — | `benchmarks/results/windows/core_benchmarks.json` |

- **Environment**: `Windows-11-10.0.26200-SP0` (`AMD64`, Intel64 Family 6 Model 154 Stepping 4, 12 cores), CPython `3.13.1`, Native C Fastpath active (`fastpath_active=true`), `seed=42`, Git commit `2a196de`.
- **Native vs. Pure-Python Speedup (Windows 11 AMD64)**: **4.14x** across identical 9,996 normalized simulator events (`seed=42`).

---

## 2. Historical v5.3 Reference & Reconciliation

The archived raw run in [`audit/v5.3/raw/benchmarks_raw.json`](../audit/v5.3/raw/benchmarks_raw.json) (recorded on **Windows 11 AMD64**) measured:

- **Native C Fastpath (`boundary_c_native_c_eps`, Windows 11 AMD64)**: **506,037.8 EPS** (p50 `1.5 µs`, p95 `2.9 µs`, p99 `4.2 µs`, p99.9 `34.3 µs`).
- **Pure-Python Fallback (`boundary_c_pure_python_eps`, Windows 11 AMD64)**: **186,789.0 EPS** (p50 `4.4 µs`, p95 `10.6 µs`, p99 `16.6 µs`, p99.9 `97.3 µs`).
- **Observed v5.3 Native Speedup (`c_speedup_factor`, Windows 11 AMD64)**: **2.71x**.
- **Full Stateful E2E (`boundary_h_full_stateful_e2e_eps`, Windows 11 AMD64)**: **33,667.4 EPS** (p50 `25.8 µs`, p95 `45.5 µs`, p99 `94.1 µs`, p99.9 `407.2 µs`).
- **SHM Roundtrip (`boundary_f_shm_roundtrip_eps`, Windows 11 AMD64)**: **254,108.9 EPS**.

**Why historical docs differed from `audit/v5.3/raw/benchmarks_raw.json`:**
1. Earlier prose reported an intermediate run (`510,820.1 EPS` vs `170,079.5 EPS`, `3.00x`) rather than updating figures to match the final committed JSON artifact (`506,037.8 EPS` vs `186,789.0 EPS`, `2.71x`). The JSON values are authoritative.
2. In v6.0.8, trading/execution companion modules (`MatchingEngine` EMS and pre-trade risk gates, formerly Boundaries H & I in v5.3) were removed from core, so v6.0.8+ benchmarks cover single-node ingestion, quality evaluation, WAL durability, SHM fanout, and SQLite projection exclusively.
3. For README high-water microbenchmarks (Windows 11 AMD64): isolated native C kernel throughput (`43,673,843 EPS`) traces to [`benchmarks/stage_breakdown.json`](../benchmarks/stage_breakdown.json), and 10-client fanout (`624,648 EPS`) and `Engine.step()` p50 (`13.9 µs`) trace to [`benchmarks/results/honest_benchmarks.json`](../benchmarks/results/honest_benchmarks.json).

---

## 3. Per-OS Layout & Reproduction

Run the core benchmark suite on any host OS (`linux`, `windows`, or `macos`) to write machine-tagged JSON under `benchmarks/results/<os>/core_benchmarks.json` with `{os, os_platform, arch, cpu, cpu_count, python_version, fastpath_active, seed, git_commit}` metadata:

```bash
python benchmarks/run_benchmarks.py --events 10000 --seed 42
```

- Windows baseline directory: [`benchmarks/results/windows/`](../benchmarks/results/windows/)
- Linux results directory: [`benchmarks/results/linux/`](../benchmarks/results/linux/)
- macOS results directory: [`benchmarks/results/macos/`](../benchmarks/results/macos/)
