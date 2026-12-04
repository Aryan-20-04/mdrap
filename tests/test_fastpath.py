import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest
from mdrap.fastpath import FastQualityEngine, NativeReplayBuffer
from mdrap.gateway import normalize
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent, Reason
from mdrap.protocol import HEADER_STRUCT, TICK_FRAME_LEN, unpack_tick_payload
from mdrap.quality import QualityEngine
from mdrap.simulator import FeedSimulator, SimulatorConfig


def _make_event(**overrides):
    base = dict(
        event_id="e1",
        instrument_id="AAPL",
        event_type=EventType.TRADE,
        exchange_timestamp=1000.0,
        receive_timestamp=1000.001,
        processing_timestamp=0.0,
        source="FEEDX",
        sequence_number=1,
        price=100.0,
        quantity=10.0,
    )
    base.update(overrides)
    return CanonicalEvent(**base)


def test_fastpath_crossed_quote_is_invalid():
    eng = FastQualityEngine()
    ev = _make_event(event_type=EventType.QUOTE, bid_price=105.0, ask_price=100.0)
    res = eng.evaluate(ev)
    assert res.quality_status == QualityStatus.INVALID
    assert Reason.CROSSED_QUOTE.value in res.reasons


def test_fastpath_sequence_gap():
    eng = FastQualityEngine()
    ev1 = _make_event(sequence_number=1)
    ev2 = _make_event(sequence_number=10)  # Gap of 9
    eng.evaluate(ev1)
    res2 = eng.evaluate(ev2)
    assert res2.quality_status == QualityStatus.SUSPICIOUS
    assert Reason.SEQUENCE_GAP.value in res2.reasons


def test_fastpath_duplicate():
    eng = FastQualityEngine()
    ev1 = _make_event(sequence_number=100)
    ev2 = _make_event(sequence_number=100)
    eng.evaluate(ev1)
    res2 = eng.evaluate(ev2)
    assert res2.quality_status == QualityStatus.INVALID
    assert Reason.DUPLICATE.value in res2.reasons


def test_fastpath_parity_with_python_engine():
    """Runs identical stream through both Python QualityEngine and Native C FastQualityEngine."""
    sim = FeedSimulator(SimulatorConfig(seed=42, num_events=3000))
    py_eng = QualityEngine()
    c_eng = FastQualityEngine()

    for raw, _label in sim.generate():
        try:
            ev_py = normalize(raw)
            ev_c = normalize(
                RawEvent(
                    source=raw.source,
                    payload=raw.payload,
                    receive_timestamp=raw.receive_timestamp,
                    raw_id=raw.raw_id,
                )
            )
        except Exception:
            continue

        res_py = py_eng.evaluate(ev_py)
        res_c = c_eng.evaluate(ev_c)

        assert res_py.quality_status == res_c.quality_status, (
            f"Status mismatch: py={res_py.quality_status}, c={res_c.quality_status}"
        )

    # Compare summary counts
    assert py_eng.counts["VALID"] == c_eng.counts["VALID"]
    assert py_eng.counts["SUSPICIOUS"] == c_eng.counts["SUSPICIOUS"]
    assert py_eng.counts["INVALID"] == c_eng.counts["INVALID"]


def test_native_replay_buffer_record_and_query():
    buf = NativeReplayBuffer(capacity=65536)
    buf.clear()
    assert len(buf) == 0
    st = buf.stats()
    assert st["total_recorded"] == 0

    buf.record(
        seq=1,
        symbol="AAPL",
        source="FEEDX",
        price=150.0,
        size=10.0,
        bid=149.9,
        ask=150.1,
    )
    buf.record(
        seq=2,
        symbol="MSFT",
        source="FEEDY",
        price=320.0,
        size=5.0,
        bid=319.9,
        ask=320.1,
    )
    buf.record(
        seq=3,
        symbol="AAPL",
        source="FEEDX",
        price=150.5,
        size=20.0,
        bid=150.4,
        ask=150.6,
    )

    assert len(buf) == 3
    st = buf.stats()
    assert st["min_seq"] == 1
    assert st["max_seq"] == 3
    assert st["total_recorded"] == 3

    # Query full range
    events = buf.replay(1, 3)
    assert len(events) == 3
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert events[0]["sym"] == "AAPL"
    assert events[1]["sym"] == "MSFT"

    # Query with symbol filter
    aapl_events = buf.replay(1, 3, symbol="AAPL")
    assert len(aapl_events) == 2
    assert [e["seq"] for e in aapl_events] == [1, 3]

    msft_events = buf.replay(1, 3, symbol="MSFT")
    assert len(msft_events) == 1
    assert msft_events[0]["seq"] == 2
    assert msft_events[0]["sym"] == "MSFT"

    # Query empty range
    assert buf.replay(10, 20) == []
    assert buf.replay(3, 1) == []


def test_native_replay_buffer_binary_slice():
    buf = NativeReplayBuffer(capacity=65536)
    buf.clear()

    buf.record(
        seq=42,
        symbol="BTC-USDT",
        source="BINANCE",
        price=67500.5,
        size=2.5,
        bid=67500.0,
        ask=67501.0,
        status="VALID",
        is_crossed=False,
        exchange_ts=1700000000.0,
        ingest_ts=1700000000.001,
        broadcast_ts=1700000000.002,
        engine_us=1.8,
    )

    raw_bytes = buf.replay_binary(42, 42)
    assert len(raw_bytes) == TICK_FRAME_LEN  # 92 bytes

    magic, msg_type, payload_len = HEADER_STRUCT.unpack_from(raw_bytes, 0)
    assert magic == b"MD"
    assert msg_type == 1  # MSG_TYPE_TICK
    assert payload_len == 88

    payload = unpack_tick_payload(raw_bytes[4:])
    assert payload["seq"] == 42
    assert payload["sym"] == "BTC-USDT"
    assert payload["source"] == "BINANCE"
    assert payload["price"] == 67500.5
    assert payload["size"] == 2.5
    assert payload["bid"] == 67500.0
    assert payload["ask"] == 67501.0
    assert payload["status"] == "VALID"
    assert payload["is_crossed"] is False


def test_native_replay_buffer_ring_wraparound():
    buf = NativeReplayBuffer(capacity=65536)
    buf.clear()

    # Record 65,545 items (exceeds 65,536 slot capacity by 9 items)
    for s in range(1, 65546):
        buf.record(seq=s, symbol="AAPL", price=float(s), size=1.0)

    st = buf.stats()
    assert st["total_recorded"] == 65545
    assert st["capacity"] == 65536
    assert st["min_seq"] == 65545 - 65536 + 1  # seq 10
    assert st["max_seq"] == 65545
    assert len(buf) == 65536

    # Expired sequences should return empty
    assert buf.replay(1, 9) == []

    # Valid recent sequences should return exact slice
    active = buf.replay(65540, 65545)
    assert len(active) == 6
    assert active[0]["seq"] == 65540
    assert active[-1]["seq"] == 65545


def test_native_replay_buffer_fallback_parity():
    buf = NativeReplayBuffer(capacity=500)
    buf.is_native = False
    buf._fallback_deque = collections.deque(maxlen=500)

    buf.record(
        seq=10,
        symbol="ETH-USDT",
        source="KRAKEN",
        price=3500.25,
        size=10.0,
        bid=3500.0,
        ask=3500.5,
        status="VALID",
        is_crossed=False,
    )

    assert len(buf) == 1
    st = buf.stats()
    assert st["is_native"] is False
    assert st["min_seq"] == 10
    assert st["max_seq"] == 10
    assert st["total_recorded"] == 1

    events = buf.replay(10, 10)
    assert len(events) == 1
    assert events[0]["seq"] == 10
    assert events[0]["sym"] == "ETH-USDT"
    assert events[0]["price"] == 3500.25

    bin_bytes = buf.replay_binary(10, 10)
    assert len(bin_bytes) == TICK_FRAME_LEN
    payload = unpack_tick_payload(bin_bytes[4:])
    assert payload["seq"] == 10
    assert payload["sym"] == "ETH-USDT"
    assert payload["price"] == 3500.25


def test_multithreaded_fastpath_safety():
    import threading

    eng = FastQualityEngine()
    errors = []

    def worker(worker_id):
        for i in range(100):
            ev = _make_event(
                source=f"FEED_{worker_id}",
                sequence_number=i + 1,
                price=100.0 + (i % 10),
            )
            try:
                res = eng.evaluate(ev)
                if res.quality_status not in (
                    QualityStatus.VALID,
                    QualityStatus.SUSPICIOUS,
                    QualityStatus.INVALID,
                ):
                    errors.append(f"Unexpected status: {res.quality_status}")
            except Exception as e:
                errors.append(str(e))

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"Encountered concurrency errors in FastQualityEngine: {errors}"


@pytest.mark.native
def test_fastpath_evaluate_batch_scratch_reuse():
    """Verify FastQualityEngine.evaluate_batch reuses scratch buffers across multiple sizes."""
    eng = FastQualityEngine(thread_safe=True)
    if not getattr(eng, "is_native", False):
        pytest.skip("Native fastpath not available")
    assert eng._batch_capacity == 0
    assert eng._batch_c_events is None

    # Batch 1: Small batch (N = 10)
    batch1 = [
        _make_event(
            source="FEEDX", instrument_id="AAPL", sequence_number=i + 1, price=150.0 + i
        )
        for i in range(10)
    ]
    res1 = eng.evaluate_batch(batch1)
    assert len(res1) == 10
    assert all(r.quality_status == QualityStatus.VALID for r in res1)
    assert eng._batch_capacity >= 1024  # Initial minimum capacity allocation
    initial_events_buf = eng._batch_c_events
    initial_results_buf = eng._batch_c_results

    # Batch 2: Same or smaller batch (N = 50) -> must reuse exact same buffer
    batch2 = [
        _make_event(
            source="FEEDX",
            instrument_id="AAPL",
            sequence_number=10 + i + 1,
            price=160.0 + i,
        )
        for i in range(50)
    ]
    res2 = eng.evaluate_batch(batch2)
    assert len(res2) == 50
    assert all(r.quality_status == QualityStatus.VALID for r in res2)
    assert eng._batch_c_events is initial_events_buf
    assert eng._batch_c_results is initial_results_buf

    # Batch 3: Large batch exceeding capacity (N = 1500) -> grows capacity cleanly
    batch3 = [
        _make_event(
            source="FEEDY",
            instrument_id="MSFT",
            sequence_number=i + 1,
            price=300.0 + (i % 20),
        )
        for i in range(1500)
    ]
    res3 = eng.evaluate_batch(batch3)
    assert len(res3) == 1500
    assert eng._batch_capacity >= 1500
    grown_events_buf = eng._batch_c_events
    grown_results_buf = eng._batch_c_results
    assert grown_events_buf is not initial_events_buf

    # Batch 4: Subsequent batch (N = 20) -> reuses enlarged buffer
    batch4 = [
        _make_event(
            source="FEEDY",
            instrument_id="MSFT",
            sequence_number=1500 + i + 1,
            price=310.0,
        )
        for i in range(20)
    ]
    res4 = eng.evaluate_batch(batch4)
    assert len(res4) == 20
    assert eng._batch_c_events is grown_events_buf
    assert eng._batch_c_results is grown_results_buf


def test_fastpath_crc32c_hardware_and_fallback_parity():
    """Verify hardware-accelerated CRC32C against RFC 3720 test vector and pure-Python parity (ADR-009)."""
    from mdrap.fastpath import fast_crc32c

    # RFC 3720 standard test vector: "123456789" -> 0xE3069283
    data = b"123456789"
    crc = fast_crc32c(data)
    assert crc == 0xE3069283

    # Differential test against Castagnoli algorithm
    samples = [
        b"",
        b"a",
        b"MDRAP v5 High-Frequency IngestLog WAL Frame",
        b"\x00" * 128,
        bytes(range(256)),
    ]
    poly = 0x82F63B78
    for s in samples:
        c_nat = fast_crc32c(s)
        # Reference calculation
        c_ref = ~0 & 0xFFFFFFFF
        for b in s:
            c_ref ^= b
            for _ in range(8):
                c_ref = (c_ref >> 1) ^ (poly if (c_ref & 1) else 0)
        c_ref = ~c_ref & 0xFFFFFFFF
        assert c_nat == c_ref


def test_fastpath_halt_and_status_event_parity():
    """Verify HALT and STATUS events evaluate as VALID across both Python and C fastpath engines (P0-01)."""
    import time
    from mdrap.models import CanonicalEvent, EventType, QualityStatus
    from mdrap.quality import QualityEngine
    from mdrap.fastpath import FastQualityEngine

    py_eng = QualityEngine()
    c_eng = FastQualityEngine()

    now = time.time()
    ev_halt = CanonicalEvent(
        event_id="evt-halt-1",
        source="BINANCE",
        instrument_id="BTC-USDT",
        event_type=EventType.HALT,
        exchange_timestamp=now,
        receive_timestamp=now,
        sequence_number=1,
    )

    ev_status = CanonicalEvent(
        event_id="evt-status-1",
        source="BINANCE",
        instrument_id="BTC-USDT",
        event_type=EventType.STATUS,
        exchange_timestamp=now,
        receive_timestamp=now,
        sequence_number=2,
    )

    res_py_halt = py_eng.evaluate(ev_halt)
    res_c_halt = c_eng.evaluate(ev_halt)
    assert res_py_halt.quality_status == QualityStatus.VALID
    assert res_c_halt.quality_status == QualityStatus.VALID

    res_py_status = py_eng.evaluate(ev_status)
    res_c_status = c_eng.evaluate(ev_status)
    assert res_py_status.quality_status == QualityStatus.VALID
    assert res_c_status.quality_status == QualityStatus.VALID


def test_split_sequence_domains_parity_and_gaps():
    """Verify Python/C parity for both unified-sequence and split-domain sequence channels."""
    import time
    from mdrap.config import QualityConfig, DEFAULT_ASSET_CLASSES
    from mdrap.models import CanonicalEvent, EventType, QualityStatus, Reason

    now = time.time()

    def _mk(ev_id, ev_type, seq, inst="AAPL"):
        if ev_type == EventType.QUOTE:
            return CanonicalEvent(
                event_id=ev_id,
                source="EXCHANGE_A",
                instrument_id=inst,
                event_type=EventType.QUOTE,
                exchange_timestamp=now,
                receive_timestamp=now,
                sequence_number=seq,
                bid_price=100.0,
                ask_price=100.1,
                bid_size=1.0,
                ask_size=1.0,
            )
        return CanonicalEvent(
            event_id=ev_id,
            source="EXCHANGE_A",
            instrument_id=inst,
            event_type=EventType.TRADE,
            exchange_timestamp=now,
            receive_timestamp=now,
            sequence_number=seq,
            price=100.05,
            quantity=1.0,
        )

    # 1. Unified-sequence feed (default split_sequence_domains=False)
    py_uni = QualityEngine(QualityConfig(split_sequence_domains=False))
    c_uni = FastQualityEngine(QualityConfig(split_sequence_domains=False))

    unified_stream = [
        (EventType.QUOTE, 1, QualityStatus.VALID, False),
        (EventType.TRADE, 2, QualityStatus.VALID, False),
        (EventType.QUOTE, 3, QualityStatus.VALID, False),
        (EventType.TRADE, 5, QualityStatus.SUSPICIOUS, True),  # Genuine gap (4 skipped)
    ]
    for idx, (etype, seq, exp_status, exp_gap) in enumerate(unified_stream):
        r_py = py_uni.evaluate(_mk(f"u-py-{idx}", etype, seq))
        r_c = c_uni.evaluate(_mk(f"u-c-{idx}", etype, seq))
        assert r_py.quality_status == exp_status
        assert r_c.quality_status == exp_status
        assert (Reason.SEQUENCE_GAP.value in r_py.reasons) == exp_gap
        assert (Reason.SEQUENCE_GAP.value in r_c.reasons) == exp_gap

    # 2. Independently-sequenced channels (split_sequence_domains=True)
    py_split = QualityEngine(QualityConfig(split_sequence_domains=True))
    c_split = FastQualityEngine(QualityConfig(split_sequence_domains=True))

    split_stream = [
        (EventType.QUOTE, 100, QualityStatus.VALID, False),
        (EventType.TRADE, 5000, QualityStatus.VALID, False),
        (EventType.QUOTE, 101, QualityStatus.VALID, False),
        (EventType.TRADE, 5001, QualityStatus.VALID, False),
        (
            EventType.QUOTE,
            103,
            QualityStatus.SUSPICIOUS,
            True,
        ),  # Genuine quote gap (102 skipped)
        (
            EventType.TRADE,
            5004,
            QualityStatus.SUSPICIOUS,
            True,
        ),  # Genuine trade gap (5002-5003 skipped)
    ]
    for idx, (etype, seq, exp_status, exp_gap) in enumerate(split_stream):
        r_py = py_split.evaluate(_mk(f"s-py-{idx}", etype, seq, inst="BTC/USD"))
        r_c = c_split.evaluate(_mk(f"s-c-{idx}", etype, seq, inst="BTC/USD"))
        assert r_py.quality_status == exp_status
        assert r_c.quality_status == exp_status
        assert (Reason.SEQUENCE_GAP.value in r_py.reasons) == exp_gap
        assert (Reason.SEQUENCE_GAP.value in r_c.reasons) == exp_gap

    # 3. Adapter asset-class selection (DEFAULT_ASSET_CLASSES -> crypto auto-splits, equities unified)
    ac_cfg = QualityConfig(asset_classes=DEFAULT_ASSET_CLASSES)
    assert ac_cfg.for_instrument("BTC/USD").split_sequence_domains is True
    assert ac_cfg.for_instrument("ETH/USD").split_sequence_domains is True
    assert ac_cfg.for_instrument("AAPL").split_sequence_domains is False


def test_process_sbe_stream_optional_out_buffer_parity(monkeypatch):
    """process_sbe_stream supports preallocated `out` reuse while keeping `out=None` isolated."""
    import ctypes
    from mdrap.fastpath import _CFastResult
    from mdrap.sbe import pack_sbe_tick

    def _build_batch(seq_base: int, flip_second_crossed: bool) -> bytearray:
        buf = bytearray(2 * 128)
        buf[0:128] = pack_sbe_tick(
            seq=seq_base,
            symbol="AAPL",
            source="SBE_OUT_TEST",
            price=150.0,
            size=10.0,
            bid=149.9,
            ask=150.1,
            status="VALID",
        )
        buf[128:256] = pack_sbe_tick(
            seq=seq_base + 1,
            symbol="AAPL",
            source="SBE_OUT_TEST",
            price=150.0,
            size=10.0,
            bid=150.5 if flip_second_crossed else 149.9,
            ask=150.0 if flip_second_crossed else 150.1,
            status="VALID",
        )
        return buf

    def _run_modes(eng: FastQualityEngine, seq_start: int) -> None:
        b1 = _build_batch(seq_start, flip_second_crossed=False)
        b2 = _build_batch(seq_start + 10, flip_second_crossed=True)

        # Default out=None allocates isolated arrays across calls
        vc1, r1 = eng.process_sbe_stream(b1, 2)
        vc2, r2 = eng.process_sbe_stream(b2, 2)
        assert vc1 == 2 and vc2 == 1
        assert (r1[1].status, r1[1].reason_mask) == (0, 0)
        assert r2[1].status == 2 and (r2[1].reason_mask & (1 << 6)) != 0

        # Preallocated out buffer can be reused explicitly
        reused = (_CFastResult * 3)()
        reused[0]._reserved = 99
        reused[1]._reserved = 99
        vc3, r3 = eng.process_sbe_stream(
            _build_batch(seq_start + 20, flip_second_crossed=True), 2, out=reused
        )
        assert r3 is reused and vc3 == 1
        assert r3[1].status == 2 and r3[1]._reserved == 0

        vc4, r4 = eng.process_sbe_stream(
            _build_batch(seq_start + 30, flip_second_crossed=False), 2, out=reused
        )
        assert r4 is reused and vc4 == 2
        assert (r4[1].status, r4[1].reason_mask, r4[1]._reserved) == (0, 0, 0)

        # Validation errors match across native and fallback paths
        with pytest.raises(ValueError, match="capacity"):
            eng.process_sbe_stream(b1, 4, out=reused)
        with pytest.raises(ValueError, match="non-negative"):
            eng.process_sbe_stream(b1, -1, out=reused)
        with pytest.raises(TypeError, match="ctypes Array"):
            eng.process_sbe_stream(b1, 2, out=(ctypes.c_uint8 * 64)())

    # 1. Default mode (native C when loaded, fallback when disabled)
    _run_modes(FastQualityEngine(), seq_start=9_100_000)

    # 2. Force pure-Python fallback path inside the same run
    import mdrap.fastpath as fp_mod

    monkeypatch.setattr(fp_mod, "_NATIVE_LIB", None)
    _run_modes(FastQualityEngine(), seq_start=9_200_000)
