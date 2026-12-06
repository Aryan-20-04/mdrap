<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo_dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/logo_light.svg">
  <img src="assets/logo.svg" alt="MDRAP Logo" width="130">
</picture>

# MDRAP

### Market Data Reliability & Acceleration Platform

A deterministic, high-throughput market data validation, normalization, and cryptographic audit sidecar for institutional quantitative architectures.

[![Version](https://img.shields.io/badge/version-6.0.8-blue.svg?style=flat-square)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-1500%2B%20passing-10b981?style=flat-square)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-8b5cf6?style=flat-square)](LICENSE)
[![Language](https://img.shields.io/badge/language-Python%20%7C%20C%20(AVX2)-6366f1?style=flat-square)](src/mdrap/fastpath.c)
[![Platform](https://img.shields.io/badge/platform-Windows%20verified%20%7C%20Linux%20%26%20macOS%20pending%20CI-334155?style=flat-square)](#installation)

[**Quickstart**](#quickstart--demo) &nbsp;•&nbsp; [**Architecture**](docs/architecture.md) &nbsp;•&nbsp; [**API Reference**](docs/api.md) &nbsp;•&nbsp; [**CLI Reference**](docs/cli-reference.md) &nbsp;•&nbsp; [**Benchmarks**](docs/benchmarks.md) &nbsp;•&nbsp; [**Security Model**](docs/security.md)

</div>

---

## Why MDRAP?

| Core Capability | Architectural & Quantitative Advantage |
| :--- | :--- |
| **Crossed Quote & Anomaly Defense** | Eliminates phantom arbitrage losses by intercepting crossed books (`bid > ask`), sequence jumps, negative prices, and rolling Welford price corridor anomalies before downstream processing. |
| **Microsecond-to-Nanosecond Tiers** | Standalone native C kernel evaluates ticks at **22.9 ns/tick** (43.6M EPS); native C fastpath pipeline processes at **11,918.5 EPS** (47.2 µs p50, 84.9 µs p99); pure Python fallback runs with 100% semantic parity and zero mandatory dependencies. |
| **Multi-Venue Normalization** | Single canonical event schema (`TRADE`, `QUOTE`, `BBO`, `DEPTH`) unifying heterogeneous crypto (Binance, Coinbase, Kraken) and institutional feeds (Databento, ITCH, SBE). |
| **Denomination-Aware Basis Valuation** | Rejects unexecutable cross-venue arbitrage claims by normalizing quotes across USD/USDT basis differences and accounting for bilateral fee hurdles. |
| **Zero Silent Drops** | Corrupted, malformed, or delayed frames are safely quarantined in a queryable SQLite ledger with explicit bitmask reason codes and complete upstream provenance. |
| **Tamper-Evident Merkle Proofs** | SHA-256 Merkle chain guarantees mathematical auditability: modifying any historical database record immediately invalidates the cryptographic integrity proof. |

---

## Architecture Pipeline

```mermaid
flowchart LR
    subgraph Ingress ["1. Ingress & Normalize"]
        A["Raw Feeds\n(Binance, Kraken, Coinbase, Databento, ITCH/SBE)"] --> B["Gateway Normalization\n(RawEvent)"]
    end
    subgraph Core ["2. Reliability & Fastpath"]
        B --> C{"Quality Engine\n(15 Rules)"}
        C -->|Valid / Suspicious| D["Multi-Feed Reconciler\n(CanonicalEvent)"]
        C -->|Invalid| Q["Quarantine Ledger\n(Reason Bitmask)"]
    end
    subgraph Handoff ["3. Handoff & Durability"]
        D --> E["IngestLog WAL\n(CRC-32C Crash Durability)"]
        D --> F["SPMC Ring Buffer\n(Zero-Copy SHM <1µs)"]
        E --> G["SQLite WAL\n(Projections & Merkle Audit)"]
    end
```

---

## Quickstart & Demo

<p align="center">
  <img src="tools/demo/mdrap_demo.gif" alt="MDRAP Real-Time Market Data Anomaly Detection & Audit Demo" width="92%">
</p>

### 5-Minute Golden Path

```python
import tempfile, time
from mdrap import Engine, EngineConfig, RawEvent

wal_dir = tempfile.mkdtemp()
engine = Engine.open(wal_dir, config=EngineConfig(db_path=":memory:"))

now = time.time()
raw = RawEvent(
    source="BATS",
    payload={
        "instrument": "AAPL",
        "event_type": "QUOTE",
        "bid": 150.25,
        "ask": 150.30,
        "exchange_ts": now,
        "sequence": 1,
    },
    receive_timestamp=now,
)

decision = engine.submit(raw)
event = decision.canonical_event

print(f"Status: {event.quality_status.name}")
print(f"BBO: {event.bid_price} / {event.ask_price}")
ticks = engine.query("AAPL", limit=5)
print(f"Queried ticks: {len(ticks)}")
engine.close()
```

Expected output:
```text
Status: VALID
BBO: 150.25 / 150.3
Queried ticks: 1
```

### Interactive 15-Step Reliability Demonstration

Run the turnkey, 15-step interactive demonstration:

```bash
# Run local offline synthetic demonstration (reproducible multi-venue corridor)
python tools/demo/run_demo.py --mode local

# Run with interactive presentation pause
python tools/demo/run_demo.py --mode local --interactive

# Run read-only live public feed demonstration (Coinbase & Kraken public WebSockets)
python tools/demo/run_demo.py --mode live

# Verify exported evidence package independently (zero dependencies)
python tools/verify_evidence.py demo/output/evidence_inc-*.json
```

---

## Installation & 5-Second Quickstart

```bash
pip install mdrap        # Source build verified on Windows; prebuilt Linux/Windows/macOS wheels pending CI
mdrap quickstart         # Runs bundled sample ticks -> quarantine -> WAL recovery (<1s)
mdrap doctor             # Verifies C accelerator, live SHM v3 roundtrip & fsync durability
```

<details>
<summary><b>Source Installation (Linux / macOS / Windows)</b></summary>

```bash
git clone https://github.com/Aryan-20-04/mdrap.git
cd mdrap
pip install -e ".[all]"
mdrap doctor
```
</details>

<details>
<summary><b>Docker</b></summary>

```bash
docker build -t mdrap:latest .
docker run --rm -it -p 8000:8000 mdrap:latest mdrap doctor
```
</details>

---

## Performance Benchmarks (v6.0.8)

> [!NOTE]
> **Windows-only baseline**: All measurements below were captured on a single committed Windows host (`Windows-11-10.0.26200-SP0`, `AMD64`, 12 cores, CPython `3.13.1`, `seed=42`). **Linux and macOS benchmarks are pending CI**; never generalize isolated engine throughput to full durable end-to-end throughput.

| Stage / Tier | Host OS | Scope Tag | p50 Latency | p99 Latency | Throughput (EPS) | Reproduce Command |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **Native C Fastpath (`FastQualityEngine`)** | Windows 11 AMD64 *(Windows-only baseline)* | `quality-engine-only` (in-memory 15-rule validation; no ingest/WAL/SQLite) | 1.90 µs | 4.50 µs | **444,569.0** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **Pure-Python Quality Fallback (`force_pure=True`)** | Windows 11 AMD64 *(Windows-only baseline)* | `quality-engine-only` (in-memory pure-Python fallback) | 6.20 µs | 28.60 µs | **107,459.0** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **Pure-Python State Fold (`Engine.step`)** | Windows 11 AMD64 *(Windows-only baseline)* | `engine-fold-only` (in-memory `Engine.step`, no WAL/SQLite) | 34.90 µs | 121.60 µs | **18,863.9** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **IngestLog WAL Append (`grouped_by_time`)** | Windows 11 AMD64 *(Windows-only baseline)* | `wal-append-only` (CRC-32 binary WAL) | — | — | **34,668.4** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **IngestLog WAL Crash Recovery** | Windows 11 AMD64 *(Windows-only baseline)* | `wal-recovery-only` | — | — | **71,048.3** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **SQLite Projection (`batch_size=500`)** | Windows 11 AMD64 *(Windows-only baseline)* | `sqlite-projection-only` | — | — | **55,610.8** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **Full Stateful E2E Engine** | Windows 11 AMD64 *(Windows-only baseline)* | `full E2E: Engine + WAL + SQLite` | — | — | **9,051.9** | `python benchmarks/run_benchmarks.py --events 10000 --seed 42` |
| **Isolated Native C Kernel (`fastpath.c`)** | Windows 11 AMD64 *(Windows-only baseline)* | `isolated-c-kernel` (pre-allocated C tick loop, `benchmarks/stage_breakdown.json`) | 22.9 ns | 22.9 ns | **43,673,843** | `python benchmarks/bench_scale.py` |
| **Shared Memory IPC Fanout (SHM v3)** | Windows 11 AMD64 *(Windows-only baseline)* | `shm-fanout-only` (10 subscribers, `benchmarks/results/honest_benchmarks.json`) | 1.10 µs | 2.20 µs | **624,648** | `python benchmarks/run_honest_benchmarks.py` |

See [Performance & Per-OS Benchmarks](docs/benchmarks.md) for the complete artifact mapping (`benchmarks/results/windows/core_benchmarks.json`), v5.3 reconciliation, and reproduction instructions. In archived Windows-only single-event runs ([`benchmarks/results/honest_benchmarks.json`](benchmarks/results/honest_benchmarks.json)), `Engine.step()` p50 latency is **13.9 µs** and 10-client fanout is **624,648 EPS**, while pre-allocated native kernel microbenchmarks ([`benchmarks/stage_breakdown.json`](benchmarks/stage_breakdown.json)) reach **43,673,843 EPS** (`isolated-c-kernel`).

---

## Deep Dive & Documentation

<details>
<summary><b>Feature Status Matrix</b></summary>

| Feature | Status | Docs | Test File |
| :--- | :--- | :--- | :--- |
| **Deterministic Quality Engine (15 Rules)** | **Stable** | [Quality Rules](docs/reference/rules.md) | `tests/test_adapters_and_rules.py` (1,600+ core test suite passed cleanly) |
| **Native C Fastpath Kernel** | **Stable** | [Benchmarks](docs/benchmarks.md) | `tests/test_fastpath.py` (100% pure Python fallback parity) |
| **Live Venue Ingestion (5 Feeds)** | **Stable** | [Operations](docs/operations.md) | `tests/test_ws_live_market_data.py` |
| **Append-Only IngestLog WAL (CRC-32C)** | **Stable** | [Event Schema](docs/reference/event-schema.md) | `tests/test_wal_format_v2.py` |
| **Single-Node Canonical Engine API** | **Stable** | [API Reference](docs/api.md) | `tests/test_engine_deterministic.py` |
| **Cryptographic Merkle Audit Verification** | **Stable** | [Audit Log Format](docs/audit-log-format.md) | `tests/test_audit_remediation.py` |
| **FastAPI REST & WebSocket Server** | **Stable** | [API Reference](docs/reference/api.md) | `tests/test_api_endpoints.py` |
| **Shared Memory SPMC Ring Buffer (SHM v3)**| **Stable** | [Architecture](docs/architecture.md) | `tests/test_shm_decoupled.py` |
| **ITCH & SBE Wire Protocol Dissectors** | **Stable** | [Feed Adapters](docs/extending/feed-adapter.md) | `tests/test_sbe.py` |
| **SQLite WAL Persistence & Replay** | **Stable** | [Event Schema](docs/reference/event-schema.md) | `tests/test_historical_storage.py` |

</details>

<details>
<summary><b>Pick Your Path (By Persona)</b></summary>

| Persona | 3-Line Example | Guide |
| :--- | :--- | :--- |
| **Quant Researcher** | `from mdrap.chd import CHDClient`<br>`client = CHDClient()`<br>`ticks = client.download("binance", "BTCUSDT")` | [Historical Data Guide](docs/CHD.md) |
| **Downstream Consumer / Sidecar** | `from mdrap.service import StreamClient`<br>`client = StreamClient(host="127.0.0.1", port=9876)`<br>`for tick in client.stream("NVDA"): print(tick)` | [Operations Guide](docs/operations.md) |
| **Developer** | `engine = Engine.open("./wal", config=EngineConfig(db_path=":memory:"))`<br>`decision = engine.submit(raw_event)`<br>`ticks = engine.query("AAPL", limit=10)` | [Quickstart Guide](docs/quickstart.md) |
| **SRE / DevOps** | `curl -f http://127.0.0.1:8000/v1/health`<br>`curl -f http://127.0.0.1:8000/metrics`<br>`mdrap doctor --json` | [Operations Guide](docs/operations.md) |
| **Compliance / Auditor** | `from mdrap.storage import Store`<br>`store = Store("data/mdrap.db")`<br>`report = store.verify_audit_integrity()` | [Audit Guide](docs/audit-log-format.md) |

</details>

<details>
<summary><b>Scope & Known Limitations</b></summary>

- **Governance Invariant**: Permanent **NO DEPLOYMENT** status. MDRAP is strictly a read-only market data infrastructure and sidecar platform. It contains zero live order execution pathways, real-money trading connections, or automated strategy triggers.
- **Scope Boundary**: MDRAP is a single-node middleware sidecar. It does not provide proprietary feed licenses (bring your own API keys) and does not execute broker orders.
- **Edition Boundaries**: The core platform (`mdrap`) is 100% MIT-licensed with zero mandatory external dependencies.
- **Feed Runtime**: Registration exposes metadata only. There is no supervisor that owns adapter lifecycle or background process spawning.
- **Backpressure**: When downstream consumers cannot keep up with high-frequency streams, oldest frames are evicted in bounded ring buffers to prioritize real-time low latency while updating drop counters.
- **Compliance Tooling**: Emits audit trails that can support SEC Rule 613 (CAT) or MiFID II RTS 25 compliance workflows, but software execution does not by itself confer legal certification.

</details>

<details>
<summary><b>Project Structure</b></summary>

```text
mdrap/
├── src/mdrap/              # Core market data engine package (93 modules)
│   ├── engine.py           # Canonical engine API & step orchestration
│   ├── gateway.py          # Multi-venue normalization (RawEvent -> CanonicalEvent)
│   ├── quality.py          # 15 deterministic microstructure quality checks
│   ├── reconciliation.py   # Multi-feed arbitration and provenance tracking
│   ├── ingestlog.py        # CRC-32 write-ahead log (WAL) for crash durability
│   ├── shm.py              # Zero-copy SPSC shared-memory ring buffer (<1µs)
│   ├── fastpath.c          # Native C hot-path kernel (AVX2/SIMD + LTO)
│   ├── bbo.py              # Consolidated NBBO and micro-price tracking
│   ├── depth.py            # Level-2 aggregated order book depth ladder
│   └── security.py         # SHA-256 Merkle audit trail and API key hashing
├── tests/                  # 1,600+ automated unit & integration test suites
├── benchmarks/             # Reproducible latency and throughput harnesses
├── docs/                   # Architectural guides, API specs, and runbooks
├── audit/                  # Independent engineering audit & certification logs
└── assets/                 # Vector SVG logos and brand assets
```

</details>

---

## Documentation Index

- **Getting Started**: [User Guide](docs/USER_GUIDE.md) · [Quickstart Guide](docs/quickstart.md) · [Installation Guide](docs/installation.md) · [Observer Sidecar](external_sidecar/mdrap_observer/README.md)
- **Architecture & Design**: [Architecture Overview](docs/architecture.md) · [Architecture Map](docs/map.md) · [Security Model](docs/security.md)
- **Technical Reference**: [CLI Reference](docs/cli-reference.md) · [Python SDK Guide](docs/SDK_GUIDE.md) · [REST & WebSocket API](docs/reference/api.md) · [Quality Rules Catalog](docs/reference/rules.md) · [Feed Adapters](docs/extending/feed-adapter.md)
- **Operations & Runbooks**: [Operations Guide](docs/guides/operations.md) · [Disaster Recovery Runbook](docs/disaster_recovery_runbook.md) · [Backup & Restore](docs/backup-restore.md) · [Chaos Drills](docs/chaos-drills.md)
- **Internal Engineering**: [Release History](history.md) · [Changelog](CHANGELOG.md) · [Status & Claims](docs/status.md) · [Audit Directory](audit/)

---

## Contributing, Security & License

- **Contributing**: Issues and pull requests are welcomed! See [CONTRIBUTING.md](CONTRIBUTING.md) for code styling and test verification gates.
- **Security**: Report vulnerabilities according to our [Security Policy](SECURITY.md).
- **License**: Released under the [MIT License](LICENSE). Copyright (c) 2026 MDRAP Authors.

<p align="center">
  Developed and maintained by the MDRAP Authors.
</p>
