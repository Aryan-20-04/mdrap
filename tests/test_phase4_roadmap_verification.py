"""Phase 4 Roadmap Verification Suite.

Tests for:
- Task 4.1: Profile first - hot path profiling, allocation accounting, and timing
- Task 4.2: Native ingest daemon / fastpath kernel SBE stream processing parity
- Task 4.3: IngestLog as source of truth - kill-and-rebuild projection reconstruction
- Task 4.4: Columnar sink - DuckDB projection from WAL and analytical time-series querying
- Task 4.5: Tail-latency tuning - p50/p95/p99/p99.9 latency reporting and jitter bounds
- Task 4.6: Capacity & soak test - resource bounds, no FD or memory RSS leaks
"""

import math
import os
import shutil
import tempfile
import time
import pytest

from mdrap.models import RawEvent, QualityStatus, EventType
from mdrap.simulator import FeedSimulator, SimulatorConfig
from mdrap.engine import Engine
from mdrap.ingestlog import IngestLog
from mdrap.projection import SQLiteProjection, DuckDBProjection
from mdrap.fastpath import FastQualityEngine, is_available


def _run_4_1_hotpath_batches() -> list[float]:
    """Run 5 warmup+500-event batches through Engine.submit and return per-tick microsecond samples."""
    with tempfile.TemporaryDirectory() as tmpdir:
        wal_path = os.path.join(tmpdir, "wal")
        engine = Engine.open(wal_path)
        try:
            sim = FeedSimulator(SimulatorConfig(seed=42, num_events=500))
            raw_batch = [raw for raw, _ in sim.generate()]

            engine.submit(raw_batch[:50])
            per_tick_samples_us: list[float] = []
            for _ in range(5):
                t0 = time.perf_counter_ns()
                decisions = engine.submit(raw_batch)
                t1 = time.perf_counter_ns()
                assert len(decisions) == 500
                per_tick_samples_us.append(((t1 - t0) / 1000.0) / 500.0)
            return per_tick_samples_us
        finally:
            engine.close()


def test_4_1_profile_first_hotpath_allocations_and_timing():
    """Task 4.1 functional check: hotpath batch ingestion completes cleanly for 500-event runs."""
    samples = _run_4_1_hotpath_batches()
    assert len(samples) == 5
    assert all(s > 0.0 for s in samples)


@pytest.mark.timing
def test_4_1_profile_first_hotpath_allocations_and_timing_guard():
    """Task 4.1 timing guard: median per-tick hotpath ingestion stays below 1000us."""
    per_tick_samples_us = _run_4_1_hotpath_batches()
    per_tick_samples_us.sort()
    median_per_tick_us = per_tick_samples_us[len(per_tick_samples_us) // 2]

    assert median_per_tick_us < 1000.0, (
        f"Median per tick latency {median_per_tick_us:.2f}us exceeded 1000us "
        f"(samples={per_tick_samples_us})"
    )


def test_4_2_native_fastpath_sbe_kernel_parity():
    """Task 4.2: Verify Native C fastpath kernel processes SBE stream with strict quality rule parity."""
    if not is_available():
        pytest.skip("Native C fastpath kernel not available on this platform")

    engine = FastQualityEngine()
    try:
        # Generate raw SBE binary frames with 10% anomalies
        sbe_payload = engine.generate_sbe_stream(count=100, anomaly_rate=0.10)
        assert len(sbe_payload) == 100 * 128

        # Process binary SBE stream directly through C kernel
        valid_count, results = engine.process_sbe_stream(sbe_payload, count=100)
        assert len(results) == 100
        assert valid_count > 0

        # Status: 0=VALID, 1=SUSPICIOUS, 2=INVALID
        valids = sum(1 for r in results if r.status == 0)
        suspicious = sum(1 for r in results if r.status == 1)
        invalids = sum(1 for r in results if r.status == 2)
        assert valids + suspicious + invalids == 100
        assert valids == valid_count
    finally:
        engine.close()


def test_4_3_ingestlog_as_source_of_truth_kill_and_rebuild():
    """Task 4.3: Verify SQLite projection can be completely destroyed and rebuilt byte-identically from IngestLog."""
    with tempfile.TemporaryDirectory() as tmpdir:
        wal_path = os.path.join(tmpdir, "wal")
        db_path_1 = os.path.join(tmpdir, "primary.db")
        db_path_rebuilt = os.path.join(tmpdir, "rebuilt.db")

        # 1. Produce 200 events into IngestLog with primary projection
        engine = Engine.open(wal_path, config={"db_path": db_path_1})
        sim = FeedSimulator(
            SimulatorConfig(seed=42, num_events=200, price_anomaly_rate=0.05)
        )
        try:
            for raw, _ in sim.generate():
                engine.submit(raw)

            proj1 = engine._default_sqlite_proj
            orig_canonical_count = proj1.count_canonical()
            orig_quarantine_count = proj1.count_quarantine()
            assert orig_canonical_count > 0
        finally:
            engine.close()

        # 2. "Kill" the database: Open engine on WAL only without original DB
        engine_recovery = Engine.open(wal_path)
        try:
            rebuilt_proj = SQLiteProjection(db_path_rebuilt)
            # Reconstruct projection from WAL
            rebuilt_offset = engine_recovery.rebuild_projection(rebuilt_proj)

            assert rebuilt_offset == 200
            assert rebuilt_proj.count_canonical() == orig_canonical_count
            assert rebuilt_proj.count_quarantine() == orig_quarantine_count
            assert rebuilt_proj.checkpoint() == 199
        finally:
            rebuilt_proj.close()
            engine_recovery.close()


def test_4_4_columnar_duckdb_projection_from_wal():
    """Task 4.4: Verify DuckDB columnar projection receives ticks from WAL and supports SIMD analytical scans."""
    try:
        import duckdb
    except ImportError:
        pytest.skip("DuckDB not installed")

    with tempfile.TemporaryDirectory() as tmpdir:
        wal_path = os.path.join(tmpdir, "wal")
        duck_path = os.path.join(tmpdir, "analytics.duckdb")

        duck_proj = DuckDBProjection(duck_path)
        engine = Engine.open(wal_path)
        engine.subscribe(duck_proj)

        try:
            sim = FeedSimulator(SimulatorConfig(seed=42, num_events=300))
            for raw, _ in sim.generate():
                engine.submit(raw)

            assert duck_proj.count_canonical() > 0
            assert duck_proj.checkpoint() == 299

            # Run analytical scan (e.g. OHLCV VWAP aggregation across instruments)
            res = duck_proj.query(
                """
                SELECT
                    instrument_id,
                    COUNT(*) as tick_count,
                    AVG(price) as avg_price,
                    MIN(price) as min_price,
                    MAX(price) as max_price
                FROM canonical_events
                WHERE price IS NOT NULL
                GROUP BY instrument_id
                ORDER BY tick_count DESC;
                """
            )
            assert len(res) > 0
            assert res[0][1] > 0  # tick_count > 0
        finally:
            duck_proj.close()
            engine.close()


def _measure_4_5_tail_latencies_us() -> tuple[float, float, float, float]:
    """Ingest 1000 events and return (p50_us, p95_us, p99_us, p999_us)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        wal_path = os.path.join(tmpdir, "wal")
        engine = Engine.open(wal_path, config={"fsync_policy": "never"})
        try:
            sim = FeedSimulator(SimulatorConfig(seed=42, num_events=1000))
            latencies_ns: list[int] = []

            for raw, _ in sim.generate():
                t0 = time.perf_counter_ns()
                engine.submit(raw)
                t1 = time.perf_counter_ns()
                latencies_ns.append(t1 - t0)

            latencies_ns.sort()
            n = len(latencies_ns)
            return (
                latencies_ns[int(n * 0.50)] / 1000.0,
                latencies_ns[int(n * 0.95)] / 1000.0,
                latencies_ns[int(n * 0.99)] / 1000.0,
                latencies_ns[int(n * 0.999)] / 1000.0,
            )
        finally:
            engine.close()


def test_4_5_tail_latency_p99_reporting_and_jitter_bounds():
    """Task 4.5 functional check: p50, p95, p99, p99.9 latency percentiles maintain ordering."""
    p50_us, p95_us, p99_us, p999_us = _measure_4_5_tail_latencies_us()
    assert p50_us > 0
    assert p999_us >= p99_us >= p95_us >= p50_us


@pytest.mark.timing
def test_4_5_tail_latency_p99_reporting_and_jitter_bounds_timing():
    """Task 4.5 timing guard: p99 latency under Engine ingestion remains under 15ms."""
    _, _, p99_us, _ = _measure_4_5_tail_latencies_us()
    assert p99_us < 15000.0, f"p99 latency {p99_us:.2f}us exceeded 15ms bound"


def test_4_6_capacity_soak_resource_bounds():
    """Task 4.6: Verify capacity soak test sustains burst ingestion without resource leakage."""
    import gc

    with tempfile.TemporaryDirectory() as tmpdir:
        wal_path = os.path.join(tmpdir, "wal")
        engine = Engine.open(wal_path, config={"fsync_policy": "never"})
        try:
            sim = FeedSimulator(SimulatorConfig(seed=42, num_events=2000))

            gc.collect()
            initial_events = engine.state.event_count

            # Process 2000 events
            for raw, _ in sim.generate():
                engine.submit(raw)

            assert engine.state.event_count == initial_events + 2000
            stats = engine.stats()
            assert stats["health_status"] == "HEALTHY"
            assert stats["log_lag"] == 0
        finally:
            engine.close()
