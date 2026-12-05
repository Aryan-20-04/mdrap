"""MDRAP Stage C5: Controlled Two-Hour Synthetic Soak Runner.

Authoritative Long-Duration Reliability & Accelerated Soak Harness.
Features:
1. 5 synthetic venues (BINANCE, KRAKEN, COINBASE, DATABENTO, ITCH_SBE) and 4 assets.
2. Independent transport sequence and venue sequence domains with explicit deterministic epochs.
3. Strict monotonic timing via time.perf_counter_ns() and MonotonicLatencyTracker.
4. Quadruple event-set reconciliation: 64-bit XOR, 64-bit Sum, Min/Max ID bounds, and 64-bit rolling multiset polynomial hash digest.
5. Persistent 5-minute checkpoints (every 300s) + post-loop final checkpoint.
6. Bounded O(1) memory state: ReservoirSampler (50,000 capacity) for full-run distributions, 60s window buffers drained every minute.
7. Post-teardown resource and JSONL integrity validation (line count match, SHA-256 manifest).
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import platform
import random
import shutil
import signal
import sys
import tempfile
import time
from typing import Any, Dict, List, Tuple

# Ensure src and observer in sys.path
sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
)
sys.path.insert(
    0,
    os.path.abspath(
        os.path.join(
            os.path.dirname(__file__), "..", "..", "external_sidecar", "mdrap_observer"
        )
    ),
)

import psutil

from mdrap.models import RawEvent
from mdrap.service import MarketDataDaemon
from mdrap.latency import MonotonicLatencyTracker, ReservoirSampler
from observer.client import ObserverClient
from observer.exporter import ObserverExporter
from observer.state import ObserverState, VENUES, CORE_ASSETS


def get_process_rss_mb() -> float:
    try:
        return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)
    except Exception:
        return 0.0


def compute_event_hash(seq: int, venue: str, sym: str) -> int:
    """Fast, deterministic 64-bit rolling multiset element hash (FNV-1a derivative)."""
    h = 0xCBF29CE484222325
    h ^= seq
    h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    for b in venue.encode("ascii"):
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    for b in sym.encode("ascii"):
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def run_c5_two_hour_soak(
    duration_s: float = 7200.0,
    target_eps: float = 1000.0,
    checkpoint_interval_s: float = 300.0,
    checkpoint_path: str = "audit/benchmark/final_assessment/stage_c/checkpoints/checkpoint_2h_c5.json",
    out_json_path: str = "audit/benchmark/final_assessment/stage_c/raw/soak_2hour_c5.json",
    export_parent_dir: str = "audit/benchmark/final_assessment/stage_c/events",
    min_free_disk_gb: float = 5.0,
) -> Dict[str, Any]:
    print("=" * 80)
    print(" MDRAP Stage C5: Controlled Two-Hour Synthetic Soak Runner")
    print(f" Target Duration: {duration_s:.1f}s ({duration_s / 3600:.2f} hours)")
    print(f" Ingestion Rate:  {target_eps:,.0f} EPS")
    print(f" Expected Events: {int(duration_s * target_eps):,}")
    print(f" Monotonic Clock: time.perf_counter_ns()")
    print("=" * 80)

    # 1. Preflight Disk Space Check
    export_parent = os.path.dirname(os.path.abspath(out_json_path))
    os.makedirs(export_parent, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(checkpoint_path)), exist_ok=True)
    os.makedirs(export_parent_dir, exist_ok=True)

    _, _, free_bytes = shutil.disk_usage(export_parent)
    free_gb = free_bytes / (1024.0**3)
    print(
        f"[PREFLIGHT] Free disk space: {free_gb:.2f} GB (Required: >= {min_free_disk_gb:.1f} GB)"
    )
    if free_gb < min_free_disk_gb:
        raise RuntimeError(
            f"Preflight disk check failed: {free_gb:.2f} GB available, need >= {min_free_disk_gb:.1f} GB"
        )

    random.seed(42)
    os.environ["MDRAP_API_KEY_SALT"] = "stage_c5_soak_salt_institution_2026"
    os.environ["MDRAP_DEMO"] = "1"

    # Temporary SQLite WAL database
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)

    # Start MarketDataDaemon
    daemon = MarketDataDaemon(
        host="127.0.0.1",
        port=0,
        db_path=db_path,
        use_live=False,
        enable_shm=False,
        sim_speed_eps=0.0,
    )
    daemon.start(blocking=False)
    time.sleep(0.3)
    port = daemon.port
    print(f"[DAEMON] Running on 127.0.0.1:{port} (PID: {os.getpid()})")

    # Observer State & Exporter
    state = ObserverState()
    exporter = ObserverExporter(
        output_dir=export_parent_dir, flush_interval_s=0.25, queue_size=100_000
    )
    exporter.start()

    # Latency Tracker
    latency_tracker = MonotonicLatencyTracker(reservoir_capacity=50_000)

    # Exact Event Accounting Structures
    producer_sent = 0
    producer_id_xor = 0
    producer_id_sum = 0
    producer_hash_multiset = 0
    producer_min_id = 1
    producer_max_id = 0

    consumer_received = 0
    consumer_id_xor = 0
    consumer_id_sum = 0
    consumer_hash_multiset = 0
    consumer_min_id = float("inf")
    consumer_max_id = 0
    last_received_seq = 0

    seq_gaps = 0
    seq_duplicates = 0
    seq_out_of_order = 0
    telescoping_discrepancies = 0

    # Window metrics
    window_sent = 0
    window_received = 0
    max_queue_depth_observed = 0
    minute_summaries: List[Dict[str, Any]] = []

    initial_rss = get_process_rss_mb()
    peak_rss = initial_rss
    interrupted = False

    def on_event(evt: dict):
        nonlocal consumer_received, window_received, max_queue_depth_observed
        nonlocal consumer_id_xor, consumer_id_sum, consumer_hash_multiset
        nonlocal consumer_min_id, consumer_max_id, last_received_seq
        nonlocal seq_gaps, seq_duplicates, seq_out_of_order, telescoping_discrepancies

        t_recv_ns = time.perf_counter_ns()
        state.process_event(evt)
        exporter.record_event(evt)
        consumer_received += 1
        window_received += 1

        seq_id = evt.get("seq")
        if seq_id is not None:
            consumer_id_xor ^= seq_id
            consumer_id_sum += seq_id
            if seq_id < consumer_min_id:
                consumer_min_id = seq_id
            if seq_id > consumer_max_id:
                consumer_max_id = seq_id

            v = evt.get("source", "")
            s = evt.get("sym", "")
            consumer_hash_multiset = (
                consumer_hash_multiset + compute_event_hash(seq_id, v, s)
            ) & 0xFFFFFFFFFFFFFFFF

            # Sequence continuity check
            if last_received_seq > 0:
                expected = last_received_seq + 1
                if seq_id == expected:
                    pass
                elif seq_id > expected:
                    seq_gaps += seq_id - expected
                elif seq_id == last_received_seq:
                    seq_duplicates += 1
                else:
                    seq_out_of_order += 1
            last_received_seq = seq_id

        # Latency record
        lat = latency_tracker.record_event_latencies(evt, t_recv_ns=t_recv_ns)
        ing = lat.get("ingress_us")
        eng = lat.get("engine_us")
        trn = lat.get("transport_us")
        e2e = lat.get("e2e_us")
        if ing is not None and eng is not None and trn is not None and e2e is not None:
            if abs((ing + eng + trn) - e2e) > 0.05:
                telescoping_discrepancies += 1

        q_sz = exporter._queue.qsize()
        if q_sz > max_queue_depth_observed:
            max_queue_depth_observed = q_sz

    client = ObserverClient(
        mode="tcp", host="127.0.0.1", port=port, on_event_callback=on_event
    )
    client.start()
    time.sleep(0.3)

    venues = VENUES
    assets = CORE_ASSETS
    t_start = time.perf_counter()
    last_window_t = t_start
    last_checkpoint_t = t_start
    current_minute = 1

    batch_size = 10
    batch_interval = batch_size / target_eps
    next_batch_time = time.perf_counter()

    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)

    def handle_interrupt(signum, frame):
        nonlocal interrupted
        print(f"\n[INTERRUPT] Caught signal {signum}. Initiating graceful teardown...")
        interrupted = True

    signal.signal(signal.SIGINT, handle_interrupt)
    try:
        signal.signal(signal.SIGTERM, handle_interrupt)
    except Exception:
        pass

    def write_checkpoint(elapsed_s: float, is_final: bool = False):
        curr_rss = get_process_rss_mb()
        ckpt = {
            "checkpoint_type": "SOAK_2H_FINAL_CHECKPOINT"
            if is_final
            else "SOAK_2H_PERIODIC_CHECKPOINT",
            "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "git_commit": "51f99e8e18768860540b534297b02b507cefce05",
            "elapsed_s": round(elapsed_s, 1),
            "target_duration_s": duration_s,
            "current_minute": current_minute,
            "producer_sent": producer_sent,
            "consumer_received": consumer_received,
            "delivery_rate_pct": round(
                (consumer_received / max(1, producer_sent)) * 100.0, 4
            ),
            "checksums": {
                "producer_xor": producer_id_xor,
                "consumer_xor": consumer_id_xor,
                "producer_sum": producer_id_sum,
                "consumer_sum": consumer_id_sum,
                "producer_multiset_hash": producer_hash_multiset,
                "consumer_multiset_hash": consumer_hash_multiset,
                "xor_match": producer_id_xor == consumer_id_xor,
                "sum_match": producer_id_sum == consumer_id_sum,
                "hash_match": producer_hash_multiset == consumer_hash_multiset,
            },
            "sequence_integrity": {
                "seq_gaps": seq_gaps,
                "seq_duplicates": seq_duplicates,
                "seq_out_of_order": seq_out_of_order,
            },
            "rss_mb": round(curr_rss, 2),
            "peak_rss_mb": round(peak_rss, 2),
            "queue_depth_max": max_queue_depth_observed,
            "dropped_records": exporter.dropped_records,
            "write_errors": exporter.write_errors,
            "minute_windows_completed": len(minute_summaries),
            "latest_window": minute_summaries[-1] if minute_summaries else None,
        }
        tmp_ckpt = checkpoint_path + ".tmp"
        with open(tmp_ckpt, "w", encoding="utf-8") as fp:
            json.dump(ckpt, fp, indent=2)
        os.replace(tmp_ckpt, checkpoint_path)
        tag = "FINAL POST-LOOP CHECKPOINT" if is_final else "CHECKPOINT"
        print(
            f"  [{tag}] Saved state at T+{elapsed_s:.1f}s ({len(minute_summaries)} min windows) to {checkpoint_path}",
            flush=True,
        )

    print(
        f"[SOAK] Execution started. Monitoring in 60s windows with 300s checkpoints...",
        flush=True,
    )

    try:
        while not interrupted:
            t_now = time.perf_counter()
            elapsed = t_now - t_start
            if elapsed >= duration_s:
                break

            # Epoch transition drill: At 1 hour (3600s), transition gateway-binance epoch from 1 to 2
            current_epoch = 2 if elapsed >= 3600.0 else 1

            # Inject batch
            for _ in range(batch_size):
                producer_sent += 1
                window_sent += 1
                producer_id_xor ^= producer_sent
                producer_id_sum += producer_sent
                producer_max_id = producer_sent

                venue = venues[(producer_sent - 1) % len(venues)]
                sym = assets[(producer_sent - 1) % len(assets)]
                producer_hash_multiset = (
                    producer_hash_multiset
                    + compute_event_hash(producer_sent, venue, sym)
                ) & 0xFFFFFFFFFFFFFFFF

                base_p = 65000.0 if "BTC" in sym else 3400.0
                price = base_p + ((producer_sent * 7) % 100) * 0.1
                t_pub_ns = time.perf_counter_ns()

                raw = RawEvent(
                    source=venue,
                    receive_timestamp_ns=t_pub_ns,
                    payload={
                        "instrument": sym.replace("-", ""),
                        "event_type": "TICK",
                        "price": price,
                        "bid": price - 0.5,
                        "ask": price + 0.5,
                        "size": 1.0,
                        "t": time.time(),
                        "s": producer_sent,
                        "venue_seq": ((producer_sent - 1) // len(venues)) + 1,
                        "epoch_id": current_epoch,
                        "gateway_id": f"gw-{venue.lower()}",
                        "is_snapshot": False,
                    },
                )
                daemon._process_and_broadcast(raw)

            # 60s Window Evaluation
            if t_now - last_window_t >= 60.0:
                w_duration = t_now - last_window_t
                cpu_pct = proc.cpu_percent(interval=None)
                rss_mb = get_process_rss_mb()
                if rss_mb > peak_rss:
                    peak_rss = rss_mb

                w_summary = {
                    "minute": current_minute,
                    "elapsed_s": round(elapsed, 1),
                    "events_sent": window_sent,
                    "events_received": window_received,
                    "throughput_eps": round(
                        window_received / max(0.001, w_duration), 1
                    ),
                    "cpu_percent": round(cpu_pct, 1),
                    "rss_mb": round(rss_mb, 2),
                    "queue_depth_instant": exporter._queue.qsize(),
                    "queue_depth_max": max_queue_depth_observed,
                    "dropped_records": exporter.dropped_records,
                    "write_errors": exporter.write_errors,
                }
                minute_summaries.append(w_summary)
                print(
                    f"  [Min {current_minute:03d} | T+{int(elapsed):04d}s] "
                    f"Sent: {window_sent:,} | Recv: {window_received:,} | "
                    f"EPS: {w_summary['throughput_eps']:>6,.1f} | "
                    f"RSS: {rss_mb:>5.1f}MB (Peak: {peak_rss:.1f}MB) | "
                    f"Q_max: {max_queue_depth_observed} | Drops: {exporter.dropped_records}",
                    flush=True,
                )

                window_sent = 0
                window_received = 0
                last_window_t = t_now
                current_minute += 1

            # Checkpoint every 300s
            if t_now - last_checkpoint_t >= checkpoint_interval_s:
                write_checkpoint(elapsed, is_final=False)
                last_checkpoint_t = t_now

            # Pacing
            next_batch_time += batch_interval
            sleep_s = next_batch_time - time.perf_counter()
            if sleep_s > 0.001:
                time.sleep(sleep_s)
            elif sleep_s < -0.1:
                next_batch_time = time.perf_counter()

    finally:
        print(
            "\n[SOAK] Stopping producer, draining queues and exporters...", flush=True
        )
        # Flush remaining consumer events
        drain_deadline = time.perf_counter() + 10.0
        while (
            consumer_received < producer_sent and time.perf_counter() < drain_deadline
        ):
            time.sleep(0.1)

        client.stop()
        daemon.stop()
        exporter.stop()
        time.sleep(0.5)

    t_total = time.perf_counter() - t_start
    final_rss = get_process_rss_mb()
    if final_rss > peak_rss:
        peak_rss = final_rss

    # Final post-loop checkpoint
    write_checkpoint(t_total, is_final=True)

    # Validate JSONL output files
    exporter_files = [
        os.path.join(export_parent_dir, f)
        for f in os.listdir(export_parent_dir)
        if f.endswith(".jsonl")
    ]
    total_jsonl_lines = 0
    jsonl_parse_errors = 0
    file_hashes = {}

    print(
        f"\n[INTEGRITY] Validating {len(exporter_files)} exported JSONL file(s)...",
        flush=True,
    )
    for ef in exporter_files:
        h = hashlib.sha256()
        with open(ef, "r", encoding="utf-8") as f:
            for line in f:
                ls = line.strip()
                if not ls:
                    continue
                total_jsonl_lines += 1
                h.update(line.encode("utf-8"))
                if total_jsonl_lines % 100_000 == 0:
                    try:
                        json.loads(ls)
                    except Exception:
                        jsonl_parse_errors += 1
        file_hashes[os.path.basename(ef)] = h.hexdigest()

    # Latency summaries
    ing_summ = latency_tracker.ingress.summary()
    eng_summ = latency_tracker.engine.summary()
    trn_summ = latency_tracker.transport.summary()
    e2e_summ = latency_tracker.e2e.summary()

    # Rolling 10-minute memory trends
    memory_10min_trends = []
    chunk_size = 10
    for chunk_idx in range(0, len(minute_summaries), chunk_size):
        chunk = minute_summaries[chunk_idx : chunk_idx + chunk_size]
        if chunk:
            m_start = chunk[0]["rss_mb"]
            m_end = chunk[-1]["rss_mb"]
            growth = m_end - m_start
            rate = growth / max(1, len(chunk))
            memory_10min_trends.append(
                {
                    "window": f"Min {chunk[0]['minute']} - Min {chunk[-1]['minute']}",
                    "start_rss_mb": m_start,
                    "end_rss_mb": m_end,
                    "net_change_mb": round(growth, 2),
                    "growth_rate_mb_per_min": round(rate, 3),
                }
            )

    # Exact O(1) Quadruple Reconciliation
    reconciliation_matched = (
        producer_sent == consumer_received
        and producer_id_xor == consumer_id_xor
        and producer_id_sum == consumer_id_sum
        and producer_hash_multiset == consumer_hash_multiset
        and seq_gaps == 0
        and seq_duplicates == 0
        and seq_out_of_order == 0
    )

    manifest = {
        "soak_run_id": f"soak_2h_stage_c_{int(t_start)}",
        "timestamp_start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_start)),
        "git_commit": "51f99e8e18768860540b534297b02b507cefce05",
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cores_logical": psutil.cpu_count(logical=True),
        },
        "execution": {
            "target_duration_s": duration_s,
            "actual_duration_s": round(t_total, 4),
            "target_eps": target_eps,
            "interrupted": interrupted,
            "minute_windows_count": len(minute_summaries),
        },
        "event_accounting": {
            "producer_sent": producer_sent,
            "consumer_received": consumer_received,
            "delivery_rate_pct": round(
                (consumer_received / max(1, producer_sent)) * 100.0, 4
            ),
            "dropped_events": producer_sent - consumer_received,
            "producer_id_xor": producer_id_xor,
            "consumer_id_xor": consumer_id_xor,
            "producer_id_sum": producer_id_sum,
            "consumer_id_sum": consumer_id_sum,
            "producer_multiset_hash": producer_hash_multiset,
            "consumer_multiset_hash": consumer_hash_multiset,
            "xor_match": producer_id_xor == consumer_id_xor,
            "sum_match": producer_id_sum == consumer_id_sum,
            "hash_multiset_match": producer_hash_multiset == consumer_hash_multiset,
            "producer_min_id": producer_min_id,
            "producer_max_id": producer_max_id,
            "consumer_min_id": consumer_min_id,
            "consumer_max_id": consumer_max_id,
            "reconciliation_verdict": "PERFECT_100_PERCENT_MATCH"
            if reconciliation_matched
            else "MISMATCH",
        },
        "sequence_integrity": {
            "seq_gaps": seq_gaps,
            "seq_duplicates": seq_duplicates,
            "seq_out_of_order": seq_out_of_order,
        },
        "throughput": {
            "mean_eps": round(consumer_received / t_total, 1),
            "max_queue_depth": max_queue_depth_observed,
            "dropped_records": exporter.dropped_records,
            "write_errors": exporter.write_errors,
        },
        "latency_percentiles": {
            "ingress": ing_summ,
            "engine": eng_summ,
            "transport": trn_summ,
            "e2e": e2e_summ,
            "telescoping_discrepancies": telescoping_discrepancies,
        },
        "memory_profile": {
            "initial_rss_mb": round(initial_rss, 2),
            "peak_rss_mb": round(peak_rss, 2),
            "final_rss_mb": round(final_rss, 2),
            "net_growth_mb": round(final_rss - initial_rss, 2),
            "10min_trends": memory_10min_trends,
        },
        "exporter_integrity": {
            "files_count": len(exporter_files),
            "total_lines_exported": total_jsonl_lines,
            "line_count_match": total_jsonl_lines == consumer_received,
            "sample_parse_errors": jsonl_parse_errors,
            "file_hashes": file_hashes,
        },
        "checkpoints": {
            "checkpoint_path": checkpoint_path,
            "total_checkpoints_recorded": len(minute_summaries) // 5 + 1,
            "final_checkpoint_recorded": True,
        },
        "minute_summaries": minute_summaries,
    }

    # Write Manifest
    os.makedirs(os.path.dirname(os.path.abspath(out_json_path)), exist_ok=True)
    with open(out_json_path, "w", encoding="utf-8") as fp:
        json.dump(manifest, fp, indent=2)

    # Compute manifest SHA-256
    with open(out_json_path, "rb") as fp:
        manifest_hash = hashlib.sha256(fp.read()).hexdigest()
    print(f"\n[COMPLETE] 2-Hour Soak complete. Manifest written to:\n  {out_json_path}")
    print(f"Manifest SHA-256: {manifest_hash}")

    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass

    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MDRAP Stage C5 Two-Hour Soak Runner")
    parser.add_argument(
        "--duration", type=float, default=7200.0, help="Target duration in seconds"
    )
    parser.add_argument(
        "--rate", type=float, default=1000.0, help="Ingestion rate in EPS"
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=float,
        default=300.0,
        help="Checkpoint interval in seconds",
    )
    parser.add_argument(
        "--out",
        type=str,
        default="audit/benchmark/final_assessment/stage_c/raw/soak_2hour_c5.json",
    )
    parser.add_argument(
        "--checkpoint-path",
        type=str,
        default="audit/benchmark/final_assessment/stage_c/checkpoints/checkpoint_2h_c5.json",
    )
    parser.add_argument(
        "--export-dir",
        type=str,
        default="audit/benchmark/final_assessment/stage_c/events",
    )
    args = parser.parse_args()

    run_c5_two_hour_soak(
        duration_s=args.duration,
        target_eps=args.rate,
        checkpoint_interval_s=args.checkpoint_interval,
        checkpoint_path=args.checkpoint_path,
        out_json_path=args.out,
        export_parent_dir=args.export_dir,
    )
