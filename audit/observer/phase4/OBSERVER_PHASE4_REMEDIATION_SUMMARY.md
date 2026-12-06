# MDRAP Observer — Phase 4 Independent Closure Audit Summary

**Audit Role:** Phase 4 Independent Read-Only Closure Auditor  
**Audit Date:** 2026-11-25  
**Platform Scope:** **Windows 11 verified. macOS and Ubuntu remain unverified.**

---

## 1. Repository State, Governance & Change Inventory

- **Current Branch & `HEAD`:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`
- **Protected Clean Release Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (verified untouched)
- **Read-Only Audit Discipline:** Zero source, test, configuration, build, or documentation files were modified during this audit; only the five reports in `audit/observer/phase4/` were updated.
- **`git diff --check` Result:** Exit code `0` (only CRLF/LF working-copy notice on `audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json`; zero whitespace/conflict errors).

### 1.1 `git status --short` Reconciliation (Phase 4 vs. Pre-Existing & Side-Effect Changes)

**Observer & SHM/Fastpath Remediation Files (Uncommitted Phase 2–4 Changes vs `04dba77` — 19 tracked files + `audit/observer/`):**
- Observer Runtime & Scripts (7 files):
  - `M external_sidecar/mdrap_observer/observer/state.py`
  - `M external_sidecar/mdrap_observer/observer/cli.py`
  - `M external_sidecar/mdrap_observer/observer/client.py`
  - `M external_sidecar/mdrap_observer/observer/dashboard.py`
  - `M external_sidecar/mdrap_observer/observer/exporter.py`
  - `M external_sidecar/mdrap_observer/run_soak.py`
  - `M external_sidecar/mdrap_observer/README.md` *(note: SHM module resides at `src/mdrap/shm.py`; `observer/shm.py` does not exist)*
- Observer Tests (8 files):
  - `M external_sidecar/mdrap_observer/tests/test_observer_adversarial.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_e2e.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_export.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_resilience.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_shm.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_state.py`
  - `M external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py`
- Shared Memory & Native C Fastpath (4 files):
  - `M src/mdrap/_fastpath_c.c`
  - `M src/mdrap/fastpath.c`
  - `M src/mdrap/fastpath.py`
  - `M src/mdrap/shm.py`
- Audit Trail (`?? audit/observer/`): historical Phase 1–3 audit documents, `sample_exports/`, `ACCEPTANCE_REPORT.md`, and `phase4/`.

**Unrelated Pre-Existing / Test Side-Effect Changes (Distinguished from Phase 4 Scope):**
- `M tests/test_honest_benchmarks.py` — pre-existing macOS benchmark reproducibility change.
- `M audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json` — timestamp updated (`2026-11-23T20:51:53` -> `2026-11-25T05:26:25`) as a side-effect when the full core suite (`pytest tests/`) ran Gate 8 dependency auditing.
- `?? audit/benchmark/...` and `?? benchmarks/stage_c/` — pre-existing benchmark artifacts outside Phase 4 Observer scope.

**Build Artifacts & Generated Files Present on Disk:**
- Active Phase 4 binaries in `src/mdrap/` (compiled `25-11-2026 02:39–02:40`):
  - `src/mdrap/_fastpath_native.dll` (`206,381` bytes)
  - `src/mdrap/mdrap-core.exe` (`385,886` bytes)
  - `src/mdrap/_fastpath_c.cp313-win_amd64.pyd` (`233,764` bytes)
- Retired Windows `.old` build backups in `src/mdrap/` (`24-11-2026 02:14`) & older Oct-2026 copies in `src/`:
  - `src/mdrap/_fastpath_native.dll.old` (`203,048` B), `src/mdrap/_fastpath_c.cp313-win_amd64.pyd.old` (`225,325` B), `src/mdrap/mdrap-core.exe.old` (`382,553` B)
  - `src/_fastpath_native.dll` (`202,470` B), `src/_fastpath_c.cp313-win_amd64.pyd` (`212,819` B) *(shadowed by `src/mdrap/` which appears first in `fastpath.py` search order)*

---

## 2. Independent Workstream Verification Findings (Code Inspection vs. Runtime Evidence)

### 2.1 Workstream A — Concurrency & Snapshot Isolation
- **Code Inspection (`state.py`, `cli.py`, `dashboard.py`):**
  - `ObserverState.__init__` creates one `threading.RLock()` (`self._lock`) and injects it into all five `VenueHealth(venue=v, _lock=self._lock)` objects.
  - Every `ObserverState` read/write method (`process_event`, `get_consolidated_nbbo`, `check_all_stale`, `get_throughput_eps`, `snapshot_health`, `snapshot_dashboard_data`) and `VenueHealth` sequence/property accessor acquires that shared `_lock`. Reentrant calls (`snapshot_dashboard_data` -> `snapshot_health` -> `_get_throughput_eps_unlocked` / `_get_consolidated_nbbo_unlocked`) execute safely on `RLock`.
  - `snapshot_health()` and `snapshot_dashboard_data()` return freshly constructed dicts, ints, tuples, and copied list slices; `dashboard.py` (`_render_rich`, `_render_plain`) and `cli.py` (`build_health_snapshot`) release `ObserverState._lock` before `os.system`, Rich console printing, or exporter stats access. (`TradePrint` entries in `recent_trades[:6]` share dataclass instances created append-only; no internal code mutates `TradePrint` after creation.)
- **Independent Runtime Stress Evidence:**
  - Executed a 3-iteration, 6-thread concurrent stress probe (`2` writers x `10,000` events/iter + `4` continuous readers: `snapshot_health` + mutator, `snapshot_dashboard_data` + mutator, `get_consolidated_nbbo`/`get_throughput_eps`, and `check_all_stale`):
    - Iteration 1: `6` threads, `20,000` events, `17,673` health snaps, `15,051` dash snaps, `2,916` NBBO/EPS reads, `484` stale sweeps in `11.693s`; `0` deadlocks, `0` errors; `accepted_stream == venue_sum == 20,000`.
    - Iteration 2: `6` threads, `20,000` events, `14,658` health snaps, `11,922` dash snaps, `3,107` NBBO/EPS reads, `393` stale sweeps in `8.100s`; `0` deadlocks, `0` errors; `accepted_stream == venue_sum == 20,000`.
    - Iteration 3: `6` threads, `20,000` events, `60,285` health snaps, `51,137` dash snaps, `5,086` NBBO/EPS reads, `1,226` stale sweeps in `38.827s`; `0` deadlocks, `0` errors; `accepted_stream == venue_sum == 20,000`.

### 2.2 Workstream B — Event Validation Ordering & Epoch Integrity
- **Code Inspection (`ObserverState.process_event`, `ChannelSequenceState.update`, `VenueHealth.update_sequence`):**
  - Execution order matches: Stage 1 `_parse_event` (immutable `_ParsedEvent`, finite timestamp/numeric parsing) -> Stage 2 `_match_venue` + `normalize_asset` -> Stage 3 `if not parsed.numeric_valid` early return (before epoch/seq/connectivity mutation) -> Stage 4 `stream_health.update` + `VenueHealth.update_sequence` -> Stage 5 `_event_timestamps` + `VenueQuote` + `TradePrint` atomic mutation.
  - **Observed Scope NUANCE (`STALE_EPOCH` + `stream_seq`):** `self.stream_health.update(parsed.stream_seq, ...)` executes before `VenueHealth.update_sequence()` rejects `STALE_EPOCH`/`OUT_OF_ORDER`/`DUPLICATE`. Because `stream_health` tracks the outer transport broadcast frame sequence (while feed sequence/epoch tracks inner venue state), a valid transport frame carrying a stale inner venue payload increments `stream_health.events_received` / `stream_health.gaps`, while keeping `VenueQuote`, `trades`, `NBBO`, `micro_price`, `current_epoch_id`, `max_accepted_seq`, `last_seen_ts`, and `VenueHealth.status` (`STALE`) untouched.
  - **Snapshot & Unscoped Reset Contracts Verified:**
    - `is_snapshot=True` with `epoch_id < current_epoch_id` (even when `feed_seq=None`) returns `STALE_EPOCH` before snapshot handling and mutates zero quotes/status.
    - `is_snapshot=True` advancing to a newer epoch with `feed_seq=None` returns `UNAVAILABLE` without advancing `current_epoch_id`.
    - `is_snapshot=True` within the current epoch (or initializing a new epoch with valid `feed_seq`) explicitly resynchronizes `last_feed_seq = max_accepted_seq = seq`.
    - Unscoped `seq=1` reset heuristic (`DEGRADED_UNSCOPED_RESET`) is strictly restricted to `epoch_id is None` streams when `high_water > 10` AND `current_epoch_id is None`; epoch-scoped channels reject unscoped `seq=1` as `UNAVAILABLE`.
    - `max_accepted_seq` blocks unscoped `100 -> 50 -> 51` rewinds while `last_feed_seq` preserves diagnostic gap compatibility.
- **Runtime Evidence:** All 12 adversarial attacks reproduced independently in memory with exact before/after state dumps (recorded in [OBSERVER_PHASE4_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase4/OBSERVER_PHASE4_TEST_EVIDENCE.md)) plus all 103 Observer pytest items passing.

### 2.3 Workstream C — SHM Source Contract & Native C/Python Parity
- **Code Inspection (`shm.py`, `fastpath.c`, `_fastpath_c.c`, `fastpath.py`, callers):**
  - `CANONICAL_SOURCE_TO_WIRE_V3` (`shm.py:187-249`) and `SHM3_SOURCE_MAP` (`fastpath.c:1519-1582`) contain the exact same 61 mappings (`@MDRP001`..`@MDRP061`, `canon_len` verified 0 mismatches), including `"EQUITIES (SIM)"` (`@MDRP058`), `"CRYPTO (SIM)"` (`@MDRP059`), `"DIFF_TEST"` (`@MDRP060`), and `"POST_TEST"` (`@MDRP061`).
  - ABI preserved verbatim: `VERSION == 3`, `HEADER_SIZE == 128`, `SLOT_SIZE == 128`, `PAYLOAD_STRUCT.size == 120`, `sizeof(NativeShmSlotV3) == 128`.
  - `_fastpath_c.c:py_shm_read_slot_v3` emits the exact 17 `EVENT_TYPE_DEPTH` keys matching `shm.py` and `fastpath.py`, removes extra `price`/`size`/`source` keys on depth events, decodes `@MDRP...` back to canonical source names on ticks, and uses `PyUnicode_DecodeUTF8(..., "replace")` so `'sym'` is always returned even on externally corrupted buffers.
  - **Callers & Fallback Nuances Observed:**
    - `live.py` (`"EQUITIES (SIM)"`, `"CRYPTO (SIM)"`, `"BINANCE"`, `"COINBASE"`, `"KRAKEN"`, `"OKX"`, `"BYBIT"`) all encode/round-trip without error. `cli/operations.py:1821` and `replay.py:460` remain unguarded if fed an arbitrary unregistered `>8B` source (`SHMWriter.write_tick` raises explicit `ValueError` rather than truncating; `service.py:1063` catches and counts `_shm_errors`).
    - Setting `MDRAP_DISABLE_FASTPATH="1"` disables `_NATIVE_LIB` (`HAS_FASTPATH=False`), while `fastpath._C_EXT` still imports `_fastpath_c`; true pure-Python SHM coverage is verified by `test_observer_shm.py` monkeypatching `shm_mod.fastpath = None` and our direct runtime audit probe.
- **Runtime Evidence:** Independent 61-source matrix passed `61/61` across pure Python `SHMWriter`/`SHMReader`, direct `_fastpath_c.shm_write_tick_v3`/`shm_read_slot_v3`, and direct C DLL `fastpath_shm_write_tick_v3`/`fastpath_shm_read_slot_v3`. Symbol collision pairs (`AAAAABBBBBCCCCCD1`/`2`) and codepoint-splitting `"AAAAAAAAAAAAAA€"` (`17B`) rejected cleanly with `ValueError` / `-4`; `"BTC€"` (`6B`) and `"€€€€€A"` (`16B`) round-tripped losslessly.

### 2.4 Workstream D — Exporter Accounting, Shutdown & Telemetry
- **Code Inspection & Adversarial 10-Scenario Reproduction (`exporter.py`, `state.py`, `cli.py`, `dashboard.py`, `client.py`, `README.md`):**
  - Verified exact accounting invariants across slow `fsync`, `>5s` work (`10.96s` drain -> `51/51` written/flushed/fsynced), complete drain, timeout incomplete reporting, write/flush/fsync/close failures, `queue_size <= 0` (`ValueError`), and injected worker `RuntimeError`:
    - `submitted_records == accepted_records + dropped_records`
    - `accepted_records == written_records + failed_records + (unprocessed remaining/abandoned)`
    - `written_records`, `flushed_records`, and `fsynced_records` advance in distinct stages; `os.fsync` failure increments `write_errors` while keeping `fsynced_records == 0`.
  - **Observed Lifecycle Nuance on Timed-Out `stop()` (`SCEN4`):** When `stop(timeout_s=0.05)` expires while the worker is blocked on I/O, `stop()` returns `drained=False, timed_out=True, worker_alive=True, remaining_queue=9, abandoned_on_timeout=9`. Because the background worker is a `daemon=True` thread whose loop exits only when `not self.running and self._queue.empty()`, if the blocked stream later unblocks while the Python process stays alive, the still-running worker continues draining those `9` items (`written=10, flushed=10, qsize=0`), whereas if the process exits immediately, Python terminates the daemon thread and those `9` records are lost. (`abandoned_on_timeout` retains `9` until another `stop()` call observes `drained=True`.)
  - **Telemetry & API Contract:** Rich and plain dashboard modes both render `Stream Gaps` and `Export Err/Drop`; `VenueHealth.drops` and `VenueHealth.reconnects` are `None` (`drops_supported=False`, `reconnects_supported=False`); `transport_reconnects` reflects `ObserverClient.reconnect_count`; `README.md` explicitly documents `mdrap.shm.ReaderState` and `O(C)` channel growth.
