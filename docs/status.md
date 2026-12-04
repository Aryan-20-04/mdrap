# MDRAP Platform Status & Verification Assessment (v6.0.8)

This document provides an honest, auditable record of the verification status of MDRAP as of **v6.0.8** (`audit/claims_manifest.json` and `audit/v6.0.8/`). It delineates verified single-node tiers, read-only boundaries, and non-goals.

---

## 1. Executive Summary

| Operating Mode | Scope | Verification Status | Operational Clearance |
| --- | --- | --- | --- |
| **Mode A** | Single-Host Process Isolation, Native C Fastpath & SHM v3 | 1,600+ core test suite passed cleanly (Windows, local) | Verified Single-Node Read-Only Sidecar |
| **Mode B** | Multi-Host Distributed Clustering & Failover | **NOT SUPPORTED** | Strictly Single-Node Scope (Architectural Non-Goal) |
| **Mode C** | Live Venue Ingestion & External Observer Sidecar | **VERIFIED** | Live Public Market Data & Read-Only Monitoring (`src/mdrap/live.py`, `external_sidecar/mdrap_observer/`) |
| **Mode D** | Physical Kernel-Bypass Hardware Acceleration (AF_XDP/DPDK) | **OUT OF SCOPE / HARDWARE DEPENDENT** | No hardware-bypass drivers shipped in core |

---

## 2. What Is Verified (v6.0.8 Baseline)

### 2.1 Test Suite & Mathematical Parity
- **1,600+ Core Automated Tests**: Verified on Windows (Linux & macOS verification pending CI); exact pass/skip/deselect counts are recorded in [`audit/claims_manifest.json`](../audit/claims_manifest.json) (external observer sidecar suite verified separately: 117 collected (96 test functions, parametrized)). See [Claims Verification Contract](claims-verification.md).
- **Dual-Tier Parity Guarantee**: Native C hot-path kernel (`src/mdrap/fastpath.c`, `src/mdrap/fastpath.py`) and pure Python fallback (`MDRAP_DISABLE_FASTPATH="1"`) produce bit-for-bit identical outputs across all 15 deterministic quality rules (`MD001`–`MD015`, synchronized via `tools/gen_reasons.py`).
- **Strict Boolean & Schema Rejection**: Type-enforcing validators reject Python booleans, `NaN`, infinity, and malformed strings before numeric schema checks.

### 2.2 Storage & Durability Engine (`IngestLog` & SQLite WAL)
- **CRC-32 Binary WAL Append**: Admitted market events are written to an IEEE 802.3 CRC-32 checksummed WAL (`src/mdrap/ingestlog.py`) with configurable `fsync` policy and atomic batch semantics.
- **SQLite WAL Projection & Merkle Quarantine**: Batched `executemany` projections (`src/mdrap/storage.py`) and SHA-256 quarantine Merkle chaining (`quarantine_merkle_log`) isolate `INVALID` events without silent drops.
- **Run-Scoped Identity**: Monotonic run-scoped identifiers eliminate primary key collisions across service restarts.

### 2.3 Single-Node Shared Memory & Read-Only Observer Sidecar
- **Local SPMC Shared Memory Ring Buffer (SHM v3)**: 128-byte cache-line aligned seqlock slots (`src/mdrap/shm.py`) for sub-microsecond local IPC (`mode 0600` on POSIX), plus TCP streaming (`src/mdrap/service.py`).
- **External Observer Sidecar (`external_sidecar/mdrap_observer/`)**: Independent read-only cockpit consuming only public `SHMReader` and `StreamClient` interfaces with deterministic epoch/sequence tracking and asynchronous JSONL export.

### 2.4 Cryptographic Lineage & Auditing
- **SHA-256 Merkle Chain**: Every administrative action and quarantined batch links into a verifiable hash chain.
- **Companion Separation (`packages/`)**: Trading strategies, matching engines, pre-trade risk gates, options pricing, and TCA reside outside `mdrap-core` (pruned from core in v6.0.8).

---

## 3. What Is NOT Supported / Explicitly Gated

### 3.1 Mode B: Multi-Host Distributed Consensus & Clustering
- **Status**: **NOT SUPPORTED / ARCHITECTURAL NON-GOAL**
- **Reasoning**: MDRAP is strictly scoped as a single-node embedded validation and capture sidecar. Distributed clustering modules were removed from core in v6.0.8. See [Scope & Guarantees Specification](product/scope-and-guarantees.md) for supported topologies.

### 3.2 Mode D: Physical Kernel-Bypass Hardware Offload
- **Status**: **NOT INCLUDED IN CORE**
- **Reasoning**: Kernel-bypass NIC capture (Solarflare EF_VI, AF_XDP/DPDK, FPGA bitstreams) is outside the zero-dependency Python/C core scope.

### 3.3 Public PyPI Distribution
- **Status**: **SOURCE / WHEEL DISTRIBUTION**
- **Reasoning**: Distributed via Git source repository and build artifacts (`pyproject.toml`, `scripts/verify_release_artifacts.py`).

---

## 4. Known Architectural Boundaries

### 4.1 Adapter Lifecycle Supervision
> [!NOTE]
> Inbound market data feeds run as independent client processes (`mdrap live`, standalone scripts, or gateway daemons). The HTTP API server records registration metadata (`REGISTERED_NOT_RUNNING`) and does not spawn or supervise external background socket processes.

### 4.2 Single-Writer WAL Concurrency
- `IngestLog` is structured for high-throughput single-writer serialization with concurrent readers. Multiple OS processes must not write concurrently to the same WAL segment directory.
