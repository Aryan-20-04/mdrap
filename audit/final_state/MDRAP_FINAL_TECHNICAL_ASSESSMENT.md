# MDRAP — Final Technical Assessment (Consolidated Phases 3–6D)

**Date:** 2026-11-26  
**Repository Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Protected Release Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (untouched)  

---

## 1. Consolidated Executive Verdict

**MDRAP is a tested read-only market-data infrastructure prototype with substantial Windows 11 and Ubuntu 22.04 WSL2 verification. It is not certified for production deployment, real-exchange operation, or HFT use. macOS and bare-metal Ubuntu remain unverified.**

---

## 2. Observer Final Technical State (Phases 3–6D Consolidation)

1. **State Integrity (`external_sidecar/mdrap_observer/observer/state.py`):**
   - **Shared `RLock` & Snapshot Isolation:** `ObserverState.__init__` shares one `threading.RLock()` across itself and all five `VenueHealth` instances. `snapshot_health()` and `snapshot_dashboard_data()` return freshly constructed dicts/lists while holding `_lock`, allowing safe concurrent reads and writes (`dashboard.py` & `cli.py` render outside `_lock`). Limitation: `RLock` does not guarantee writer fairness under extreme tight zero-sleep reader spins (`task-105281` on Ubuntu WSL2; resolved cleanly under realistic 2–10 Hz or 2,000 Hz paced readers).
   - **Validation Ordering & Mutation Guards:** Stage-ordered pipeline (`_parse_event` -> `_match_venue` / `normalize_asset` -> `numeric_valid` early return -> `stream_health.update` / `VenueHealth.update_sequence` -> `VenueQuote` / `TradePrint` mutation) rejects invalid numerics, `STALE_EPOCH` (`even when feed_seq is None`), out-of-order rewinds (`max_accepted_seq`), and duplicates before touching quote books, `status`, or `current_epoch_id`. Note: outer transport `stream_health` still records arrival of valid transport frames even when inner venue validation rejects the payload.
   - **Symbol Normalization:** `normalize_asset()` strictly distinguishes `USD` vs `USDT` (`BTC-USD`, `BTC-USDT`, `ETH-USD`, `ETH-USDT`) and excludes derivatives/wrapped tokens (`BTCUSDT-PERP`, `WBTC-USD`, `ETHW-USD`).
   - **Unscoped Sequence-Reset Contract:** Inferred `seq == 1` reset (`DEGRADED_UNSCOPED_RESET`) applies only when `epoch_id is None`, `high_water > 10`, and the channel has never observed an `epoch_id`; epoch-scoped channels reject unscoped `seq == 1` as `UNAVAILABLE`.
2. **Shared Memory (`src/mdrap/shm.py`, `fastpath.c`, `_fastpath_c.c`, `fastpath.py`):**
   - **SHM v3 Wire ABI:** Preserves `VERSION == 3`, `HEADER_SIZE == 128`, `SLOT_SIZE == 128`, `PAYLOAD_STRUCT.size == 120`, and `NativeShmSlotV3 == 128` bytes.
   - **Source Registry & C/Python Parity:** `CANONICAL_SOURCE_TO_WIRE_V3` (`shm.py:187-249`) and `SHM3_SOURCE_MAP` (`fastpath.c:1519-1582`) share identical `61` token mappings (`@MDRP001`..`@MDRP061`). Verified `61/61` lossless round-trips across Python `SHMWriter`/`SHMReader`, `_fastpath_c`, and ctypes DLL/SO, plus exact 17-key `EVENT_TYPE_DEPTH` parity.
   - **UTF-8 & Input Contracts:** Fixed `<=16`-byte UTF-8 symbols (`"BTC€"`, `"€€€€€A"`); `>16B`, mid-codepoint splits (`"AAAAAAAAAAAAAA€"`), `@MDRP*` spoof inputs, and unregistered `>8B` sources raise explicit errors (`ValueError` / `-3` / `-4`).
   - **Lifecycle & OS Evidence:** `SHMReader` handles publisher restarts without dropping `1..9` retained epoch events and idles on dead/stale writers without busy-spin (`0.0000s` CPU spin verified). Verified on both Windows (`CreateFileMappingW`) and Ubuntu WSL2 POSIX `/dev/shm` (`0o600` permissions + clean unlink).
3. **Exporter (`external_sidecar/mdrap_observer/observer/exporter.py`):**
   - Bounded `queue.Queue(maxsize=queue_size)` (`<= 0` raises `ValueError`) drops excess items into `dropped_records` without silent loss.
   - Distinct accounting invariants: `submitted == accepted + dropped`; `accepted == written + failed + unprocessed`; separated `written_records`, `flushed_records`, `fsynced_records`. `os.fsync` failures increment `write_errors` cleanly (`fsynced_records == 0`).
   - **Timeout & Durability Limitations:** On `stop(timeout_s=...)` expiration while blocked on I/O, the `daemon=True` worker stays alive (`drained=False, timed_out=True, incomplete_shutdown=True, abandoned_on_timeout=remaining`): if the host process stays up and I/O unblocks, the worker continues draining queued items; if the process exits immediately, Python terminates the daemon thread and queued items are lost. No `SIGKILL` crash durability across queued buffers.
4. **Observability (`dashboard.py`, `cli.py`, `client.py`, `README.md`):**
   - Rich and plain dashboard modes render `Stream Gaps` and `Export Err/Drop`; `transport_reconnects` reflects `ObserverClient.reconnect_count`; per-venue `VenueHealth.drops` / `reconnects` remain `None` (`*_supported=False`); `README.md` documents `mdrap.shm.ReaderState` and `O(C)` `VenueHealth.channels` scaling.

---

## 3. Separate Verdicts by Evaluation Domain

| Domain | Verdict | Concrete Basis |
| :--- | :--- | :--- |
| **Architecture & Read-Only Boundary** | **VERIFIED** | Core + Observer read-only boundary verified across `src/mdrap/` and `observer/`; 0 order-submission/routing/broker-execution APIs; `use_live=True` unactivated in verified Observer flows; finite static scan caveat noted. |
| **Observer Correctness** | **VERIFIED (WIN 11 & WSL2)** | `103/103` tests passing in Native & Genuine Fallback on both OSes; Phases 3–4 concurrency, epoch, SHM, and exporter defects resolved within explicit `O(C)` and timeout contracts. |
| **Windows Verification (`AMD64`, Py `3.13.1`)** | **VERIFIED CLOSED** | Post-edit full core `1,549 passed` (Native) / `1,507 passed` (Fallback); Observer `103/103` (both); OPS-02 `20/20` (both); Gate 8 `8/8`; Preflight/Java/Wheel `10/10` (Phase 6). |
| **Ubuntu WSL2 Verification (`x86_64`, Py `3.10.12`)** | **VERIFIED CLOSED (`WSL2` ONLY)** | Post-edit full core `1,548 passed` (Native) / `1,506 passed` (Fallback); Observer `103/103` (both); OPS-02 `20/20` (both); F-01 `10/10` (both); Gate 8 `8/8`; Preflight/Java/Wheel `10/10` (Phase 6). Bare-metal Ubuntu `NOT TESTED`. |
| **Pure-Python Fallback** | **VERIFIED CLOSED (WIN 11 & WSL2)** | `_is_fastpath_disabled()` disables `_NATIVE_LIB` and `_C_EXT` (`has_native_shm() is False`); `1,507` (Win) & `1,506` (Ubuntu WSL2) pass with `-m "not slow and not network and not native"`. |
| **Native C Backend** | **VERIFIED (WIN 11 & WSL2)** | Fresh MSYS2 GCC `14.2.0` (Windows) and GCC `11.4.0` (Ubuntu WSL2) C DLL/SO/`_fastpath_c`/`mdrap-core` builds verified; C/Python parity proven. |
| **Packaging** | **VERIFIED** | `mdrap-core` `0` runtime deps; isolated PEP 517 wheel (`mdrap_core-6.0.8-py3-none-any.whl`) and sdist (`119` files) contain `0` compiled binaries and `0` scanner deps. |
| **Dependency Security** | **PARTIALLY VERIFIED / ACCEPTED TOOLCHAIN RISK** | `requirements.txt` clean (`0` CVEs Win/Ubuntu); Python `3.10` `[audit]` / `requirements-audit.txt` has `pip-audit==2.10.1 -> CacheControl==0.15.0 -> filelock==4.1.0` (`17` CVEs, transparently logged, `0` suppression). Overall Py `3.10` CI venv is not vulnerability-free. |
| **Performance Characterization** | **PARTIAL / SYNTHETIC & LOCAL ONLY** | Synthetic/loopback micro/soak metrics retained cleanly; historical 30m/2h soak claims explicitly corrected to `NOT RUN`; no real-exchange or universal zero-loss claims. |
| **Documentation Cleanup** | **VERIFIED COMPLETED** | `189` tracked non-audit docs inventoried; `5` strictly verified obsolete files deleted; `184` retained; `tools/check_docs.py` (`327` links, `5` doc-tests) & `13` doc/claims pytest checks pass. |
| **Deployment Readiness** | **NOT READY / UNAUTHORIZED** | `macOS`, `bare-metal Ubuntu`, and `Ubuntu Python 3.11+` are `NOT TESTED`; real-exchange feeds, live trading, HFT, and deployments remain strictly prohibited. |
