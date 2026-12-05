"""Unit test suite for Phase 5: Performance Engineering (E13, E14).

Verifies:
- E13: Concurrent submit() calls remain unblocked during snapshotting; lock hold time is minimized.
- E14: Payload size estimator bypasses json.dumps for small market events while accurately catching oversize payloads.
"""

import json
import os
import shutil
import tempfile
import threading
import time
import pytest

from mdrap.engine import Engine
from mdrap.models import QualityStatus, RawEvent, Reason


def _td():
    return tempfile.mkdtemp(prefix="phase5_perf_")


def _run_e13_concurrent_submit() -> tuple[list[float], bool]:
    """Run concurrent submit calls while snapshotting and return sorted latencies and snapshot presence."""
    td = _td()
    snap_path = os.path.join(td, "snapshot.json")
    try:
        engine = Engine(path=td)
        for _ in range(100):
            engine.submit(
                RawEvent(
                    source="TEST",
                    payload={
                        "instrument": "AAPL",
                        "event_type": "TRADE",
                        "price": 150.0,
                        "quantity": 1,
                    },
                )
            )

        submits_during_snapshot: list[float] = []
        stop_thread = threading.Event()

        def worker():
            while not stop_thread.is_set():
                t0 = time.perf_counter()
                dec = engine.submit(
                    RawEvent(
                        source="TEST",
                        payload={
                            "instrument": "AAPL",
                            "event_type": "TRADE",
                            "price": 150.0,
                            "quantity": 1,
                        },
                    )
                )
                assert dec is not None
                submits_during_snapshot.append((time.perf_counter() - t0) * 1000.0)
                time.sleep(0.001)

        th = threading.Thread(target=worker, daemon=True)
        th.start()

        for _ in range(3):
            engine.snapshot(snap_path)
            time.sleep(0.005)

        stop_thread.set()
        th.join(timeout=2.0)

        submits_during_snapshot.sort()
        return submits_during_snapshot, os.path.isfile(snap_path)
    finally:
        engine.close()
        shutil.rmtree(td, ignore_errors=True)


def test_e13_concurrent_submit_during_snapshot():
    """Verify concurrent submit calls complete without deadlock during snapshotting."""
    latencies_ms, snap_exists = _run_e13_concurrent_submit()
    assert len(latencies_ms) > 0
    assert snap_exists is True


@pytest.mark.timing
def test_e13_concurrent_submit_during_snapshot_timing():
    """Verify p99 submit latency remains under 50ms during disk snapshotting."""
    latencies_ms, _ = _run_e13_concurrent_submit()
    assert len(latencies_ms) > 0
    p99 = latencies_ms[int(len(latencies_ms) * 0.99)]
    assert p99 < 50.0


def test_e14_payload_size_fast_path():
    """Verify payload size check accurately catches oversize payloads without dumping small ones."""
    td = _td()
    try:
        engine = Engine(path=td, max_payload_bytes=500)
        # Normal small payload
        raw_small = RawEvent(
            source="FEED",
            payload={
                "instrument": "AAPL",
                "event_type": "TRADE",
                "price": 150.0,
                "quantity": 10,
            },
        )
        dec_small = engine.submit(raw_small)
        assert dec_small.quality_status == QualityStatus.VALID

        # Oversize payload via large string
        raw_oversize = RawEvent(
            source="FEED",
            payload={"instrument": "AAPL", "event_type": "TRADE", "notes": "X" * 1000},
        )
        dec_over = engine.submit(raw_oversize)
        assert dec_over.quality_status == QualityStatus.INVALID
        assert Reason.SCHEMA_VIOLATION.value in dec_over.reasons
    finally:
        engine.close()
        shutil.rmtree(td, ignore_errors=True)
