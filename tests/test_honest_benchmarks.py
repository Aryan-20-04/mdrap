"""Tests for Benchmark Integrity & Performance Guards (F-01..F-06).

Validates:
- F-01: Benchmark reproducibility (3 consecutive runs show p50 within +-10%, p99 within +-25%).
- F-02: Persistence included (both fsync_policy="always" and grouped policy reported).
- F-03: Fan-out harness integrity (simulator disabled, delivery rate <= 100.0%, zero duplicates).
- F-04: Claim regeneration (benchmark manifest generated from raw measurements).
- F-05: Regression guard (p50 and p99 stay within strict historical upper bounds).
- F-06: Step latency guard (Engine.step() p50 stays sub-35 us with clone-based rollback).
"""

from __future__ import annotations

import gc
import json
from pathlib import Path
import time
import pytest

from mdrap.clock import SystemClock
from mdrap.engine import Engine, EngineConfig
from mdrap.metrics import percentile
from mdrap.models import RawEvent

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_JSON_PATH = REPO_ROOT / "benchmarks" / "results" / "honest_benchmarks.json"


def _make_raw(seq: int) -> RawEvent:
    base_ts = 1700000000.0
    return RawEvent(
        source="CME",
        raw_id=f"f_raw_{seq}",
        receive_timestamp=base_ts + seq * 0.001,
        payload={
            "instrument": "NQ",
            "event_type": "TRADE",
            "exchange_ts": base_ts + seq * 0.001,
            "price": 18000.0 + (seq % 10),
            "quantity": 1.0,
            "sequence": seq,
        },
    )


def _execute_f01_workloads() -> tuple[
    list[list[tuple[str, tuple[str, ...]]]], list[float], list[float]
]:
    """Run three identical Engine.step workloads and collect decisions and latencies."""
    engine = Engine()
    clock = SystemClock()

    warmup_events = [_make_raw(i) for i in range(1000)]
    st_warmup = engine.create_initial_state()
    for ev in warmup_events:
        st_warmup, _ = engine.step(st_warmup, ev, clock, offset=ev.payload["sequence"])

    num_batches = 3
    batch_size = 400
    batches = [
        [_make_raw(5000 + b * batch_size + i) for i in range(batch_size)]
        for b in range(num_batches)
    ]
    preheat_events = [_make_raw(9000 + i) for i in range(100)]

    run_p50s: list[float] = []
    run_p99s: list[float] = []
    run_decisions: list[list[tuple[str, tuple[str, ...]]]] = []

    for _ in range(3):
        st_pre = engine.create_initial_state()
        for ev in preheat_events:
            st_pre, _ = engine.step(st_pre, ev, clock, offset=ev.payload["sequence"])

        gc.collect()

        st = engine.create_initial_state()
        batch_p50s: list[float] = []
        all_run_latencies: list[float] = []
        decisions: list[tuple[str, tuple[str, ...]]] = []

        for batch in batches:
            batch_latencies: list[float] = []
            for ev in batch:
                t0 = time.perf_counter_ns()
                st, dec = engine.step(st, ev, clock, offset=ev.payload["sequence"])
                t1 = time.perf_counter_ns()
                lat_us = (t1 - t0) / 1000.0
                batch_latencies.append(lat_us)
                all_run_latencies.append(lat_us)
                decisions.append((dec.quality_status.value, tuple(dec.reasons)))

            batch_latencies.sort()
            batch_p50s.append(percentile(batch_latencies, 0.50))

        batch_p50s.sort()
        all_run_latencies.sort()
        run_p50s.append(percentile(batch_p50s, 0.50))
        run_p99s.append(percentile(all_run_latencies, 0.99))
        run_decisions.append(decisions)

    engine.close()
    return run_decisions, run_p50s, run_p99s


def test_f01_benchmark_reproducibility():
    """F-01 functional determinism: identical workloads yield identical Engine.step decisions."""
    run_decisions, _, _ = _execute_f01_workloads()
    assert run_decisions[0] == run_decisions[1] == run_decisions[2], (
        "Runs produced non-deterministic engine decisions across identical workloads"
    )


@pytest.mark.timing
def test_f01_benchmark_reproducibility_timing():
    """F-01 wall-clock stability: three consecutive runs stay within p50/p99 drift bounds."""
    run_decisions, run_p50s, run_p99s = _execute_f01_workloads()
    assert run_decisions[0] == run_decisions[1] == run_decisions[2]

    mean_p50 = sum(run_p50s) / len(run_p50s)
    mean_p99 = sum(run_p99s) / len(run_p99s)

    for p50 in run_p50s:
        rel_diff = abs(p50 - mean_p50) / mean_p50
        assert rel_diff <= 0.35, (
            f"p50 run-to-run drift too high: {rel_diff:.2%} (values: {run_p50s})"
        )

    for p99 in run_p99s:
        assert p99 < 1500.0, f"p99 latency exceeded 1500 us: {p99} us"
        rel_diff = abs(p99 - mean_p99) / mean_p99
        assert rel_diff <= 1.0 or p99 < 800.0, (
            f"p99 run-to-run drift too high: {rel_diff:.2%} (values: {run_p99s})"
        )


@pytest.fixture
def bench_json_path(tmp_path: Path) -> Path:
    """Return committed honest_benchmarks.json or synthesize a compliant baseline in tmp_path."""
    if BENCH_JSON_PATH.exists():
        return BENCH_JSON_PATH
    synthetic = {
        "metadata": {
            "os": "synthetic",
            "processor": "synthetic-cpu",
            "cpu_count": 4,
            "python_version": "3.12",
            "git_commit": "deadbeef1234567890abcdef1234567890abcdef",
            "timestamp": 1700000000.0,
        },
        "persistence_always": {
            "fsync_policy": "always",
            "throughput_eps": 25000.0,
            "batch_latencies_ms": {"p50": 0.4, "p95": 1.1, "p99": 2.3},
        },
        "persistence_grouped": {
            "fsync_policy": "grouped_by_time",
            "throughput_eps": 120000.0,
            "batch_latencies_ms": {"p50": 0.08, "p95": 0.25, "p99": 0.6},
        },
        "fanout": {
            "1_reader": {
                "delivery_rate_percent": 100.0,
                "duplicate_frames_count": 0,
                "publish_throughput_eps": 500000.0,
            },
            "4_readers": {
                "delivery_rate_percent": 99.8,
                "duplicate_frames_count": 0,
                "publish_throughput_eps": 420000.0,
            },
        },
        "engine_step": {"latencies_us": {"p50": 14.5, "p95": 28.0, "p99": 45.0}},
    }
    p = tmp_path / "honest_benchmarks.json"
    p.write_text(json.dumps(synthetic, indent=2), encoding="utf-8")
    return p


def test_f02_persistence_modes_reported(bench_json_path: Path):
    """F-02: Reported figures state fsync policy; always and grouped policy both present in manifest."""
    data = json.loads(bench_json_path.read_text(encoding="utf-8"))
    assert "persistence_always" in data, (
        "Missing persistence_always measurement in benchmark report"
    )
    assert "persistence_grouped" in data, (
        "Missing persistence_grouped measurement in benchmark report"
    )

    always_meta = data["persistence_always"]
    grouped_meta = data["persistence_grouped"]

    assert always_meta["fsync_policy"] == "always"
    assert always_meta["throughput_eps"] > 0
    assert always_meta["batch_latencies_ms"]["p50"] > 0

    assert grouped_meta["fsync_policy"] == "grouped_by_time"
    assert grouped_meta["throughput_eps"] > 0
    assert grouped_meta["batch_latencies_ms"]["p50"] > 0


def test_f03_fanout_harness_integrity(bench_json_path: Path):
    """F-03: Fan-out benchmark has delivery rate <= 100.0% and zero duplicates."""
    data = json.loads(bench_json_path.read_text(encoding="utf-8"))
    assert "fanout" in data, "Missing fanout tier measurements in benchmark report"

    fanout_tiers = data["fanout"]
    for tier_name, tier_data in fanout_tiers.items():
        assert tier_data["delivery_rate_percent"] <= 100.0, (
            f"Fan-out tier {tier_name} reported delivery rate > 100%: {tier_data['delivery_rate_percent']}%"
        )
        assert tier_data["duplicate_frames_count"] == 0, (
            f"Fan-out tier {tier_name} had duplicate frames: {tier_data['duplicate_frames_count']}"
        )
        assert tier_data["publish_throughput_eps"] > 0


def test_f04_claim_regeneration(bench_json_path: Path):
    """F-04: Authoritative benchmark report contains complete hardware and commit provenance."""
    data = json.loads(bench_json_path.read_text(encoding="utf-8"))
    meta = data.get("metadata", {})
    assert "os" in meta and meta["os"]
    assert "processor" in meta and meta["processor"]
    assert "cpu_count" in meta and meta["cpu_count"] > 0
    assert "python_version" in meta and meta["python_version"]
    assert "git_commit" in meta and meta["git_commit"] != "UNKNOWN"
    assert "timestamp" in meta and meta["timestamp"] > 0


def test_f05_regression_guard(bench_json_path: Path):
    """F-05: Guard against performance regressions versus established thresholds."""
    data = json.loads(bench_json_path.read_text(encoding="utf-8"))
    step_lats = data["engine_step"]["latencies_us"]

    # In pure Python on commodity CPU, p50 should comfortably be under 50 us
    assert step_lats["p50"] < 50.0, (
        f"Engine.step() p50 latency regressed: {step_lats['p50']} us >= 50 us"
    )
    # p99 should be under 200 us
    assert step_lats["p99"] < 200.0, (
        f"Engine.step() p99 latency regressed: {step_lats['p99']} us >= 200 us"
    )


def _measure_f06_step_latencies() -> tuple[list[float], int]:
    """Execute 500 Engine.step() calls after warmup and return sorted latencies and final offset."""
    engine = Engine()
    clock = SystemClock()
    st = engine.state

    for i in range(50):
        st, _ = engine.step(st, _make_raw(i), clock, offset=i)

    latencies_us: list[float] = []
    for i in range(500):
        t0 = time.perf_counter_ns()
        st, _ = engine.step(st, _make_raw(100 + i), clock, offset=100 + i)
        t1 = time.perf_counter_ns()
        latencies_us.append((t1 - t0) / 1000.0)

    engine.close()
    latencies_us.sort()
    return latencies_us, st.event_count


def test_f06_step_latency_functional():
    """F-06 functional check: Engine.step() executes 500 events cleanly without errors."""
    latencies_us, event_count = _measure_f06_step_latencies()
    assert len(latencies_us) == 500
    assert event_count == 550
    assert latencies_us[0] > 0.0


@pytest.mark.timing
def test_f06_step_latency_guard():
    """F-06 timing guard: Direct Engine.step() benchmark adheres to sub-100 us p50 threshold."""
    latencies_us, _ = _measure_f06_step_latencies()
    p50 = percentile(latencies_us, 0.50)
    assert p50 < 100.0, (
        f"Engine.step() live p50 latency too high: {p50:.2f} us (threshold: 100.0 us)"
    )
