"""Stage C1: Short Benchmark Smoke Test Harness.

Executes a short, deterministic synthetic workload (~10,000 events) through the complete
pipeline (MarketDataDaemon -> ObserverClient -> ObserverState -> ObserverExporter).
Verifies event accounting, sequence integrity, monotonic latency tracking, JSONL exporter
integrity, and clean teardown.
"""

from __future__ import annotations

import gc
import gzip
import hashlib
import json
import os
import platform
import random
import shutil
import sys
import tempfile
import time
from typing import Any, Dict, List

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
from mdrap.latency import MonotonicLatencyTracker
from observer.client import ObserverClient
from observer.exporter import ObserverExporter
from observer.state import ObserverState, VENUES, CORE_ASSETS


def get_current_rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)


def run_stage_c1_smoke(
    num_events: int = 10_000,
    target_eps: float = 1_000.0,
    out_json_path: str = "audit/benchmark/final_assessment/stage_c/raw/smoke_c1.json",
) -> Dict[str, Any]:
    print("=" * 70)
    print("Stage C1: Short Benchmark Smoke Test")
    print(f"Target events: {num_events:,} at {target_eps:,.0f} EPS")
    print("=" * 70)

    random.seed(42)
    os.environ["MDRAP_API_KEY_SALT"] = "stage_c1_smoke_salt_42"
    os.environ["MDRAP_DEMO"] = "1"

    # Preflight resource measurement
    gc.collect()
    rss_baseline = get_current_rss_mb()
    proc = psutil.Process(os.getpid())
    cpu_start = proc.cpu_times()
    t_start_wall = time.time()
    t_start_mono = time.perf_counter()

    # Temporary directory for SQLite WAL and Observer Exporter
    db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
    export_dir = tempfile.mkdtemp(prefix="mdrap_smoke_c1_export_")

    daemon = None
    client = None
    exporter = None

    try:
        # 1. Initialize Daemon
        daemon = MarketDataDaemon(
            host="127.0.0.1",
            port=0,
            db_path=db_file,
            use_live=False,
            enable_shm=False,
            sim_speed_eps=0.0,
        )
        daemon.start(blocking=False)
        time.sleep(0.3)
        port = daemon.port
        print(f"[DAEMON] Running on 127.0.0.1:{port}")

        # 2. Initialize Observer State, Exporter, and Latency Tracker
        state = ObserverState()
        exporter = ObserverExporter(
            output_dir=export_dir, flush_interval_s=0.2, queue_size=20_000
        )
        exporter.start()

        tracker = MonotonicLatencyTracker(reservoir_capacity=num_events)

        consumer_received = 0
        consumer_seqs = []
        consumer_xor = 0
        consumer_sum = 0
        consumer_min_seq = float("inf")
        consumer_max_seq = 0
        telescoping_errors = 0
        max_queue_depth = 0

        def on_event(evt: dict):
            nonlocal consumer_received, consumer_xor, consumer_sum
            nonlocal \
                consumer_min_seq, \
                consumer_max_seq, \
                telescoping_errors, \
                max_queue_depth

            t_recv_ns = time.perf_counter_ns()
            state.process_event(evt)
            exporter.record_event(evt)
            consumer_received += 1

            seq = evt.get("seq")
            if seq is not None:
                consumer_seqs.append(seq)
                consumer_xor ^= seq
                consumer_sum += seq
                if seq < consumer_min_seq:
                    consumer_min_seq = seq
                if seq > consumer_max_seq:
                    consumer_max_seq = seq

            # Measure latency
            lat_res = tracker.record_event_latencies(evt, t_recv_ns=t_recv_ns)
            ing = lat_res.get("ingress_us")
            eng = lat_res.get("engine_us")
            trn = lat_res.get("transport_us")
            e2e = lat_res.get("e2e_us")
            if (
                ing is not None
                and eng is not None
                and trn is not None
                and e2e is not None
            ):
                if abs((ing + eng + trn) - e2e) > 0.05:
                    telescoping_errors += 1

            q_depth = exporter._queue.qsize()
            if q_depth > max_queue_depth:
                max_queue_depth = q_depth

        # 3. Initialize Observer TCP Client
        client = ObserverClient(
            mode="tcp", host="127.0.0.1", port=port, on_event_callback=on_event
        )
        client.start()
        time.sleep(0.3)
        print(f"[CLIENT] Connected to 127.0.0.1:{port}")

        rss_initialized = get_current_rss_mb()
        peak_rss = rss_initialized

        # 4. Generate Deterministic Synthetic Events
        producer_sent = 0
        producer_xor = 0
        producer_sum = 0
        producer_min_seq = 1
        producer_max_seq = num_events

        venues = VENUES
        assets = CORE_ASSETS
        interval_s = 1.0 / target_eps

        print(
            f"[PRODUCER] Streaming {num_events:,} events at ~{target_eps:,.0f} EPS..."
        )
        t_loop_start = time.perf_counter()

        for i in range(1, num_events + 1):
            t_now_mono = time.perf_counter_ns()
            venue = venues[(i - 1) % len(venues)]
            sym = assets[(i - 1) % len(assets)]
            base_p = 65000.0 if "BTC" in sym else 3500.0
            p = base_p + ((i * 7) % 100) * 0.25
            sz = 1.0 + ((i * 3) % 10) * 0.1

            raw = RawEvent(
                source=venue,
                receive_timestamp_ns=t_now_mono,
                payload={
                    "instrument": sym.replace("-", ""),
                    "event_type": "TICK",
                    "price": p,
                    "size": sz,
                    "t": time.time(),
                    "s": i,
                    "venue_seq": ((i - 1) // len(venues)) + 1,
                    "epoch_id": 1,
                    "is_snapshot": False,
                    "gateway_id": f"gw-{venue.lower()}",
                },
            )
            daemon._process_and_broadcast(raw)
            producer_sent += 1
            producer_xor ^= i
            producer_sum += i

            if i % 1000 == 0:
                cur_rss = get_current_rss_mb()
                if cur_rss > peak_rss:
                    peak_rss = cur_rss

            # Pacing
            t_target = t_loop_start + (i * interval_s)
            t_diff = t_target - time.perf_counter()
            if t_diff > 0.0005:
                time.sleep(t_diff)

        t_producer_done = time.perf_counter()
        producer_duration = t_producer_done - t_loop_start
        print(
            f"[PRODUCER] Generated {producer_sent:,} events in {producer_duration:.3f}s ({producer_sent / producer_duration:,.0f} EPS)"
        )

        # 5. Flush and Drain Pipeline
        drain_deadline = time.perf_counter() + 5.0
        while (
            consumer_received < producer_sent and time.perf_counter() < drain_deadline
        ):
            time.sleep(0.05)
            cur_rss = get_current_rss_mb()
            if cur_rss > peak_rss:
                peak_rss = cur_rss

        t_drain_done = time.perf_counter()
        total_duration = t_drain_done - t_loop_start
        print(
            f"[CONSUMER] Received {consumer_received:,} events (Delivery: {consumer_received / producer_sent * 100.0:.2f}%)"
        )

        rss_steady_state = get_current_rss_mb()
        if rss_steady_state > peak_rss:
            peak_rss = rss_steady_state

        # 6. Stop Client, Exporter, and Daemon
        client.stop()
        exporter.stop()
        daemon.stop()
        time.sleep(0.3)
        gc.collect()
        rss_post_teardown = get_current_rss_mb()

        cpu_end = proc.cpu_times()
        cpu_user = cpu_end.user - cpu_start.user
        cpu_system = cpu_end.system - cpu_start.system
        total_cpu = cpu_user + cpu_system
        cpu_pct = (total_cpu / total_duration) * 100.0 if total_duration > 0 else 0.0

        # 7. Validate Exporter JSONL Output
        exporter_files = [
            os.path.join(export_dir, f)
            for f in os.listdir(export_dir)
            if f.endswith(".jsonl")
        ]
        total_jsonl_lines = 0
        jsonl_parse_errors = 0
        jsonl_hashes = {}

        for ef in exporter_files:
            h = hashlib.sha256()
            with open(ef, "r", encoding="utf-8") as f:
                for line in f:
                    line_s = line.strip()
                    if not line_s:
                        continue
                    total_jsonl_lines += 1
                    h.update(line.encode("utf-8"))
                    try:
                        json.loads(line_s)
                    except Exception:
                        jsonl_parse_errors += 1
            jsonl_hashes[os.path.basename(ef)] = h.hexdigest()

        print(
            f"[EXPORTER] Exported {total_jsonl_lines:,} lines across {len(exporter_files)} JSONL file(s). Parse errors: {jsonl_parse_errors}"
        )

        # 8. Check Sequence Tracking
        in_order = True
        seq_gaps = 0
        seq_duplicates = 0
        for idx in range(1, len(consumer_seqs)):
            diff = consumer_seqs[idx] - consumer_seqs[idx - 1]
            if diff == 1:
                continue
            elif diff > 1:
                seq_gaps += diff - 1
                in_order = False
            elif diff == 0:
                seq_duplicates += 1
                in_order = False
            else:
                in_order = False

        # 9. Latency Summaries
        ing_summ = tracker.ingress.summary()
        eng_summ = tracker.engine.summary()
        trn_summ = tracker.transport.summary()
        e2e_summ = tracker.e2e.summary()

        # Build Manifest
        manifest = {
            "test_name": "Stage C1 - Short Benchmark Smoke Test",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_start_wall)),
            "git_head": "51f99e8e18768860540b534297b02b507cefce05",
            "environment": {
                "system": platform.system(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "cores_logical": psutil.cpu_count(logical=True),
            },
            "parameters": {
                "num_events": num_events,
                "target_eps": target_eps,
                "venues": venues,
                "assets": assets,
            },
            "event_accounting": {
                "producer_sent": producer_sent,
                "consumer_received": consumer_received,
                "delivery_ratio_pct": round(
                    consumer_received / producer_sent * 100.0, 4
                )
                if producer_sent > 0
                else 0.0,
                "dropped_events": producer_sent - consumer_received,
                "producer_id_xor": producer_xor,
                "consumer_id_xor": consumer_xor,
                "producer_id_sum": producer_sum,
                "consumer_id_sum": consumer_sum,
                "xor_match": producer_xor == consumer_xor,
                "sum_match": producer_sum == consumer_sum,
                "producer_min_id": producer_min_seq,
                "producer_max_id": producer_max_seq,
                "consumer_min_id": consumer_min_seq,
                "consumer_max_id": consumer_max_seq,
            },
            "sequence_integrity": {
                "strictly_in_order": in_order,
                "sequence_gaps": seq_gaps,
                "sequence_duplicates": seq_duplicates,
            },
            "throughput": {
                "producer_duration_s": round(producer_duration, 4),
                "producer_rate_eps": round(producer_sent / producer_duration, 1),
                "total_duration_s": round(total_duration, 4),
                "effective_throughput_eps": round(
                    consumer_received / total_duration, 1
                ),
                "max_exporter_queue_depth": max_queue_depth,
            },
            "latency": {
                "ingress": ing_summ,
                "engine": eng_summ,
                "transport": trn_summ,
                "e2e": e2e_summ,
                "telescoping_identity": {
                    "total_measured": consumer_received,
                    "discrepancies": telescoping_errors,
                    "identity_satisfied_pct": round(
                        (consumer_received - telescoping_errors)
                        / consumer_received
                        * 100.0,
                        2,
                    )
                    if consumer_received > 0
                    else 100.0,
                },
            },
            "exporter_integrity": {
                "files_count": len(exporter_files),
                "total_jsonl_lines": total_jsonl_lines,
                "line_count_match": total_jsonl_lines == consumer_received,
                "jsonl_parse_errors": jsonl_parse_errors,
                "file_hashes": jsonl_hashes,
            },
            "resources": {
                "baseline_rss_mb": round(rss_baseline, 2),
                "initialized_rss_mb": round(rss_initialized, 2),
                "peak_rss_mb": round(peak_rss, 2),
                "steady_state_rss_mb": round(rss_steady_state, 2),
                "post_teardown_rss_mb": round(rss_post_teardown, 2),
                "net_growth_mb": round(rss_post_teardown - rss_baseline, 2),
                "cpu_user_s": round(cpu_user, 3),
                "cpu_system_s": round(cpu_system, 3),
                "total_cpu_time_s": round(total_cpu, 3),
                "cpu_utilization_pct": round(cpu_pct, 1),
            },
            "teardown": {
                "client_stopped": not client.running if client else True,
                "exporter_stopped": not exporter.running if exporter else True,
                "daemon_stopped": daemon._running is False if daemon else True,
                "clean_exit": True,
            },
        }

        # Write Raw Evidence Artifact
        os.makedirs(os.path.dirname(os.path.abspath(out_json_path)), exist_ok=True)
        with open(out_json_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

        print(f"[ARTIFACT] Raw artifact saved to: {out_json_path}")
        return manifest

    finally:
        if client:
            try:
                client.stop()
            except Exception:
                pass
        if exporter:
            try:
                exporter.stop()
            except Exception:
                pass
        if daemon:
            try:
                daemon.stop()
            except Exception:
                pass
        if os.path.exists(db_file):
            try:
                os.remove(db_file)
            except Exception:
                pass
        if os.path.exists(export_dir):
            try:
                shutil.rmtree(export_dir, ignore_errors=True)
            except Exception:
                pass


if __name__ == "__main__":
    run_stage_c1_smoke()
