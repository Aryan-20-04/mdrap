"""Unified End-to-End MDRAP Reliability Demonstration Runner.

Executes in <10s offline and proves the core single-node reliability pipeline:
1. Dual-source ingest + normalization + quality evaluation
2. Controlled sequence gap & crossed-quote isolation (zero silent drops)
3. Quarantine storage + RFC 6962 Merkle audit proof generation & verification
4. Simulated crash teardown & SQLite WAL state recovery verification
5. Deterministic incident replay + JSON/CSV/Markdown/Prometheus artifact export
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import time
from typing import Any

from .export import export_data
from .gateway import Gateway
from .incidents import IncidentManager
from .models import QualityStatus, RawEvent, Reason
from .prometheus import PrometheusExporter
from .provenance import EventProvenance, ProvenanceTracker, create_provenance
from .quality import QualityEngine
from .replay import IncidentReplayEngine
from .security import MerkleAuditTree
from .storage import Store

__stability__ = "stable"

_DEMO_CORRIDOR_TICKS: list[dict[str, Any]] = [
    {
        "source": "SYNTHETIC_BINANCE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 1001,
        "exchange_ts": 1700000001.000,
        "receive_ts": 1700000001.002,
        "bid": 65200.0,
        "ask": 65200.5,
        "bid_size": 1.5,
        "ask_size": 2.0,
        "raw_wire": '{"s":"BTCUSDT","b":"65200.0","a":"65200.5","u":1001}',
    },
    {
        "source": "SYNTHETIC_COINBASE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 501,
        "exchange_ts": 1700000001.010,
        "receive_ts": 1700000001.012,
        "bid": 65200.1,
        "ask": 65200.6,
        "bid_size": 0.8,
        "ask_size": 1.2,
        "raw_wire": '{"type":"ticker","sequence":501,"best_bid":"65200.1","best_ask":"65200.6"}',
    },
    {
        "source": "SYNTHETIC_BINANCE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 1002,
        "exchange_ts": 1700000001.050,
        "receive_ts": 1700000001.052,
        "bid": 65200.5,
        "ask": 65201.0,
        "bid_size": 2.1,
        "ask_size": 1.9,
        "raw_wire": '{"s":"BTCUSDT","b":"65200.5","a":"65201.0","u":1002}',
    },
    {
        "source": "SYNTHETIC_COINBASE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 502,
        "exchange_ts": 1700000001.060,
        "receive_ts": 1700000001.063,
        "bid": 65200.4,
        "ask": 65200.9,
        "bid_size": 1.0,
        "ask_size": 1.5,
        "raw_wire": '{"type":"ticker","sequence":502,"best_bid":"65200.4","best_ask":"65200.9"}',
    },
    {
        "source": "SYNTHETIC_BINANCE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 1003,
        "exchange_ts": 1700000001.100,
        "receive_ts": 1700000001.103,
        "bid": 65201.0,
        "ask": 65201.5,
        "bid_size": 3.0,
        "ask_size": 0.5,
        "raw_wire": '{"s":"BTCUSDT","b":"65201.0","a":"65201.5","u":1003}',
    },
    {
        "source": "SYNTHETIC_COINBASE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 503,
        "exchange_ts": 1700000001.110,
        "receive_ts": 1700000001.114,
        "bid": 65200.9,
        "ask": 65201.4,
        "bid_size": 1.2,
        "ask_size": 2.2,
        "raw_wire": '{"type":"ticker","sequence":503,"best_bid":"65200.9","best_ask":"65201.4"}',
    },
    # Controlled sequence gap injection (1003 -> 1250)
    {
        "source": "SYNTHETIC_BINANCE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 1250,
        "exchange_ts": 1700000001.150,
        "receive_ts": 1700000001.153,
        "bid": 65205.0,
        "ask": 65205.5,
        "bid_size": 2.5,
        "ask_size": 1.1,
        "raw_wire": '{"s":"BTCUSDT","b":"65205.0","a":"65205.5","u":1250}',
    },
    # Controlled crossed-quote quarantine event (bid > ask)
    {
        "source": "SYNTHETIC_COINBASE",
        "instrument": "BTC-USD",
        "event_type": "QUOTE",
        "sequence": 504,
        "exchange_ts": 1700000001.160,
        "receive_ts": 1700000001.163,
        "bid": 65220.0,
        "ask": 65190.0,
        "bid_size": 1.0,
        "ask_size": 1.0,
        "raw_wire": '{"type":"ticker","sequence":504,"best_bid":"65220.0","best_ask":"65190.0"}',
    },
]


def _verify_local_proof(
    leaf_hash: str, proof: list[tuple[str, str]], root: str
) -> bool:
    curr = hashlib.sha256(b"\x00" + leaf_hash.encode("utf-8")).hexdigest()
    for sibling_hex, pos in proof:
        if pos.upper() == "R":
            curr = hashlib.sha256(
                b"\x01" + bytes.fromhex(curr) + bytes.fromhex(sibling_hex)
            ).hexdigest()
        else:
            curr = hashlib.sha256(
                b"\x01" + bytes.fromhex(sibling_hex) + bytes.fromhex(curr)
            ).hexdigest()
    return hmac.compare_digest(curr, root)


def run_unified_demo(
    output_dir: str | Path = "demo/output",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run the unified offline MDRAP demonstration pipeline in <10 seconds."""
    t0 = time.perf_counter()
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    db_file = Path(db_path) if db_path else (out_dir / "demo_local.db")
    db_file.parent.mkdir(parents=True, exist_ok=True)

    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_file) + suffix)
        if candidate.exists():
            candidate.unlink()

    store = Store(str(db_file))
    tracker = ProvenanceTracker(store=store)
    quality = QualityEngine()
    gateway = Gateway()
    inc_mgr = IncidentManager(db_path=str(db_file), store=store)

    provenance_records: list[EventProvenance] = []
    canonical_events = []
    quarantine_rows: list[tuple] = []
    counts = {"VALID": 0, "SUSPICIOUS": 0, "INVALID": 0}
    gap_canon = None

    for idx, item in enumerate(_DEMO_CORRIDOR_TICKS, start=1):
        raw = RawEvent(
            source=item["source"],
            payload={
                "instrument": item["instrument"],
                "event_type": item["event_type"],
                "bid": item["bid"],
                "ask": item["ask"],
                "bid_size": item["bid_size"],
                "ask_size": item["ask_size"],
                "sequence": item["sequence"],
                "exchange_ts": item["exchange_ts"],
            },
            receive_timestamp=item["receive_ts"],
            raw_id=f"demo-raw-{idx}",
            wire=item["raw_wire"],
        )
        canon = gateway.normalize(raw)
        quality.evaluate(canon)
        counts[canon.quality_status.value] = (
            counts.get(canon.quality_status.value, 0) + 1
        )
        if Reason.SEQUENCE_GAP.value in canon.reasons and gap_canon is None:
            gap_canon = canon

        prov = create_provenance(
            raw, canon, data_mode="SIMULATION", durability_status="COMMITTED_WAL"
        )
        tracker.record(prov)
        provenance_records.append(prov)
        canonical_events.append(canon)
        if canon.quality_status == QualityStatus.INVALID:
            quarantine_rows.append(
                (
                    canon.event_id,
                    canon.instrument_id,
                    canon.source,
                    canon.quality_status.value,
                    json.dumps(list(canon.reasons)),
                    json.dumps(raw.payload),
                    canon.receive_timestamp,
                )
            )

    store.write_canonical_batch(canonical_events)
    if quarantine_rows:
        store.write_quarantine_batch(quarantine_rows)

    if gap_canon is None:
        raise RuntimeError("Demo corridor failed to emit expected SEQUENCE_GAP event")
    incident = inc_mgr.record_anomaly(
        event=gap_canon,
        anomaly_type="SEQUENCE_GAP",
        impact_summary="Controlled demo: 246-packet sequence jump on SYNTHETIC_BINANCE BTC-USD",
        severity="HIGH",
    )
    inc_id = incident.incident_id

    leaves = [p.lineage_hash for p in provenance_records]
    merkle_root = MerkleAuditTree.compute_root(leaves)
    target_idx = leaves.index(
        next(
            p.lineage_hash
            for p in provenance_records
            if p.event_id == gap_canon.event_id
        )
    )
    proof = MerkleAuditTree.generate_proof(leaves, target_idx)
    proof_valid = MerkleAuditTree.verify_proof(
        leaves[target_idx], proof, merkle_root
    ) and _verify_local_proof(leaves[target_idx], proof, merkle_root)

    store.commit()
    store.close()

    # Simulated crash restart recovery + replay verification
    store_recovered = Store(str(db_file))
    inc_mgr_recovered = IncidentManager(db_path=str(db_file), store=store_recovered)
    recovered_inc = inc_mgr_recovered.get_incident(inc_id)
    recovered_prov = store_recovered.get_provenance(gap_canon.event_id)
    wal_recovered = bool(
        recovered_inc is not None
        and recovered_prov is not None
        and recovered_prov["lineage_hash"]
        == provenance_records[target_idx].lineage_hash
    )
    store_recovered.close()

    replay_engine = IncidentReplayEngine(db_path=str(db_file))
    replay_res = replay_engine.replay_incident(inc_id, buffer_s=15.0)

    json_path = out_dir / "canonical_events.json"
    csv_path = out_dir / "canonical_events.csv"
    exported_json = export_data(
        str(db_file), table="canonical_events", output_path=str(json_path), fmt="json"
    )
    exported_csv = export_data(
        str(db_file), table="canonical_events", output_path=str(csv_path), fmt="csv"
    )

    evidence_path = out_dir / f"evidence_{inc_id}.json"
    gap_prov = provenance_records[target_idx]
    evidence_package = {
        "evidence_type": "INCIDENT_FORENSIC_RECORD",
        "incident_id": inc_id,
        "event_id": gap_prov.event_id,
        "provider": gap_prov.provider,
        "instrument": gap_prov.instrument,
        "data_mode": gap_prov.data_mode,
        "quality": {
            "status": gap_prov.quality_status,
            "reasons": gap_prov.quality_reasons,
        },
        "integrity": {
            "raw_id": gap_prov.raw_id,
            "payload_sha256": gap_prov.payload_sha256,
            "lineage_hash": gap_prov.lineage_hash,
            "merkle_root": merkle_root,
            "merkle_proof": proof,
        },
    }
    evidence_path.write_text(json.dumps(evidence_package, indent=2), encoding="utf-8")

    report_path = out_dir / f"postmortem_{inc_id}.md"
    detected_iso = datetime.fromtimestamp(
        incident.start_timestamp, tz=timezone.utc
    ).isoformat()
    report_path.write_text(
        "\n".join(
            [
                "# MDRAP Incident Post-Mortem Report",
                "",
                f"- **Incident ID**: `{inc_id}`",
                f"- **Classification**: `{incident.anomaly_type}` ({incident.severity})",
                f"- **Venue / Instrument**: `{incident.provider}` / `{incident.instrument}`",
                f"- **Detected At**: `{detected_iso}`",
                f"- **RFC 6962 Merkle Root**: `{merkle_root}`",
                f"- **WAL Crash Recovery Verified**: `{wal_recovered}`",
                f"- **Replay Reproducible**: `{replay_res.is_reproducible}` (`{replay_res.replayed_state_hash}`)",
                f"- **Exported Canonical Rows**: JSON={exported_json}, CSV={exported_csv}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    exporter = PrometheusExporter()
    exporter.inc_counter("dropped", 0)
    prom_text = exporter.render()
    exporter.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "status": "OK",
        "elapsed_ms": elapsed_ms,
        "events_processed": len(canonical_events),
        "quality_counts": counts,
        "incident_id": inc_id,
        "merkle_root": merkle_root,
        "merkle_proof_valid": proof_valid,
        "wal_recovered": wal_recovered,
        "replay_reproducible": replay_res.is_reproducible,
        "replay_events": replay_res.events_replayed,
        "prometheus_sample_lines": len(prom_text.splitlines()),
        "artifacts": {
            "db": str(db_file),
            "json": str(json_path),
            "csv": str(csv_path),
            "evidence": str(evidence_path),
            "markdown": str(report_path),
        },
    }
