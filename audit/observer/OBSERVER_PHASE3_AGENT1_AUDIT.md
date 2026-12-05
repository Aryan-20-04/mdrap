# MDRAP Observer Phase 3 Independent Audit — Agent 1 (SHM Transport & Lifecycle)

**Date:** 2026-11-25  
**Auditor:** Agent 1 — SHM Transport and Lifecycle Auditor  
**Platform Executed:** Windows (`win32`, Python `3.13.1`, `x86_64`)  
**Scope Inspected (Read-Only):**
- `external_sidecar/mdrap_observer/observer/client.py`
- `src/mdrap/shm.py`
- `src/mdrap/fastpath.c`, `src/mdrap/fastpath.py`, `src/mdrap/_fastpath_c.c`
- `src/mdrap/service.py`, `external_sidecar/mdrap_observer/observer/state.py`
- `external_sidecar/mdrap_observer/tests/test_observer_shm.py`
- `external_sidecar/mdrap_observer/tests/test_observer_resilience.py`
- `tests/test_shm.py`, `tests/test_shm_decoupled.py`, `tests/test_shm_publisher_crash.py`, `tests/test_phase9_native_memory_safety.py`
- `audit/observer/OBSERVER_AGENT_1_SHM_REMEDIATION.md`

---

## Executive Summary

| # | Audit Requirement | Classification | Summary |
|---|---|---|---|
| 1 | Dead-writer detection, timeout handling, interruptible shutdown, reconnection | **VERIFIED** | Dead writer via `close()` and stale heartbeat detected promptly; backoff interrupted immediately by `_stop_event`; pause-then-resume and restart recovery work. Minor telemetry/platform notes documented. |
| 2 | No busy-spin after publisher death, epoch invalidation, or detachment | **VERIFIED** | `ObserverClient._run_shm()` exits inner loop and enters exponential `_stop_event.wait(backoff)` (`0.1s`–`2.0s`); empirical CPU delta `< 0.15s` over `0.65s` wall. |
| 3 | `earliest_available_seq()` behavior (empty, normal, overrun, restart, concurrent) | **PARTIALLY VERIFIED** | Empty (`head==0`), normal (`seq=0`/`seq=1`), overrun (`head > slot_count`), and restart paths verified; minor `seq=1..slot_count` overrun telemetry quirk and untested concurrent mid-scan wraparound race remain. |
| 4 | No initial-tick loss across publisher recreation | **VERIFIED** | All 5 restart/startup-race scenarios pass with fastpath ON and OFF; `SHMWriter.__init__()` writes Cache Line 2 before Cache Line 1 after epoch poisoning and slot clearing. |
| 5 | Epoch transitions: no duplication, silent skip, or reordering | **PARTIALLY VERIFIED** | Sequential and restart transitions pass in tests; adversarial inspection found a sub-microsecond TOCTOU window in `SHMReader.stream()` (`shm.py:1139-1176`) because `read_slot()` does not re-verify `epoch_id`. |
| 6 | V3 source encoding/decoding parity across C and Python | **FAILED** | `SHMWriter.write_tick` / `SHMReader.read_slot` match for ASCII and all 57 registered sources, **but** direct `fastpath` C/ctypes APIs omit v3 source encoding/decoding, `_fastpath_c.c` returns mismatched dict keys for `DEPTH` slots, and `_fastpath_c.c` raises `KeyError: 'sym'` on split multi-byte UTF-8 symbols (`seq >= 2`). |
| 7 | `"DATABENTO"` round-trip; unsupported long sources & spoofed prefixes fail safely | **PARTIALLY VERIFIED** | `SHMWriter.write_tick` / `encode_shm_source` round-trips `"DATABENTO"` and rejects unregistered `>8`-byte and `@MDRP*` inputs with `ValueError`; direct `fastpath.native_shm_write_tick` / C APIs bypass `encode_shm_source` and silently truncate or accept `"@MDRP001"`. |
| 8 | Slot size (`128`), header size (`128`), version (`3`), alignment, ABI compatibility | **VERIFIED** | `HEADER_SIZE=128`, `SLOT_SIZE=128`, `VERSION=3`, `MAGIC=b"MDRP"`, 64-byte cache-line structs, `_Static_assert` checks, and 8-byte alignment checks verified. |

> **Cross-Platform Caveat:** All tests and probes executed on **Windows (`win32`)**. POSIX `/dev/shm` (`0o600` permissions, `st_nlink == 0` unlinked inode detection in `shm.py:379-384, 916-927`) and macOS Darwin (`31`-char `shm_open` boundary, `st_nlink` skip in `shm.py:914-916`) are **NOT TESTED** at runtime on this host.

---

## Detailed Requirement Findings

### 1. Dead-Writer Detection, Timeout Handling, Interruptible Shutdown, and Reconnection — **VERIFIED**
- **Source Verification:**
  - `external_sidecar/mdrap_observer/observer/client.py:29, 39, 55-70, 107-108, 138-209`:
    - `ObserverClient` configures `shm_writer_dead_timeout: float = 2.0` and `self._stop_event = threading.Event()`.
    - On attach (`client.py:107-108`), `reader.is_writer_alive(max_stale_s=self.shm_writer_dead_timeout)` prevents attaching to an already-stale mapping.
    - Inside `reader.stream(...)` (`client.py:138-142`), `writer_dead_timeout=self.shm_writer_dead_timeout` causes `SHMReader.stream()` (`src/mdrap/shm.py:1108-1119, 1197-1209`) to yield `PUBLISHER_DEAD` when heartbeat age exceeds timeout.
    - On `PUBLISHER_DEAD`, `reader.state != ReaderState.ATTACHED`, or `not reader.check_epoch_valid()` (`client.py:177-186`), the inner attached loop sets `self.connected = False`, closes `reader` in `finally`, and sleeps via `self._stop_event.wait(backoff)` (`0.1s` doubling to `2.0s`).
    - `stop()` (`client.py:55-70`) sets `self.running = False`, `self._stop_event.set()`, closes `_current_reader`, and joins `_thread` (`timeout=2.0`).
- **Empirical Verification:**
  - `test_observer_shm_dead_writer_no_busy_spin` (`test_observer_shm.py:179-223`) and `test_shm_client_stale_heartbeat_recovery_and_interruptible_stop` (`test_observer_resilience.py:150-212`) passed with both fastpath ON and `MDRAP_DISABLE_FASTPATH=1`.
  - Independent adversarial probe (writer paused with `heartbeat = time.time() - 5.0`, then resumed on the **same epoch** via `w.update_heartbeat()` and `write_tick(seq=2)`): `ObserverClient` dropped `connected=False`, then reconnected to the same writer and delivered `[1, 2]` with `reconnect_count=1`.
  - Independent `stop()` probe under continuous tick load (`0.5ms` tick interval): `client.stop()` completed in `0.0007s` with `_thread.is_alive() == False`.
- **Adversarial Observations (Non-Blocking):**
  - `reconnect_count` (`client.py:184, 195`) increments both on initial disconnect and on **each** failed retry iteration while the writer remains dead/absent (same convention as `_run_tcp` at lines `223, 240`), rather than counting only disconnect/reconnect transitions.
  - If `stop()` calls `self._current_reader.close()` (`client.py:66`) concurrently while `_run_shm()` is mid-call inside `reader.stream()`, `self.shm = None` can raise `AttributeError`/`ValueError` caught by `client.py:192`, incrementing `reconnect_count` by 1 during shutdown before exiting cleanly (no backoff wait because `self.running` is `False`).

### 2. No Busy-Spin After Publisher Death, Epoch Invalidation, or Detachment — **VERIFIED**
- **Source Verification:**
  - `SHMWriter.close()` (`src/mdrap/shm.py:678-679`) writes `epoch_id = 0` at offset `16` and `heartbeat_ts = 0.0` at offset `64` before closing/unlinking.
  - Stale heartbeat without `close()` is trapped by `is_writer_alive(max_stale_s=writer_dead_timeout)` at `shm.py:1108` and `1198` (`spin_count == 0 or (spin_count & 0x3F) == 0`).
  - Epoch invalidation (`epoch == 0`, `epoch != self.epoch_id`, or `st_nlink == 0` on Linux) sets `ReaderState.INVALIDATED` (`shm.py:922-949`); detachment (`reader.close()`) sets `ReaderState.DETACHED` (`shm.py:1256`). In all three cases `SHMReader.stream()` exits (`shm.py:1134, 1226`), `ObserverClient._run_shm()` breaks the inner `while` loop (`client.py:177-186`), closes `reader`, and blocks on `self._stop_event.wait(backoff)`.
  - Even when `SHMReader.stream()` is called directly with `timeout=None` and `writer_dead_timeout=None`, spin-then-sleep (`shm.py:1233-1239`) yields after 2000 spins (`50µs` then `1ms`) and still exits on `check_epoch_valid() == False` (`shm.py:1211-1226`).
- **Empirical Verification:**
  - `test_observer_shm_dead_writer_no_busy_spin` asserted `cpu_delta < 0.15s` over `>= 0.6s` wall after `writer.close()` (passed under fastpath ON and OFF).

### 3. `earliest_available_seq()` Behavior — **PARTIALLY VERIFIED**
- **Source Verification (`src/mdrap/shm.py:864-902`):**
  - `head == 0`: returns `0`, no overrun stats mutated.
  - `head > 0`: computes `oldest_ring_seq = max(0, head - self.slot_count)`, records overrun if `oldest_ring_seq > 0 and record_overrun`, and calls `_find_first_committed_seq(oldest_ring_seq, head)` to skip leading `UNCOMMITTED` slots (e.g., writers starting at `seq=1`).
- **Empirical Verification:**
  - Direct probe (`slot_count=16`):
    - Empty ring (`head=0`): returned `0`, `total_laps == 0`.
    - `seq=0` start (`head=1`): returned `0`.
    - `seq=1` start (`head=2`): returned `1`, `total_laps == 0`.
    - 100x wraparound (`seq=1..1605`, `head=1606`): returned `1590`, `total_laps == 1`, `skipped_ticks == 1590`.
- **Subtle Edge Cases & Gaps:**
  1. **1-based writer full-ring boundary:** If a writer starts at `seq=1` and writes exactly `slot_count` ticks (e.g., `1..16`, `head=17`, `slot_count=16`), `oldest_ring_seq = 1 > 0` triggers `total_laps += 1`, `skipped_ticks += 1`, `last_lap_seq = 0` when `record_overrun=True`, even though all 16 real ticks (`1..16`) are still retained and only unused slot `0` fell out of window.
  2. **`ObserverClient._run_shm()` line 190 (`record_overrun=False`):** After a `0.2s` idle `stream()` timeout while `last_seq is None and start_seq == 0`, calling `earliest_available_seq(record_overrun=False)` avoids missing ticks if a burst started, but would omit overrun telemetry if `> slot_count` ticks landed in the tiny gap before line 190.
  3. **Concurrent writer wraparound during `_find_first_committed_seq()` (`shm.py:870-878`):** If a concurrent writer laps `oldest_ring_seq` while `_find_first_committed_seq` scans, `c != UNCOMMITTED` returns `seq` and `stream()`'s overrun guard (`shm.py:1168-1174`) recovers to `head - slot_count`. No multi-threaded stress test specifically targets `_find_first_committed_seq()` mid-wraparound.
  4. **`SHMWriter.write_depth` (`shm.py:590-669`):** Uses pure Python `PAYLOAD_STRUCT`, hardcodes `"DEPTH"` (5 bytes), does not call `encode_shm_source()` (safe for `"DEPTH"`, though inconsistent with `write_tick`), and tracks `trunc` via `_fast_encode_sym_src`.

### 4. No Initial-Tick Loss Across Publisher Recreation — **VERIFIED**
- **Source Verification:**
  - `SHMWriter.__init__()` (`src/mdrap/shm.py:375-412`) on segment reuse poisons `(epoch=0, head=0)` first, clears all slots to `UNCOMMITTED`, writes Cache Line 2 (`heartbeat_ts = time.time()`) **before** Cache Line 1 (`MAGIC`, `epoch_id`), preventing attaching readers from observing a valid header with `heartbeat_ts == 0.0` or stale slots.
  - `ObserverClient._run_shm()` (`client.py:115-128`) tracks `last_epoch_id` and on new/changed epochs starts from `reader.earliest_available_seq(record_overrun=True)`.
  - `SHMReader.stream()` (`shm.py:1124, 1156, 1218`) uses `earliest_available_seq(record_overrun=True)` across all three epoch-transition paths, and advances `curr_seq == 0` when `head > 1` (`shm.py:1190-1194`).
- **Empirical Verification:**
  - All 5 tests in `test_observer_shm.py:231-446` (`restart_fully_retained_backlog`, `restart_partially_overwritten_backlog`, `restart_empty_epoch_then_ticks`, `multiple_consecutive_epoch_transitions`, `reader_races_writer_startup`) passed with fastpath ON and OFF.
- **Platform Note:** On Windows, recreating `SHMWriter` with a *strictly larger* `slot_count` while an existing `SHMReader` still holds the mapping open would fail at `shm.py:371` (`FileExistsError` because Windows `unlink()` is a no-op while handles remain open). Fixed-capacity restarts (`slot_count` unchanged or smaller) succeed cleanly.

### 5. Epoch Transitions Do Not Duplicate, Silently Skip, or Reorder Events — **PARTIALLY VERIFIED**
- **Source Verification & Empirical Tests:**
  - `test_observer_shm_restart_fully_retained_backlog`, `test_observer_shm_restart_partially_overwritten_backlog`, `test_observer_shm_multiple_consecutive_epoch_transitions`, and `test_client_streaming_epoch_auto_recovery` passed under both fastpath ON and OFF without duplication, skipping, or reordering.
- **Adversarial Finding (TOCTOU Race Window):**
  - In `SHMReader.stream()` (`src/mdrap/shm.py:1139-1186`), `current_epoch` is read at line `1139` **before** `self.read_slot(curr_seq)` at line `1176`, and `SHMReader.read_slot()` (`shm.py:964-1088`) does **not** check or re-verify `epoch_id` after unpacking a slot.
  - If `writer1` closes and `writer2` initializes in-place and commits `seq == curr_seq` in the window between line `1139` and line `1176`, `stream()` can yield that slot from `epoch2` *before* line `1139` on the next iteration detects `current_epoch != self.epoch_id`, emits `EPOCH_CHANGE`, and resets `curr_seq = earliest_available_seq()` (which would then re-deliver `1..curr_seq`, duplicating/reordering across the epoch boundary). Under normal sequential execution this window is sub-microsecond, and no test currently triggers this exact interleaving.

### 6. V3 Source Encoding/Decoding Parity Across C and Python — **FAILED**
- **What Works:**
  - Through `SHMWriter.write_tick()` (`shm.py:494`) and `SHMReader.read_slot()` (`shm.py:994, 1039`), ASCII sources and all 57 registered entries in `CANONICAL_SOURCE_TO_WIRE_V3` round-trip identically with fastpath ON and OFF (verified empirically across all 57 entries and the 10,000-event 5-venue `ObserverState` parity test).
- **Reproducible Parity & Direct-API Defects Found:**
  1. **Direct C / `fastpath.py` SHM APIs omit v3 source mapping (`fastpath.c:1551`, `fastpath.py:2068, 2234-2295`, `_fastpath_c.c:339, 454`):**
     - `encode_shm_source()` and `decode_shm_source()` exist **only** in `src/mdrap/shm.py`.
     - Empirical probe: calling `fastpath.native_shm_write_tick(w.shm.buf, 16, 1, 'BTC', 'DATABENTO', 30.0, 1.0)` returned `True` and wrote `'DATABENT'` (silently truncated), and `fp.native_shm_read_slot(w.shm.buf, 16, 2)` returned raw `'@MDRP001'` instead of `'DATABENTO'`.
     - Similarly, `sbe_stream_impl` in `src/mdrap/fastpath.c:1769-1775` passes raw `p->source` directly to `fastpath_shm_write_tick_v3`, truncating >8-byte sources if SBE->SHM zero-copy is used.
     - Additionally, `fastpath.py:2272` (ctypes path) slices `[:8]` in Python before calling `fastpath_shm_write_tick_v3`, preventing C from setting `trunc |= 2` (unlike `_C_EXT.shm_write_tick_v3` which passes the full string so `fastpath.c:1551` sets `trunc |= 2`).
  2. **`EVENT_TYPE_DEPTH` dict keys mismatch (`src/mdrap/_fastpath_c.c:351-401` vs `src/mdrap/shm.py:1050-1069` & `fastpath.py:2101-2120`):**
     - Empirical probe: reading a `SHMWriter.write_depth(...)` slot with C fastpath ON returns extra keys `{'price', 'size', 'source'}` (`source='DEPTH'`) that pure-Python `SHMReader.read_slot()` (`MDRAP_DISABLE_FASTPATH=1`) omits (`Diff: {'size', 'price', 'source'}`).
  3. **Non-ASCII >16-byte `symbol` crash (`KeyError: 'sym'`) in `_fastpath_c.c` (`_fastpath_c.c:349-353, 425` vs `shm.py:298, 313`):**
     - `_fastpath_c.c:425` encodes `symbol` as UTF-8 (`PyUnicode_AsUTF8String`), `fastpath.c:1550` truncates to 16 bytes (splitting multi-byte UTF-8 sequences), and `_fastpath_c.c:352` decodes via `PyUnicode_FromString(sym_str)` inside `SET_NEW_ITEM`, which ignores `NULL` on `UnicodeDecodeError` and returns a partial `dict` missing `'sym'`.
     - Empirical probe: `w.write_tick(2, 'A'*15 + '\u20ac' + 'B', 'DATABENTO', 20.0, 1.0)` followed by `r.read_slot(2)['sym']` failed with `KeyError: 'sym'` under fastpath ON, whereas `seq=1` (which fell back to pure Python!) returned `'AAAAAAAAAAAAAAA?'`.
  4. **First-tick `seq=1` C fastpath silent fallback (`fastpath.c:1538-1539` & `shm.py:502-525`):**
     - `fastpath_shm_write_tick_v3` requires `seq == head` (returning `-2` otherwise). Because `SHMWriter` initializes `head=0` and callers typically start at `seq=1`, empirical probe confirmed `native_shm_write_tick(..., seq=1, ...)` returns `False` when `head=0`, silently falling back to pure Python `struct.pack_into` for `seq=1` before using C fastpath for `seq >= 2`.

### 7. `"DATABENTO"` Round-Trip & Safe Rejection of Invalid/Spoofed Sources — **PARTIALLY VERIFIED**
- **Verified (`SHMWriter` / `SHMReader`):**
  - `"DATABENTO"` maps to `"@MDRP001"` on the wire and decodes back to `"DATABENTO"` identically with fastpath ON and OFF (`test_observer_shm_10000_events_five_venues_databento_parity[False/True]`: `2,000/2,000` `"DATABENTO"` events, `0` gaps).
  - Unregistered >8-byte sources (e.g., `"UNKNOWN_LONG_SOURCE"`, lowercase `"databento"`), non-ASCII sources, and `@MDRP*` reserved prefixes (`"@MDRP001"`, `"@MDRPXYZ"`) raise `ValueError` in `encode_shm_source()` (`test_shm_source_rejects_unregistered_and_reserved_prefix`).
  - `SHMWriter.write_depth()` hardcodes `"DEPTH"` (5 ASCII bytes).
- **Gap (Direct `fastpath` C/ctypes Bypass):**
  - Empirical probe confirmed `fastpath.native_shm_write_tick(..., source="@MDRP001")` returns `True` without raising `ValueError`, allowing wire-prefix spoofing (`SHMReader.read_slot` then decodes `"@MDRP001"` as `"DATABENTO"`), and `source="DATABENTO"` silently truncates to `"DATABENT"`.

### 8. Slot Size (`128`), Header Size (`128`), Version (`3`), Alignment, and ABI Compatibility — **VERIFIED**
- **Source & Empirical Verification:**
  - `src/mdrap/shm.py:130-168`: `MAGIC == b"MDRP"`, `VERSION == 3`, `SLOT_SIZE == 128`, `HEADER_SIZE == 128`, `HEADER_LINE1_STRUCT.size == 64`, `HEADER_LINE2_STRUCT.size == 64`, `SLOT_STRUCT.size == 128`, `PAYLOAD_STRUCT.size + 8 == 128`.
  - `src/mdrap/fastpath.c:1389, 1471-1514`: `_Static_assert(sizeof(NativeShmSlot) == 128)`, `_Static_assert(sizeof(ShmSlotV3) == 128)`, `SHM3_HDR_SIZE == 128u`, `SHM3_SLOT_SIZE == 128u`, `SHM3_VERSION == 3u`, and `shm3_geometry_ok()` enforces 8-byte buffer alignment (`((uintptr_t)buf & 7u) != 0u`).
  - `src/mdrap/fastpath.py:1970-2023`: `ctypes.sizeof(NativeShmSlot) == 128`, `ctypes.sizeof(NativeShmSlotV3) == 128`.
  - `test_seqlock_struct_sizes_and_alignments` in `tests/test_phase9_native_memory_safety.py` passed.

---

## Reproducible Test & Probe Ledger

All commands executed read-only on Windows (`win32`, Python `3.13.1`) without modifying any source or test files:

1. **Observer SHM & Resilience Suite (Native C Fastpath Enabled):**
   - Command: `pytest external_sidecar/mdrap_observer/tests/test_observer_shm.py external_sidecar/mdrap_observer/tests/test_observer_resilience.py -v --tb=short`
   - Result: **`15 passed, 1 warning in 9.59s`** (0 failed, 0 skipped).
2. **Observer SHM & Resilience Suite (`MDRAP_DISABLE_FASTPATH=1`):**
   - Command: `$env:MDRAP_DISABLE_FASTPATH="1"; pytest external_sidecar/mdrap_observer/tests/test_observer_shm.py external_sidecar/mdrap_observer/tests/test_observer_resilience.py -v --tb=short`
   - Result: **`15 passed, 1 warning in 8.45s`** (0 failed, 0 skipped).
3. **Core SHM, Fastpath, Sidecar Integration & Native Memory Safety Suite (Native C Fastpath Enabled):**
   - Command (run in two batches):
     - `pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_phase9_native_memory_safety.py -v --tb=short` -> **`44 passed, 1 warning in 6.85s`**
     - `pytest tests/test_fastpath.py tests/test_sidecar_integration_v607.py -v --tb=short` -> **`18 passed, 1 warning in 3.04s`**
   - Combined Result: **`62 passed`** (0 failed, 0 skipped).
4. **Core SHM, Fastpath, Sidecar Integration & Native Memory Safety Suite (`MDRAP_DISABLE_FASTPATH=1`):**
   - Command: `$env:MDRAP_DISABLE_FASTPATH="1"; pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_phase9_native_memory_safety.py tests/test_fastpath.py tests/test_sidecar_integration_v607.py -v --tb=short`
   - Result: **`59 passed, 3 skipped, 1 warning in 6.33s`** (0 failed; skipped: `test_native_c_library_loaded`, `test_sbe_bounds_checking_truncated_and_corrupt`, `test_fastpath_evaluate_batch_scratch_reuse`).
   - *Shell Note:* `cmd /c "set MDRAP_DISABLE_FASTPATH=1 && ..."` with a space before `&&` sets `MDRAP_DISABLE_FASTPATH="1 "` (trailing space), which does **not** match `("1", "true", "yes", "on")` in `src/mdrap/fastpath.py:218-223`, silently leaving C fastpath active; PowerShell `$env:MDRAP_DISABLE_FASTPATH="1"` (or `set VAR=1&&` without a space) must be used.
7. **Adversarial Python Probes (all reproduced directly):**
   - `native_shm_write_tick(..., seq=1)` when `head=0` -> `False` (`seq=0` -> `True`).
   - `write_depth` read parity: C keys include `{'price', 'size', 'source'}` omitted by pure Python.
   - Non-ASCII >16-byte symbol (`'A'*15 + '\u20ac' + 'B'`) at `seq=2`: `r.read_slot(2)['sym']` raised `KeyError: 'sym'` with fastpath ON (`seq=1` returned `'AAAAAAAAAAAAAAA?'`).
   - Direct `native_shm_write_tick(..., source='DATABENTO')` truncated to `'DATABENT'`; `source='@MDRP001'` accepted and decoded as `'DATABENTO'`.
   - All 57 `CANONICAL_SOURCE_TO_WIRE_V3` entries round-tripped identically with fastpath ON and OFF.
   - `ObserverClient` writer pause (`heartbeat - 5s`) -> `connected=False` -> same-epoch resume delivered `[1, 2]` with `reconnect_count=1`; `stop()` under `0.5ms` tick load completed in `0.0007s`.

---

## Timing-Dependent Tests & Platform Assumptions

- **Timing-dependent `time.sleep` assertions:**
  - `test_observer_shm.py`: uses `time.sleep(0.1)`–`0.4` in `test_observer_shm_end_to_end`, `test_observer_shm_ring_wraparound`, `test_observer_multiple_concurrent_consumers`, `test_observer_shm_restart_empty_epoch_then_ticks`, `test_observer_shm_reader_races_writer_startup`, and `time.sleep(0.65)` in `test_observer_shm_dead_writer_no_busy_spin` (`cpu_delta < 0.15s`).
  - `test_observer_resilience.py`: uses `asyncio.sleep(0.4)`–`0.8` in TCP tests and `0.02s` polling loops up to `2.0s`/`3.0s` in SHM tests.
  - Under heavy CI CPU contention, fixed `0.1s`–`0.4s` sleeps could become flaky, though `_wait_until(..., timeout=2.0..10.0)` is used on the newer Phase 2 regression tests.
- **Platform coverage:**
  - Windows (`win32`) thoroughly tested.
  - Linux (`/dev/shm` `0600` chmod, `os.fstat(fd).st_nlink == 0` unlink detection) and macOS (`31`-char `shm_open` limit, Darwin `st_nlink` handling) **NOT TESTED** in this audit.
