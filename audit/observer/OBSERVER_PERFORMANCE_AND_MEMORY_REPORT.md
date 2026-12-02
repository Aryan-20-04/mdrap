# MDRAP Observer — Performance and Memory Report

**Date:** 2026-11-24  
**Verified Platform:** `Windows-11-10.0.26200-SP0 AMD64` (12 CPUs), Python `3.13.1`  
**Timing Methodology:** Monotonic `time.perf_counter_ns()` across every event; bounded `ReservoirSampler(capacity=50000)` + exact all-event maximum (`all_event_max_us`).  
**Scope Disclaimers:** Local loopback synthetic workloads only. Not HFT-ready, not production-ready, not lossless under overrun, not universally zero-copy, and not universally $O(1)$ memory.

---

## 1. Benchmark Methodology Correction Over Historical Harness

The historical soak script (`external_sidecar/mdrap_observer/run_soak.py`) suffered from two measurement flaws:
1. Used wall-clock `time.time()` instead of monotonic `time.perf_counter_ns()`.
2. Stored all per-event latencies in an unbounded list (`latencies_us: list[float]`), conflating benchmark harness memory growth with Observer memory behavior and causing artificial RSS escalation (~103.52 MB peak in historical 121s run).

Our new verification harnesses (`run_observer_benchmarks.py`, `run_longer_soak_and_history_check.py`) separate:
- **Observer Isolated Processing Latency:** `state.process_event(evt)` only (`perf_counter_ns()`).
- **End-to-End Transport Latency:** Producer `RawEvent.receive_timestamp_ns` (or SHM `write_tick` pre-stamp) to `ObserverClient` callback arrival (`perf_counter_ns()`).

---

## 2. Measured Performance Across Synthetic Soak Workloads

### 2.1 Short TCP Soak (`5.51s`, Target `1,000` EPS)
- **Events Sent / Received:** `3,950 / 3,950` (`100.0%` delivery, `0` missing, `0` stream gaps, `0` duplicates)
- **Effective Throughput:** `716.43` EPS (producer rate capped by synchronous `MarketDataDaemon._process_and_broadcast()` SQLite/engine pipeline in test process)
- **End-to-End TCP Latency (µs):** `p50 = 1,620.2` · `p90 = 2,829.1` · `p95 = 3,409.7` · `p99 = 4,748.5` · `p99.9 = 7,223.2` · `max = 12,464.8`
- **Observer Processing Latency (µs):** `p50 = 45.5` · `p90 = 76.3` · `p95 = 95.4` · `p99 = 144.7` · `p99.9 = 226.0` · `max = 300.0`
- **Memory RSS (MiB):** Baseline `38.60` · Peak `50.98` · Steady State `51.04` · Post-Teardown `48.12`
- **Exporter:** Queue HWM `3` / `10,000` · Dropped `0` · Events written `3,950` (`2,479,811` bytes, `invalid=0`, SHA-256 `ec4656ae3029ea3b...`) · Health written `17`
- **CPU Utilization (combined producer + daemon + observer process):** `105.8%`

### 2.2 Medium TCP Soak (`20.54s`, Target `1,500` EPS)
- **Events Sent / Received:** `17,250 / 17,250` (`100.0%` delivery, `0` missing, `0` stream gaps, `0` duplicates)
- **Effective Throughput:** `839.63` EPS
- **End-to-End TCP Latency (µs):** `p50 = 1,547.8` · `p90 = 2,656.8` · `p95 = 3,222.5` · `p99 = 4,649.9` · `p99.9 = 10,160.4` · `max = 163,012.8`
- **Observer Processing Latency (µs):** `p50 = 43.4` · `p90 = 69.9` · `p95 = 87.8` · `p99 = 149.6` · `p99.9 = 261.2` · `max = 688.0`
- **Memory RSS (MiB):** Baseline `48.12` · Peak `58.60` · Steady State `58.61` · Post-Teardown `50.61`
- **Exporter:** Queue HWM `6` / `10,000` · Dropped `0` · Events written `17,250` (`10,864,400` bytes, `invalid=0`, SHA-256 `73cc62d12ef0edbd...`) · Health written `67`
- **CPU Utilization (combined test process):** `118.1%`

### 2.3 Sustained TCP Soak (`45.51s`, Target `1,000` EPS)
- **Events Sent / Received:** `40,200 / 40,200` (`100.0%` delivery, `0` missing, `0` stream gaps, `0` duplicates)
- **Effective Throughput:** `883.42` EPS
- **End-to-End TCP Latency (µs):** `p50 = 1,415.7` · `p90 = 2,263.6` · `p95 = 2,664.4` · `p99 = 3,722.2` · `p99.9 = 5,596.4` · `max = 142,508.9`
- **Observer Processing Latency (µs):** `p50 = 40.7` · `p90 = 63.3` · `p95 = 77.4` · `p99 = 126.9` · `p99.9 = 216.9` · `max = 827.8`
- **Memory RSS (MiB):** Baseline `38.28` · Peak `69.18` · Steady State `69.18` · Post-Teardown `50.69`
- **Exporter:** Queue HWM `4` / `10,000` · Dropped `0` · Events written `40,200` (`25,338,079` bytes, `invalid=0`, SHA-256 `98f8b58141aba9fd...`) · Health written `162`
- **CPU Utilization (combined test process):** `116.3%`

### 2.4 SHM Soak (`10,000` Events, `slot_count=4096`)
Two controlled runs exposed an important contrast:
1. **All 5 Venues (`shm_10000`):** `0.96s` · `10,000 / 10,000` received (`10,416.0` EPS) · `overrun_laps = 0` · **`stream_gaps = 1,250`** caused by `SHMWriter` 8-byte `source` truncation turning `"DATABENTO"` into `"DATABENT"` (dropped silently in `ObserverState.process_event()`).
   - **E2E SHM Latency (µs):** `p50 = 1,635.7` · `p95 = 2,811.4` · `p99 = 3,366.8` · `p99.9 = 4,141.9` · `max = 4,339.8` (batch-paced delivery with 5 ms sleeps every 100 ticks)
   - **Observer Processing Latency (µs):** `p50 = 12.9` · `p95 = 17.6` · `p99 = 42.7` · `p99.9 = 145.0` · `max = 840.6`
2. **Clean `<= 8`-Char Venues (`BINANCE`, `COINBASE`, `KRAKEN`, `ITCH_SBE`):** `0.95s` · `10,000 / 10,000` received · **`stream_gaps = 0`**.
   - **E2E SHM Latency (µs):** `p50 = 1,668.4` · `p95 = 2,772.9` · `p99 = 3,264.2` · `p99.9 = 3,881.4` · `max = 4,009.4`
   - **Observer Processing Latency (µs):** `p50 = 12.7` · `p95 = 16.4` · `p99 = 41.5` · `p99.9 = 156.6` · `max = 240.7`

---

## 3. Memory-Bound & Scaling Audit (`O(C)` Proof)

Code inspection + empirical scaling verification confirm Observer does **NOT** have universal $O(1)$ memory:

| Data Structure | Location | Bound Type | Empirical Observation / Notes |
| :--- | :--- | :--- | :--- |
| `ObserverExporter._queue` | `exporter.py:23` | Bounded ($O(Q)$) | Fixed `queue.Queue(maxsize=10000)`. Drops excess (`queue.Full`). |
| `ObserverState._event_timestamps` | `state.py:463` | Bounded ($O(1)$) | `deque(maxlen=5000)`. |
| `ObserverState.trades` | `state.py:454` | Bounded ($O(A \cdot T)$) | Fixed 4 `CORE_ASSETS` $\times$ `deque(maxlen=50)` = 200 items max. |
| `ObserverState.quotes` | `state.py:448` | Fixed ($O(A \cdot V)$) | Fixed 4 `CORE_ASSETS` $\times$ 5 `VENUES` = 20 `VenueQuote` objects. |
| `VenueHealth.latencies_us` | `state.py:301` | Bounded ($O(1)$) | `deque(maxlen=1000)` — **never populated** by `ObserverState.process_event()`. |
| **`VenueHealth.channels`** | `state.py:302, 389` | **Unbounded $O(C)$** | Keyed by `f"{gateway_id}:{symbol}"`. **Empirical Test:** Injecting 5,000 distinct `(gateway_id, symbol)` pairs on `BINANCE` (even unsupported `ALT*-USDT` symbols!) stored **5,000 `ChannelSequenceState` objects** (`stored_channel_states = 5000`, RSS `+0.59 MiB`). |
| `Dashboard` buffers | `dashboard.py:125` | Bounded | Slices top 5 trades per asset; temporary `Table` objects GC'd per render. |

**Co-Located Process RSS Note:** During the 45.5s TCP soak (`38.28 -> 69.18 MiB` during run, `50.69 MiB` post-teardown), steady growth inside the single test process reflects both in-process `MarketDataDaemon` replay/persistence buffers and Python allocator arena retention; post-teardown RSS drop does not by itself prove zero leaks across long multi-hour runs.
