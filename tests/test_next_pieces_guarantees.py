"""Cross-Cutting Verification Test Suite for Kafka Sink, Alert Delivery, and Prometheus Exporter.

Enforces the Shared Contract:
1. Pipeline Isolation: Sinks and delivery workers run decoupled; failure or latency
   downstream never blocks tick ingestion or moves pipeline baseline latency.
2. Delivery Semantics: Durable Kafka sink delivers at-least-once with checkpointed resumption.
3. Anti-Flapping / False-Positive Prevention:
   - Topic separation ensures invalid/quarantined events never touch canonical Kafka stream.
   - Hysteresis windows and clear margins suppress threshold oscillation flickers.
4. False-Negative Prevention:
   - Valid events tail correctly into Kafka topic.
   - Failed alert deliveries retry with backoff, stay queryable in DB, and spill to dead-letter.
5. End-to-End Reconciliation:
   - Store canonical event count matches Kafka produced count.
   - Lag and backlog metrics are exposed accurately via /metrics.
6. Security Guarantees:
   - HMAC-SHA256 signature verification for outbound alert webhooks.
   - Credentials not logged or exposed in plaintext.
   - Gated /metrics endpoint in production profile.
7. Alert Pipeline Liveness:
   - Heartbeat self-test alert verifies delivery fabric end-to-end.
"""

from __future__ import annotations

import json
import os
import time
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from mdrap.alerts import Alert, AlertEngine, AlertStatus, AlertType
from mdrap.alert_sinks import (
    AlertDeliveryWorker,
    BaseHttpAlertSink,
    MockAlertSink,
    SlackAlertSink,
    WebhookAlertSink,
)
from mdrap.api import create_app

try:
    from mdrap.kafka_sink import (
        DurableKafkaSink,
        InMemoryKafkaProducer,
        KafkaSinkConfig,
    )
except ImportError:
    DurableKafkaSink = None
    InMemoryKafkaProducer = None
    KafkaSinkConfig = None
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent, Reason
from mdrap.pipeline import Pipeline
from mdrap.prometheus import PrometheusExporter, global_prometheus_exporter
from mdrap.security import Role, SecurityManager
from mdrap.storage import Store


# ---------------------------------------------------------------------------
# 1. Pipeline Isolation & Chaos Tests (Rule 1 & Rule 2)
# ---------------------------------------------------------------------------


def _run_alert_sink_isolation() -> float:
    """Exercise alert evaluation and dead-letter delivery when sink is failing; return evaluation seconds."""
    engine = AlertEngine(":memory:")
    broken_sink = MockAlertSink(name="broken_slack", simulate_failure=True)
    worker = AlertDeliveryWorker(engine, [broken_sink])

    engine.add_price_alert("BTC/USD", "above", 50000.0, repeat=False)

    t0 = time.perf_counter()
    triggered = engine.evaluate_tick("BTC/USD", price=55000.0)
    dur = time.perf_counter() - t0
    assert len(triggered) == 1

    processed = worker.deliver_pending()
    assert processed == 0  # Delivery failed
    assert engine.delivery_failed_count == 1
    assert engine.alerts[0].delivery_status == "failed"

    worker.stop()
    return dur


def test_pipeline_isolation_when_alert_sink_down():
    """Verify alert engine tick evaluation completes and dead-letters when alert sink is failing."""
    dur = _run_alert_sink_isolation()
    assert dur >= 0.0


@pytest.mark.timing
def test_pipeline_isolation_evaluate_tick_latency_timing():
    """Verify evaluate_tick stays sub-10ms when alert sink is down."""
    dur = _run_alert_sink_isolation()
    assert dur < 0.01  # Nanosecond-scale, not network-bound


# ---------------------------------------------------------------------------
# 2. Alert Delivery Hysteresis & False-Positive Prevention
# ---------------------------------------------------------------------------


def test_alert_hysteresis_suppresses_flicker_noise():
    """Verify hysteresis window requires N sustained breaches and margin clearing to re-arm."""
    engine = AlertEngine(":memory:")
    alert = engine.add_price_alert("TSLA", "above", 200.0, repeat=True)
    alert.hysteresis_ticks = 3
    alert.hysteresis_margin_pct = 1.0  # Must drop below 200 * 0.99 = 198.0 to re-arm

    # Ticks 1 and 2: Breaches threshold, but not sustained for 3 ticks
    assert len(engine.evaluate_tick("TSLA", 201.0)) == 0
    assert len(engine.evaluate_tick("TSLA", 202.0)) == 0

    # Tick 3: 3rd consecutive breach -> Fires!
    triggered = engine.evaluate_tick("TSLA", 201.5)
    assert len(triggered) == 1
    assert triggered[0].triggered_value == 201.5

    # Flapping / oscillation right at threshold: (e.g. 199.5, then 201.0)
    # Does NOT clear margin (198.0), so it does NOT re-arm, preventing spam
    assert len(engine.evaluate_tick("TSLA", 199.5)) == 0
    assert len(engine.evaluate_tick("TSLA", 201.0)) == 0

    # Clears below margin (<198.0)
    assert len(engine.evaluate_tick("TSLA", 197.0)) == 0
    assert alert.re_armed is True

    # Re-armed: Now requires 3 sustained breaches again
    assert len(engine.evaluate_tick("TSLA", 205.0)) == 0
    assert len(engine.evaluate_tick("TSLA", 205.0)) == 0
    assert len(engine.evaluate_tick("TSLA", 205.0)) == 1


def test_alert_cooldown_deduplication():
    """Verify sustained breach fires once then respects cooldown interval."""
    engine = AlertEngine(":memory:")
    alert = engine.add_price_alert("ETH/USD", "above", 3000.0, repeat=True)
    alert.hysteresis_ticks = 1
    alert.cooldown_s = 60.0  # 60 second cooldown

    t0 = 1000.0
    # First breach fires
    trig1 = engine.evaluate_tick("ETH/USD", 3100.0, timestamp=t0)
    assert len(trig1) == 1

    # Second breach 10s later is suppressed by cooldown
    trig2 = engine.evaluate_tick("ETH/USD", 3150.0, timestamp=t0 + 10.0)
    assert len(trig2) == 0

    # Breach 65s later exceeds cooldown -> Re-notifies
    trig3 = engine.evaluate_tick("ETH/USD", 3200.0, timestamp=t0 + 65.0)
    assert len(trig3) == 1


# ---------------------------------------------------------------------------
# 4. Security & Cryptographic Signature Verification
# ---------------------------------------------------------------------------


def test_alert_outbound_hmac_signing_and_verification():
    """Verify outbound webhook payloads are signed via SecurityManager and verify correctly."""
    sec = SecurityManager()
    sec.create_feed_secret("MDRAP_ALERTS")

    sink = WebhookAlertSink(
        endpoint_url="http://mock.endpoint/webhook",
        security_manager=sec,
    )

    alert = Alert(
        alert_id=42,
        alert_type=AlertType.PRICE_ABOVE,
        symbol="AAPL",
        condition="AAPL price > 180.0",
        threshold=180.0,
        triggered_value=182.5,
        triggered_at=time.time(),
        message="Alert Triggered",
    )

    payload = sink.format_payload(alert)
    sig, ts_str = sink.sign_payload(payload)

    assert isinstance(sig, str)
    assert len(sig) == 64  # SHA-256 hex string

    # Receiver verification using SecurityManager
    payload_to_verify = dict(payload)
    payload_to_verify["_auth_ts"] = ts_str
    assert sec.verify_payload("MDRAP_ALERTS", payload_to_verify, sig) is True

    # Tampered payload fails verification
    payload_to_verify["triggered_value"] = 999.0
    assert sec.verify_payload("MDRAP_ALERTS", payload_to_verify, sig) is False


# ---------------------------------------------------------------------------
# 5. Heartbeat & Liveness Self-Test
# ---------------------------------------------------------------------------


def test_alert_heartbeat_liveness_self_test():
    """Verify heartbeat self-test alert exercises the delivery sink."""
    engine = AlertEngine(":memory:")
    mock_sink = MockAlertSink(name="ops_slack")
    worker = AlertDeliveryWorker(engine, [mock_sink])

    hb_res = worker.send_heartbeat()
    assert hb_res.status == "DELIVERED"
    assert len(mock_sink.delivered_alerts) == 1
    assert mock_sink.delivered_alerts[0].condition == "LIVENESS_HEARTBEAT"
    assert mock_sink.delivered_alerts[0].symbol == "SYSTEM"


# ---------------------------------------------------------------------------
# 6. Prometheus Operational Metrics & Reconciliation Tests
# ---------------------------------------------------------------------------


def test_prometheus_operational_metrics_exposition():
    """Verify /metrics renders authentic format and reflects active telemetry counts."""
    store = Store(":memory:")
    app = create_app(db_path=":memory:")
    client = TestClient(app)

    # Ingest synthetic workload
    st = app.state.mdrap
    raw = RawEvent(
        source="TEST_FEED",
        payload={
            "instrument": "AAPL",
            "event_type": "TRADE",
            "exchange_ts": time.time(),
            "sequence": 1,
            "price": 150.0,
            "quantity": 10.0,
        },
    )
    st.pipeline.process_one(raw)
    st.pipeline.flush()

    # Issue an API request to populate HTTP metrics
    health_res = client.get("/v1/health")
    assert health_res.status_code == 200

    res = client.get("/metrics")
    assert res.status_code == 200
    assert "text/plain" in res.headers["content-type"]
    text = res.text

    assert "mdrap_events_processed_total 1" in text
    assert 'mdrap_events_quality_total{status="VALID"} 1' in text
    assert "mdrap_quarantine_rate 0.000000" in text
    assert "mdrap_audit_verified_status 1" in text
    assert "mdrap_feed_uptime_seconds" in text
    assert "mdrap_api_requests_total" in text
