# MDRAP Observer — Transport, Health, and Failure-Recovery Report

**Date:** 2026-11-24  
**Verified Platform:** `Windows-11-10.0.26200-SP0 AMD64`, Python `3.13.1`  
**Transports Tested:** Loopback TCP (`127.0.0.1`) and Windows Named Shared Memory (`multiprocessing.shared_memory`)  

---

## 1. TCP Transport Verification (`VERIFIED` on Windows 11)

Verified via `test_observer_e2e.py`, `test_observer_resilience.py`, `verify_observer_transport_recovery.py`, and `verify_observer_recovery_focused.py`:

| Scenario | Observed Result | Classification |
| :--- | :--- | :--- |
| **Connect, Subscribe, Delivery, Continuity** | 3 consecutive start/deliver(20 ticks)/stop cycles delivered 20/20 events each with `stream_health.gaps == 0` and `health["BINANCE"].gaps == 0`. `127.0.0.1` loopback only. | **VERIFIED** |
| **Backpressure & Slow Reader Eviction** | Stalled `StreamClient` with throttled `sess.queue(maxsize=3)` and `max_dropped_ticks=5` triggered deterministic daemon eviction: `dropped_ticks=5`, `active_clients=0`. | **VERIFIED** |
| **Mid-Stream Disconnect & Reconnect** | Stopping `MarketDataDaemon` `d1` dropped `client.connected` to `False`; starting `d2` on the same port restored `client.connected == True` and delivered all 10 post-restart events (`total_evts=20`). Note: `client.reconnect_count` reached `2` (counts both failed attempts and successful reconnection). | **VERIFIED** |
| **Malformed TCP Frames** | `CORRUPTED_RAW_BYTES_NOT_JSON` frames skipped cleanly inside `StreamClient.stream()` without terminating `ObserverClient` (`test_client_malformed_event_resilience`). | **VERIFIED** |
| **Repeated Startup/Shutdown** | Clean thread exit (`join(timeout=2.0s)`) and socket close across repeated cycles. | **VERIFIED** |

---

## 2. Shared-Memory (SHM) Transport Verification (`PARTIALLY VERIFIED` on Windows 11; `NOT VERIFIED` on macOS/Ubuntu)

Verified via `test_observer_shm.py`, `verify_observer_transport_recovery.py`, and `run_longer_soak_and_history_check.py`:

### 2.1 Verified Behaviors
- **Reader Attachment & Multi-Consumer SPMC:** Attached to `SHMWriter` v3 ring buffers (`slot_count=64`, `256`, `4096`) and delivered 100% of events concurrently to 2 independent `ObserverClient` consumers (`test_observer_multiple_concurrent_consumers`). **VERIFIED** (Windows 11).
- **Clean SHM Soak (`<= 8`-char venues):** 10,000 events (`BINANCE`, `COINBASE`, `KRAKEN`, `ITCH_SBE`) delivered `10,000 / 10,000` (`100.0%`) with `stream_health.gaps == 0` in `0.95s`. **VERIFIED** (Windows 11).
- **Overrun Detection (`SHMReader` direct):** Writing 50 ticks on a 16-slot ring while reader held `start_seq=1` detected `skipped_ticks=43`, `watermark_warnings=5`, and yielded valid slots `44..59`. **VERIFIED** (Windows 11).
- **Cleanup & Unlink:** After `writer2.close()` and `client.stop()`, `SHMReader(name=ring_name)` raised `FileNotFoundError`, confirming segment release on Windows. **VERIFIED** (Windows 11).

### 2.2 Critical SHM Defects Discovered
1. **CPU Tight Spin Loop & Missing Disconnection Signal on Writer Close (`FAILED` / Defect):**
   - **Observed Behavior:** When `SHMWriter.close()` zeroed the epoch (`epoch_id=0`) while `ObserverClient(mode="shm")` was attached:
     - `ObserverClient` consumed **`0.5781s` of CPU time in `0.60s` wall time (~96% single-core busy-spin)**!
     - `client.connected` remained **`True`** and `reconnect_count` remained **`0`**, with `reader_state=ReaderState.REATTACHING`.
     - **Root Cause:** `ObserverClient._run_shm()` (`observer/client.py:92-93`) loops `while self.running: for evt in reader.stream(start_seq=start_seq, timeout=0.2):` without passing `writer_dead_timeout` and without breaking out of the inner loop when `reader.stream()` exits cleanly on invalidated epoch (`reader.state == ReaderState.INVALIDATED`), causing zero-sleep tight polling.
2. **Event Loss Across SHM Publisher Restart (`FAILED` / Defect):**
   - **Observed Behavior:** When `SHMWriter2` restarted with a new epoch (`500460683324943743`) and wrote ticks `seq=1..10` right after creation, `ObserverClient` received only tick `10` (`total_evts` went `10 -> 11`, `latest_price=70010.0`), missing ticks `1..9`.
   - **Root Cause:** `_reattach()` resets `curr_seq = self.read_latest_seq()` inside `SHMReader.stream()`, skipping ticks committed before reattach detects the new segment; and if `reader.stream()` exited before reattaching, `_run_shm()` persisted stale `start_seq=11` from `writer1`.
3. **8-Byte Source Truncation Causes Silent Venue Drop for `"DATABENTO"` (`FAILED` / Defect):**
   - **Observed Behavior:** In a 10,000-event SHM soak across all 5 venues, `"DATABENTO"` (9 bytes) was truncated by `SHMWriter` (`src/mdrap/shm.py:190`) to `"DATABENT"`. Because `"DATABENTO"` is in `VENUES` (`observer/state.py:11`) while `"DATABENT"` is not, `ObserverState.process_event()` silently dropped all 1,250 `"DATABENT"` events (`stream_health.gaps == 1250`).

### 2.3 Platform Support Status
- **Windows 11:** **PARTIALLY VERIFIED** (works cleanly for <=8-char venues while publisher stays alive; fails graceful idle/recovery semantics on publisher death/restart and drops `"DATABENTO"`).
- **macOS:** **NOT VERIFIED** (not executed locally; macOS POSIX SHM naming/unlinking cannot be claimed supported from Windows tests).
- **Ubuntu Linux:** **NOT VERIFIED** (not executed locally).

---

## 3. Exporter & Health Reporting Verification

### 3.1 Controlled JSONL Export & Crash Behavior
- **Controlled 1,000-Event Export (`verify_observer_functional.py`):**
  - Expected: `1,000` · Written: `1,000` · Missing: `0` · Duplicates: `0` · Invalid JSON lines: `0` · Monotonic `ts`: `True`.
  - `events_*.jsonl`: `125,625` bytes (`sha256: 273f98d6d9280eb9...`)
  - `health_*.jsonl`: `422` bytes, `5` valid records (`sha256: 001d3f341e1a974e...`)
- **Queue Saturation (`test_exporter_bounded_queue_drop_tracking`):** Queue capacity `5` with `20` submissions dropped `15` (`dropped_records == 15`) without blocking caller (**VERIFIED**).
- **Write Failure (`verify_observer_functional.py`):**
  - *Note:* Existing `test_observer_export.py::test_exporter_io_error_resilience` actually creates a valid temp directory and **never triggers an `OSError`**.
  - Injecting an unopenable directory path at `exporter.events_file` triggered `[Errno 13] Permission denied` and cleanly incremented `write_errors == 1` without uncaught thread crash (**VERIFIED**).
- **Abrupt Process Termination (`proc.kill()` during CLI `--export`):**
  - Previously flushed lines (`120` lines, `83,190` bytes) parsed as 100% valid JSON (`invalid_truncated=0`).
  - **Persistence Limitation:** `ObserverExporter` uses `flush()` every `flush_interval_s` with **zero `os.fsync()`** and no WAL; records still in `_queue` or OS page cache upon `SIGKILL`/power loss are not crash-durable (**VERIFIED LIMITATION**).

### 3.2 Health Snapshot Path (`PARTIALLY VERIFIED`)
- **Empty Initialization Proof:** Calling `ObserverExporter.start()` without `record_health()` creates a `0`-byte `health_<session>.jsonl` (`health_written == 0`).
- **Real CLI Health Recording (`observer.cli --mode tcp --no-ui --duration 2.0`):**
  - Exit code `0`; generated `events_1795543596.jsonl` (`287` lines) and `health_1795543596.jsonl` (`6` non-empty JSON lines).
  - **Observed Discrepancy:** In CLI mode against `MarketDataDaemon` default simulator (`sim_speed_eps=200.0`), equity simulator ticks had unrecognized sources/symbols, so `venues` reported `"DISCONNECTED"` (`events: 0`) even though `eps` was `140.4`. Furthermore, `cli.py` never calls `state.check_all_stale()` and omits `stream_health.gaps` from its snapshot schema.

---

## 4. Failure & Recovery Matrix

| Scenario | Observed Outcome | Recovery Behavior |
| :--- | :--- | :--- |
| **1. Publisher stops unexpectedly (TCP)** | `client.connected -> False` | **Automatic backoff reconnect loop** (`0.2s..3.0s`) until daemon returns |
| **2. Publisher stops unexpectedly (SHM)** | `epoch=0`; client enters ~96% CPU tight spin; `connected` stays `True` | **Fails to detect cleanly / spins** (`FAILED`) |
| **3. Publisher restarts with new epoch (TCP)** | Client reconnects; subsequent events delivered; `resets` tracked when seq rewinds | **Automatic recovery** |
| **4. Publisher restarts with new epoch (SHM)** | Reattaches via `_reattach()`, but skips pre-reattach ticks (`1..9` missed, only `10` delivered) | **Partial recovery with initial tick loss** |
| **5. Temporary TCP disconnect** | Reconnects automatically, `reconnect_count` incremented (`+= 2` per cycle) | **Automatic recovery** |
| **6. Slow reader (TCP / SHM)** | TCP: daemon evicts after `max_dropped_ticks`; SHM: `SHMReader` tracks `skipped_ticks` & skips ahead | **Fails safely / sheds load** (with loss telemetry) |
| **7. Queue saturation (`ObserverExporter`)** | `record_event()` drops via `queue.Full`, increments `dropped_records` | **Fails safely without blocking hot path** |
| **8. Malformed input (TCP & State)** | Non-JSON skipped; bad state dicts ignored (except `float("inf")` ask & negative microprice sizes) | **Partial safe handling** |
| **9. Exporter write failure** | Catches `OSError`, increments `write_errors`, avoids crash | **Fails safely (telemetry halted on open failure)** |
| **10. Observer clean & repeated CLI shutdown** | Clean thread join, file flush/close, exit code `0` | **Automatic clean shutdown** |
