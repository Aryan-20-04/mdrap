# MDRAP Observer Phase 2 Remediation Report — Agent 1 (SHM Transport, Source Identity & Lifecycle)

**Date:** 2026-11-25  
**Agent:** Agent 1 — SHM Transport, Source Identity and Lifecycle  
**Scope / Assigned Files Modified:**
- `external_sidecar/mdrap_observer/observer/client.py`
- `src/mdrap/shm.py`
- `external_sidecar/mdrap_observer/tests/test_observer_shm.py`
- `external_sidecar/mdrap_observer/tests/test_observer_resilience.py`
- `audit/observer/OBSERVER_AGENT_1_SHM_REMEDIATION.md`

**Invariants Preserved:**
- `HEADER_SIZE == 128`, `SLOT_SIZE == 128`, `VERSION == 3`, `MAGIC == b"MDRP"` unchanged.
- Precompiled native C binaries (`.pyd`/`.dll`/`.so`) untouched.
- 100% parity maintained between native C fastpath and `MDRAP_DISABLE_FASTPATH=1` pure-Python fallback.

---

## 1. Root Causes & Remediations

### Finding A — Dead-Writer Busy-Spin (`observer/client.py`)
- **Root Cause:**
  - `ObserverClient._run_shm()` called `reader.stream(start_seq=start_seq, timeout=0.2)` inside an inner `while self.running:` loop without `writer_dead_timeout`.
  - When `SHMWriter` closed (`epoch_id=0`, `heartbeat_ts=0.0`, or unlinked) or stopped updating heartbeats, `reader.stream()` either yielded `PUBLISHER_DEAD` (where `break` only exited the `for` loop, not the inner `while self.running:` loop) or exited silently with `ReaderState.INVALIDATED` (`reader.shm = None`).
  - The inner `while self.running:` loop immediately re-invoked `reader.stream()` in a tight zero-sleep loop, causing ~96% CPU spin while leaving `client.connected = True`.
- **Remediation:**
  - Added configurable `shm_writer_dead_timeout: float = 2.0` to `ObserverClient.__init__` and `self._stop_event = threading.Event()` for interruptible sleep/shutdown.
  - Passed `writer_dead_timeout=self.shm_writer_dead_timeout` to `reader.stream(...)` and validated `reader.is_writer_alive(...)` on initial attach.
  - Upon `PUBLISHER_DEAD`, `reader.state != ReaderState.ATTACHED`, or `not reader.check_epoch_valid()`, the inner attached loop now breaks cleanly, sets `self.connected = False`, increments `self.reconnect_count` (after initial connection succeeds), closes `reader` in `finally`, and waits using bounded exponential backoff (`0.1s` -> `2.0s`) via `self._stop_event.wait(backoff)` so `stop()` interrupts backoff immediately.
- **Observed Verification Measurement:**
  - Dead-writer CPU probe after `SHMWriter.close()` (`shm_writer_dead_timeout=0.2`): `connected=False`, `reconnect_count=4`, `wall=0.6505s`, `cpu=0.0000s` (well below the `< 0.15s` threshold).
  - `test_observer_shm_dead_writer_no_busy_spin` and `test_shm_client_stale_heartbeat_recovery_and_interruptible_stop` passed.

---

### Finding B — Publisher Restart Initial-Tick Loss (`src/mdrap/shm.py`, `observer/client.py`)
- **Root Cause:**
  1. `SHMReader.stream()` jumped to `curr_seq = self.read_latest_seq()` (`head - 1`) after `_reattach()`, discarding all retained ticks `earliest..head-2` written before reattach; and on in-place epoch change set `curr_seq = 0`, stalling forever if the writer started at `seq=1` (slot 0 `UNCOMMITTED`).
  2. `ObserverClient._run_shm()` did not track `last_epoch_id`; after a publisher restart with a new `epoch_id`, it could resume with stale `last_seq` from the dead epoch or skip retained backlog via `read_latest_seq()`.
  3. `SHMWriter.__init__()` wrote `Cache Line 1` (`MAGIC`, `epoch_id`) before `Cache Line 2` (`heartbeat_ts`), creating a startup race window where a concurrently attaching reader observed `MAGIC == b"MDRP"` with `heartbeat_ts == 0.0` (false `PUBLISHER_DEAD`) or uninitialized slots.
- **Remediation:**
  - Added `SHMReader._find_first_committed_seq(start, head)` and `SHMReader.earliest_available_seq(record_overrun=False)`:
    - `head == 0` -> returns `0`.
    - `head > 0` -> computes `oldest_ring_seq = max(0, head - self.slot_count)`, advances past leading `UNCOMMITTED` slots (e.g., writers starting at `seq=1`), and when `record_overrun=True` and `oldest_ring_seq > 0`, records `total_laps`, `skipped_ticks`, `last_lap_seq`, and `last_lap_ts` in `self.overrun_stats`.
  - Updated `SHMReader._reattach()` and all three epoch-transition paths in `SHMReader.stream()` (startup reattach, in-memory epoch change with Header Line 1 refresh, and mid-stream reattach) to resume from `earliest_available_seq(record_overrun=True)` instead of `read_latest_seq()`.
  - Updated `SHMReader.stream()` so that if `curr_seq == 0` and `head > 1` with slot 0 `UNCOMMITTED`, it advances to the first committed slot (`seq=1`) instead of spinning indefinitely on `seq=0`.
  - Updated `SHMWriter.__init__()` to enforce `epoch_id != 0`, poison `epoch_id = 0` and `head = 0` first on segment reuse, clear slots, write `Cache Line 2` (`heartbeat_ts = now`) before `Cache Line 1`, and guarded `SHMReader.__init__()` against `epoch_id == 0`.
  - Updated `ObserverClient._run_shm()` to track `last_epoch_id`, reset `last_seq` and start from `reader.earliest_available_seq(record_overrun=True)` on new epochs, and accumulate `shm_overrun_laps` / `shm_skipped_ticks` across reconnections.
- **Regression Tests Added (all 5 scenarios passing):**
  1. `test_observer_shm_restart_fully_retained_backlog` (10 ticks written on epoch 2 before/during reattach -> all 10 delivered).
  2. `test_observer_shm_restart_partially_overwritten_backlog` (`slot_count=16`, 25 ticks written -> retained 16 `[10..25]` delivered, `shm_overrun_laps >= 1`, `shm_skipped_ticks >= 10`).
  3. `test_observer_shm_restart_empty_epoch_then_ticks` (`head == 0` on restart, then `seq=1..5` arrive cleanly).
  4. `test_observer_shm_multiple_consecutive_epoch_transitions` (`epoch1 -> epoch2 -> epoch3`).
  5. `test_observer_shm_reader_races_writer_startup` (`ObserverClient` started before `SHMWriter` attaches cleanly and receives `seq=1..10`).

---

### Finding C — Eight-Byte Source Truncation (`src/mdrap/shm.py`)
- **Root Cause:**
  - SHM v3's 128-byte slot layout reserves 8 ASCII bytes for `source`. `"DATABENTO"` (9 bytes) and other institutional/test >8-byte sources were silently truncated (`b[:8]`) to `"DATABENT"`, breaking downstream venue matching in `ObserverState.process_event()` where `"DATABENTO"` is expected verbatim.
- **Remediation:**
  - Added explicit, collision-free `CANONICAL_SOURCE_TO_WIRE_V3` and `WIRE_TO_CANONICAL_SOURCE_V3` registries in `src/mdrap/shm.py` using reserved 8-char printable ASCII tokens (`"@MDRP001"` -> `"DATABENTO"`, plus all repo >8-byte institutional/test sources including `"COINBASE_PRO"`, `"NASDAQ_ITCH"`, `"NASDAQ_ITCH50"`, `"NYMEX_FUTURES"`, `"OPRA_CHICAGO"`, `"FEED_ROTATING"`, `"PRIMARY_FEED"`, `"STANDBY_FEED"`, etc.).
  - Added `encode_shm_source()` and `decode_shm_source()`:
    - Sources `<= 8` ASCII bytes not starting with `"@MDRP"` pass through unchanged (zero overhead).
    - Literal inputs starting with `"@MDRP"` raise `ValueError` to prevent wire-token spoofing/collision.
    - Unregistered `> 8`-byte or non-ASCII sources raise `ValueError` (never silently truncated or coerced).
  - Applied `encode_shm_source(source)` in `SHMWriter.write_tick()` BEFORE `native_shm_write_tick` and pure-Python packing, and `decode_shm_source(...)` in `SHMReader.read_slot()` AFTER `native_shm_read_slot` and pure-Python unpacking.
- **Regression Tests Added:**
  - `test_observer_shm_10000_events_five_venues_databento_parity[False]` & `[True]`: 10,000/10,000 events across `BINANCE`, `KRAKEN`, `COINBASE`, `DATABENTO`, `ITCH_SBE` received by `ObserverState`, exact `"DATABENTO"` identity preserved (`2,000/2,000` per venue), `0` stream gaps, `0` feed gaps, identical parity with fastpath enabled and disabled.
  - `test_shm_source_rejects_unregistered_and_reserved_prefix`: verifies `ValueError` on unregistered >8-byte source and `@MDRP*` spoofed inputs, and exact `"DATABENTO"` round-trip.

---

## 2. Exact Verification Commands & Observed Results

1. **Observer SHM & Resilience Suite (Native C Fastpath Enabled):**
   ```powershell
   pytest external_sidecar/mdrap_observer/tests/test_observer_shm.py external_sidecar/mdrap_observer/tests/test_observer_resilience.py -v --tb=short
   ```
   - **Result:** `15 passed, 1 warning in 9.06s` (0 failed, 0 skipped).

2. **Observer SHM & Resilience Suite (Pure-Python Fallback `MDRAP_DISABLE_FASTPATH=1`):**
   ```powershell
   $env:MDRAP_DISABLE_FASTPATH="1"; pytest external_sidecar/mdrap_observer/tests/test_observer_shm.py external_sidecar/mdrap_observer/tests/test_observer_resilience.py -v --tb=short
   ```
   - **Result:** `15 passed, 1 warning in 9.41s` (0 failed, 0 skipped).

3. **Core SHM, Integration, Memory Safety & Fastpath Suite (Native C Fastpath Enabled):**
   ```powershell
   pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_sidecar_integration_v607.py tests/test_phase9_native_memory_safety.py tests/test_fastpath.py -v --tb=short
   ```
   - **Result:** `62 passed, 1 warning in 6.83s` (0 failed, 0 skipped).

4. **Core SHM, Integration, Memory Safety & Fastpath Suite (Pure-Python Fallback `MDRAP_DISABLE_FASTPATH=1`):**
   ```powershell
   $env:MDRAP_DISABLE_FASTPATH="1"; pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_sidecar_integration_v607.py tests/test_phase9_native_memory_safety.py tests/test_fastpath.py -v --tb=short
   ```
   - **Result:** `59 passed, 3 skipped, 1 warning in 9.53s` (0 failed; the 3 skipped tests are C-library-specific tests in `test_phase9_native_memory_safety.py` and `test_fastpath.py` that skip cleanly when native fastpath is disabled).

5. **Dead-Writer CPU Spin Probe (`0.65s` wall after `SHMWriter.close()`):**
   - **Result:** `connected=False reconnect_count=4 wall=0.6505s cpu=0.0000s`.
