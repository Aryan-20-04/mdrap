# MDRAP Observer — Phase 3 Independent Audit: Executive Summary

**Audit Date:** 2026-11-25  
**Lead Auditor / Coordinator:** Phase 3 Independent Reconciliation Coordinator  
**Audited Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (uncommitted Phase 2 working tree across 15 Observer/SHM files)  
**Protected Clean Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (verified untouched)  
**Verified Platform:** Windows 11 (`win32`, `Python 3.13.1`, `pytest 9.2.0`, 12 CPUs)  
**Untested Platforms:** macOS and Ubuntu Linux (**`NOT TESTED`** locally)  
**Governance Confirmation:** Zero deployments, zero live market feeds, zero broker/exchange/order-routing connections, zero commits/pushes/tags/branch switches, zero source/test modifications during Phase 3, and all historical evidence (`ACCEPTANCE_REPORT.md` & 10 `sample_exports/*.jsonl`) preserved byte-identical.

---

## 1. Executive Assessment

An independent four-agent adversarial audit reviewed the Phase 2 remediation against actual source lines, ABI layouts, C-vs-Python equivalence, runtime concurrency, failure injection, and non-overlapping test execution.

### Overall Outcome: **PARTIALLY REMEDIATED — NOT RELEASE-READY WITHOUT TARGETED FOLLOW-UP**

1. **Primary Phase 1 Failure Modes Fixed:** The primary failure paths originally flagged in Phase 1 are genuinely remediated for standard operating inputs on Windows 11:
   - SHM dead-writer 96% CPU busy-spin is eliminated (`cpu=0.0000s` in `0.6505s` wall time; `connected=False`).
   - Publisher-restart initial-tick loss across new epochs is fixed for fixed-capacity ring restarts (`earliest_available_seq()`).
   - `"DATABENTO"` truncation via `SHMWriter.write_tick` / `SHMReader.read_slot` is eliminated via collision-free `@MDRP001` registry mapping (`10,000/10,000` events, `0` gaps under both C fastpath and pure-Python fallback).
   - Epoch-scoped stale/out-of-order quote overwriting (with valid `feed_seq` and market prices), non-finite/negative market numerics (`NaN`, `±inf`, `< 0`), `WBTC-USD` / `BTCUSDT-PERP` substring collisions, `cli.py` `check_all_stale()` wiring, and `ObserverExporter` `OSError` test gaps are fixed.
2. **New & Residual Adversarial Defects Confirmed (`FAILED` Items):**
   - **Thread-Safety Violation (`state.py`):** `ObserverState` is documented `"Thread-safe"` (`state.py:610`) but uses **zero locks**. Concurrent `cli.py` main-thread health snapshots (`build_health_snapshot`, `get_throughput_eps`) and `ObserverIngressWorker` `process_event()` deterministically crash with `RuntimeError: dictionary changed size during iteration` (`VenueHealth.channels`) and `RuntimeError: deque mutated during iteration` (`_event_timestamps`).
   - **State Validation & Resurrection Bypasses (`state.py`):** `feed_seq=None` stale-epoch packets bypass epoch checks and mutate quotes; `VenueHealth.update_sequence()` runs *before* `numeric_valid` and unconditionally resets `status="CONNECTED"`, allowing `bid=NaN, epoch_id=99` to poison `current_epoch_id` and rejected packets to resurrect `"STALE"` venues; unscoped (`epoch_id=None`) OOO rewinds and raw-symbol channel keys split/poison shared `(asset, venue)` books.
   - **Core SHM Caller Contract Regression (`src/mdrap/shm.py`):** `SHMWriter.write_tick()` now unconditionally raises `ValueError` on unregistered `> 8`-byte sources (previously truncated). `live.py`'s `"EQUITIES (SIM)"` / `"CRYPTO (SIM)"` are unregistered, causing `MarketDataDaemon(enable_shm=True)` to increment `_shm_errors` and drop SHM ticks, while unguarded callers (`cli/operations.py:1821`, `replay.py:460`) raise unhandled `ValueError`.
   - **Direct C Fastpath Parity Gaps (`fastpath.c`, `_fastpath_c.c`, `fastpath.py`):** Direct `fastpath.native_shm_write_tick` / `_C_EXT` APIs omit `encode_shm_source()`/`decode_shm_source()` (allowing truncation and `@MDRP001` spoofing), `EVENT_TYPE_DEPTH` returns mismatched keys in C vs Python, and split multi-byte UTF-8 >16-byte symbols trigger `KeyError: 'sym'` in `_fastpath_c.c`.

---

## 2. Independent Agent Reports & Classifications

| Agent | Audit Focus | `VERIFIED` | `PARTIALLY VERIFIED` | `FAILED` | `NOT TESTED` | Report |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Agent 1** | SHM Transport, Restart, Parity & ABI | 4 | 3 | 1 | Linux/macOS runtime | [OBSERVER_PHASE3_AGENT1_AUDIT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_AGENT1_AUDIT.md) |
| **Agent 2** | State Integrity, Numerics & Normalization | 3 | 1 | 3 | — | [OBSERVER_PHASE3_AGENT2_AUDIT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_AGENT2_AUDIT.md) |
| **Agent 3** | CLI Health, Exporter & Dashboard | 2 | 5 | 1 | Linux/macOS POSIX & live TTY | [OBSERVER_PHASE3_AGENT3_AUDIT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_AGENT3_AUDIT.md) |
| **Agent 4** | Read-Only Boundary & Regression Accounting | 4 | 2 | 1 | Linux/macOS fallback | [OBSERVER_PHASE3_AGENT4_BOUNDARY_AUDIT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_AGENT4_BOUNDARY_AUDIT.md) |

---

## 3. Clean Non-Overlapping Test Count Reconciliation

All test counts reported during Phase 2 and verified in Phase 3 map cleanly to disjoint test sets with **zero double-counting**:

### 3.1 Observer Sidecar Suite (`external_sidecar/mdrap_observer/tests/`, 9 files)
| Sub-Suite (Agent Ownership) | Pre-Existing `def test_*` | Newly Added `def test_*` | Total `def test_*` | Pytest Collected Items (w/ Param.) | Native Fastpath Result | `MDRAP_DISABLE_FASTPATH=1` Result |
| :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| Agent 1 (`test_observer_shm.py`, `test_observer_resilience.py`) | 5 | 9 | 14 | 15 | **15 passed** | **15 passed** |
| Agent 2 (`test_observer_{state,adversarial,sequence_domains}.py`, `test_venue_sequence_remediation.py`) | 24 | 9 | 33 | 53 | **53 passed** | **53 passed** |
| Agent 3 (`test_observer_export.py`, `test_observer_e2e.py`) | 4 | 7 | 11 | 11 | **11 passed** | **11 passed** |
| Legacy Sequence Attack (`test_sequence_heuristic_attack_phase25.py`) | 10 | 0 | 10 | 10 | **10 passed** | **10 passed** |
| **Observer Total (Disjoint Sum)** | **43** | **25** | **68** | **89** | **89 passed** (`19.79s`) | **89 passed** (`18.70s`) |

*(Note: Parameterization accounts for the `68 -> 89` delta: `test_atomic_rejection_of_invalid_numeric_inputs` adds 21 items for 1 function, and `test_observer_shm_10000_events_five_venues_databento_parity` adds 2 items for 1 function.)*

### 3.2 Core MDRAP Suites (`tests/`, Completely Disjoint from `external_sidecar/`)
- **Core Dedicated SHM Suite (`tests/test_shm*.py`, 6 files):** **40 passed / 40** (both fastpath ON and `$env:MDRAP_DISABLE_FASTPATH="1"`).
- **Extended 9-File SHM/Fastpath/Memory Suite (`6 test_shm*.py` + `test_sidecar_integration_v607.py` [5] + `test_phase9_native_memory_safety.py` [4] + `test_fastpath.py` [13]):**
  - Fastpath ON: **62 passed** (`40 + 5 + 4 + 13 = 62`).
  - Pure-Python Fallback (`$env:MDRAP_DISABLE_FASTPATH="1"`): **59 passed, 3 skipped** (the 3 skipped items are native-C-library-only tests; **62 and 59 are two modes of the same 62-item suite, NOT additive**).
- **Full Core Repository Suite (`pytest tests/ -q --timeout=120 --tb=short`):** **1,545 passed, 32 skipped, 29 deselected** (`492.05s`, disjoint from the 89 Observer tests).

---

## 4. Timing-Dependent & Platform-Specific Assumptions

1. **Fixed `time.sleep` / `asyncio.sleep` Dependencies:**
   - `test_observer_shm.py` uses fixed sleeps (`0.1s`–`0.65s`), `test_observer_resilience.py` uses `asyncio.sleep(0.4)`–`0.8`, `test_observer_export.py` uses `0.15s`–`0.3s`, and `test_observer_e2e.py` uses `0.3s`–`0.6s`. Under heavy CI runner CPU starvation, short fixed sleeps risk sporadic timing sensitivity (mitigated in newer Phase 2 tests via `_wait_until` polling up to `2.0s`–`10.0s`).
2. **Windows-Specific Shared Memory Semantics:**
   - On Windows, named `SharedMemory` segments remain alive until the last handle closes (`unlink()` is a no-op). Recreating `SHMWriter` with a larger `slot_count` while an older `SHMReader` holds the segment open fails with `FileExistsError`; tests strictly restart with `<=` slot counts.
3. **PowerShell vs `cmd.exe` Env Quoting Pitfall:**
   - `cmd /c "set MDRAP_DISABLE_FASTPATH=1 && ..."` (space before `&&`) assigns `"1 "` (trailing space), which fails `fastpath.py`'s `("1", "true", "yes", "on")` check and silently runs C fastpath. True fallback verification must use `$env:MDRAP_DISABLE_FASTPATH="1"` in PowerShell.
4. **Untested OS Paths (`NOT TESTED`):**
   - Linux `/dev/shm` `0600` permissions & `os.fstat(fd).st_nlink == 0` inode detection, macOS `31`-char `shm_open` boundary & Darwin `st_nlink` handling, POSIX `SIGTERM`/`SIGKILL`/`os.fsync` directory durability, and interactive TTY Rich terminal behavior were **NOT TESTED** in this Windows 11 audit.
