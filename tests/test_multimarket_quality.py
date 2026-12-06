"""
Tests for Venue-Aware Market Quality & Microstructure Rules (Circuit Bands, Volatility Interruptions).
"""

import pytest
from mdrap.fastpath import FastQualityEngine
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent, Reason
from mdrap.pipeline import Pipeline
from mdrap.quality import QualityEngine, QualityConfig
from mdrap.security import SecurityManager
from mdrap.storage import Store


def _make_event(
    instrument="AAPL", price=100.0, venue="XNAS", currency="USD", seq=1, ts=1000.0
):
    return CanonicalEvent(
        event_id=f"evt-{seq}",
        instrument_id=instrument,
        event_type=EventType.TRADE,
        exchange_timestamp=ts,
        receive_timestamp=ts + 0.001,
        processing_timestamp=0.0,
        source="EXCHANGE_FEED",
        sequence_number=seq,
        price=price,
        quantity=100.0,
        venue=venue,
        currency=currency,
    )


def test_nse_circuit_filter_breach():
    """Verify Indian NSE price spike >= 10% is marked as CIRCUIT_FILTER_BREACH."""
    engine = QualityEngine(QualityConfig(price_anomaly_stddev=3.0, price_window=20))

    # Feed 20 baseline events at ₹2400.0
    for i in range(1, 21):
        evt = _make_event(
            instrument="RELIANCE.NS",
            price=2400.0 + (i % 2),
            venue="XNSE",
            currency="INR",
            seq=i,
            ts=1000.0 + i,
        )
        evaluated = engine.evaluate(evt)
        assert evaluated.quality_status == QualityStatus.VALID

    # Sudden 15% jump beyond circuit limit (₹2400 -> ₹2780)
    spike_evt = _make_event(
        instrument="RELIANCE.NS",
        price=2780.0,
        venue="XNSE",
        currency="INR",
        seq=21,
        ts=1022.0,
    )
    evaluated_spike = engine.evaluate(spike_evt)

    assert evaluated_spike.quality_status == QualityStatus.SUSPICIOUS
    assert Reason.CIRCUIT_FILTER_BREACH.value in evaluated_spike.reasons


def test_xetra_volatility_interruption():
    """Verify German Xetra price corridor breach >= 5% is marked as VOLATILITY_INTERRUPTION."""
    engine = QualityEngine(QualityConfig(price_anomaly_stddev=3.0, price_window=20))

    # Feed 20 baseline events at €150.0
    for i in range(1, 21):
        evt = _make_event(
            instrument="SAP.DE",
            price=150.0 + 0.05 * (i % 2),
            venue="XETR",
            currency="EUR",
            seq=i,
            ts=1000.0 + i,
        )
        evaluated = engine.evaluate(evt)
        assert evaluated.quality_status == QualityStatus.VALID

    # Sudden 6% move beyond Xetra volatility corridor (€150 -> €160)
    spike_evt = _make_event(
        instrument="SAP.DE",
        price=160.0,
        venue="XETR",
        currency="EUR",
        seq=21,
        ts=1022.0,
    )
    evaluated_spike = engine.evaluate(spike_evt)

    assert evaluated_spike.quality_status == QualityStatus.SUSPICIOUS
    assert Reason.VOLATILITY_INTERRUPTION.value in evaluated_spike.reasons


def test_tse_special_quote_indication():
    """Verify Japanese TSE Tokuhai special quote >= 8% is marked as SPECIAL_QUOTE_INDICATION."""
    engine = QualityEngine(QualityConfig(price_anomaly_stddev=3.0, price_window=20))

    # Feed 20 baseline events at ¥3000
    for i in range(1, 21):
        evt = _make_event(
            instrument="7203.T",
            price=3000.0 + (i % 2),
            venue="XTKS",
            currency="JPY",
            seq=i,
            ts=1000.0 + i,
        )
        evaluated = engine.evaluate(evt)
        assert evaluated.quality_status == QualityStatus.VALID

    # Sudden 10% move (¥3000 -> ¥3350)
    spike_evt = _make_event(
        instrument="7203.T",
        price=3350.0,
        venue="XTKS",
        currency="JPY",
        seq=21,
        ts=1022.0,
    )
    evaluated_spike = engine.evaluate(spike_evt)

    assert evaluated_spike.quality_status == QualityStatus.SUSPICIOUS
    assert Reason.SPECIAL_QUOTE_INDICATION.value in evaluated_spike.reasons


def test_us_standard_price_anomaly():
    """Verify standard US equities produce standard PRICE_ANOMALY."""
    engine = QualityEngine(QualityConfig(price_anomaly_stddev=3.0, price_window=20))

    # Feed baseline events at $100
    for i in range(1, 21):
        evt = _make_event(
            instrument="AAPL",
            price=100.0 + 0.01 * (i % 2),
            venue="XNAS",
            currency="USD",
            seq=i,
            ts=1000.0 + i,
        )
        engine.evaluate(evt)

    spike_evt = _make_event(
        instrument="AAPL", price=125.0, venue="XNAS", currency="USD", seq=21, ts=1022.0
    )
    evaluated = engine.evaluate(spike_evt)

    assert evaluated.quality_status == QualityStatus.SUSPICIOUS
    assert Reason.PRICE_ANOMALY.value in evaluated.reasons


@pytest.mark.parametrize(
    ("venue", "currency", "symbol", "base_px", "spike_px", "expected_reason"),
    [
        (
            "XNSE",
            "INR",
            "RELIANCE.NS",
            2400.0,
            2780.0,
            Reason.CIRCUIT_FILTER_BREACH.value,
        ),
        ("XETR", "EUR", "SAP.DE", 150.0, 160.0, Reason.VOLATILITY_INTERRUPTION.value),
        (
            "XTKS",
            "JPY",
            "7203.T",
            3000.0,
            3350.0,
            Reason.SPECIAL_QUOTE_INDICATION.value,
        ),
    ],
)
@pytest.mark.parametrize("use_batch", [False, True])
def test_venue_corridor_native_fastpath_parity(
    venue: str,
    currency: str,
    symbol: str,
    base_px: float,
    spike_px: float,
    expected_reason: str,
    use_batch: bool,
) -> None:
    """Verify FastQualityEngine matches Python QualityEngine on MD010-MD012 rules."""
    cfg = QualityConfig(price_anomaly_stddev=3.0, price_window=20)
    py_eng = QualityEngine(cfg)
    c_eng = FastQualityEngine(cfg)

    py_events = [
        _make_event(
            instrument=symbol,
            price=base_px + 0.05 * (i % 2),
            venue=venue,
            currency=currency,
            seq=i,
            ts=1000.0 + i,
        )
        for i in range(1, 21)
    ] + [
        _make_event(
            instrument=symbol,
            price=spike_px,
            venue=venue,
            currency=currency,
            seq=21,
            ts=1022.0,
        )
    ]
    c_events = [
        _make_event(
            instrument=symbol,
            price=ev.price,
            venue=ev.venue,
            currency=ev.currency,
            seq=ev.sequence_number,
            ts=ev.exchange_timestamp,
        )
        for ev in py_events
    ]

    py_out = [py_eng.evaluate(ev) for ev in py_events]
    c_out = (
        c_eng.evaluate_batch(c_events)
        if use_batch
        else [c_eng.evaluate(ev) for ev in c_events]
    )

    assert (
        py_out[-1].quality_status
        == c_out[-1].quality_status
        == QualityStatus.SUSPICIOUS
    )
    assert expected_reason in py_out[-1].reasons
    assert expected_reason in c_out[-1].reasons
    assert py_out[-1].reasons == c_out[-1].reasons


def test_pipeline_sanitizer_emits_security_reject(monkeypatch) -> None:
    """Sanitizer rejection at ingress must quarantine with SECURITY_REJECT (MD015)."""
    monkeypatch.setenv("MDRAP_DEMO", "1")
    store = Store(":memory:")
    sec = SecurityManager(demo_mode=True)
    pipe = Pipeline(store=store, security=sec, async_writer=False, journal=False)
    try:
        bad = RawEvent(
            source="FEED_UNTRUSTED",
            payload={
                "instrument": "AAPL\n;DROP",
                "event_type": "TRADE",
                "price": 150.0,
                "quantity": 10.0,
                "exchange_ts": 1700000000.0,
            },
            receive_timestamp=1700000000.001,
            raw_id="raw-sec-1",
        )
        res = pipe.process_one(bad)
        assert res is not None
        assert res.quality_status == QualityStatus.INVALID
        assert Reason.SECURITY_REJECT.value in res.reasons

        bad_batch = RawEvent(
            source="FEED_UNTRUSTED",
            payload={
                "instrument": "AAPL\n;DROP",
                "event_type": "TRADE",
                "price": 150.0,
                "quantity": 10.0,
                "exchange_ts": 1700000000.0,
            },
            receive_timestamp=1700000000.002,
            raw_id="raw-sec-2",
        )
        batch_res = pipe.process_batch([bad_batch])
        assert len(batch_res) == 1
        assert batch_res[0].quality_status == QualityStatus.INVALID
        assert Reason.SECURITY_REJECT.value in batch_res[0].reasons
    finally:
        pipe.finish()
        store.close()
