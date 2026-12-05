# MDRAP Observer — Current State Report

**Date:** 2026-11-24  
**Repository Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Verified Platform:** `Windows-11-10.0.26200-SP0 AMD64` (12 CPUs), Python `3.13.1`  
**Governance:** NO DEPLOYMENT · NO LIVE MARKET DATA · NO BROKER/EXCHANGE CONNECTIONS · NO ORDER ROUTING OR TRADING  

---

## 1. Baseline Git & Source Inventory

### 1.1 Baseline Git State Recorded Before Testing
- **Branch:** `main`
- **HEAD:** `04dba772e76a15ce81f4b147de34706c2a1348a1`
- **`git status --short`:**
  - ` M tests/test_honest_benchmarks.py` (prior macOS benchmark remediation, preserved untouched)
  - `?? audit/benchmark/final_assessment/...`
  - `?? audit/observer/`
  - `?? benchmarks/stage_c/`
- **Observer Source Changes:** Zero tracked diffs (`git diff --stat external_sidecar/ audit/observer/` returned empty).

### 1.2 Observer Package Source Hashes (`external_sidecar/mdrap_observer/observer/`)
| File | SHA-256 | Role |
| :--- | :--- | :--- |
| `__init__.py` | `4c8315aab463f22fe1c67be111f7d3b804007203187e3dccdde52bcc6f6c8da9` | Package docstring & `__version__ = "1.0.0"` |
| `cli.py` | `fbfccdf7af118a9d450234cb5c52f66c25555c46df1584890cbf546a53e8bca0` | CLI (`mdrap-observer`), signal handler, health snapshot loop |
| `client.py` | `477baf496f4b74dedd390e5238a5fb8b2a87c4b1665c523daa2f4a4a9037ef5e` | `ObserverClient` (TCP `StreamClient` & SHM `SHMReader` worker) |
| `dashboard.py` | `11e511d18f4526f0033509f15b4035e91af9b4938ca3d40cb7dbd140d3bbf793` | `ObserverDashboard` (Rich terminal UI + plain fallback) |
| `exporter.py` | `45f118b6df6475c7861f2afebf6ec2ff24954bb606530a03c920eb46987756f` | `ObserverExporter` (async bounded-queue JSONL writer) |
| `state.py` | `d77353182c7c208f0e70402cf6900fa74a24a4b74616d903235e9eb9d0eca32f` | `ObserverState`, `VenueQuote`, `ChannelSequenceState`, `StreamHealth`, `VenueHealth`, `normalize_asset` |

---

## 2. Subsystem Architecture Inventory

| Subsystem | Implementation Entry Points | Verified Current Behavior | Classification |
| :--- | :--- | :--- | :--- |
| **Public APIs** | `mdrap.service.StreamClient`, `mdrap.shm.SHMReader` | AST scan proves `observer/` imports only `StreamClient` and `SHMReader` in `client.py`. Strictly passive read-only consumption; zero order-routing/execution paths. | **VERIFIED** |
| **TCP Transport** | `ObserverClient._run_tcp()` (`observer/client.py:130-176`) | Connects to local `MarketDataDaemon`, sends `SUB ALL`, exponential backoff `0.2s` to `3.0s`, survives disconnect/restart & malformed JSON frames. | **VERIFIED** (Windows 11) |
| **SHM Transport** | `ObserverClient._run_shm()` (`observer/client.py:71-128`) | Reads `SHMWriter` v3 ring buffer on Windows; however, exhibits tight CPU spin when writer closes (`cpu_s=0.5781s` in `0.6s`), drops `"DATABENTO"` due to 8-byte SHM source truncation, and does not pass `writer_dead_timeout`. | **PARTIALLY VERIFIED** (Windows 11) / **NOT VERIFIED** (macOS/Ubuntu) |
| **State Engine** | `ObserverState.process_event()` (`observer/state.py:465-615`) | Tracks 5 venues (`BINANCE`, `KRAKEN`, `COINBASE`, `DATABENTO`, `ITCH_SBE`) and 4 quote-isolated assets (`BTC-USD`, `BTC-USDT`, `ETH-USD`, `ETH-USDT`). Defect: stale-epoch and out-of-order packets still overwrite live quotes. | **PARTIALLY VERIFIED** |
| **NBBO Computation** | `ObserverState.get_consolidated_nbbo()` (`observer/state.py:616-646`) | Selects highest bid and lowest positive ask per asset without implicit USD/USDT blending; supports explicit `usdt_fx_rate`. | **VERIFIED** |
| **Microprice** | `VenueQuote.micro_price` (`observer/state.py:236-245`) | Computes `(P_ask * Q_bid + P_bid * Q_ask) / (Q_bid + Q_ask)` with `mid_price` fallback when `Q_bid + Q_ask == 0` or one-sided. Unvalidated negative sizes can skew result outside `[bid, ask]`. | **PARTIALLY VERIFIED** |
| **Trade Classification** | `ObserverState.process_event()` (`observer/state.py:579-614`) | Implements Lee-Ready rule (quote rule then tick/zero-tick rule). Functions as a heuristic only; neither `state.py` nor `README.md` explicitly warns it is a heuristic rather than true aggressor identity. | **PARTIALLY VERIFIED** |
| **Rich Terminal UI** | `ObserverDashboard` (`observer/dashboard.py:24-171`) | Renders summary panel, Consolidated NBBO table, 5-venue matrix, and recent trades tape (`Console(record=True)` tested cleanly). Plain fallback (`_render_plain`) observed by inspection only. | **PARTIALLY VERIFIED** |
| **JSONL Exporter** | `ObserverExporter` (`observer/exporter.py:16-126`) | Bounded `queue.Queue(maxsize=10000)` background thread writing `events_<session>.jsonl` & `health_<session>.jsonl`. Periodic `flush()`, no `fsync()`. Handles `OSError` cleanly. | **VERIFIED** |
| **Lifecycle & Cleanup** | `ObserverClient.stop()`, `ObserverExporter.stop()`, `observer/cli.py` | Clean join (`timeout=2.0s` / `3.0s`), closes sockets/SHM/file handles; tested across 3 repeated start/stop cycles and CLI `--duration 2.0`. | **VERIFIED** (TCP) / **PARTIALLY VERIFIED** (SHM dead-writer case) |
| **Health & Diagnostics** | `cli.py:66-80`, `VenueHealth`, `StreamHealth` | `cli.py` writes `health_<session>.jsonl` snapshots cleanly, **but never invokes `state.check_all_stale()`** and omits `stream_health.gaps` & `feed_seq_unavailable` from CLI health JSON. | **PARTIALLY VERIFIED** |

---

## 3. Existing Pytest Baseline Result

Executed existing suite on Windows 11 / Python 3.13.1:
```bash
pytest external_sidecar/mdrap_observer/tests/ -v --tb=short
```
- **Result:** `43 passed, 1 warning in 11.99s` (Exit code `0`).

---

## 4. Platform Verification Matrix

| Platform | Python | TCP Verification | SHM Verification |
| :--- | :--- | :--- | :--- |
| **Windows 11 (`10.0.26200-SP0 AMD64`)** | `3.13.1` | **VERIFIED** (functional, reconnect, backpressure, CLI, 5s/20s/45s soaks) | **PARTIALLY VERIFIED** (attachment, multi-consumer, wraparound, overrun, 10k clean soak pass; defects found on dead-writer spin & 8-byte `"DATABENTO"` truncation) |
| **macOS** | N/A | **NOT VERIFIED** (not executed in this session) | **NOT VERIFIED** (not executed in this session; historical CI SHM macOS issues out of scope) |
| **Ubuntu Linux** | N/A | **NOT VERIFIED** (not executed in this session) | **NOT VERIFIED** (not executed in this session) |
