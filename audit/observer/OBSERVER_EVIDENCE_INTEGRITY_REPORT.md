# MDRAP Observer — Evidence Integrity & Historical Comparison Report

**Date:** 2026-11-24  
**Verified Platform:** `Windows-11-10.0.26200-SP0 AMD64`, Python `3.13.1`  
**Audit Method:** Direct cryptographic hashing (`SHA-256`), independent JSONL parsing, monotonic-clocked re-execution, and cross-validation against source code.

---

## 1. Independent Verification of Historical Sample Exports (`audit/observer/sample_exports/`)

All 10 historical JSONL files stored under `audit/observer/sample_exports/` were independently hashed and parsed line-by-line:

| File | Size (Bytes) | Valid JSON Lines | Invalid Lines | Full SHA-256 |
| :--- | ---: | ---: | ---: | :--- |
| `events_1795199207.jsonl` | 6,115,190 | 14,775 | 0 | `fc965997e2132dc07757918c7944312188e3a0777fd340e30caa3ca6a8f23b83` |
| `events_1795199259.jsonl` | 3,071,008 | 7,425 | 0 | `68f491683cf8d93a8bdaecdbb7523b6b5353b1ceaef1e03f0d4a92b57cd195b0` |
| `events_1795201934.jsonl` | 11,896,456 | 28,700 | 0 | `a03e24260bc2b2d3eacfa3a5fb8b63279717ed212e7cc0c2e45785dfc0b7226f` |
| `events_1795206126.jsonl` | 11,835,580 | 28,550 | 0 | `ed36be169c6f4286616b606fd8661f6e9347b2fe63f33480ceeb77e61fa59957` |
| `events_1795206206.jsonl` | 48,062,811 | 115,850 | 0 | `edcf2804cd47c0cb979542983bfd369bcfe5a0bc1fee5cc447f6d7259e8a7773` |
| `health_1795199207.jsonl` | 330,579 | 591 | 0 | `d6ef5fa325294cef0c4101093310b24fc70122643dc55349573e76aebbe57526` |
| `health_1795199259.jsonl` | 165,879 | 297 | 0 | `7ff1a92244bc71db55f498ec7f96f10a0f9a148594d6338867ade5ce7fd1c7cf` |
| `health_1795201934.jsonl` | 487,859 | 574 | 0 | `9bda73090c9a5d70e97d404506fdc3eda4c3c7b84f0f29f3ca019acb83b9349e` |
| `health_1795206126.jsonl` | 532,656 | 571 | 0 | `9fe8b652969aaa4bcd4b6828cee650315a1f5eee99b8703e6d692788e3b13fc7` |
| `health_1795206206.jsonl` | 2,170,068 | 2,317 | 0 | `761c333bbb115a73b2638e3cdc6eee6328afffaf700703dd9d0f89414ea53236` |

- **Historical Health File Finding:** Inspecting `health_1795199207.jsonl`, `health_1795199259.jsonl`, and `health_1795201934.jsonl` confirms they captured the pre-remediation phantom gap bug (`"gaps": 15, 33, 66...` per venue), whereas `health_1795206126.jsonl` and `health_1795206206.jsonl` confirm the later `"stream"` + `"venues"` schema after the sequence-domain fix.

---

## 2. Historical Baseline vs. Newly Measured Verification Comparison

| Metric / Claim | Historical (`ACCEPTANCE_REPORT.md` 2026-11-21) | Fresh Measurement (2026-11-24, Windows 11) | Comparison / Integrity Note |
| :--- | :--- | :--- | :--- |
| **31.21s vs 20.54s / 45.51s TCP Delivery** | 28,550 / 28,550 (`100.0%`), `0` gaps | 17,250 / 17,250 (`100.0%`) & 40,200 / 40,200 (`100.0%`), `0` gaps | **Matched & Reproduced** (`100.0%` lossless on loopback TCP under <=883 EPS) |
| **Historical Latency Clock** | `p50=919.6–1107.9 µs`, `p99=3764.6–4514.2 µs` (measured via non-monotonic `time.time()`) | `E2E p50=1415.7–1620.2 µs`, `p99=3722.2–4748.5 µs` (`perf_counter_ns()`); `Proc p50=40.7–45.5 µs` | **Incomparable clocks + separated stages**; new measurement uses true monotonic `perf_counter_ns()` and isolates `process_event()` |
| **Bounded Memory Claim** | Historical 121s run peaked at `103.52 MiB` and dropped to `54.31 MiB` (claimed "Bounded Memory") | 45.5s run with bounded reservoirs stayed at `69.18 MiB` peak (`50.69 MiB` teardown); **$O(C)$ scaling test grew `5,000` channel dicts (`+0.59 MiB`)** | **Historical Claim Partially Refuted:** Historical 103.5 MiB spike was exacerbated by `run_soak.py`'s unbounded `latencies_us` list; Observer's own `VenueHealth.channels` is $O(C)$, **not universally $O(1)$** |
| **Exporter I/O Error Resilience Test** | Marked `PASSED` (`test_exporter_io_error_resilience`) | Existing test creates a valid temp folder and never hits `OSError`; manual fault injection triggered `write_errors=1` cleanly | **Test Gap Identified:** Existing test was ineffective; behavior **VERIFIED** only via our targeted fault injection |
| **SHM Production/Restart Readiness** | Listed `test_observer_shm.py` (3/3 passed) under "VERIFIED & CERTIFIED" | Clean steady-state SHM passes (`0` gaps, `10.4k` EPS); **writer close triggers ~96% CPU spin, writer restart skips initial ticks `1..9`, and `"DATABENTO"` silently dropped via 8-byte truncation** | **Regression / Unverified Historical Gap Discovered** |
| **Cross-Platform Status** | Implicitly certified solely from `win32` Python 3.13.1 | Explicitly scoped to `Windows 11 / Python 3.13.1`; **macOS & Ubuntu NOT VERIFIED** | **Platform Claims Scoped Strictly** |

---

## 3. Master Classification Matrix

| Requirement Area | Final Verdict | Basis / Evidence |
| :--- | :--- | :--- |
| Public API Exclusivity (`StreamClient`, `SHMReader`) & Read-Only Invariant | **VERIFIED** | AST inspection + runtime tests (`verify_observer_functional.py`) |
| Consolidated NBBO & USD/USDT Currency Separation | **VERIFIED** | Existing suite + `verify_observer_functional.py` |
| Symbol Normalization (`normalize_asset`) | **PARTIALLY VERIFIED** | Spot rules pass; `"WBTC-USD"` / `"BTCUSDT-PERP"` collide via substring check |
| Market-Data State Quote Integrity | **PARTIALLY VERIFIED** | Normal updates pass; **DEFECT:** stale-epoch & out-of-order packets overwrite quotes; `Inf` accepted |
| Microprice Formula & Zero-Size Fallback | **PARTIALLY VERIFIED** | Asymmetric & zero-size pass; **DEFECT:** negative size unvalidated |
| Lee-Ready Trade Classification | **PARTIALLY VERIFIED** | Quote/tick/zero-tick rules pass; lacks explicit heuristic caveat in `state.py` / `README.md` |
| Multi-Domain Sequence Continuity Accounting | **VERIFIED** | 24/24 sequence & remediation tests pass; live soak `0` gaps on TCP |
| TCP Transport (Connect, Sub, Backpressure, Disconnect, Reconnect, Shutdown) | **VERIFIED** (Windows 11) | `test_observer_*` + `verify_observer_transport_recovery.py` + 45.5s soak |
| SHM Transport (Attachment, SPMC, Overrun, Restart, Dead-Writer) | **PARTIALLY VERIFIED** (Windows 11) / **NOT VERIFIED** (macOS, Linux) | Steady-state & overrun pass; **FAILS** dead-writer CPU spin (~96%), restart tick loss, & `"DATABENTO"` 8-byte truncation |
| JSONL Exporter & Bounded Queue Drop Accounting | **VERIFIED** (No Crash Durability) | 40,200/40,200 valid lines on soak; queue drops & OSError verified; abrupt kill shows no fsync/WAL |
| Health Reporting (`cli.py` vs `ObserverExporter`) | **PARTIALLY VERIFIED** | `cli.py` records non-empty health snapshots, **but never calls `state.check_all_stale()`** and omits stream gaps |
| Performance & Memory Bounds | **VERIFIED** ($O(C)$ channels) | Monotonic `perf_counter_ns()` metrics across 5s, 20s, 45s TCP & 10k SHM soaks |

---

## 4. Exact Verification Commands Executed

1. `pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` (`43 passed, 1 warning in 11.99s`)
2. `python verify_observer_functional.py` (Exit `0` — AST API check, normalization, state stale-epoch/OOO/NaN/Inf/microprice/Lee-Ready, exporter JSONL + write error + empty health check)
3. `python verify_observer_transport_recovery.py` (TCP lifecycle/backpressure/restart, SHM writer close/restart/overrun, CLI `--duration 2.0`)
4. `python verify_observer_recovery_focused.py` (TCP mid-stream disconnect/reconnect, CLI abrupt kill, Rich `Console(record=True)` UI verification)
5. `python run_observer_benchmarks.py` (5s TCP soak, 20s TCP soak, 10k SHM soak, 5,000-channel $O(C)$ memory scaling)
6. `python run_longer_soak_and_history_check.py` (45.51s TCP soak, 10k clean-venue SHM soak, 10 historical JSONL SHA-256 audits)
