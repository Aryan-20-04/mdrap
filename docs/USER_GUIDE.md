# MDRAP User Guide

MDRAP is a single-node market data validation, normalization, cross-feed reconciliation, and crash-safe WAL sidecar library and CLI (`Linux`, `Windows`, `macOS`, Python `3.10–3.13`).

## 1. Quick Start & Diagnostics

```bash
pip install mdrap
mdrap quickstart    # Bundled 100-tick sample: validation, quarantine & WAL replay (<1s)
mdrap doctor        # Native C fastpath, live SHM v3 roundtrip & fsync durability check
```

See the [Quickstart Guide](quickstart.md) and [Installation Guide](installation.md).

## 2. Core Workflows

- **Live Crypto & Venue Monitoring**: [Live Monitoring Guide](guides/live-monitoring.md) (`mdrap live`, WebSocket connectors, watchdog alerts).
- **Research & Deterministic Backtesting**: [Research & Backtesting Guide](guides/research-backtesting.md) (deterministic `Engine.step()`, historical replay).
- **Quarantine & Merkle Audit Verification**: [Audit Verification Guide](guides/audit-verification.md) (SHA-256 Merkle proofs, zero silent drops).
- **Production Single-Node Deployment**: [Operations Guide](guides/operations.md) (Docker Compose, Caddy TLS, online backups via `scripts/backup.py`, Prometheus `/metrics`).

## 3. Reference & Extending

- [CLI Reference](cli-reference.md) — full command index (`mdrap --help`)
- [Python SDK Guide](SDK_GUIDE.md) — synchronous/async clients, `Engine`, SHM v3 readers
- [15 Quality Rules Reference](reference/rules.md) — `MD001–MD015` status lattice and payloads
- [Custom Feed Adapter Guide](extending/feed-adapter.md) — `FeedAdapter` protocol and conformance tests
- [Benchmarks & Status](benchmarks.md) · [Platform Status](status.md)
