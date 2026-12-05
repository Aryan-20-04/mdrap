# MDRAP Observer Phase 3 Independent Audit — Agent 3 (CLI, Exporter & Persistence)

**Auditor:** Agent 3 — CLI, Exporter, and Persistence Auditor  
**Date:** 2026-11-25  
**Platform Verified:** Windows 11 (`Python 3.13.1`, `pytest 9.2.0`), local loopback only  
**Untested Platforms:** Linux and macOS (`NOT TESTED` locally)  
**Governance Compliance:** Read-only audit. **Zero source, test, or documentation files modified** outside this report. No live market feeds, no broker/exchange/order-routing connections, no deployment, no git commits/pushes.

---

## 1. Executive Summary & Classification Matrix

| # | Requirement | Classification | Summary of Empirical Findings |
| :--- | :--- | :--- | :--- |
| **1** | `check_all_stale()` is called at the correct refresh cadence and does not block event processing (incl. thread safety) | **FAILED** | `cli.py:108` calls `state.check_all_stale()` every `--refresh` (`0.5s` default) without blocking `ObserverIngressWorker`, **but** `ObserverState` (`state.py:610`) holds **no locks**. Reproducible cross-thread `RuntimeError` crashes occur when `cli.py` main thread reads `build_health_snapshot()` / `get_throughput_eps()` concurrently with `state.process_event()` (`RuntimeError: dictionary changed size during iteration` in `VenueHealth.channels`, `RuntimeError: deque mutated during iteration` in `_event_timestamps`), plus a check-then-act race on `vh.status`. |
| **2** | Health snapshots include the documented stream, venue, sequence, and exporter fields | **PARTIALLY VERIFIED** | `build_health_snapshot()` (`cli.py:18-56`) emits all 6 `stream` keys, 11 `venues[v]` keys, and 3 `exporter_*` keys matching `OBSERVER_AGENT_3_CLI_EXPORTER_REMEDIATION.md` and `test_observer_e2e.py`. However, `venues[v]["reconnects"]` reads `VenueHealth.reconnects` (`state.py:442`), which is **never incremented anywhere** (`ObserverClient.reconnect_count` is unwired), `invalid_numeric_events` / `degraded_resets` / `exporter_health_written` / `exporter_queue_size` are omitted, and `README.md` lacks a field-by-field schema. |
| **3** | Health JSONL records accurately represent stale status and recovery | **VERIFIED** | Verified in `test_cli_health_snapshot_and_stale_transition` (`CONNECTED -> STALE`) and confirmed in an independent live-daemon probe showing full `DISCONNECTED -> CONNECTED -> STALE -> CONNECTED -> STALE` transitions in `health_*.jsonl`. Nuance: any inbound venue packet (including duplicate/OOO/invalid-numeric/non-core) resets `status` to `"CONNECTED"` because `update_sequence()` runs before rejection filters (`state.py:791-814`), and transport drops only reach `"STALE"`, never `"DISCONNECTED"`. |
| **4** | Open, write, flush, and fsync failures are handled without silently claiming successful persistence | **PARTIALLY VERIFIED** | Open, write, flush, and `os.fsync` `OSError`s are caught, logged, and counted via `write_errors += 1` without leaking handles or crashing; `write()` failures do not increment `events_written`/`health_written`. **Caveats:** (a) `events_written`/`health_written` increment after Python userspace-buffered `fp.write()` *before* `flush()`/`os.fsync()` can fail (Probe 3e: `fsync` `OSError` yields `events_written=1, health_written=1, write_errors=6`); (b) an `events_file` open failure aborts `_writer_loop()` immediately without opening `health_file` while leaving `running=True` until `stop()`; (c) `os.makedirs` in `__init__` (`exporter.py:54`) raises uncaught `OSError` if `output_dir` is an existing file. |
| **5** | Clean shutdown drains and flushes queued events as documented | **PARTIALLY VERIFIED** | Drains and flushes cleanly when total drain time is under `5.0s` (`test_exporter_clean_shutdown_drain`). **Defect:** `ObserverExporter.stop()` (`exporter.py:92`) calls `self._thread.join(timeout=5.0)` on a **`daemon=True`** thread (`exporter.py:61`) and returns silently when the timeout expires. Probe 4 (`100` queued records, `50ms` simulated slow `os.fsync`) returned in `5.01s` with `_thread.is_alive() == True`, `remaining_qsize == 53`, and `events_written == 47`—without warning, exception, or documentation of the `5.0s` ceiling. |
| **6** | Abrupt termination limitations are accurately described | **VERIFIED** | `exporter.py:23-27` and `README.md:33` accurately state that `SIGKILL`, power loss, and hard crashes are **not crash-durable** for in-queue or OS-buffered records even with `fsync_on_flush=True`. Minor note: `cli.py:100` installs a handler only for `SIGINT` (not `SIGTERM`), so `SIGTERM` also bypasses `stop()` and acts as abrupt termination. |
| **7** | Queue bounds and memory growth are characterized honestly | **PARTIALLY VERIFIED** | `ObserverExporter._queue` (`maxsize=10000` default) and non-blocking drop tracking (`dropped_records += 1`) are accurately documented for positive `queue_size`. **Gaps:** (a) `state.py:610` labels `ObserverState` `"bounded"`, whereas `VenueHealth.channels` (`state.py:448,534-540,570-571`) grows **unboundedly as $O(C)$** per `(gateway_id, symbol)`—even for non-core symbols rejected later at `state.py:801` (Probe 5b: `1,000` `ALT*-USD` ticks created `1,000` persistent channel states); (b) `README.md` omits `O(C)` channel growth; (c) `queue_size <= 0` creates an unbounded `queue.Queue(maxsize=0)` (Probe 5a). |
| **8** | Dashboard status does not conceal stale or unhealthy channels | **PARTIALLY VERIFIED** | Both `_render_rich()` and `_render_plain()` highlight `STALE` (`bold yellow` / `STALE (!)`), `DISCONNECTED`, `Age`, and per-venue `Gaps`. **Omissions:** `_render_plain()` omits `stream_health.gaps` entirely; **both** modes omit `vh.invalid_numeric_events`, `vh.stale_epoch_packets`, `vh.duplicates`, `vh.out_of_order`, `vh.feed_resets`, `vh.feed_seq_unavailable`, and `exporter.write_errors`/`dropped_records`; `Reconnects` is permanently `0`; Consolidated NBBO (`state.py:850-880`) blends `STALE` venue quotes without flagging. |

---

## 2. Pytest Baseline Verification

Executed unmodified existing suites in both native C fastpath mode and pure-Python fallback mode (`MDRAP_DISABLE_FASTPATH=1`):

1. **Native fastpath enabled:**
   ```powershell
   pytest external_sidecar/mdrap_observer/tests/test_observer_export.py external_sidecar/mdrap_observer/tests/test_observer_e2e.py -v --tb=short
   ```
   **Result:** `11 passed, 1 warning in 11.00s` (exit code `0`).

2. **Pure-Python fallback (`MDRAP_DISABLE_FASTPATH=1`):**
   ```powershell
   cmd /c "set MDRAP_DISABLE_FASTPATH=1 && pytest external_sidecar/mdrap_observer/tests/test_observer_export.py external_sidecar/mdrap_observer/tests/test_observer_e2e.py -v --tb=short"
   ```
   **Result:** `11 passed, 1 warning in 10.64s` (exit code `0`).

---

## 3. Detailed Adversarial Audit Findings

### Requirement 1 — `check_all_stale()` Cadence, Non-Blocking Execution & Thread Safety (`FAILED`)

- **Cadence & non-blocking ingress (`cli.py:80-120`, `client.py:52`):**
  - `ObserverClient` runs `_run_tcp()` / `_run_shm()` on background thread `ObserverIngressWorker`, invoking `on_event()` (`state.process_event` + `exporter.record_event`).
  - `cli.main()` executes `state.check_all_stale()` at the top of each `while running:` iteration (`cli.py:108`) before `dashboard.render()` (`cli.py:111`) and `build_health_snapshot()` (`cli.py:114`), sleeping `args.refresh` (`0.5s` default) at `cli.py:120`. Thus `check_all_stale()` does not block event ingestion.
  - Minor timing/input caveats: `time.sleep(args.refresh)` is uninterruptible by `SIGINT` (`handle_sigint` at `cli.py:94-96` only flips `running = False`), and `--refresh` / `--stale-threshold` lack validation for `<= 0`.
- **Thread-safety defects (`state.py:448-585, 610, 773, 842, 890`):**
  - Despite `ObserverState`'s docstring claiming `"Thread-safe bounded in-memory market data state engine"` (`state.py:610`), **no synchronization primitive (`threading.Lock` / `RLock`) exists in `state.py`**.
  - **Probe 1a (`channels` dict race):** While a background thread called `state.process_event()` with distinct `(gateway_id, symbol)` pairs and the main thread called `build_health_snapshot(state, exp, t0)` (which evaluates `vh.gaps`, `vh.feed_gaps`, `vh.duplicates`, `vh.out_of_order`, `vh.feed_resets`, `vh.stale_epoch_packets` via `sum(... for ch in self.channels.values())` at `state.py:471,484,497,510,518`), Python immediately raised:
    `[('channels_dict_race', 'RuntimeError', 'dictionary changed size during iteration')]`.
  - **Probe 1b (`_event_timestamps` deque race):** Once `_event_timestamps` reached `maxlen=5000` (`state.py:639`), concurrent `append()` (`state.py:773`) and `get_throughput_eps()` list comprehension (`state.py:890`) raised:
    `[('timestamps_deque_race', 'RuntimeError', 'deque mutated during iteration')]`.
  - **Probe 1c (`trades` deque race):** Tight iteration of `list(state3.trades[asset])[:5]` (`dashboard.py:136`) against concurrent `appendleft` (`state.py:842`) did not trigger `RuntimeError` in 50,000 iterations on CPython 3.13 (`maxlen=50` fits in one deque block under the GIL), though unguarded concurrent access remains structurally unsafe if `max_trades` is increased or under non-GIL builds.
  - **Status check-then-act race (`state.py:559-560` vs `582-584`):** `VenueHealth.check_stale()` evaluates `(time.time() - self.last_seen_ts) > max_stale_s` and then assigns `self.status = "STALE"`. If the worker thread runs `update_sequence()` (`self.last_seen_ts = time.time(); self.status = "CONNECTED"`) between the check and the assignment, `check_stale()` overwrites `"CONNECTED"` back to `"STALE"` until the next packet arrives.

---

### Requirement 2 — Health Snapshot Field Completeness (`PARTIALLY VERIFIED`)

- **Verified schema (`cli.py:18-56`):**
  - Top-level: `uptime` (`float`), `eps` (`float`), `rss_mb` (`float`), `stream` (`dict`), `venues` (`dict` across all 5 `VENUES`), `exporter_events_written` (`int`), `exporter_dropped_records` (`int`), `exporter_write_errors` (`int`).
  - `stream`: `events`, `gaps`, `duplicates`, `out_of_order`, `resets`, `filtered_events`.
  - `venues[<V>]`: `status`, `feed_type`, `events`, `gaps`, `feed_gaps`, `duplicates`, `out_of_order`, `feed_resets`, `stale_epoch_packets`, `feed_seq_unavailable`, `reconnects`.
  - Exporter JSONL wrapper (`exporter.py:84`): `{"type": "health", "data": <snapshot>, "ts": <float>}`.
- **Discrepancies / Gaps:**
  1. **`venues[<V>]["reconnects"]` is dead telemetry:** `Select-String` across `external_sidecar/mdrap_observer/` confirms `VenueHealth.reconnects` (`state.py:442`) is **never incremented anywhere**. Transport-level reconnects are tracked separately in `ObserverClient.reconnect_count` (`client.py:43`), which is never passed into `ObserverState` or `build_health_snapshot()`.
  2. **Omitted diagnostics:** `VenueHealth.invalid_numeric_events`, `degraded_resets`, `epoch_unavailable`, `gateway_unscoped`, `feed_snapshots`, `drops`, as well as `exporter.health_written` and `exporter._queue.qsize()`, are omitted from `build_health_snapshot()`.
  3. **Documentation precision:** `OBSERVER_AGENT_3_CLI_EXPORTER_REMEDIATION.md:20-23` enumerates the exact emitted keys, while `README.md:23` describes them only qualitatively.

---

### Requirement 3 — Health JSONL Stale Status & Recovery (`VERIFIED`)

- **Empirical verification (`Probe 2`):** Ran `observer.cli.main()` against an in-process `MarketDataDaemon` (`--refresh 0.1 --duration 1.4 --stale-threshold 0.3 --no-ui`), holding `KRAKEN` silent (`DISCONNECTED`), activating `COINBASE` (`CONNECTED`), pausing `0.65s` (`STALE`), sending a new `COINBASE` tick (`CONNECTED` recovery), and letting the window expire again (`STALE`).
- **Observed `health_*.jsonl` output:**
  - `CLI rc: 0`, `health records: 15`
  - `KRAKEN` status set across all 15 snapshots: `{'DISCONNECTED'}`
  - `COINBASE` status sequence: `['DISCONNECTED', 'DISCONNECTED', 'DISCONNECTED', 'DISCONNECTED', 'CONNECTED', 'CONNECTED', 'CONNECTED', 'STALE', 'STALE', 'STALE', 'CONNECTED', 'CONNECTED', 'CONNECTED', 'STALE', 'STALE']`
  - Collapsed transitions: **`DISCONNECTED -> CONNECTED -> STALE -> CONNECTED -> STALE`**.
- **Behavioral caveats observed in `state.py`:**
  - `self.health[venue].update_sequence(...)` (`state.py:791`) executes *before* non-core symbol filtering (`state.py:801`), `SequenceDisposition` rejection (`state.py:806-809`), and numeric validation (`state.py:812-814`), so even a rejected/duplicate/invalid-numeric/non-core packet from a venue transitions `STALE -> CONNECTED`.
  - When `ObserverClient` loses its daemon/SHM connection, `VenueHealth.status` transitions `CONNECTED -> STALE` after `stale_threshold_s` rather than returning to `"DISCONNECTED"`.

---

### Requirement 4 — Open, Write, Flush & Fsync Error Handling (`PARTIALLY VERIFIED`)

- **Empirical failure-path probes (`Probes 3a–3e`) & `test_observer_export.py`:**
  - **Probe 3a (`output_dir` is an existing regular file):** `ObserverExporter.__init__` (`exporter.py:54`, `os.makedirs(self.output_dir, exist_ok=True)`) raises uncaught `FileExistsError` before `_writer_loop` is ever started.
  - **Probe 3b (`events_file` open failure while `health_file` is valid):** `_writer_loop()` (`exporter.py:125-133`) catches `OSError`, increments `write_errors` (`1`), closes handles, and **returns immediately** without opening `health_file` (`health_exists=False`). `self.running` stays `True` until `stop()` is called; queued records remain in `_queue` (`qsize=6`), `events_written=0`, `health_written=0`, `write_errors=1`, and `stop()` exits cleanly without hanging.
  - **Probe 3c (`health_file` open failure while `events_file` is valid):** `_close_stream(events_fp, "events")` closes `events_fp` cleanly (`events_file_bytes=0`, `events_written=0`, `health_written=0`, `write_errors=1`), preventing handle leaks.
  - **Probe 3d (`health_fp.write()` raises `OSError`):** `health_written=0`, `write_errors=2`; counter does not claim persistence when `write()` throws.
  - **Probe 3e (`os.fsync()` raises `OSError` with `fsync_on_flush=True`):** Observed `events_written=1`, `health_written=1`, `write_errors=6` (periodic flushes + final `_close_stream` flush errors).
- **Remaining subtle defect / caveat:**
  - Because `events_fp` and `health_fp` are Python buffered text files (`open(..., "a", encoding="utf-8")`), `events_written += 1` / `health_written += 1` (`exporter.py:151-155`) execute immediately after `fp.write(line)` copies bytes into Python's 8 KiB userspace buffer—**before** `fp.flush()` or `os.fsync()` validates OS/disk persistence. Thus, on flush/fsync `OSError` (Probe 3e and `test_exporter_midstream_flush_oserror:208`), `events_written` / `health_written` already indicate written records; callers cannot rely on `events_written > 0` alone without also checking `write_errors == 0`.

---

### Requirement 5 — Clean Shutdown Drain & Flush (`PARTIALLY VERIFIED`)

- **What works:** Under normal local I/O, `stop()` sets `self.running = False`, `_writer_loop` drains `while self.running or not self._queue.empty():` (`exporter.py:138`), flushes/fsyncs, and closes both streams (`test_exporter_clean_shutdown_drain`: `200` events + `20` health records drained with `0` errors/drops).
- **Reproducible defect (`Probe 4`):**
  - `ObserverExporter.stop()` (`exporter.py:89-92`) executes `self._thread.join(timeout=5.0)` on a **`daemon=True`** thread (`exporter.py:61`) and returns `None` silently if `_thread.is_alive()` after `5.0s`.
  - **Probe 4 output** (`100` queued records, `flush_interval_s=0.0`, `fsync_on_flush=True`, `50ms` simulated `os.fsync` latency):
    `stop_elapsed=5.01s thread_alive_after_stop= True remaining_qsize= 53 events_written= 47`
  - When `cli.main()` exits after `exporter.stop()` returns on timeout, Python interpreter shutdown kills the daemon thread mid-drain, silently dropping the remaining `53` queued records (and risking truncated lines if mid-write).
  - Neither `exporter.py:20-22` nor `README.md:32` discloses the `5.0s` `join(timeout=5.0)` bound.
  - Minor TOCTOU race: a producer thread passing `if not self.running:` (`exporter.py:66,81`) just before `stop()` sets `self.running = False` can call `self._queue.put_nowait(record)` after `_writer_loop` observes `self._queue.empty()` and exits.

---

### Requirement 6 — Abrupt Termination Limitations (`VERIFIED`)

- `exporter.py:23-27` and `README.md:33` explicitly and accurately document that abrupt termination (`SIGKILL`, power loss, hard crash) is **not crash-durable** for in-queue or OS page-cache-buffered records, even when `fsync_on_flush=True`.
- Minor operational note: `cli.py:100` registers a graceful shutdown handler only for `signal.SIGINT`, not `signal.SIGTERM`. On `SIGTERM`, the `finally:` block (`cli.py:122-126`) does not execute, so `SIGTERM` behaves identically to an abrupt crash with respect to queued/unflushed records.

---

### Requirement 7 — Queue Bounds & Memory Growth Characterization (`PARTIALLY VERIFIED`)

- **Exporter queue bounds (`exporter.py:28-29, 46, 75-87`):**
  - For `queue_size > 0` (default `10000`), `self._queue` is strictly bounded in record count and drops excess items non-blockingly (`dropped_records += 1`).
  - **Footgun (`Probe 5a`):** `ObserverExporter(queue_size=0)` silently creates an **unbounded** `queue.Queue(maxsize=0)` (`_queue.maxsize= 0`); no validation rejects `queue_size <= 0`.
- **Unbounded `ObserverState` channel memory (`state.py:448, 528-540, 570-571, 610, 791`):**
  - `state.py:610` inaccurately characterizes `ObserverState` as a `"bounded in-memory market data state engine"`.
  - In reality, `VenueHealth.channels` is an **unbounded `dict[str, ChannelSequenceState]`** keyed by `f"{gateway_id or 'default'}:{symbol or 'ALL'}"`, populated at `state.py:791` *before* non-core symbol filtering at `state.py:801`.
  - **Probe 5b:** Sending `1,000` distinct non-core `ALT*-USD` ticks with `gateway_id=gw{i}` produced `len(st.health['BINANCE'].channels) == 1000` (confirming $O(C)$ unbounded growth as previously measured in `OBSERVER_PERFORMANCE_AND_MEMORY_REPORT.md` Section 3).
  - `README.md` documents the bounded exporter queue (`10000`) but **does not mention** the unbounded $O(C)$ growth in `ObserverState` `VenueHealth.channels`.

---

### Requirement 8 — Dashboard Visibility of Stale & Unhealthy Channels (`PARTIALLY VERIFIED`)

- **What is clearly visible (`Probe 6`, `dashboard.py:48-183`):**
  - `_render_rich()` displays `Stream Gaps` in the header (`bold red` when `> 0`), and displays per-venue `Status` (`CONNECTED` green, `STALE` yellow, `DISCONNECTED` red), `Events`, `Gaps` (`vh.gaps`), and `Age`.
  - `_render_plain()` displays `Status: STALE (!)` / `CONNECTED` / `DISCONNECTED`, `Events`, `Gaps` (`vh.gaps`), and `Age`.
- **Unhealthy states concealed or omitted (`Probe 6`):**
  1. **`_render_plain()` omits `stream_health.gaps` completely:** With `st_dash.stream_health.gaps = 7`, Rich rendered `Stream Gaps: 7` in its header, whereas `_render_plain()` (`dashboard.py:169`) printed only `Mode`, `Uptime`, `EPS`, and `RSS`—concealing transport-level stream gaps in non-Rich environments.
  2. **Omitted integrity/persistence diagnostics in BOTH modes:** With `BINANCE.invalid_numeric_events = 9`, `stale_epoch_packets = 5`, `duplicates = 2`, and `stream_health.duplicates = 3`, `out_of_order = 2`, **none** of these counters appear in either `_render_rich()` or `_render_plain()`. Likewise, `ObserverDashboard` receives no reference to `ObserverExporter`, so `exporter.write_errors` and `exporter.dropped_records` are never surfaced on the UI.
  3. **Hardcoded-zero `Reconnects` column (`dashboard.py:98,118`):** `_render_rich()` displays `vh.reconnects`, which is permanently `0` because `VenueHealth.reconnects` is never updated.
  4. **NBBO includes stale quotes (`state.py:850-880`):** `get_consolidated_nbbo()` aggregates bids/asks from `STALE` venues alongside `CONNECTED` venues without excluding or marking stale contributors in the NBBO table.
  5. **Minor doc drift:** `README.md:24` claims `"In-place Rich terminal dashboard rendering at up to 10 Hz with zero flicker"`, whereas `dashboard.py:155,163` spawns `os.system("cls" if os.name == "nt" else "clear")` on every render.

---

## 4. Untested / Out-of-Scope Areas (`NOT TESTED`)

- **Linux / macOS execution (`NOT TESTED`):** POSIX `SIGKILL`, `SIGTERM`, POSIX `os.fsync` / directory-fsync durability semantics, POSIX `clear`, and file-descriptor exhaustion limits (`EMFILE`) were not tested in this Windows 11 environment.
- **Interactive TTY Rich `SIGINT` behavior (`NOT TESTED`):** Only `--no-ui` CLI execution and mocked `Console(record=True)` / `StringIO` dashboard rendering were exercised.

---

## 5. Recommended Phase 3 Remediations (Advisory)

1. **Add locking or immutable snapshots in `ObserverState` (`state.py`):** Guard `VenueHealth.channels`, `vh.status`/`last_seen_ts`, `_event_timestamps`, `trades`, and `quotes` with an `RLock` (or snapshot copies under lock) to eliminate `RuntimeError` crashes during concurrent `build_health_snapshot()` / `dashboard.render()`.
2. **Make `ObserverExporter.stop()` honest (`exporter.py`, `README.md`):** Either remove/increase the `5.0s` timeout (or expose `stop(timeout_s: Optional[float] = ...)` returning `bool` drained status and logging an error if `_thread.is_alive()`), and document the timeout behavior explicitly. Guard `queue_size <= 0`.
3. **Clarify buffered `write()` vs `flush()`/`fsync()` telemetry (`exporter.py`):** Consider counting `events_written`/`health_written` upon successful flush (or documenting clearly that `*_written` counts buffered `write()` calls and must be paired with `write_errors == 0`), and surface `exporter.write_errors`/`dropped_records` in `ObserverDashboard` + `cli.py`.
4. **Fix Dashboard & Telemetry gaps (`dashboard.py`, `cli.py`, `state.py`):** Add `Stream Gaps` to `_render_plain()`; surface `invalid_numeric_events`, `stale_epoch_packets`, and `duplicates`/`out_of_order` (or an aggregated anomaly count); wire `ObserverClient.reconnect_count` (or drop the dead `Reconnects` column); document `O(C)` `VenueHealth.channels` growth (or bound/evict non-core channels).
