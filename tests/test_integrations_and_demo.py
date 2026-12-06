"""Phase 3 tests for unified demo, Grafana/Prometheus, webhook delivery, export, and crypto-ws preset."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from mdrap.alert_sinks import WebhookAlertSink
from mdrap.alerts import Alert, AlertType
from mdrap.config_loader import load_config, validate_config
from mdrap.demo_runner import run_unified_demo
from mdrap.prometheus import PrometheusExporter


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.setdefault("NO_COLOR", "1")
    return subprocess.run(
        [sys.executable, "-m", "mdrap.cli", *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )


def test_unified_demo_under_10s_and_cli_json(tmp_path: Path) -> None:
    out_dir = tmp_path / "demo_out"
    res = run_unified_demo(output_dir=out_dir)
    assert res["status"] == "OK"
    assert res["elapsed_ms"] > 0.0
    assert res["events_processed"] == 8
    assert res["quality_counts"]["SUSPICIOUS"] >= 1
    assert res["quality_counts"]["INVALID"] >= 1
    assert res["merkle_proof_valid"] is True
    assert res["wal_recovered"] is True
    assert res["replay_reproducible"] is True
    for key in ("db", "json", "csv", "evidence", "markdown"):
        assert Path(res["artifacts"][key]).is_file(), f"Missing artifact: {key}"

    cli_dir = tmp_path / "demo_cli"
    proc = _run_cli("demo", "--json", "--output-dir", str(cli_dir))
    assert proc.returncode == 0, proc.stderr + proc.stdout
    cli_payload = json.loads(proc.stdout)
    assert cli_payload["status"] == "OK"
    assert cli_payload["wal_recovered"] is True
    assert cli_payload["merkle_proof_valid"] is True


@pytest.mark.timing
def test_unified_demo_under_10s_timing(tmp_path: Path) -> None:
    res = run_unified_demo(output_dir=tmp_path / "demo_timing")
    assert res["status"] == "OK"
    assert res["elapsed_ms"] < 10_000.0


def test_cli_export_json_and_csv_roundtrip(tmp_path: Path) -> None:
    demo_dir = tmp_path / "export_src"
    res = run_unified_demo(output_dir=demo_dir)
    db_path = res["artifacts"]["db"]

    json_out = tmp_path / "exported.json"
    csv_out = tmp_path / "exported.csv"

    p_json = _run_cli(
        "export", "--db", db_path, "--format", "json", "-o", str(json_out)
    )
    assert p_json.returncode == 0, p_json.stderr + p_json.stdout
    rows_json = json.loads(json_out.read_text(encoding="utf-8"))
    assert len(rows_json) == 8

    p_csv = _run_cli("export", "--db", db_path, "--format", "csv", "-o", str(csv_out))
    assert p_csv.returncode == 0, p_csv.stderr + p_csv.stdout
    with csv_out.open("r", encoding="utf-8", newline="") as f:
        rows_csv = list(csv.DictReader(f))
    assert len(rows_csv) == 8


def test_grafana_dashboard_and_prometheus_drop_error_counters() -> None:
    exporter = PrometheusExporter()
    try:
        exporter.inc_counter("dropped", 4)
        exporter.inc_counter("kafka_sink_dropped", 2)
        exporter.inc_counter("alert_delivered", 5)
        exporter.inc_counter("alert_failed", 1)
        exporter.set_gauge("fastpath_native_active", 1.0)
        exporter.record_api_request("POST", "/v1/ingest", 0.012, status_code=500)
        mock_state = SimpleNamespace(
            watchdog=SimpleNamespace(source_states=lambda: {"BINANCE": "HEALTHY"})
        )
        rendered = exporter.render(state=mock_state)
    finally:
        exporter.close()

    assert "mdrap_events_dropped_total 4" in rendered
    assert "mdrap_kafka_sink_dropped_total 2" in rendered
    assert 'mdrap_api_errors_total{method="POST",endpoint="/v1/ingest"} 1' in rendered

    dash_path = Path("deploy/grafana/mdrap-dashboard.json")
    dash = json.loads(dash_path.read_text(encoding="utf-8"))
    assert dash["uid"] == "mdrap-reliability-v1"
    metric_names = set()
    for panel in dash["panels"]:
        for tgt in panel.get("targets", []):
            metric_names.update(re.findall(r"\bmdrap_[a-z0-9_]+\b", tgt["expr"]))
    assert metric_names
    for m_name in metric_names:
        assert m_name in rendered, (
            f"Grafana metric missing from Prometheus output: {m_name}"
        )


def test_webhook_alert_delivery_and_deadletter_spill(tmp_path: Path) -> None:
    dlq_path = tmp_path / "dlq" / "alerts.jsonl"
    sink = WebhookAlertSink(
        endpoint_url="https://alerts.example.invalid/webhook",
        signing_secret_key="test-webhook-secret",
        max_retries=2,
        backoff_base_s=0.001,
        dead_letter_path=str(dlq_path),
    )
    alert = Alert(
        alert_id=1,
        alert_type=AlertType.QUALITY_DEGRADATION,
        symbol="BTC/USD",
        condition="SEQUENCE_GAP",
        threshold=1.0,
        triggered_value=246.0,
        triggered_at=1700000001.0,
        message="Sequence gap detected",
    )

    class _OkResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    seen_headers: list[dict[str, str]] = []

    class _OkOpener:
        def open(self, req, timeout=2.0):
            seen_headers.append(dict(req.header_items()))
            return _OkResp()

    with patch("urllib.request.build_opener", return_value=_OkOpener()):
        ok_res = sink.deliver(alert)
    assert ok_res.status == "DELIVERED"
    assert sink.success_count == 1
    assert any(
        "X-mdrap-signature" in h or "X-Mdrap-Signature" in h for h in seen_headers
    )

    class _FailOpener:
        def open(self, req, timeout=2.0):
            return SimpleNamespace(
                status=503, __enter__=lambda s: s, __exit__=lambda s, *a: False
            )

    with patch("urllib.request.build_opener", return_value=_FailOpener()):
        fail_res = sink.deliver(alert)
    assert fail_res.status == "FAILED"
    assert sink.failure_count == 1
    assert dlq_path.is_file()
    dlq_records = [
        json.loads(line) for line in dlq_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(dlq_records) == 1
    assert dlq_records[0]["alert_id"] == 1


def test_crypto_ws_preset_init_and_offline_mock_stream(tmp_path: Path) -> None:
    cfg_path = tmp_path / "crypto_ws.toml"
    proc = _run_cli("init", str(cfg_path), "--preset", "crypto-ws", "--json")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    info = json.loads(proc.stdout)
    assert info["preset"] == "crypto-ws"

    parsed = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    validate_config(parsed)
    assert parsed["feeds"]["crypto"]["channels"] == ["bookTicker", "depth5", "trade"]

    root_cfg = load_config("mdrap.toml")
    assert "crypto" in root_cfg["feeds"]

    live_db = tmp_path / "live_crypto.db"
    live_proc = _run_cli(
        "live",
        "BTC/USD",
        "--feed",
        "crypto",
        "--mock-feed",
        "--limit",
        "4",
        "--poll-ms",
        "1",
        "--db",
        str(live_db),
    )
    assert live_proc.returncode == 0, live_proc.stderr + live_proc.stdout
    assert live_db.is_file()
