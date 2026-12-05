# MDRAP — Current Architecture & Read-Only Boundary Specification

**Date:** 2026-11-26  
**Audited Revision:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (+ Phase 2–6D uncommitted working tree)  
**Scope:** Actual modules present in `src/mdrap/`, `external_sidecar/mdrap_observer/`, `contrib/`, `compat/`, `sdk/`, `scripts/`, `tools/` (historical removed modules such as `src/mdrap/research.py` are excluded as non-existent).

---

## 1. System Topology & Public Entry Points

### Core & Companion Distributions
| Distribution | Manifest | Version / Python | Scope & Runtime Dependencies |
| :--- | :--- | :--- | :--- |
| **`mdrap-core`** | [pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pyproject.toml) | `6.0.8` (`dynamic`), `>=3.10` | **Dependencies: `[]` (0 mandatory external deps)**. Pure-Python stdlib engine, gateway, quality rules, reconciler, ingest WAL, projection, SHM v3, Fastpath FFI/C loader, client, service/daemon, supervisor. Entry script: `mdrap = mdrap.cli:main`. |
| **`mdrap-contrib`** | [contrib/pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/contrib/pyproject.toml) | `6.0.8`, `>=3.10` | `dependencies = ["mdrap-core>=3.1.2"]`. Extended adapters, peripheral modules, and expanded CLI command groups. Extras: `ui`, `chd`, `export`, `columnar`, `stream`, `config`, `api`, `all`. |
| **`mdrap-compat`** | [compat/pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/compat/pyproject.toml) | `6.0.8`, `>=3.10` | `dependencies = ["mdrap-core>=3.1.2", "mdrap-contrib>=3.1.2"]`. Opt-in legacy flat-module import shims (`models`, `pipeline`, `security`, etc.). |
| **`mdrap-observer`** | [external_sidecar/mdrap_observer/pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/pyproject.toml) | `1.0.0`, `>=3.10` | `dependencies = ["mdrap-core>=6.0.8", "rich>=13.0.0"]`. Entry script: `mdrap-observer = observer.cli:main`. Detached read-only sidecar consumer. |

### Public Core Python API ([src/mdrap/\_\_init\_\_.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/__init__.py))
Exports deterministic engine & lifecycle primitives: `Client`, `MDRAPClient`, `AsyncClient`, `MarketEvent`, `RawEvent`, `CanonicalEvent`, `EventType`, `QualityStatus`, `Reason`, `ReasonRegistry`, `reason_registry`, `Clock`, `FixedClock`, `SystemClock`, `Engine`, `CoreEngine`, `EngineConfig`, `EngineDecision`, `EngineState`, `Pipeline`, `EnginePipeline`, `IngestLog`, `SQLiteProjection`, `DuckDBProjection`, `AsyncProjectionWorker`, `Store`, `GapManager`, `ProvenanceTracker`, `ChannelWorker`, `MultiChannelSupervisor`, `stream`, `connect`, `doctor`, and `__version__`.

---

## 2. Core Pipeline Architecture (`src/mdrap/`)

1. **Market-Data Ingress & Adapters:**
   - Modules: `ingress.py`, `feed_handler.py`, `ws_feed.py`, `databento_feed.py`, `polygon_feed.py`, `itch.py`, `sbe.py`, `simulator.py`, and adapter registry under `src/mdrap/adapters/` (`base.py`, `binance.py`, `coinbase`/`kraken`, `databento.py`, `itch.py`, `reference.py`, `template.py`). Note `cmd_edgar` in `cli/integrations.py:422` emits an out-of-core-scope notice; legacy `src/mdrap/research.py` is absent.
2. **Event Normalization, Validation & Sequencing:**
   - `gateway.py`, `symbology.py`, `quality.py`, `rules.py` / `rules.def` (single source of truth verified by `tools/gen_reasons.py --check`), `quarantine.py`, `gap.py`, `engine.py`.
   - Status precedence enforced strictly: `INVALID > SUSPICIOUS > VALID`. Bad ticks are quarantined with explicit bitmask reasons (`ReasonRegistry`), never silently discarded.
3. **Reliability, Reconciliation & Supervision:**
   - `reconciliation.py`, `bbo.py`, `depth.py`, `watchdog.py`, `supervisor.py` (`ChannelWorker`, `MultiChannelSupervisor`, `SpscRingQueue`), `alerts.py`, `alert_sinks.py`, `prometheus.py` (`PrometheusExporter` with dedicated daemon `prometheus-audit-worker` thread).
4. **Persistence, WAL & Projection:**
   - `ingestlog.py` (CRC32-framed WAL), `storage.py`, `storage_schema.py`, `storage_audit.py` (SHA-256 Merkle audit chaining), `projection.py`, `recovery.py`, `replay.py`, `archive.py`, `columnar.py`, `export.py`.
5. **Transport Tiers (TCP & Shared-Memory IPC v3):**
   - **TCP Transport (`service.py`, `client.py`, `protocol.py`, `protocols.py`):** Authenticated loopback/private JSON or fixed-binary (`MDRAP-BIN`) framing via `MarketDataDaemon` and `MDRAPClient` / `ObserverClient`, with slow-consumer eviction and reconnect backoff.
   - **Shared Memory (`src/mdrap/shm.py`, `shm_drainer.py`):** Cross-process `SHMWriter` / `SHMReader` seqlock ring buffer (`VERSION == 3`, `HEADER_SIZE == 128`, `SLOT_SIZE == 128`, `PAYLOAD_STRUCT.size == 120`, `NativeShmSlotV3 == 128` bytes). Fixed `CANONICAL_SOURCE_TO_WIRE_V3` registry (`61` mappings `@MDRP001`..`@MDRP061`) maps >8-byte canonical venue identifiers (`"EQUITIES (SIM)"`, `"CRYPTO (SIM)"`, `"DATABENTO"`, etc.). Enforce strict `<= 16`-byte UTF-8 symbol validation (no mid-codepoint split) and POSIX `0o600` SHM file mode / Windows `CreateFileMappingW`.
6. **Native C Acceleration vs Genuine Pure-Python Fallback (`src/mdrap/fastpath.py`, `fastpath.c`, `_fastpath_c.c`, `mdrap_core.c`, `build_fastpath.py`):**
   - Native C provides ctypes DLL/SO (`_fastpath_native.dll` / `.so`), CPython C-API extension (`_fastpath_c`), and standalone `mdrap-core` executable.
   - Phase 6 Workstream E added `_is_fastpath_disabled()` in `src/mdrap/fastpath.py` gating **both** `_C_EXT` (`_fastpath_c`) import and `_NATIVE_LIB` loading so `MDRAP_DISABLE_FASTPATH=1` engages 100% pure-Python fallback (`_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() is False`, `is_available() is False`).
7. **CLI, API & Telemetry:**
   - `src/mdrap/cli/` (`__init__.py`, `__main__.py`, `_common.py`, `core.py`, `integrations.py`, `market.py`, `operations.py`, `security.py`) plus `api.py` (optional FastAPI/Uvicorn REST & WebSocket server), `dashboard.py`, `terminal_display.py`, `tui.py`, `telemetry.py`.

---

## 3. Detached Observer Sidecar (`external_sidecar/mdrap_observer/`)

- **Modules (`6` runtime + `1` soak + `8` test files + `README.md`):**
  - `observer/client.py`: Read-only `ObserverClient` consuming `MarketDataDaemon` streams over TCP (`asyncio`/`StreamClient`) or SHM (`SHMReader` polling without busy-spin when writers disconnect/stale).
  - `observer/state.py`: Thread-safe `ObserverState`, `VenueHealth`, `ChannelSequenceState`, `StreamHealth`, `normalize_asset()`, L1/L2 quote tracking, consolidated NBBO computation, Lee-Ready trade attribution heuristic, bounded timestamp/trade deques (`_event_timestamps` `maxlen=5000`, `recent_trades` `maxlen=50` x `4` core assets), and dynamic `VenueHealth.channels` registry (`O(C)` scaling).
  - `observer/exporter.py`: `ObserverExporter` backed by bounded `queue.Queue(maxsize=queue_size)` and background worker thread writing JSONL event/health records with distinct `submitted`, `accepted`, `dropped`, `written`, `flushed`, `fsynced`, `failed`, and `abandoned_on_timeout` counters.
  - `observer/dashboard.py` & `observer/cli.py`: Rich live terminal and plain-text dashboards displaying stream gaps, export errors/drops, per-venue status, and `mdrap-observer` CLI options (supporting `--use-shm`, `--live` intentionally absent from verified read-only Observer workflows).

---

## 4. Packaging, Dev, Build & Security Tooling Separation

| Role | Source Manifest / Configuration | Key Packages |
| :--- | :--- | :--- |
| **Runtime Core** | `pyproject.toml` `[project].dependencies` | `[]` (stdlib only) |
| **Optional App Extras** | `[project.optional-dependencies]` `api`, `ui`, `config`, `yaml`, `feeds`, `all` | `rich`, `fastapi`, `uvicorn`, `httpx`, `websockets`, `pyyaml` (+ `duckdb`, `pyarrow`, `zstandard` in `contrib`) |
| **Observer Sidecar** | `external_sidecar/mdrap_observer/pyproject.toml` | `mdrap-core>=6.0.8`, `rich>=13.0.0` |
| **Dev & Test Tooling** | [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt), `[dev]` / `[test]` | `pytest>=9.0.3`, `pytest-timeout`, `pytest-asyncio`, `pytest-cov`, `psutil`, `ruff`, `duckdb`, `pyarrow` |
| **Build Tooling** | `[build-system]` | `setuptools>=61.0`, `wheel>=0.40.0`, `build>=1.0.0` |
| **Security Audit Tooling** | [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt), `[audit]` extra | `pip-audit>=2.7.0,<3.0.0` (isolated from runtime, wheels, sdists, and `requirements.txt`) |

---

## 5. Read-Only & Non-Trading Governance Boundary

Static keyword and AST/diff inspections performed across `src/mdrap/` and `external_sidecar/mdrap_observer/observer/` plus Phase 3–6 audit reviews establish:
1. **Observer Sidecar (`external_sidecar/mdrap_observer/observer/`):** Zero occurrences of order submission (`submit_order`, `place_order`, `cancel_order`, `route_order`, `execute_trade`), broker execution interfaces, exchange trading APIs, or live-feed `use_live` switches. Observer opens SHM strictly in consumer read mode (`SHMReader`) and never allocates or mutates `SHMWriter` headers/slots.
2. **Core Engine (`src/mdrap/`):** Keyword scan across `src/mdrap/` returned `0` hits for `submit_order`, `place_order`, `cancel_order`, `route_order`, `execute_trade`, `exchange_api`. Hits for `broker` relate strictly to synthetic multi-broker/MPID market attribution formatting (`cli/__init__.py:1739`, `cli/market.py:1901`) and abstract messaging broker commentary (`protocols.py:229`). Hits for `use_live` (`cli/operations.py:1028`, `service.py:95,113,777`) gate optional market-data ingress reading only — and `use_live=True` live-feed execution was **not activated** in any Phase 3–6D verified workflow.
3. **Methodology Caveat:** Finite static source scans and test executions confirm the verified read-only boundary across inspected code paths and test harnesses, but **do not mathematically prove the absence of every conceivable execution path** (such as dynamically loaded external plugins or modified configurations outside reviewed trees). MDRAP is strictly a **tested read-only market-data infrastructure prototype**, not production-ready, HFT-ready, lossless, or cleared for live trading.
