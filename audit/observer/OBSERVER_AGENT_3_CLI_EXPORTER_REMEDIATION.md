# MDRAP Observer Phase 2 Remediation Report — Agent 3 (CLI Health Reporting, Exporter Durability Contract & I/O Error Tests)

## Scope & Modified Files
Only files assigned to Agent 3 were modified:
- `external_sidecar/mdrap_observer/observer/cli.py`
- `external_sidecar/mdrap_observer/observer/dashboard.py`
- `external_sidecar/mdrap_observer/observer/exporter.py`
- `external_sidecar/mdrap_observer/README.md`
- `external_sidecar/mdrap_observer/tests/test_observer_export.py`
- `external_sidecar/mdrap_observer/tests/test_observer_e2e.py`
- `audit/observer/OBSERVER_AGENT_3_CLI_EXPORTER_REMEDIATION.md`

---

## 1. Priority 6 — CLI Health Reporting & Dashboard Staleness Visibility

### Changes Implemented
1. **`external_sidecar/mdrap_observer/observer/cli.py`**:
   - Added `state.check_all_stale()` at the start of every monitoring loop iteration in `main()`, prior to `dashboard.render()` and health snapshot emission, ensuring silent/idle venues transition from `"CONNECTED"` to `"STALE"` once `stale_threshold_s` elapses.
   - Extracted `build_health_snapshot(state, exporter, start_time)` to emit full stream, venue, and exporter telemetry:
     - `stream`: `events`, `gaps`, `duplicates`, `out_of_order`, `resets`, `filtered_events`
     - `venues[<VENUE>]`: `status`, `feed_type`, `events`, `gaps`, `feed_gaps`, `duplicates`, `out_of_order`, `feed_resets`, `stale_epoch_packets`, `feed_seq_unavailable`, `reconnects`
     - Exporter telemetry: `exporter_events_written`, `exporter_dropped_records`, `exporter_write_errors`
   - Updated `main(argv: Optional[list[str]] = None)` to accept explicit `argv`, added optional `--stale-threshold` (default `3.0`), and guarded/restored `SIGINT` signal registration on the main thread.

2. **`external_sidecar/mdrap_observer/observer/dashboard.py`**:
   - Added `_venue_status_style(status)` returning `"bold green"` for `"CONNECTED"`, `"bold yellow"` for `"STALE"`, and `"bold red"` for `"DISCONNECTED"` (or other states).
   - Updated `_render_plain()` to display `"STALE (!)"` and venue age (`Age: <n>s` / `—`) for clear staleness visibility in non-Rich environments.

### Observed Health Snapshot Output
Captured from `observer.cli.build_health_snapshot` after `BINANCE` remained active and `COINBASE` went idle past `stale_threshold_s=0.1` followed by `state.check_all_stale()`:

```json
{
  "uptime": 1.0000033378601074,
  "eps": 19.523252584525583,
  "rss_mb": 41.15234375,
  "stream": {
    "events": 3,
    "gaps": 0,
    "duplicates": 0,
    "out_of_order": 0,
    "resets": 0,
    "filtered_events": 0
  },
  "venues": {
    "BINANCE": {
      "status": "CONNECTED",
      "feed_type": "LIVE",
      "events": 2,
      "gaps": 0,
      "feed_gaps": 0,
      "duplicates": 0,
      "out_of_order": 0,
      "feed_resets": 0,
      "stale_epoch_packets": 0,
      "feed_seq_unavailable": 0,
      "reconnects": 0
    },
    "KRAKEN": {
      "status": "DISCONNECTED",
      "feed_type": "LIVE",
      "events": 0,
      "gaps": 0,
      "feed_gaps": 0,
      "duplicates": 0,
      "out_of_order": 0,
      "feed_resets": 0,
      "stale_epoch_packets": 0,
      "feed_seq_unavailable": 0,
      "reconnects": 0
    },
    "COINBASE": {
      "status": "STALE",
      "feed_type": "LIVE",
      "events": 1,
      "gaps": 0,
      "feed_gaps": 0,
      "duplicates": 0,
      "out_of_order": 0,
      "feed_resets": 0,
      "stale_epoch_packets": 0,
      "feed_seq_unavailable": 0,
      "reconnects": 0
    },
    "DATABENTO": {
      "status": "DISCONNECTED",
      "feed_type": "LIVE",
      "events": 0,
      "gaps": 0,
      "feed_gaps": 0,
      "duplicates": 0,
      "out_of_order": 0,
      "feed_resets": 0,
      "stale_epoch_packets": 0,
      "feed_seq_unavailable": 0,
      "reconnects": 0
    },
    "ITCH_SBE": {
      "status": "DISCONNECTED",
      "feed_type": "LIVE",
      "events": 0,
      "gaps": 0,
      "feed_gaps": 0,
      "duplicates": 0,
      "out_of_order": 0,
      "feed_resets": 0,
      "stale_epoch_packets": 0,
      "feed_seq_unavailable": 0,
      "reconnects": 0
    }
  },
  "exporter_events_written": 0,
  "exporter_dropped_records": 0,
  "exporter_write_errors": 0
}
```

---

## 2. Priority 7 — Exporter Durability Contract & Effective I/O-Error Tests

### Changes Implemented
1. **`external_sidecar/mdrap_observer/observer/exporter.py`**:
   - Added `fsync_on_flush: bool = False` constructor parameter (preserving backward-compatible default `False`). When `True`, `_flush_stream()` and `_close_stream()` invoke `os.fsync(fp.fileno())` after `fp.flush()`.
   - Refactored `_writer_loop()` to flush and close `events_fp` and `health_fp` independently via `_flush_stream()` and `_close_stream()`, preventing an `OSError` on one stream from skipping flush/close on the other or leaking handles (including partial open failures where `events_fp` opens and `health_fp` fails).
   - Handled `OSError` on open, write, flush, fsync, and close cleanly, incrementing `self.write_errors` and continuing subsequent record processing on mid-stream write/flush errors.
   - Documented the **Explicit Durability Contract** in `ObserverExporter` docstring.

2. **`external_sidecar/mdrap_observer/README.md`**:
   - Documented the **Exporter Durability Contract**:
     - Clean shutdown (`stop()`) drains all queued records, flushes both JSONL streams (and calls `os.fsync(fp.fileno())` when `fsync_on_flush=True`), and closes all file handles.
     - Abrupt termination (`SIGKILL`, power loss, hard crash) is **NOT crash-durable** for in-queue or OS-buffered records (even with `fsync_on_flush=True`, in-memory queue items at crash time are lost).
     - Bounded `queue.Queue(maxsize=queue_size)` drops excess records non-blockingly (`dropped_records += 1`).
     - Open/write/flush/fsync/close `OSError` failures increment `write_errors += 1` without crashing or leaking handles.
   - Added explicit note that Lee-Ready trade aggressor classification (`BUY` / `SELL`) in `ObserverState` is a **heuristic estimate** based on top-of-book quote comparison and tick-rule fallback.

3. **`external_sidecar/mdrap_observer/tests/test_observer_export.py`**:
   - Fixed `test_exporter_io_error_resilience` to trigger real `OSError` failures on open (both `events_file` pointing to an existing directory and partial open failure where `health_file` points to an existing directory, verifying `write_errors >= 1` and clean handle closure).
   - Added `test_exporter_midstream_write_oserror`: injects `OSError` on write calls 2 and 3, verifies `write_errors == 2`, `events_written == 4`, `health_written == 2`, and confirms the worker loop continues persisting subsequent records.
   - Added `test_exporter_midstream_flush_oserror`: injects `OSError` on periodic/final `flush()`, verifies `write_errors >= 1` and clean shutdown.
   - Added `test_exporter_fsync_on_flush`: verifies `os.fsync` is invoked when `fsync_on_flush=True` and JSONL records persist cleanly.
   - Added `test_exporter_clean_shutdown_drain`: verifies `stop()` drains 200 events and 20 health snapshots with zero missing, duplicate, or invalid JSONL lines.

4. **`external_sidecar/mdrap_observer/tests/test_observer_e2e.py`**:
   - Added `test_cli_health_snapshot_and_stale_transition`: runs `observer.cli.main()` against a live `MarketDataDaemon`, verifies `health_*.jsonl` contains full `stream`, `venues`, and exporter telemetry fields, and confirms an idle venue (`COINBASE`) transitions from `"CONNECTED"` to `"STALE"`.
   - Added `test_cli_subprocess_emits_health_jsonl`: executes `python -m observer.cli` in a subprocess and verifies valid `health_*.jsonl` creation and schema.
   - Added `test_dashboard_renders_stale_status_clearly`: verifies `_venue_status_style` (`bold green` / `bold yellow` / `bold red`) and Rich + plain rendering of `"STALE"`.

---

## 3. Verification

Command executed after final edits:
```powershell
pytest external_sidecar/mdrap_observer/tests/test_observer_export.py external_sidecar/mdrap_observer/tests/test_observer_e2e.py -v --tb=short
```

Observed Result:
- **11 passed, 1 warning in 10.11s** (exit code `0`)
  - `test_observer_export.py::test_exporter_writes_and_parses_jsonl` — PASSED
  - `test_observer_export.py::test_exporter_bounded_queue_drop_tracking` — PASSED
  - `test_observer_export.py::test_exporter_io_error_resilience` — PASSED
  - `test_observer_export.py::test_exporter_midstream_write_oserror` — PASSED
  - `test_observer_export.py::test_exporter_midstream_flush_oserror` — PASSED
  - `test_observer_export.py::test_exporter_fsync_on_flush` — PASSED
  - `test_observer_export.py::test_exporter_clean_shutdown_drain` — PASSED
  - `test_observer_e2e.py::test_observer_e2e_with_mdrap_daemon` — PASSED
  - `test_observer_e2e.py::test_cli_health_snapshot_and_stale_transition` — PASSED
  - `test_observer_e2e.py::test_cli_subprocess_emits_health_jsonl` — PASSED
  - `test_observer_e2e.py::test_dashboard_renders_stale_status_clearly` — PASSED
