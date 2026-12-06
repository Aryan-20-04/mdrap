# MDRAP Observer — Phase 4 Remaining Limitations & Scope Boundaries

**Audit Date:** 2026-11-25  
**Platform Scope:** **Windows 11 verified. macOS and Ubuntu remain unverified.**

---

## Explicitly Classified Remaining Limitations & Operational Contracts

1. **Untested Operating Systems (`NOT TESTED`):**
   - All Phase 4 native C compilation and pytest/adversarial runs executed strictly on **Windows 11 (`win32`, Python `3.13.1`, GCC `mingw64`)**.
   - **macOS** (Darwin `31`-char `shm_open` limit, `.dylib`/`.so` compilation, BSD signals) and **Ubuntu Linux** (`/dev/shm` `0600` permissions, `os.fstat(fd).st_nlink == 0`, POSIX directory `fsync`) remain **`NOT TESTED`**.

2. **Post-Timeout `ObserverExporter` Worker Lifecycle (`ACCEPTED LIMITATION`):**
   - When `ObserverExporter.stop(timeout_s=..., raise_on_timeout=False)` times out while the background thread is blocked in I/O, `stop()` sets `self.running = False`, leaves the worker alive (`daemon=True`), logs an error, marks `incomplete_shutdown=True`, records `abandoned_on_timeout=remaining_queue`, and returns `drained=False, timed_out=True` (or raises `TimeoutError` if `raise_on_timeout=True`).
   - Because `_writer_loop()` exits only when `not self.running and self._queue.empty()`, if the host Python process continues running and the blocked I/O later unblocks, that daemon worker **continues draining remaining queued items** (`SCEN4` observed `written=10, flushed=10` after timeout), while `abandoned_on_timeout` retains its timeout-time snapshot (`9`) until a subsequent `stop()` observes `drained=True`. Conversely, if the Python process exits immediately after `stop()` returns, Python terminates the daemon thread and those `9` queued records are lost.

3. **Non-Crash-Durable Persistence & Bounded Queue Backpressure (`ACCEPTED LIMITATION`):**
   - `ObserverExporter` enforces bounded memory (`queue_size > 0`), dropping overflow items into `dropped_records`.
   - Even with `fsync_on_flush=True`, abrupt process death (`SIGKILL`, hardware power loss) loses records waiting in `_queue` or OS page cache between flushes. Clean `flush()` / `stop()` does not guarantee `SIGKILL` crash durability.

4. **Channel State Scaling `O(C)` (`ACCEPTED LIMITATION`):**
   - `ObserverState.quotes`, `trades`, `_event_timestamps`, and `VenueHealth.latencies_us` are bounded, whereas `VenueHealth.channels` grows linearly as `O(C)` with distinct `(gateway_id, normalized_asset)` channel keys observed.

5. **Unscoped Sequence-Reset Operational Contract (`ACCEPTED LIMITATION`):**
   - Inferred resets (`seq == 1` when `high_water > 10` -> `DEGRADED_UNSCOPED_RESET`) are permitted **only** on unscoped streams (`epoch_id is None`) whose channel has never observed an `epoch_id`. Epoch-scoped channels reject unscoped `seq=1` as `UNAVAILABLE` and require an advancing `epoch_id` (`cmp > 0`) with explicit `feed_seq` for clean reconnect transitions.

6. **SHM v3 Fixed Wire Geometry & Direct Caller Contracts (`ACCEPTED LIMITATION`):**
   - `VERSION == 3`, `HEADER_SIZE == 128`, `SLOT_SIZE == 128` limit `symbol` to `16` UTF-8 bytes and `source` to `8` ASCII bytes (or registered `@MDRP001`..`@MDRP061` tokens). Unregistered `>8`-byte sources (e.g., if passed to unguarded callers in `src/mdrap/cli/operations.py:1821` or `src/mdrap/replay.py:460`), `@MDRP*` spoof inputs, and `>16`-byte or split UTF-8 symbols fail explicitly (`ValueError` / `-3` / `-4`) rather than silently colliding.
   - Setting `MDRAP_DISABLE_FASTPATH="1"` clears `_NATIVE_LIB` (`HAS_FASTPATH=False`), whereas `_fastpath_c._C_EXT` imports unless `shm.fastpath = None` is set (as done explicitly inside `test_observer_shm.py`).
   - `src/mdrap/` contains retired `.old` Windows build backups (`_fastpath_native.dll.old`, `mdrap-core.exe.old`, `_fastpath_c.cp313-win_amd64.pyd.old`) and `src/` contains stale Oct-2026 `.dll`/`.pyd` copies (shadowed by `src/mdrap/`).

7. **Transport Stream Accounting & Stale NBBO Blending (`ACCEPTED LIMITATION`):**
   - `ObserverState.process_event` updates transport `stream_health` when an outer frame carries a `stream_seq` even if its inner venue payload fails `STALE_EPOCH`/`OUT_OF_ORDER`/`DUPLICATE`, accurately reflecting frame arrival on the broadcast stream while preserving `VenueQuote`, `trades`, `VenueHealth.status` (`STALE`), and `current_epoch_id`.
   - `get_consolidated_nbbo()` continues to consider quotes from venues currently marked `STALE` until overwritten or cleared; per-venue `VenueHealth.drops` and `reconnects` remain `None` (`*_supported=False`) rather than synthesizing per-venue transport counts.
