"""Cross-platform multiprocessing spawn isolation tests for SHM v3, Engine, and FastQualityEngine."""

from __future__ import annotations

import multiprocessing
import time
from pathlib import Path

from mdrap.clock import FixedClock
from mdrap.engine import Engine
from mdrap.fastpath import FastQualityEngine
from mdrap.models import QualityStatus, RawEvent
from mdrap.shm import HAS_SHM, SHMReader, SHMWriter


def _spawn_shm_consumer(shm_name: str, expected_count: int, q: object) -> None:
    reader = None
    deadline = time.monotonic() + 5.0
    while reader is None:
        try:
            reader = SHMReader(name=shm_name)
        except FileNotFoundError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.02)

    received: list[tuple[int, str, float]] = []
    next_seq = 1
    try:
        while len(received) < expected_count and time.monotonic() < deadline:
            item = reader.read_slot(next_seq)
            if item is not None:
                received.append(
                    (int(item["seq"]), str(item["sym"]), float(item["price"]))
                )
                next_seq += 1
            else:
                time.sleep(0.005)
    finally:
        reader.close()
    q.put(received)


def _spawn_engine_worker(wal_dir: str, q: object) -> None:
    clock = FixedClock(1700000000.0)
    eng = Engine(wal_dir, fsync_policy="always", clock=clock)
    try:
        fast = FastQualityEngine()
        ev = RawEvent(
            source="FEED_A",
            payload={
                "instrument": "BTC/USD",
                "event_type": "TRADE",
                "exchange_ts": 1700000000.0,
                "sequence": 1,
                "price": 50000.0,
                "quantity": 0.5,
            },
            receive_timestamp=1700000000.001,
        )
        decision = eng.submit(ev)
        fast_eval = fast.evaluate(decision.canonical_event)
        q.put((decision.quality_status.value, fast_eval.quality_status.value))
    finally:
        eng.close()


def test_spawn_shm_writer_and_reader(tmp_path: Path) -> None:
    """Verify SHM v3 writer/reader work reliably under multiprocessing 'spawn' context."""
    assert HAS_SHM is True
    ctx = multiprocessing.get_context("spawn")
    shm_name = f"spawn_iso_{int(time.time_ns() % 1_000_000_000)}"
    q = ctx.Queue()

    writer = SHMWriter(name=shm_name, slot_count=64)
    proc = ctx.Process(target=_spawn_shm_consumer, args=(shm_name, 5, q))
    proc.start()
    try:
        for i in range(1, 6):
            writer.write_tick(
                seq=i,
                symbol="AAPL",
                source="FEEDX",
                price=150.0 + i,
                size=10.0,
            )
        rows = q.get(timeout=8.0)
        proc.join(timeout=5.0)
        assert proc.exitcode == 0
        assert [(r[0], r[1]) for r in rows] == [(i, "AAPL") for i in range(1, 6)]
    finally:
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2.0)
        writer.close()


def test_spawn_engine_and_fastpath(tmp_path: Path) -> None:
    """Verify Engine WAL + FastQualityEngine work cleanly in a fresh 'spawn' child process."""
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    wal_dir = tmp_path / "spawn_wal"
    proc = ctx.Process(target=_spawn_engine_worker, args=(str(wal_dir), q))
    proc.start()
    proc.join(timeout=10.0)
    assert proc.exitcode == 0
    dec_status, fast_status = q.get(timeout=2.0)
    assert dec_status == QualityStatus.VALID.value
    assert fast_status == QualityStatus.VALID.value
