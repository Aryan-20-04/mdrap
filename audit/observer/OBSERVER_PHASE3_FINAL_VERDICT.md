# MDRAP Observer — Phase 3 Final Independent Audit Verdict

**Audit Date:** 2026-11-25  
**Audited Revision:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (+ Phase 2 uncommitted working tree)  
**Protected Clean Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (verified untouched)  
**Platform Evidence:** Windows 11 (`win32`, Python `3.13.1`)  

---

## Final Audit Classification: **PARTIALLY VERIFIED (WITH CONFIRMED REMAINING `FAILED` DEFECTS)**

**Not Production-Ready · Not HFT-Ready · Not Lossless · Not Universally $O(1)$ Memory · Not Cross-Platform Certified**

---

## 1. Verdict Basis

### What Is Verified (`VERIFIED`)
1. **Read-Only Sidecar Boundary:** AST and line-by-line diff review confirm zero trading, zero order routing, zero broker/exchange connectivity, zero live-feed activation (`use_live=True`), and zero SHM publisher mutation inside `external_sidecar/mdrap_observer/observer/`.
2. **SHM Busy-Spin Elimination & Fixed-Capacity Restart Delivery (Windows 11):** `ObserverClient._run_shm()` no longer busy-spins when `SHMWriter` closes or heartbeats go stale (`0.0000s` CPU in `0.6505s` wall), recovers cleanly with interruptible backoff, preserves `VERSION == 3` / `HEADER_SIZE == 128` / `SLOT_SIZE == 128` ABI, and delivers retained epoch backlogs without dropping ticks `1..9`.
3. **Asset Normalization Isolation & Lee-Ready Documentation:** `normalize_asset()` cleanly separates `USD` vs `USDT` and excludes `WBTC-USD`, `BTCUSDT-PERP`, `ETHW-USD`, etc., with Lee-Ready explicitly documented as a heuristic.
4. **Suite Integrity & Regression Accounting (Windows 11):** Disjoint verified test counts pass cleanly: **89 / 89** Observer items (both fastpath ON and `$env:MDRAP_DISABLE_FASTPATH="1"`), **40 / 40** core `test_shm*.py` items (both modes), **62 / 62** extended SHM/fastpath/memory items (fastpath ON), **59 passed / 3 skipped** (`MDRAP_DISABLE_FASTPATH=1`), and **1,545 passed / 32 skipped / 29 deselected** across the full core repository suite. Historical audit files (`ACCEPTANCE_REPORT.md`, `sample_exports/*.jsonl`) remain unmodified.

### Why Final Certification Cannot Be Issued Yet (`FAILED` Items Confirmed)
Independent adversarial probing reproduced four concrete, high-impact defects that were missed by Phase 2 unit tests:
1. **`FAILED` — `ObserverState` Thread-Safety Race (`state.py`):** Zero locks exist despite the `"Thread-safe"` docstring; concurrent `cli.py` health/EPS reading vs `ObserverIngressWorker` `process_event()` deterministically raises `RuntimeError` on `VenueHealth.channels` and `_event_timestamps`.
2. **`FAILED` — State Validation Ordering & `feed_seq=None` Epoch Bypass (`state.py`):** Stale-epoch packets without `feed_seq` bypass epoch checks and mutate quotes; `VenueHealth.update_sequence()` executes before numeric validation and unconditionally resets `status="CONNECTED"`, letting invalid-numeric packets poison `current_epoch_id` and resurrect `"STALE"` venues; unscoped OOO rewinds and raw-symbol alias channel keys still allow delayed-quote poisoning.
3. **`FAILED` — Core `SHMWriter.write_tick()` Source Contract Break (`src/mdrap/shm.py`):** Raising `ValueError` unconditionally on unregistered `> 8`-byte sources drops `live.py` simulated ticks (`"EQUITIES (SIM)"`) in `MarketDataDaemon(enable_shm=True)` and leaves `src/mdrap/cli/operations.py:1821` and `src/mdrap/replay.py:460` vulnerable to unhandled `ValueError`.
4. **`FAILED` — Direct C Fastpath Parity Mismatches (`fastpath.c`, `_fastpath_c.c`, `fastpath.py`):** Direct `native_shm_*` / `_C_EXT` APIs bypass `encode_shm_source()`/`decode_shm_source()`, `EVENT_TYPE_DEPTH` returns mismatched keys between C and Python, and split multi-byte UTF-8 symbols trigger `KeyError: 'sym'` in `_fastpath_c.c`.

### What Remains `NOT TESTED`
- **macOS (`Darwin`)** and **Ubuntu Linux**: TCP, SHM (`/dev/shm`, `0600` perms, `st_nlink`, 31-char `shm_open`), signal handling (`SIGTERM`/`SIGKILL`), and fastpath/fallback runs on non-Windows platforms.
- **Interactive TTY Rich Terminal Rendering** and **`O(C)` long-run channel-eviction behavior** (unbounded `VenueHealth.channels` remains an acknowledged $O(C)$ scaling limit).

---

## 2. Unresolved Limitations Requiring Explicit Follow-Up (Out of Phase 3 Scope)

*(Per Phase 3 governance, no source fixes were applied during this audit. Any remediation requires a separate coordinator-authorized phase.)*

1. Add `threading.RLock` (or snapshot locking) across `ObserverState` / `VenueHealth` mutations and readers (`process_event`, `check_all_stale`, `get_throughput_eps`, `get_consolidated_nbbo`, `channels` iteration).
2. Reorder `ObserverState.process_event()` so numeric validation (`numeric_valid`) and epoch validation (even when `feed_seq is None`) execute **before** mutating `current_epoch_id`, `status`, or `last_seen_ts`; key channels by canonical `asset` rather than raw symbol alias; prevent unscoped OOO rewinds on epoch-scoped or delayed streams.
3. Align `src/mdrap/shm.py` with `live.py`, `operations.py`, `replay.py`, and direct `fastpath` C/Python `EVENT_TYPE_DEPTH` / UTF-8 / source-registry APIs (or provide an explicit legacy fallback/registration policy).
4. Make `ObserverExporter.stop()` honor or explicitly report timeout expiration, guard `queue_size <= 0`, clarify buffered `*_written` vs flushed counts, wire `ObserverClient.reconnect_count` (or remove dead `VenueHealth.reconnects`), and expose stream/numeric/exporter anomaly counters in `dashboard.py`.
5. Execute full Observer + core SHM verification natively on macOS and Ubuntu Linux runners.

---

## 3. Governance & Repository Hygiene Verification

- **No deployment** performed.
- **No live feeds, broker/exchange connections, or order routing** executed.
- **No commits, pushes, tags, history rewrites, or branch switches** performed.
- **`maintenance/architecture-pruning-v608-clean`** verified untouched at `38ec051e0958c2199268a03afb54f6f24b89cd58`.
- **Zero source or test files modified** during Phase 3.
