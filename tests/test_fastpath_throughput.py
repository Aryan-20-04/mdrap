import ctypes
import os
import sys
import time
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from mdrap.fastpath import FastQualityEngine, _CFastResult, _NATIVE_LIB
from mdrap.sbe import pack_sbe_tick

if _NATIVE_LIB is None:
    pytest.skip(
        "Native C fastpath library is disabled or not available",
        allow_module_level=True,
    )


@pytest.mark.slow
def test_native_sbe_stream_validation_rules():
    engine = FastQualityEngine()

    # 4 ticks: 1 clean, 1 crossed quote, 1 invalid negative price, 1 duplicate sequence
    raw_buf = bytearray(4 * 128)

    # Tick 0: Clean
    raw_buf[0:128] = pack_sbe_tick(
        seq=101,
        symbol="AAPL",
        source="FEEDX",
        price=150.0,
        size=100.0,
        bid=149.9,
        ask=150.1,
        status="VALID",
    )
    # Tick 1: Crossed quote (bid 150.5 > ask 150.0)
    raw_buf[128:256] = pack_sbe_tick(
        seq=102,
        symbol="AAPL",
        source="FEEDX",
        price=150.0,
        size=100.0,
        bid=150.5,
        ask=150.0,
        status="VALID",
    )
    # Tick 2: Negative price (-10.0)
    raw_buf[256:384] = pack_sbe_tick(
        seq=103,
        symbol="AAPL",
        source="FEEDX",
        price=-10.0,
        size=100.0,
        bid=149.9,
        ask=150.1,
        status="VALID",
    )
    # Tick 3: Duplicate of Tick 0 (seq 101)
    raw_buf[384:512] = pack_sbe_tick(
        seq=101,
        symbol="AAPL",
        source="FEEDX",
        price=150.0,
        size=100.0,
        bid=149.9,
        ask=150.1,
        status="VALID",
    )

    valid_count, results = engine.process_sbe_stream(raw_buf, 4)

    # Tick 0: Valid
    assert results[0].status == 0  # VALID
    assert results[0].reason_mask == 0

    # Tick 1: Crossed quote (Reason bit 6 = 1 << 6 = 64)
    assert results[1].status == 2  # INVALID
    assert (results[1].reason_mask & (1 << 6)) != 0

    # Tick 2: Negative price (Reason bit 0 = 1 << 0 = 1)
    assert results[2].status == 2  # INVALID
    assert (results[2].reason_mask & (1 << 0)) != 0

    # Tick 3: Duplicate sequence (Reason bit 1 = 1 << 1 = 2)
    assert results[3].status == 2  # INVALID
    assert (results[3].reason_mask & (1 << 1)) != 0

    assert valid_count == 1


def _measure_packed_sbe_stream(
    count: int, symbol: bytes, source: bytes, start_seq: int, base_px: float
) -> tuple[int, float, float]:
    """Pack count valid SBE frames, evaluate via FastQualityEngine, and return (valid_count, eps, lat_ns)."""
    engine = FastQualityEngine()
    raw_buf = bytearray(count * 128)
    for i in range(count):
        _NATIVE_LIB.fastpath_sbe_pack_tick(
            (ctypes.c_uint8 * 128).from_buffer(raw_buf, i * 128),
            i + start_seq,
            symbol,
            source,
            base_px + (i % 50) * 0.01,
            50.0,
            base_px - 0.1,
            base_px + 0.1,
            100.0,
            100.0,
            1,
            0,
            1000.0 + i * 0.0001,
            1000.0005,
            1000.001,
            0.1,
        )

    t0 = time.perf_counter_ns()
    valid_count, _ = engine.process_sbe_stream(raw_buf, count)
    dt_ns = max(1, time.perf_counter_ns() - t0)
    return valid_count, count / (dt_ns / 1e9), dt_ns / count


@pytest.mark.slow
def test_native_sbe_stream_functional_100k():
    valid_count, _, _ = _measure_packed_sbe_stream(
        100000, b"MSFT", b"FEEDY", 5000, 420.0
    )
    assert valid_count == 100000


@pytest.mark.timing
def test_native_sbe_stream_throughput_100k():
    valid_count, eps, lat_ns = _measure_packed_sbe_stream(
        100000, b"MSFT", b"FEEDY", 5000, 420.0
    )
    assert valid_count == 100000
    assert eps > 5000000.0, f"Throughput was {eps:,.0f} eps (expected >5,000,000)"
    assert lat_ns < 200.0, f"Latency was {lat_ns:.1f} ns (expected <200 ns)"


@pytest.mark.slow
def test_native_sbe_stream_functional_500k():
    valid_count, _, _ = _measure_packed_sbe_stream(
        500000, b"NVDA", b"FEEDZ", 200000, 130.0
    )
    assert valid_count == 500000


@pytest.mark.timing
def test_native_sbe_stream_throughput_500k():
    valid_count, eps, _ = _measure_packed_sbe_stream(
        500000, b"NVDA", b"FEEDZ", 200000, 130.0
    )
    assert valid_count == 500000
    assert eps > 10000000.0, f"Throughput was {eps:,.0f} eps (expected >10M eps)"


def _run_generate_and_validate_1m() -> tuple[int, int, float, float, float]:
    """Generate and validate 1M SBE frames; return (raw_len, valid_count, gen_eps, eps, lat_ns)."""
    import gc

    gc.collect()
    engine = FastQualityEngine()
    count = 1000000

    t_gen_0 = time.perf_counter_ns()
    raw_buf = engine.generate_sbe_stream(count, anomaly_rate=0.01)
    gen_eps = count / (max(1, time.perf_counter_ns() - t_gen_0) / 1e9)

    t0 = time.perf_counter_ns()
    valid_count, _ = engine.process_sbe_stream(raw_buf, count)
    dt_ns = max(1, time.perf_counter_ns() - t0)
    return len(raw_buf), valid_count, gen_eps, count / (dt_ns / 1e9), dt_ns / count


@pytest.mark.slow
def test_native_sbe_stream_generate_and_validate_1m_functional():
    raw_len, valid_count, _, _, _ = _run_generate_and_validate_1m()
    count = 1000000
    assert raw_len == count * 128
    assert valid_count < count
    assert valid_count > count * 0.98


@pytest.mark.timing
def test_native_sbe_stream_generate_and_throughput_1m():
    raw_len, valid_count, gen_eps, eps, lat_ns = _run_generate_and_validate_1m()
    count = 1000000
    assert raw_len == count * 128
    assert gen_eps > 2000000.0  # C generator runs at >2M frames/sec on standard CI VMs
    assert valid_count < count
    assert valid_count > count * 0.98
    assert eps > 10000000.0, f"Throughput was {eps:,.0f} eps (expected >10M eps)"
    assert lat_ns < 150.0, f"Per-tick latency was {lat_ns:.1f} ns (expected <150 ns)"
