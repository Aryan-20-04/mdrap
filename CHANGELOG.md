# Changelog

All notable changes to MDRAP are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Breaking Changes
- **Removed legacy `config.yaml` loader (`58da94c`, `13d8f4d`)**: `mdrap.config.load_config()` now raises `RuntimeError` instead of loading YAML configuration files (target release: **6.1.0** per SemVer 2.0.0 — no version bump yet). **Migration**: convert legacy files with `mdrap config migrate --file config.yaml --out mdrap.toml` (self-contained parser) and load configuration via `mdrap.config_loader.load_config()`.

### Deprecated
- **`cmd_flow` flags (`5488d9f`)**: `--whales`, `--export`, and `--open` are accepted for one minor release and emit `Warning: <flag> is no longer implemented, had no effect (will be removed in the next minor release).` to stderr; the unreachable dead "Whale Blocks" / CSV stub block after `return 0` in `src/mdrap/cli/market.py` has been removed.

### Removed
- **Unpublished `compat/` and `contrib/` distributions (`9b453a9`, `9383c75`)**: Deleted `compat/` (`mdrap-compat`) and `contrib/` (`mdrap-contrib`), which were never published to PyPI or TestPyPI (HTTP 404), along with their CI, release-verifier, and documentation references.

### Changed & Fixed
- **CLI, runtime, and packaging hygiene (`05e4c39`, `04ae9cd`, `cbf6df7`)**:
  - Dropped the redundant `_fsync_dir` wrapper in `src/mdrap/engine.py` in favor of calling `_durability.fsync_dir` directly.
  - Marked consumer SDKs as `EXPERIMENTAL` in `sdk/README.md`.
  - Guarded `src/mdrap/cli/__main__.py` with `if __name__ == "__main__":` so importing it no longer launches the interactive REPL.
  - Loaded `_NATIVE_SPSC` unconditionally in `src/mdrap/supervisor.py` so `MDRAP_DISABLE_FASTPATH` toggles cleanly at runtime.
  - Migrated `pyproject.toml` `[project.license]` to PEP 639 SPDX format (`license = "MIT"`, `license-files = ["LICENSE"]`), bumped `setuptools>=77.0.0`, and removed the unmatched `*.h` glob from `MANIFEST.in`.
  - Replaced `from ._common import *` with explicit imports across all 6 `src/mdrap/cli/*.py` modules, re-enabled Ruff `F403`/`F405`, and added `src/` to the CI Ruff `F821` check (`5488d9f`).

### Behavior Changes
- **SHM vs. TCP Sequence Isolation**: Decoupled `SHMWriter`'s shared-memory ring sequence from `MarketDataDaemon._global_seq` (`src/mdrap/shm.py`, `src/mdrap/service.py`) so SHM `TICK`/`DEPTH` writes allocate contiguous ring sequences independently of TCP broadcasts; TCP L1 subscribers no longer observe unreplayable sequence holes (`gaps_detected == 0`) while SHM consumers keep strictly contiguous ring slots.

### Phase 1 — Cross-Platform Hardening, Security Fixes & CI Matrix
- Expanded GitHub Actions `ci.yml` across `ubuntu-latest`, `windows-latest`, and `macos-latest` on Python `3.10`–`3.13` with native C compilation, `HAS_SHM` / `HAS_FASTPATH` assertions, pure-Python fallback parity runs, and `fetch-depth: 0` commit ancestry checks in `.github/workflows/claims-refresh.yml` *(Linux & macOS CI matrix verification pending CI)*.
- Added cross-platform durable `fsync` helper (`src/mdrap/_durability.py`) supporting macOS `F_FULLFSYNC` with fallback and eliminating silent `except Exception: pass` persistence drops (`ingestlog.py`, `pipeline.py`, `journal.py`, `archive.py`).
- Hardened shared memory v3 (`src/mdrap/shm.py`, `mdrap_core.c`, `_fastpath_c.c`, `fastpath.c`) for macOS 31-byte POSIX SHM name bounds, descriptor `fchmod(0600)`, Windows ARM64 barriers, slot-before-header initialization, and replay ring concurrency locks.
- Remediated Bandit findings (URL scheme validation in `client.py` and `live.py`, allowlisted partition keys in `columnar.py`), emitted explicit `UserWarning` on native fallback (`fastpath.py`), cleaned 31 obsolete module tests, and fixed native binary wheel bundling (`setup.py`, `src/mdrap_build.py`).

### Phase 2 — Package Rename, Quickstart, Doctor Upgrades, Docker & Streamlined Docs
- Renamed primary distribution package from `mdrap-core` to `mdrap` across `pyproject.toml`, `MANIFEST.in`, release verifiers, and user guides.
- Added bundled sample dataset (`src/mdrap/samples/sample_ticks.jsonl`) and offline `mdrap quickstart` (`qs`) subcommand (`<5s` end-to-end validation and WAL recovery check).
- Upgraded `mdrap doctor` with OS-specific native binary detection, live SHM v3 roundtrip probing, durability primitive reporting, and `degraded_reasons`.
- Updated `Dockerfile` and added multi-arch `.github/workflows/docker.yml`.
- Moved internal engineering ledgers and ADRs under `docs/internal/`, added `docs/USER_GUIDE.md`, and expanded `tools/check_docs.py` to verify backticked repo paths and live CLI subcommands.

### Phase 3 — Full 15-Rule C Parity, Unified Demo, Observability & Adapter Conformance
- Achieved full 15-rule (`MD001`–`MD015`) native C vs. pure-Python parity in `fastpath.c` and `fastpath.py` (adding `XNSE`, `XETR`, and `XTKS` venue corridor rules) and fixed pipeline sanitizer rejection (`pipeline.py`) to emit `SECURITY_REJECT`.
- Documented all 15 rules in `docs/reference/rules.md` and fixed `docs/extending/feed-adapter.md` signatures and imports, both guarded by executable `# doc-test` verification and `tests/test_adapter_conformance.py`.
- Added `crypto-ws` configuration preset (`mdrap.toml`, `mdrap init --preset crypto-ws`, offline `mdrap live --feed crypto --mock-feed`).
- Added self-contained `<10s` `mdrap demo` runner (`src/mdrap/demo_runner.py`), fixed `Store._reader_connection()` / `IncidentManager` pooled reader lease handling, added `deploy/grafana/mdrap-dashboard.json`, and verified (Windows baseline; Linux/macOS pending CI) Prometheus drop/error counters, webhook HMAC signing + dead-letter spillover, and JSON/CSV exports.

### Phase 4 — Per-OS Seeded Benchmarks, Release Process & Scheduled Dependency CI
- Updated `benchmarks/run_benchmarks.py` (`--seed`, `_os_bucket()`) to output per-OS results under `benchmarks/results/{linux,windows,macos}/` with host/CPU/Python/fastpath/seed metadata and recorded fresh Windows 11 AMD64 (`seed=42`) baseline results in `benchmarks/results/windows/core_benchmarks.json`.
- Reconciled `docs/benchmarks.md` against `audit/v5.3/raw/benchmarks_raw.json` and current core scope (`506,037.8` vs. `186,789.0` EPS historical figures tagged with OS).
- Added `docs/RELEASE_CHECKLIST.md` (with merge-commit-only GitHub branch ruleset configuration) and weekly unpinned dependency audit workflow `.github/workflows/ci-latest-deps.yml`.

## [6.0.8] - 2026-11-20

### Core Architecture Pruning, Dependency Decoupling & Read-Only Infrastructure Certification
- **Core Architecture Pruning (28 Modules Removed, -16,693 Net LOC)**:
  - Pruned dead, speculative, and out-of-scope enterprise/trading components:
    - *Trading & Risk Stubs*: `backtest.py`, `fix_engine.py`, `options.py`, `risk.py`, `shadow.py`, `strategy_sdk.py`, `tca.py`, `vessel.py`.
    - *Distributed Clustering & Multi-Node*: `consensus.py`, `failover.py`, `journal_replicator.py`, `partition.py`, `async_fanout.py`, `network.py`, `multicast_arbitrator.py`, `pcap.py`, `scheduler.py`, `sample_plugins.py`.
    - *Duplicate Protocols & Secondary Gateways*: `cme.py`, `eurex.py`, `gateway_tcp.py`, `mbo.py`, `flow_tracker.py`, `bardb.py`, `chd_history.py`, `workload_simulator.py`.
    - *Ad-Hoc Stress Scripts & External Sinks*: `stresstest.py`, `kafka_sink.py`.
  - Inlined zero-allocation SPSC ring queues (`PySpscRingQueue`, `SpscRingQueue`, `ChannelIngressSequencer`) directly into `src/mdrap/supervisor.py`.
  - Relocated hardware nanosecond latency converter `compute_latencies_us(durations_ns: list[int]) -> dict` to `src/mdrap/metrics.py`.
  - Streamlined `cmd_stress` to benchmark via native engine primitives with zero synthetic bloat.
  - Reduced Python modules in `src/mdrap/` from 121 to 93 files (-23.1%).
- **Dependency Reduction & Packaging Streamlining**:
  - Removed 4 heavy optional dependencies: `confluent-kafka`, `duckdb`, `pyarrow`, and unbundled `pyyaml`.
  - Reduced wheel package size by 16.0% (710 KB -> 596 KB) and source distribution by 12.6% (1,167 KB -> 1,019 KB).
  - Maintained zero mandatory runtime dependencies in `mdrap-core` (pure Python stdlib + optional native C compilation).
- **Performance & Latency Optimization**:
  - Dedicated native fastpath microbenchmarks achieved up to 11,918.5 EPS (2.1x improvement over baseline 5,635.4 EPS) with 47.2 µs p50 and 84.9 µs p99 processing latency.
  - Standard end-to-end pipeline benchmark with SQLite WAL storage reproduced at ~5,991.3 EPS with 75.3 µs p50 and 374.2 µs p99 processing latency, with zero dropped events and zero storage conflicts.
  - Shared memory ring buffer achieves sub-microsecond IPC latency (22.9 ns seqlock write, <1 µs IPC read), while TCP streaming daemon handles multi-client socket fanout at low-millisecond network latencies.
- **Read-Only Infrastructure & Governance Affirmation**:
  - Re-certified strict **NO DEPLOYMENT** policy: zero live order execution paths, zero real-money trading capabilities, zero broker credentials required.
  - Full regression suite verified clean: 1,489 passed, 32 skipped, 0 failed.
  - Pure-Python fallback verified: 100% semantic parity with native C hot path.

## [6.0.0] - 2026-11-11

### Strategic Product Reset, Read-Only Assurance Platform & Launch Experience
- **Strategic Identity & Boundary Consolidation**:
  - Refocused MDRAP strictly as an independent, read-only market-data reliability, provenance, and forensic evidence sidecar.
  - Eliminated order routing, execution logic, trading terminals, and corporate filing shims from core engine.
  - Preserved 100% passive, non-intrusive tap architecture with zero private key requirements.
- **15-Step Interactive Demonstration (`tools/demo/run_demo.py`)**:
  - Built repeatable, turnkey demonstration supporting Mode A (offline synthetic multi-venue corridor) and Mode B (read-only live public feeds).
  - Validates 15 core architectural invariants: dual-venue normalization, telemetry, sequence tracking, SHA-256 provenance, 15-rule quality engine, sequence gap injection, quarantine, incident creation, RFC 6962 Merkle tree anchoring, crash teardown, WAL recovery, deterministic replay, standalone verification, and post-mortem export.
- **Self-Hosted Deployment Experience (`deploy/`)**:
  - Multi-stage Dockerfile and docker-compose.yml running as unprivileged user `10001` with `cap_drop: [ALL]` and read-only rootfs.
  - Hardened Linux systemd service unit (`deploy/mdrap.service`) with `ProtectSystem=strict` and `NoNewPrivileges=true`.
  - Automated pre-flight environment validator (`deploy/validate_environment.py`) and non-intrusive container health probe (`deploy/healthcheck.py`).
- **Comprehensive Developer Documentation (`docs/developer/`)**:
  - Published 18 comprehensive technical guides covering getting started, installation, configuration, architecture, connectors, provenance, quality engine, incidents, replay, evidence verification, CLI reference, API reference, deployment, troubleshooting, security, limitations, and demo walkthrough.
- **Headless CLI & Terminal Operator Experience**:
  - Streamlined CLI command suite with Rich and plain-text fallbacks, non-TTY pipe support, structured exit codes, and automated pre-flight diagnostics.
  - Zero browser frontend, zero web dashboard, zero external UI dependencies.
- **Design Partner Onboarding Package (`business/phase4/`)**:
  - Authored 5-stage onboarding workflow, technical discovery questionnaire, 30-day pilot agreement, deployment checklist, weekly review template, and clean decommissioning protocol.
  - Published technical marketing whitepapers on why sequence gaps matter, deterministic replay value, and read-only security.

## [5.3.0] - 2026-11-05

### Independent Engineering Remediation, Quantitative Hardening & Release Certification
- **Native C Fastpath Isolation & Pure Python Parity**:
  - Remediated `FastQualityEngine(force_pure=True)` in `src/mdrap/fastpath.py` to completely decouple `_engine_ptr_c` and set `is_native=False`.
  - Verified pure-Python fallback achieves **170,079.5 EPS** while native C achieves **510,820.1 EPS** (true **3.00x** speedup), resolving historical benchmark coupling where fallback ran the C extension.
- **Microstructure Strategy Decoupling**:
  - Implemented `LinearInventorySkewQuotes` and `compute_linear_inventory_skew()` in `packages/mdrap-strategies/mdrap_strategies/microstructure.py`.
  - Decoupled simple linear inventory skew market making (`INVENTORY_SKEWED_MM`) from non-linear Avellaneda–Stoikov reservation price dynamics (`AS_MM`).
- **Denomination-Aware Cross-Venue Valuation**:
  - Implemented `DenominationAwareValuator` and `ArbitrageSpreadAnalysis` in `packages/mdrap-strategies/mdrap_strategies/fx_basis.py`.
  - Explicitly normalizes quotes across fiat USD and stablecoin USDT basis differentials and accounts for bilateral maker/taker fees.
  - Proved that apparent $76.09 cross-venue spread between Coinbase BTC-USD ($64,200) and Binance BTC-USDT ($64,276.09) yields a -$65.23 net loss (-10.16 bps) after basis discount and fees, correctly rejecting phantom arbitrage trades.
- **Institutional Risk & Performance Metrics**:
  - Added Bailey-López de Prado Probabilistic Sharpe Ratio (`compute_probabilistic_sharpe_ratio`) and Deflated Sharpe Ratio (`compute_deflated_sharpe_ratio`) in `packages/mdrap-strategies/mdrap_strategies/tear_sheet.py`.
  - Added Calmar ratio (`compute_calmar_ratio`), bootstrap Sharpe ratio confidence intervals (`compute_sharpe_confidence_interval`), sample skewness, and excess kurtosis.
- **Matching Engine Hardening & Risk Protection**:
  - Implemented duplicate order ID rejection (`DUPLICATE_ORDER_ID`) in `MatchingEngine`, preventing order state corruption.
  - Implemented global emergency kill switches (`activate_kill_switch()`, `deactivate_kill_switch()`) and mass cancellation (`cancel_all()`).
  - Added maximum stale market data threshold (`max_stale_data_s`) preventing stale quote execution.
- **Unified Architectural Benchmark Runner**:
  - Built `benchmarks/run_v53_unified_benchmark.py` measuring architectural boundaries A through I, latency percentiles, and multi-process scaling (82.1k EPS stateful on 8 workers).
- **Independent Release Certification**:
  - Completed all 11 release gates with 100% PASS in `audit/v5.3/` across 28 audit reports and 4 machine-readable raw JSON evidence files.

## [5.2.0] - 2026-11-04

### Quantitative Microstructure Audit & Engineering Forensics
- **Microstructure Forensics**:
  - Adversarially audited reported trading profits and uncovered immediate-touch execution bias and zero-slippage anomalies in legacy simulation logs.
  - Audited cross-venue arbitrage claims, demonstrating unexecutable basis differentials across disparate quote currencies.
- **Latency & Concurrency Profiling**:
  - Characterized multi-worker scaling limits under lock contention and SQLite WAL write serialization.
  - Profiled seqlock shared memory ring buffer throughput and consumer lag under bursty market conditions.
- **Release Verification**:
  - Published comprehensive v5.2 independent audit package in `audit/v5.2/`.

## [5.1.1] - 2026-11-03

### Live Market Data, Microstructure Simulation & Institutional Risk Controls
- **Live Multi-Exchange Connectivity**:
  - Integrated live WebSocket market data adapters for Binance, Coinbase, Kraken, OKX, and Bybit in `src/mdrap/live.py`.
  - Added message parsing, exchange sequence validation, heartbeat monitoring, and automatic reconnect backoff.
- **Institutional Order Matching Engine**:
  - Implemented discrete-event price-time priority matching engine in `packages/mdrap-strategies/mdrap_strategies/matching_engine.py`.
  - Modeled order queue position, queue-ahead volume, simulated network latency, partial fills, and cancellation races.
  - Added adverse-selection markout metrics (100ms, 1s, 5s price markouts).
- **Algorithmic Strategies**:
  - Implemented Avellaneda–Stoikov high-frequency market-making strategy (`AvellanedaStoikovStrategy`).
  - Implemented Whale Momentum volume-imbalance tracking strategy (`WhaleMomentumStrategy`).
- **Institutional Pre-Trade Risk Gates**:
  - Implemented 14 pre-trade institutional risk gates in `packages/mdrap-strategies/mdrap_strategies/risk_manager.py` (max order size, max position, price collars, daily loss circuit breakers).

## [5.1.0] - 2026-11-03

### Research-Driven Systems Engineering & Core Ingress Optimization
- **Hardware-Accelerated CRC32C**:
  - Added hardware-accelerated CRC32C with SSE4.2 / ARM NEON intrinsic detection and pure-Python bitwise fallback.
- **Direct Wire Ingestion & SBE Decoders**:
  - Implemented Simple Binary Encoding (SBE) parser for CME MDP 3.0 and Eurex T7 market data feeds.
  - Integrated NASDAQ TotalView-ITCH binary protocol dissector.
- **Shared Memory Distribution (SHM v3)**:
  - Upgraded lock-free SPMC shared memory distribution with 128-byte cache-line aligned slots, seqlock sequence numbers, and watermark telemetry.
- **Linux Kernel-Bypass Blueprint**:
  - Designed AF_XDP and DPDK zero-copy packet ingress architecture and ring buffer blueprints.

## [5.0.0] - 2026-11-02

### High-Throughput Kernel Optimization & Architectural Audit
- **Hot-Path Optimization**:
  - Decoupled userspace buffering under non-durable persistence modes.
  - Replaced repetitive `f.tell()` syscall overhead with in-memory segment byte tracking.
  - Purged redundant JSON serialization from in-memory processing pipelines.
  - Replaced per-tick closure generation with static helper functions.
- **Native C Hot-Path Kernel**:
  - Hardened native C hot-path validation kernel (`src/mdrap/fastpath.c`, `src/mdrap/mdrap_core.c`).
  - Achieved sub-50 ns tick validation on committed benchmark hardware.
- **Phase 7 Release Verification**:
  - Verified 14 release gates and pure-Python fallback parity.

## [4.0.1] - 2026-11-02

### Recovery, Projection & Processing Correctness Remediation
- **P0-A: Crash-Safe Snapshot Lifecycle & Multi-Candidate Recovery**:
  - Implemented multi-candidate snapshot discovery (`_discover_candidate_snapshots`) loading candidates ordered descending by offset.
  - Added cryptographic SHA-256 state digest verification over canonical sorted state keys, preventing corrupted snapshots from poisoning state.
  - Added automatic fallback to older valid snapshots when the newest snapshot fails verification.
  - Enforced fail-closed recovery invariant: raises explicit `RecoveryError` if history prior to WAL `earliest_offset` is missing, preventing silent data loss.
  - Retained historical snapshots in a durable manifest (`snapshot_manifest.json`) with safe WAL segment pruning.
- **P0-B: Offset Consistency & State Replay Invariance**:
  - Eliminated `event_count - 1` offsets, binding state checkpoints directly to contiguous WAL offsets.
  - Separated operational telemetry (`observed_raw_count`, `rejected_count`) from authoritative state, guaranteeing 0/300 divergences in stateful property tests.
- **P0-C: Projection Reliability, Isolation & Contiguous Checkpoints**:
  - Decoupled `Engine._lock` from projection execution, reducing cross-feed head-of-line blocking under SQLite lock contention from 3.04s to 0.06s.
  - Added `ProjectionTracker` enforcing strict contiguous checkpoint advancement: a checkpoint never advances over a gap of failed offsets.
  - Added bounded retry queues, exponential backoff, and degraded health telemetry exposing exact failed offsets and projection lag.
- **P0-D: Sequence Tracking & Multi-Tier Semantic Alignment**:
  - Implemented 64-bit sliding window seen bitmask (`sequence_seen`) and candidate tracking (`sequence_cand`) for forward jumps > 1000, preventing permanent sequence poisoning.
  - Flagged old retransmissions within window as `INVALID` (`DUPLICATE` and `OUT_OF_ORDER`), matching institutional MoldUDP64/ITCH line arbitration.
  - Added dynamic price corridor adaptation (`DEFAULT_PRICE_RESEED_AFTER = 8`) to gracefully absorb genuine market regime shifts.
  - Verified 100% semantic agreement across Engine inline, pure Python `QualityEngine`, and native C `FastQualityEngine`.
- **P0-E: Grouped WAL Durability Semantics**:
  - Implemented background flusher coordinator (`_flusher_loop`) in `IngestLog` ensuring trailing events during quiet periods are durably fsynced within `group_commit_interval_ms`.
  - Added `await_durable()` barrier for regulatory and transactional commit verification.
- **Snapshot Lock Contention Elimination**:
  - Replaced deep copy during snapshot creation with efficient dictionary comprehension, enabling concurrent submits during snapshots of 10,000 instruments.

## [4.0.0] - 2026-10-22

### Infrastructure, Streaming Replication & Low-Latency Extensions
- **Streaming WAL Journal Replication Daemon**: Added `src/mdrap/journal_replicator.py` supporting point-to-point streaming Write-Ahead Log replication between primary and standby nodes, featuring CRC32 segment validation, offline spooling, and exponential backoff reconnection.
- **Hardware PTP & Linux Timestamping**: Added `src/mdrap/clock.py` implementing `SO_TIMESTAMPING` cmsg hardware timestamp extraction for Linux network sockets and software drift modeling (`PTPClock`).
- **AF_XDP Kernel Bypass Driver**: Added `src/mdrap/af_xdp.py` with UMEM chunk allocation and zero-copy packet batch polling simulation.
- **Documentation Verification Guardrails**: Restructured `README.md` to single golden path (<= 250 lines), created runnable guides in `docs/guides/`, updated `docs/reference/`, established `docs/roadmap.md` for aspirational features, and added `tools/check_docs.py`.

### Section 22 Audit Remediation (Findings N-14 through N-19)
- **N-14: Sparse WAL Index Resilience & Point-of-Use Verification**:
  - Upgraded binary sparse index format to `MDIDX002` with 36-byte header binding segment file size and last offset, with CRC32 integrity verification over header and entries.
  - Implemented point-of-use frame verification (`_verify_candidate_frame`) in `iter_from()` and `seek_record()` validating `FRAME_MAGIC`, offset, length, and payload CRC prior to seeking.
  - Added self-healing fallback: on index corruption, shifted byte positions, or truncation, queries transparently rewind to segment header (`SEGMENT_HEADER_SIZE`), scan linearly, and rebuild the index file.
  - Wired automatic index cleanup and rebuild into `IngestLog.salvage()` and torn-tail recovery (`_verify_and_repair_segment()`), guaranteeing 100% record reachability without silent drops or skips.
- **N-15: Fastpath Native Capacity Clamping & False Invalid Elimination**:
  - Bound native C compiled static table limits via `fastpath_get_compiled_max_sources()` (32) and `fastpath_get_compiled_max_instruments()` (8192).
  - Enforced `effective_max_instruments = min(max_instruments, compiled_max_instruments)` in `FastQualityEngine` with dynamic property setters.
  - Clamped fast-path routing so instrument and source IDs exceeding compiled capacities automatically divert to pure-Python fallback, eliminating false `INVALID / SCHEMA_VIOLATION` classifications and maintaining bit-for-bit parity across tiers.
- **N-16: Multi-Run Benchmark Variance Scoring**:
  - Updated `benchmarks/bench_fallback_cliff.py` to execute multi-run measurement loops (`--runs 5`), tracking min, median, max throughput, and latency percentiles across native in-bounds, overflow fallback, and pure-Python execution tiers.
- **N-17: Strict Mutual TLS (mTLS) CA Enforcement**:
  - Configured `MarketDataDaemon.__init__` to strictly raise `ValueError` when `require_client_cert=True` is set without a designated `tls_ca_cert` (or `MDRAP_TLS_CA_CERT`).
  - Prohibited fallback to host system trust store for institutional client certificate validation.
- **N-18 & N-19: Release Integrity & Verifiable Claims Manifest**:
  - Aligned documentation test claims with clean-checkout verification figures.
  - Promoted platform release to canonical version `4.0.0`.

### Improvement Programs (I-1 through I-10)
- **I-1: Constant-Cost Transactional State**: Replaced deep-copy rollbacks with an $O(1)$ zero-allocation `Transaction` undo journal in `src/mdrap/engine.py`. Converted unsequenced deduplication sliding window to `collections.deque` ($O(1)$ popleft). Validated flat latency (~500–600 µs submit p50) across 24, 1,000, and 10,000 instruments.
- **I-2: Sessions & Sequence Epochs**: Added slot coordinates `(source, instrument, epoch_id)` supporting `strict`, `session_marker`, and `auto_detect` sequence reset policies. Tagged sequence resets with `Reason.EPOCH_RESET` (Severity: VALID), eliminating 199/200 false alarms on start-of-day sequence resets.
- **I-3: Deterministic Simulation Fuzzer & Formal WAL Model**: Seeded fault harness (`tests/test_simulation_fuzz.py`) simulating torn tail writes, corrupt magic headers, bit flips, and burst out-of-order delivery with 100% lockstep parity against differential deepcopy oracle.
- **I-4: Bounded Fast Recovery & Automatic Snapshot Cadence**: Implemented policy-driven snapshot cadence (`snapshot_cadence_events=50_000`, `snapshot_cadence_seconds=300.0`), SHA-256 state integrity verification, atomic temp-file replace, and `RecoveryMetrics` diagnostics.
- **I-5: True WAL Group Commit**: Implemented `fsync_policy="true_group_commit"` in `src/mdrap/ingestlog.py`, using condition variable synchronization to guarantee zero lost ACKed events across crash sweeps.
- **I-6: Gap Lifecycle & Retransmission Hooks**: Introduced `GapManager` (`src/mdrap/gap.py`) with `OPEN` -> `FILLED` / `EXPIRED` / `UNRECOVERABLE` states and `on_gap` extension hook for external retransmission dispatch.
- **I-7: Observability Explainer CLI (`mdrap explain`)**: Added CLI command `mdrap explain <offset>` reconstructing exact state provenance, quotes, and validation rule reasons at any historical WAL frame.
- **I-8: Scaled Universe Benchmark Suite**: Added `benchmarks/bench_scale.py` measuring latency distributions and memory footprint across small (24), medium (1,000), and broad institutional (10,000) universes.
- **I-9: Developer Experience & Typed Public Surface**: Verified PEP 561 marker `src/mdrap/py.typed` and explicit `__all__` symbols across core modules.
- **I-10: Transport Security Enforcement**: Enforced loopback-only binding for unencrypted sockets in `src/mdrap/service.py` unless TLS context or explicit `--allow-insecure-bind` is provided. Added TLS wrapping support to `StreamClient`.

## [3.1.2] - 2026-10-18

### Added
- **A1: Verifiable Test Manifest & Claims Generation**: Added `scripts/gen_claims.py` and `audit/claims_manifest.json` ensuring all claims in `README.md` and `docs/status.md` are cryptographically tied to exact test outcomes.
- **A2: Explicit Companion Package Degradation**: Introduced `mdrap.exceptions.CompanionPackageMissing` with standardized exit code `3` (`EXIT_COMPANION_MISSING`), structured error payload (`--json`), and rich terminal panels guiding users on installing optional companion packages (`mdrap-analytics`, `mdrap-strategies`, `mdrap-contrib-vessel`).
- **A4: Platform-Independent WAL Rotation & Fault Injection**: Implemented `tests/helpers/faults.py` (`fail_commit_fsync`) targeting the caller frame of `append_batch` directly, providing robust cross-platform simulation of partial commit failures across Windows and POSIX without depending on raw syscall call counts.
- **B2 / F-01..F-06: Honest Benchmarks & Provenance Runner**: Added `benchmarks/run_honest_benchmarks.py` measuring `Engine.step()` latency (sub-25 µs p50), durable persistence under `fsync_policy="always"` and `grouped_by_time`, and fan-out concurrency with simulator disabled. Added tests F-01 through F-06 in `tests/test_honest_benchmarks.py`.
- **B3 / L-01..L-04: Long-Running Stability & Soak Test Suite**: Added `tests/test_stability_soak_l01_l04.py` verifying soak memory slope bounds (L-01), crash-restart replay equivalence (L-02 / E-05), 10x burst handling (L-03), and disk pressure poisoning/recovery (L-04).
- **B4 / X-01: Call-Site Review & Non-Test Assert Elimination**: Audited all `eval`, `exec`, `pickle`, `shell=True`, and non-test `assert`s in `src/`. Replaced all non-test `assert`s in `engine.py` and `journal.py` with explicit `RuntimeError` checks (now 0 non-test asserts in `src/`). Documented all call sites in `docs/audit/call_site_review_x01.md`.
- **B5 / W-08, W-09, F-06: WAL Format Version 2 with Header CRC**: Upgraded `IngestLog` framing to format v2, extending CRC-32 coverage to both the 24-byte frame header prefix and payload. Added regression test `tests/test_wal_format_v2.py` verifying detection of single-bit flips across every header field (magic, ver, offset, ts, length, crc). Preserved 100% backward compatibility for legacy v0 and v1 segments.
- **Universal Test Plan Suite**: Added tests `test_companion_absence.py` (P-01..P-03), `test_n01_rotation_policy.py` (W-03..W-05), and claim verification tests (`test_claims_verification.py`).
- **Phase C: Customer Discovery & Shadow PoC Framework**: Added Customer Discovery Playbook (`docs/DISCOVERY_PLAYBOOK.md`), Shadow-Mode Evaluation Guide (`docs/SHADOW_MODE_EVALUATION.md`), Shadow Evaluation Engine (`src/mdrap/shadow.py`), executable PoC script (`scripts/shadow_poc.py`), Commercial Edition Boundaries (`docs/COMMERCIAL_STRATEGY.md`), and automated test suite (`tests/test_shadow_mode.py`).

### Fixed
- **CRIT-01: Architectural Dualism Ingestion Cutover**: Cut over REST/WebSocket ingestion `/v1/ingest` in `src/mdrap/api.py` 100% to `Engine.submit(batch)`. Implemented direct `apply(batch, offset)` projection interfaces on `BBOEngine` and `SourceWatchdog` and wired them directly to `Engine.subscribe()`, completely eliminating duplicate processing through the legacy `Pipeline`.
- **A5: Quality Status Counter Parity**: Ensured early schema validation returns in pure-Python `QualityEngine.evaluate()` increment `self.counts[event.quality_status.value]`, achieving 100% parity with native C hot paths (Q-04).
- **A6: Multi-Feed Continuity Transparency**: Renamed client acceptance test `test_feed_failover_continuity` to `test_two_source_continuity_no_loss` in `tests/test_phase10_client_acceptance.py` to transparently reflect data continuity across feeds without claiming autonomous multi-node failover.
- **Disaster Recovery RTO Documentation**: Qualified disaster recovery metrics in `docs/disaster_recovery_runbook.md`, verifying RTO boundaries under varying event scales.

## [3.1.1] - 2026-10-15

### Fixed
- **N-08: Python Engine Quality Count Parity**: Fixed early return in pure-Python `QualityEngine.evaluate()` to increment `self.counts[event.quality_status.value]` on structural validation errors, guaranteeing 100% counter parity with the native C accelerator across all event sequences.
- **N-10: Cross-Platform WAL Batch Rollback Test Portability**: Fixed `test_f04_io_failure_during_batch_rolls_back_cleanly_without_orphans` by inspecting caller stack for `append_batch` rather than counting raw `os.fsync` calls, eliminating Linux directory fsync (`_sync_dir`) counting discrepancies.
- **N-11: Companion Package Clean Checkout Graceful Fallback**: Added stub definitions and demo generators to `mdrap.tca` and `mdrap.strategy_sdk`. Hardened CLI commands (`tca`, `strategy`, `vessel`, `report rts28`) to catch missing companion exceptions and display clear, styled Rich guidance panels directing users to install `packages/` companions.
- **DuckDB Optional Dependency Declaration**: Declared `duckdb` and `pyarrow` under `columnar` in `[project.optional-dependencies]` in `pyproject.toml` and guarded columnar projection tests with `pytest.importorskip("duckdb")`.

### Changed
- **N-12: Documentation Test Counts & Staging Claims Alignment**: Updated `README.md` and `docs/status.md` to reflect 1,300+ core tests on clean public checkouts and clarified Mode B multi-node failover boundaries.
- **N-13: Disaster Recovery Scale-Dependent RTO Boundaries**: Documented recovery time scale boundaries in `docs/disaster_recovery_runbook.md`, verifying RTO < 500 ms holds up to 5,000 tail events and establishing baseline linear replay rates of ~12,500 ev/s for tail recovery beyond 50,000 events.

## [3.1.0] - 2026-10-10

### Added
- **Phase 7–11 Single-Node Hardening & Production-Readiness Evaluation**:
  - **In-Process Consensus & Lease Fencing Prototype**: Evaluated simulated lease-based coordinator (`ConsensusCoordinator`) and epoch-fenced writer boundaries (`FencedWALWriter`) in local single-node test scenarios. Distributed clustering across independent physical hosts is out of scope and unsupported (see `docs/product/scope-and-guarantees.md`).
  - **Single-Node Failover Transition Benchmark**: Measured in-process simulated failover transition across 100 trials with a 100ms lease timer (detection p50: 101.30 ms; total transition p50: 104.99 ms, p95: 106.98 ms, p99: 108.44 ms, max: 122.44 ms).
  - **Local Loopback TCP Fanout Evaluation**: Asynchronous non-blocking loopback TCP fanout delivering **32,404.7 frames/s** aggregate delivery across 25 concurrent local client threads with bounded backpressure queues.
  - **Comprehensive Production-Readiness Gap Assessment**: Documented 14-gate release criteria and release certification evidence manifest (`audit/phase11/`).
- **Companion Package Architecture & Modularization**:
  - Segregated non-core domain subsystems into dedicated companion distributions:
    - `packages/mdrap-options` (`mdrap_options`): Derivatives pricing, binomial trees, implied volatility, and Greeks.
    - `packages/mdrap-analytics` (`mdrap_analytics`): Transaction Cost Analysis (TCA), execution benchmarks, and broker scorecards.
    - `packages/mdrap-strategies` (`mdrap_strategies`): Algorithmic execution models, market-making, Avellaneda-Stoikov quoting, and risk guards.
    - `packages/mdrap-contrib-vessel` (`mdrap_vessel`): AIS vessel intelligence, geospatial haversine tracking, and maritime choke-point geofencing.

### Changed
- **Ponytail De-Duplication & Soft-Deletion Refactor**:
  - Soft-deleted 4,766 lines of redundant monolithic code across `options.py`, `tca.py`, `vessel.py`, and `strategy_sdk.py` (-4,016 net lines reduction).
  - Replaced duplicate implementations with 25-line transparent delegation forwarders that preserve singleton class identity (`sys.modules[__name__] = _impl`), runtime `__stability__ = "experimental"` contracts, and backwards compatibility.
  - Standardized root forwarder shims across all `src/*.py` modules to canonical `src/mdrap/*.py` implementations, resolving wheel packaging import boundaries.

### Fixed
- **API App Caching & WAL Contention Errata (`mdrap serve`)**: Fixed `AppState` re-initialization where `uvicorn` resolved `mdrap.api:app` multiple times without singleton caching, causing the second instance to fail acquiring the exclusive WAL directory lock and reporting `engine: failed` (`503 Service Unavailable`). Implemented `_cached_app` / `get_app()` singleton resolution in `api.py` and passed `factory=True` with `"mdrap.api:create_app"` in `cmd_serve`.
- **API Key Salt Collision Errata (`MDRAP_API_KEY_SALT`)**: Fixed environment variable parser in `SecurityManager` treating `MDRAP_API_KEY_SALT` as an active `VIEWER` client token. This collision populated `_api_keys`, which prevented initial admin bootstrap (`MDRAP_INITIAL_ADMIN_KEY` and `MDRAP_AUTO_BOOTSTRAP_ADMIN`) from running on clean startups. `MDRAP_API_KEY_SALT` is now explicitly skipped during client key registration.
- **Idempotent Projection Checkpoints DDL**: Added idempotent table creation for `projection_checkpoints` to ensure compatibility across all migrated SQLite database files during `Store.apply`.
- **Native C Spatial Fallback Binding**: Corrected fastpath spatial fallback monkeypatching in `mdrap.vessel` to bind directly to the underlying `mdrap_vessel` implementation.
- **Wheel Isolation Consistency**: Ensured companion package modules dynamically resolve when executed from source checkouts or installed standalone wheels.

## [3.0.0] - 2026-10-07

### Added
- **Phase 1: Event Identity Decoupling (Card #1)**: Decoupled monotonic event identity from deduplication using `{run_id}-{n}` run-scoped prefixes, eliminating primary key collisions across restarts. Added observable SQLite conflict metrics (`mdrap_storage_conflicts_total`) and `StorageConflictError` on unhandled collisions.
- **Phase 1: Audit Checkpoints (Card #5)**: Added local HMAC-SHA256 signing for `(entry_count, head_hash)` checkpoints and prefix verification that accepts valid appends. Checkpoints are not automatically exported off-box, and the unkeyed entry chain does not prevent a database writer from rewriting the whole chain without a trusted checkpoint.
- **Phase 2: Database Schema Version Tracking (Card #8)**: Added a `schema_migrations` log and rejection of databases with a future `user_version`. The log is not authoritative and no ordered per-version migration functions are implemented.
- **Phase 3: Storage Writer Recovery & Dead-Letter Replay (Card #9)**: Added a writer-thread liveness check and dead-letter replay CLI. A storage write followed by a spill failure now marks the pipeline degraded, raises `WriterFailure` on subsequent ingest, and makes readiness return 503. The configured default dead-letter directory is still derived from the current working directory. The async queue remains volatile until a journal-first write path is implemented.
- **Phase 5: Plugin Registry & Conformance Tests (Card #4)**: Added `PluginRegistry` source code with entry-point discovery, signature checks, version-handshake validation (`__min_mdrap_version__`), pipeline hooks, and conformance tests. Hook drops/errors now produce quarantine outcomes with counters and lineage. The runtime does not consume the registry, and `plugins.py` is omitted from the wheel's module list.
- **Phase 6: Stability Labels & Deprecation (Card #10)**: Added `__stability__` labels and a `@deprecated` decorator emitting `DeprecationWarning`. Current tests do not compare public signatures against a prior release, so these labels do not constitute an enforced compatibility guarantee.

### Fixed
- **Phase 1: Feed Status & Documentation (Card #3)**: The API no longer creates a phantom simulator feed; feed registration records metadata as `REGISTERED_NOT_RUNNING`. The API does not start or supervise registered feeds, and its WebSocket broadcaster is not connected to a source runtime. Documentation now omits the unserved TCP port.
- **Phase 1: Security Hardening (Card #6)**: TCP gateway fails closed when `require_auth=True` without a security manager. API key revocation and expired-key cleanup persist before mutating memory. Non-demo `SecurityManager` startup now requires a non-empty `MDRAP_API_KEY_SALT`; test configuration supplies a test-only salt without enabling demo mode.
- **Phase 3: Native Delivery Safety (Card #7)**: Gated automatic C compilation behind `MDRAP_AUTO_COMPILE=1` without compile-on-import races.
- **Phase 6: Strict Boolean Numeric Rejection (Card H)**: Fixed Python `bool` numeric subclass trap in `models.py` and `gateway.py`; booleans are strictly rejected for prices, quantities, bids, asks, sequence numbers, and timestamps.
- **Phase 6: Monotonic Watchdog Silence Detection (Card H)**: Replaced wall-clock `time.time()` with monotonic clock (`time.monotonic()`) in `watchdog.py` to eliminate false silence alerts during NTP clock adjustments.
- **Phase 6: Exception Handling Changes (Card H)**: Replaced some broad silent handlers with explicit handling/logging in selected modules. Broad exception handlers remain, including in API, storage, watchdog, gateway, and WebSocket paths; silent exception swallowing has not been eradicated.
- **Phase 6: Test Loopback Isolation (Card H)**: Gated `"testclient"` loopback authentication bypass in `api.py` strictly behind test environments.

### Changed
- **Phase 2: Version Reporting (Card #2)**: CLI/API, the plugin handshake, and setuptools now use the package version from `src/_version.py`. The Docker image no longer embeds a duplicate version label; the README badge and quickstart response example are checked by the documentation claims test.
- **Phase 3: Batched Processing and Timing Sampling (Card P)**: Added batch processing and configurable timing sampling. The published pipeline latency improvements have not been independently reproduced for this checkout and must not be treated as production performance evidence.
- **Phase 5: Storage Interface Segregation (Card #4)**: Split `StorageBackend` into `AppendStorageSink` (ingest write path) and `QueryStorageStore` (query path), while keeping `StorageBackend` as composite interface for 100% backward compatibility.
- **Phase 6: Zero Mandatory Dependencies (Card H / Card #2)**: Provided graceful pure-Python stdlib fallback in `term.py` and `cli.py`, making `rich` an optional extra (`.[ui]`) and enabling `mdrap` core to run with zero external runtime dependencies.
- **Supply Chain Hardening (Card H)**: Purged test dependencies (`pytest`) from production `.[all]` optional extras.

## [2.4.1] - 2026-10-02

### Added
- **Slowest-Reader Watermark Tracking**: Real-time reader watermark tracking in zero-copy shared memory (`src/shm.py`, `tests/test_shm_watermark.py`).
- **Memory Ordering Fences**: Explicit native memory barrier fences (`_mm_sfence` / `_mm_lfence`) in `_fastpath_native.dll` and `src/fastpath.c`.
- **GIL-Released C Micro-Batching**: GIL release around C compute batches in `src/_fastpath_c.c` and `src/fastpath.py`.
- **WebSocket Drop Counters**: Backpressure drop tracking and resilient connection logging in `src/ws_feed.py`.

### Fixed
- **API Key Revocation**: Deterministic key ID entropy matching in `src/security.py`.
- **Gateway Timestamp Normalization**: Nullable exchange timestamp fallback for unsequenced crypto feeds (`src/gateway.py`).
- **Reconciliation In-Place Mutation**: Fixed cache mutation on cross-feed disagreement in `src/reconciliation.py`.
- **Spinlock Self-Deadlock Fix**: Resolved recursion and thread cleanup deadlocks in `src/fastpath.c`.

### Changed
- **Stdlib Hygiene Cleanups**: Replaced hand-rolled percentile logic with `statistics.quantiles` in contention benchmark.
- **Byte Formatting Optimization**: Replaced manual hex formatting with `bytes.hex(' ')` in differential runner.
- **Service Dedup**: Imported `poll_keypress` directly from `term.py`.

## [2.4.0] - 2026-09-25

### Added
- **Layer 1: Native Core AVX2 SIMD & Invariant RDTSC Engine (`src/mdrap_core.c`)**:
  - Calibrated Invariant RDTSC hardware timing (`CPUID.80000007H:EDX[8]`) with zero kernel context-switch overhead (2.61 GHz invariant clock).
  - AVX2 256-bit SIMD slot writes (`_mm256_storeu_si256`) writing 128-byte slots in four vector operations with store fences (`_mm_sfence`).
  - Hardware L1 cache prefetching (`_mm_prefetch`).
  - 32-tick amortized head sequence publishing with seqlock consumer decoupling.
  - Command-line CPU core pinning (`--core` argument via Windows `SetProcessAffinityMask` / Linux `sched_setaffinity`).
  - Measured throughput: **21,296,184 eps** (p50: **47.0 ns**) at 1M events; **21,096,231 eps** (p50: **47.4 ns**) sustained at 10M events.
- **Layer 2: Native Python C-API Extension Module (`src/_fastpath_c.c`, `src/fastpath.py`)**:
  - Direct C-API extension (`_fastpath_c.pyd`) with `METH_FASTCALL` parameter passing, eliminating ctypes FFI marshaling and object boxing.
  - Measured throughput: **415,581 eps** (+108.9% speedup / 2.09x over Phase 0 baseline).
  - Per-event compute latency: **p50: 1.90 µs**, **p95: 2.10 µs**, **p99: 2.70 µs**.
- **Layer 3: Decoupled Memory-Mapped Binary Journal & Asynchronous Drainer (`src/journal.py`, `src/shm_drainer.py`)**:
  - Fixed 128-byte append-only binary transaction log (`.dbn` / AOF) matching the SHM slot format.
  - Asynchronous background worker (`SHMDrainWorker`) polling the lock-free circular SHM ring buffer without producer contention.
  - Auto-healing partial file truncation recovery on system crash or abnormal termination.
  - Measured throughput: **332,871 eps** (+1,780.4% / 18.80x speedup over SQLite WAL baseline).
  - Persistence latency: **p50: 2.50 µs** (99.7% latency reduction), **p95: 4.50 µs**, **p99: 5.80 µs**.
- **Catastrophic Failure Mode Test Suite (`tests/test_failure_modes.py`)**:
  - Writer process crash and epoch rollover validation.
  - Seqlock torn-read recovery during writer mid-write race conditions.
  - Asynchronous drain worker crash and seamless restart resumption from journal state.
  - Binary journal partial record auto-healing and truncation recovery.
  - Buffer overrun and extreme watermark backpressure telemetry verification.
- **Multi-Venue Soak Load Test (`benchmarks/run_soak_test.py`)**:
  - 1,000,000-event multi-symbol (5 instruments) and multi-venue (3 sources) continuous soak stream.
  - Verified **zero dropped events**, zero laps, and flat memory RSS.
- **Comprehensive Post-Optimization Benchmark Suite (`benchmarks/measure_phase6_optimized.py`)**:
  - Automated scorecard reporting and serialization to `benchmarks/results/optimized_phase6.json`.

### Benchmark Scorecard (Baseline Phase 0 vs Optimized Phase 6)

| Layer / Metric | Baseline (Phase 0) | Optimized (Phase 6) | Speedup / Improvement Delta |
| :--- | :--- | :--- | :--- |
| **Layer 1: Native Hotpath EPS (1M)** | 19,513,680 eps | **21,296,184 eps** | **+1.09x (+9.1%)** |
| **Layer 1: Per-Tick Latency (1M)** | 51.20 ns | **47.00 ns** | **+8.2% faster** (Sub-50ns scale) |
| **Layer 1: Sustained Run EPS (10M)** | *(unscaled)* | **21,096,231 eps** | **Sustained >21M eps** |
| **Layer 1: Latency per Tick (10M)** | *(unscaled)* | **47.40 ns** | **Sub-50ns scale** |
| **Layer 2: Python Compute Loop EPS** | 198,912 eps | **415,581 eps** | **+2.09x (+108.9% speedup)** |
| **Layer 2: Compute Latency p50** | 4.60 µs | **1.90 µs** | **+58.7% faster** |
| **Layer 2: Compute Latency p99** | 6.70 µs | **2.70 µs** | **+59.7% faster** |
| **Layer 3: Persistence EPS** | 17,702 eps | **332,871 eps** | **+18.80x (+1,780.4% speedup)** |
| **Layer 3: Persistence Latency p50** | 795.10 µs | **2.50 µs** | **+99.7% latency reduction** |
| **Layer 3: Multi-Venue Soak (1M)** | *(unscaled)* | **1,000,000 events** | **0 dropped events / 0 laps** |

## [2.3.0] - 2026-09-24

### Added
- **Formal Institutional Development Protocol**: Established the 20-rule development protocol and 9-stage zero-defect gate in `CONTRIBUTING.md` and automated validation via `scripts/check.py`.
- **Public API Stability Contract (`docs/API_STABILITY.md`)**: Formalized module and symbol lifecycle designations across `STABLE`, `EXPERIMENTAL`, `INTERNAL`, and `DEPRECATED`. Added `__stability__` annotations across all core and research modules.
- **Unified Canonical Event Model (`MarketEvent`)**: High-level unified domain model with typed polymorphic variants (`TradeEvent`, `QuoteEvent`, `BookEvent`, `DepthEvent`), zero-loss serialization roundtrip, and fuzz-tested boundary safety.
- **Rule Metadata Registry & Introspection Matrix**: Added structured rule definitions (`MD001` through `MD015`), severity levels (`INVALID`, `SUSPICIOUS`, `VALID`), trigger conditions, execution stages, and lookup APIs (`get_rule_by_id`, `get_rule_by_name`, `list_registered_definitions`) in `src/rules.py`.
- **Quarantine Subsystem (`src/quarantine.py`)**: Standalone non-loss quarantine records (`QuarantineRecord`, `QuarantineManager`) preserving raw payloads, venue provenance, timestamps, violation reasons, and triage states.
- **Feed Adapter Protocol & Reference Implementation**: Formalized `FeedAdapter` protocol (`connect`, `disconnect`, `receive`, `normalize`, `health`) and built `ReferenceFeedAdapter` (`src/adapters/reference.py`) with complete authoring guide (`docs/extending/feed-adapter-guide.md`).
- **Python Public SDK Contract**: Clean top-level SDK import (`from mdrap import Client, MDRAPClient, MarketEvent`) with authenticated REST, WebSocket streaming, and client-side error handling.
- **Automated Regression & Efficiency Sweeps**: Standalone benchmark suite (`benchmarks/run_performance_suite.py`), regression gate (`benchmarks/check_regression.py`), and scaling efficiency sweep (`benchmarks/efficiency_sweep.py`).
- **Clean-Room Bootstrap Verification**: Cross-platform bootstrap runner (`scripts/bootstrap.py`) for clean-clone environment compilation and smoke test validation.

### Changed
- **Reconciliation Engine Determinism**: Hardened source tie-breaking using strictly sorted unique venue keys, guaranteeing 100% deterministic consensus across identical feeds regardless of input stream order.
- **Research Module Isolation**: Decoupled research, options, TCA, and risk modules (`src/options.py`, `src/risk.py`, `src/backtest.py`) with explicit `__stability__ = "experimental"` markings to prevent experimental code from dictating core pipeline stability.
- **Health Probe Separation**: Split system health monitoring into distinct `/liveness` (process responsiveness), `/readiness` (database and pipeline processing readiness), and `/health` (summary diagnostic) HTTP endpoints.

### Fixed
- **Audit Hash Chain Tamper Proofing**: Secured cryptographic audit logging with verifiable tamper resistance, corruption detection, deletion detection, and portable JSON proof export (`Store.export_audit_proof`).
- **Storage Subsystem Resilience**: Hardened SQLite WAL mode against writer locking, confirmed zero-leak DuckDB columnar writes, and validated concurrent reader isolation.
- **Transport Subsystem Contention**: Enhanced shared memory ring buffer empty/full boundary handling and hardened WebSocket subscription protocol framing.
- **Adapter Subclass Compatibility**: Enabled structural subtyping in `FeedAdapter` protocol via custom `__subclasshook__`, allowing backward compatibility with legacy `open`/`close`/`__iter__` streams while supporting modern `connect`/`receive` adapters.

### Security
- **Strict Bearer & First-Frame Authorization**: Replaced deprecated query-string URL token authentication with mandatory handshake headers (`Authorization: Bearer <token>` or `X-API-Key: <token>`) and first-frame JSON message authentication (`{"action": "authenticate", "token": "..."}`) on WebSocket streaming and all REST routes. Query-string parameter `?token=` is now strictly rejected with `1008 Policy Violation` (WebSocket) and `401 Unauthorized` (REST) to prevent credential leakage in proxy/access logs.
- **Explicit CORS Origin Policy**: Restrained CORS default to empty (disabled), requiring explicit comma-separated trusted origins or explicit `*` override in `MDRAP_CORS_ORIGINS` for development.
- **Metrics Endpoint Authentication**: Secured Prometheus metrics export behind operator/admin authentication by default (`MDRAP_METRICS_AUTH=1`) with trusted reverse proxy support via `MDRAP_TRUSTED_PROXY_IPS`.
- **API Key In-Memory Hashing**: Purged raw plaintext API keys from process memory (`ClientEntitlement.token` cleared, `HashedKeyStore` storing only SHA-256 digests), and disabled automatic admin bootstrap by default (`MDRAP_AUTO_BOOTSTRAP_ADMIN=0`).
- **Supply Chain CVE Hardening**: Enforced safe dependency floors (`pyarrow>=20.0.0` for PYSEC-2026-113, `pytest>=8.4.2` for PYSEC-2026-1845).

### Performance
- **Microsecond Tail Latency**: Achieved end-to-end Python pipeline latency of **p50: 783.6 µs** and **p99: 2,179.8 µs** at 13,529 events/sec with zero dropped ticks.
- **Flat Memory Footprint**: Verified constant memory usage across 10,000 to 50,000 event continuous runs (31 MB to 106 MB RSS) with no garbage collector degradation.

### Breaking Changes
- **Deprecated URL Tokens**: Passing API tokens via `?token=` query parameters in REST or WebSocket requests is now rejected (`401 Unauthorized` / `WS 1008 Policy Violation`). Clients must supply tokens via handshake headers or first-frame authentication.
- **Secure Defaults**: Prometheus metrics endpoint (`/metrics`) now requires authentication by default (`MDRAP_METRICS_AUTH=1`). CORS is disabled by default unless explicitly configured in `MDRAP_CORS_ORIGINS`. Automatic admin key creation is disabled by default (`MDRAP_AUTO_BOOTSTRAP_ADMIN=0`).
- **Health Probes**: Infrastructure orchestrators (Kubernetes, Docker) should migrate probes from `/health` to `/liveness` and `/readiness`.

### Benchmark Comparison (v2.2.0 vs v2.3.0)

| Metric | v2.2.0 Baseline | v2.3.0 Release Candidate | Delta / Verification |
| :--- | :--- | :--- | :--- |
| **Throughput (eps)** | 13,500 eps | **13,529.9 eps** | +0.2% (stable) |
| **Latency p50** | 785.0 µs | **783.6 µs** | -0.2% (improved) |
| **Latency p95** | 1,780.0 µs | **1,774.1 µs** | -0.3% (improved) |
| **Latency p99** | 2,185.0 µs | **2,179.8 µs** | -0.2% (improved) |
| **Memory RSS (10k)** | 48.0 MB | **46.5 MB** | -3.1% (reduced) |
| **Dropped Events** | 0 | **0** | Zero loss verified |
| **Audit Verification** | 100% | **100%** | Cryptographically verified |

## [2.2.0] - 2026-09-22

### Added
- **Standalone Native C Hot-Path Engine (`mdrap-core`)**: Fully decoupled out-of-process C binary (`src/mdrap_core.c`) running wire-to-SHM with zero Python runtime, CPython FFI, or GIL involvement, achieving **22.35 Million events/sec** (**44.8 ns per tick** wire-to-SHM latency).
- **Zero-Lock SPSC Shared Memory Ring Buffer**: Cross-platform memory-mapped ring buffer (Windows named file mapping / POSIX `shm_open`) with 128-byte cache-line aligned slots, atomic release fences, and two-phase commit protocol (`UNCOMMITTED` seq invalidation -> payload store -> fence -> commit sequence publication).
- **Single-Writer Lock-Free Ingestion Benchmark**: Multi-source contention benchmark (`benchmarks/bench_contention.py`) proving flat p99.9 tail latency (0.30 µs at 8 sources) and eliminating mutex convoying.
- **Hardware Timestamping Diagnostics (`mdrap doctor`)**: Added institutional clock source diagnostics detecting `SO_TIMESTAMPING` capabilities and Linux PTP Hardware Clocks (`/dev/ptp*`), with graceful fallback to software QPC on Windows and mach time on macOS.
- **CLI Subcommand `mdrap core`**: Terminal command and runner for executing the standalone native hot-path engine with configurable event counts, shared memory names, rate throttling, and automatic compilation.
- **Shared Memory Fuzzing Suite**: Fuzz testing harness (`tests/test_shm_fuzz.py`) covering torn reads, corrupted magic numbers, unsupported versions, epoch mutation, and ring buffer wrap-around overrun detection.
- **Architecture Decision Record (ADR 0003)**: Documented process split decision retaining C with single-writer process boundary and backlogging Rust rewrite (`docs/decisions/0003-native-core-process-split.md`).
- **T2 FPGA Hardware Learning Track**: Synthesizable Verilog RTL modules (`fpga/mdrap_crossed_quote.v`, `fpga/mdrap_sequence_gap.v`, `fpga/tb_mdrap_rules.v`), cycle-accurate parity test (`tests/test_fpga_parity.py`) with 100% agreement on 1,000 events, and an in-depth hardware latency findings report (`docs/fpga-spike-findings.md`).

## [2.1.0] - 2026-09-21

### Added
- **Avellaneda-Stoikov Quantitative HFT Market Maker**: High-frequency market-making strategy (`src/strategy_sdk.py`) with inventory skewing, toxic order-flow spread widening, tick grid quantization, and integrated `FastQualityEngine` quality shield.
- **Micro-Throughput Vectorized SBE Engine**: SIMD-capable C validation kernel achieving **15.54 Million events/sec** (**64.4 ns per event**, 15.5x over the 1 MEPS goal; measured with a preallocated result buffer; default `process_sbe_stream` measured 9.0M-11.06M EPS).
- **Golden Parity Suite**: 350-vector golden test suite (`tests/test_golden_parity.py`) guaranteeing 100% Python-to-C verdict and reason code agreement.
- **Covering Time-Series & Retention Indexes**: Added `idx_canonical_exch_ts` on `canonical_events(exchange_timestamp DESC)` for instant time-series query scans and `idx_quarantine_recv_ts` on `quarantine(receive_timestamp)` for retention chunking.

### Optimized
- **Hot-Path Memory Allocations & Generator Streaming**: Streamed canonical events via generator expressions in `write_canonical_batch` and `write_batches_atomic`, eliminating multi-megabyte intermediate list allocations.
- **Zero-Allocation Field Validation & Enum Caching**: Replaced list comprehensions with short-circuit loops in `gateway.normalize` and cached static `EventType` enum instances.
- **Decoupled SHM String Caching**: Bounded ASCII encoding and decoding caches in `src/shm.py` eliminating string allocations on IPC ticks.
- **Throttled Live Terminal Visualizer**: Limited `LiveTickerDashboard` terminal re-renders to 15 Hz while processing events at maximum wire speed, eliminating up to 50,000 table/panel allocations per second.
- **Magic Number Elimination**: Extracted all inline literals into documented institutional constants across strategy, quality, pipeline, storage, reconciliation, and native C kernels.

## [2.0.2] - 2026-09-18

### Optimized
- **Telemetry Latency Sampling & O(1) Memory Footprint**: Implemented `CompactSampleBuffer` using single-precision 32-bit float arrays (`array.array('f')`) and systematic downsampling capped at 50,000 samples. Strictly bounds telemetry memory to < 200 KB regardless of event volume (slashing memory by 290x on 100k events and eliminating OOM on 1B events).
- **SQLite Storage Memory Overhead**: Tuned default SQLite pragmas to 64 MB mmap (down from 256 MB) and 16 MB page cache (down from 64 MB) across read/write connections, reclaiming ~430 MB of virtual working set with equal or faster throughput. Added `MDRAP_SQLITE_MMAP_MB` and `MDRAP_SQLITE_CACHE_MB` environment variable overrides.
- **Paper Trading EMS Memory Bounding**: Converted `PaperExecutor` order, fill, and equity records to bounded rolling deques (`maxlen=10_000`) and introduced running scalar accumulators (`_total_trades`, `_win_count`, `_slippage_bps_sum`, `_total_slippage_usd`) to allow long-running and multi-million event strategy executions in constant memory.
- **Quality Deduplication Cache Hashing**: Converted `QualityEngine` dedup keys from 6-element Python tuples to 64-bit integer hashes and tuned default LRU window to 50,000 entries, cutting dedup heap footprint from 37 MB down to ~6 MB.

### Fixed
- **Strategy Universe Simulation**: Ensured simulator generates targeted symbols when running single or custom multi-instrument universes.
- **Export Directory Auto-Creation**: Automatically creates parent directories when exporting strategy or table reports to nested paths.
- **CLI Visual Ergonomics & Accessibility**: Added colorblind indicators (`● VALID`, `▲ SUSPICIOUS`, `✕ INVALID`), rounded border aesthetics, `NO_COLOR` standard compliance, and scoped error command palettes.

## [2.0.1] - 2026-09-18

### Fixed
- **Desk Navigator Parameter Error**: Updated `MDRAPNavigator.__init__` to accept `db_path` parameter and guarded `mdrap demo` to cleanly handle headless/non-TTY execution without failing raw input mode.

## [2.0.0] - 2026-09-18

### Added
- **Single Source of Truth Quality Engine**: `src/rules.def` X-macro shared between C hot-path and Python with `CORE_REASON_MASK` enforcement and CI sync verification (`tools/gen_reasons.py`).
- **Micro-FFI Struct-by-Pointer Acceleration**: High-performance batch ctypes boundary crossing achieving 452 ns per-event boundary latency (4.58x faster than baseline) with direct pointer array buffer mapping.
- **Continuous Fuzzing & Differential Verification**: libFuzzer SBE and batch harnesses (`fuzz/fuzz_sbe.c`, `fuzz/fuzz_batch.c`), differential property fuzzing (`fuzz/fuzz_differential.py`) guaranteeing 100% rejection/acceptance parity between Python and C.
- **Layered TOML Configuration**: `mdrap.toml` schema and stdlib `tomllib` config loader with hierarchical inheritance (`defaults -> venue -> instrument_class -> instrument`) and origin tracking (`mdrap config show`).
- **Extensibility Framework**: Standardized `FeedAdapter` protocol (`src/adapters/__init__.py`), rapid venue adapter template (`src/adapters/template.py`), and zero-overhead custom rule decorator `@register_rule(bit=32..63)`.
- **Institutional Diagnosability & Demo**: `mdrap doctor` environment and integrity self-checks, `mdrap demo` 50k live desk run, and non-silent native fallback telemetry.
- **Reproducibility & Compliance Export**: Run reproducibility manifests (`manifest.json`), Parquet/JSON/CSV export with SQL injection prevention (`mdrap export`), and strict typing stubs (`py.typed`, `src/fastpath.pyi`).
- **Multi-Python CI Matrix**: Automated GitHub Actions testing across Python 3.11, 3.12, 3.13, and 3.13 free-threaded (`3.13t`).

## [1.2.2] - 2026-09-17

### Added
- **Storage Retention & Compaction**: `mdrap retention` (`compact`, `prune`) with `--days` and `--quarantine-days` (default 90 days for compliance evidentiary completeness) and WAL checkpoint truncation / VACUUM disk reclamation.
- **Scheduled Retention**: `Scheduler.schedule_retention()` to automate database maintenance on recurring cron schedules.
- **Agent-Friendly JSON Support**: `--json` flag support across all data-producing commands (`status`, `bbo`, `analytics`, `watchdog`, `version`, etc.) for zero-scraping AI agent consumption.
- **OpenFIGI Support**: Added Financial Instrument Global Identifier (`figi`) field to `SymbolInfo` and 12-character global resolution in `resolve_symbol()`.
- **Clock Source Traceability**: Added `clock_source` field to `CanonicalEvent` for MiFID II RTS 25 compliance.
- **Supply Chain & Security**: `SECURITY.md` vulnerability disclosure policy, upper-bound dependency bounds in `requirements.txt`, and market data licensing disclaimer in `README.md`.
- **Binary Wheels Matrix**: GitHub Actions workflow (`wheels.yml`) using `cibuildwheel` across Linux, macOS, and Windows.

### Fixed
- **Linux Native Library Import Collision**: Renamed compiled C library to `_fastpath_native.*` to prevent `fastpath.so` from hijacking Python's `import fastpath`.
- **CLI Global Flag Mangling**: Fixed bug where global flags like `--json` were misidentified as stock tickers.
- **Non-Windows CI Test Guard**: Fixed unconditional `msvcrt` import in `test_navigator_coverage.py` on Linux/macOS.
- **Unbounded Symbol Cache**: Added LRU cache eviction (`max_instruments=2000`) in `ConsolidatedDepthEngine` to prevent daemon memory leaks.
- **Fast Local Test Loop**: Tagged stress/throughput tests with `@pytest.mark.slow`, reducing local test runs from 116s to ~70s.

## [1.2.1] - 2026-09-15

### Added
- **Pipeline Micro-Batching**: Micro-batching support for C boundary crossing to minimize FFI overhead.
- **Read Connection Decoupling**: Secondary read-only SQLite connection to eliminate reader/writer lock contention.
- **Symbology As-Of-Date Awareness**: Point-in-time ticker resolution to prevent lookahead bias in historical analysis.
- **Instrument-Sharded Stress Testing**: Parallelized stress testing partitioned across instruments.

## [1.2.0] - 2026-09-12

### Added
- **Modal Navigator Desk**: Interactive full-screen terminal workspace (`mdrap desk`).
- **Strict Sync & Security Hardening**: DuckDB divergence detection, SSRF protection, and error quarantine.

### Changed
- **85% Test Coverage**: Achieved 85% automated test coverage across core ingestion and validation modules.

## [1.1.0] - 2026-08-28

### Added
- Native C fastpath acceleration, global venue symbology, and maritime vessel tracking.

## [1.0.0] - 2026-08-15

### Added
- Initial stable release with deterministic market data validation, SQLite storage, and CLI tools.
