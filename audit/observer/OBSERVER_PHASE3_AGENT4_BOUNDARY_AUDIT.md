# MDRAP Observer Phase 3 — Independent Read-Only Boundary and Regression Audit (Agent 4)

**Audit Date:** 2026-11-25  
**Auditor Role:** Agent 4 — Read-Only Boundary and Regression Auditor  
**Platform / Runtime:** Windows 11 (`win32`, `Python 3.13.1`, `pytest 9.2.0`)  
**Repository HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (dirty working tree)  
**Protected Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58`  
**Audit Governance:** Read-only inspection and reproducible local verification only. Zero source/test/README edits, zero deployments, zero live market feeds, zero broker/order-routing connections, zero git mutations.

---

## Executive Summary & Classification Matrix

| # | Audit Requirement | Classification | Summary Finding |
| :--- | :--- | :--- | :--- |
| **1** | Public API Import Restriction (`StreamClient`, `SHMReader`, and `ReaderState` evaluation) | **PARTIALLY VERIFIED** | AST scan of all 6 files in `external_sidecar/mdrap_observer/observer/` shows zero internal/private (`_...`) coupling. However, `observer/client.py:11` imports a 3rd symbol, `ReaderState` (`mdrap.shm`), which is a public `str, Enum` for `SHMReader.state` (`__stability__ = "stable"`) but exceeds the literal 2-symbol exclusivity claim in `external_sidecar/mdrap_observer/README.md:7,13`. |
| **2** | Read-Only Invariant (No publisher mutation, trading, order routing, execution, broker connectivity, or live-feed activation) | **VERIFIED** | Line-by-line inspection of `git diff external_sidecar/ src/mdrap/shm.py` and full AST/pattern scan across `external_sidecar/mdrap_observer/` confirm zero SHM write paths, zero order/trading/broker logic, and zero live-feed (`use_live=True`) activation. |
| **3** | Safe Subprocess, Filesystem & Network Behavior | **PARTIALLY VERIFIED** | No unsafe subprocess, shell injection, or external network endpoints were introduced. Pre-existing `os.system("cls" if os.name == "nt" else "clear")` remains in `observer/dashboard.py:155,163` (constant strings only). Pre-existing unbounded `VenueHealth.channels` dict ($O(C)$ on distinct `(gateway_id, symbol)` pairs) and unrotated append-only JSONL disk export (`exporter.py`) also remain. |
| **4** | Core API Contract Preservation (`src/mdrap/shm.py`) | **FAILED** | `VERSION==3`, `HEADER_SIZE==128`, `SLOT_SIZE==128`, and method signatures are preserved, **but `SHMWriter.write_tick()` now unconditionally calls `encode_shm_source(source)` (`src/mdrap/shm.py:494`), raising `ValueError` on unregistered >8-byte sources** (previously truncated silently). Empirically reproduced with `MarketDataDaemon(..., enable_shm=True)` on `live.py`'s `"EQUITIES (SIM)"` source: TCP broadcasts succeed while SHM silently drops the tick (`daemon._shm_errors=1`, `slot2=None`). Unguarded callers `src/mdrap/cli/operations.py:1821` and `src/mdrap/replay.py:460` will raise unhandled `ValueError`. |
| **5** | Fastpath-Enabled vs Pure-Python Fallback (`MDRAP_DISABLE_FASTPATH=1`) Parity | **VERIFIED** (Windows 11) / **NOT TESTED** (macOS, Linux) | Observer suite passes identically (**89/89**) under both native C fastpath (`HAS_FASTPATH=True`) and `MDRAP_DISABLE_FASTPATH=1`. Core `test_shm*.py` passes **40/40** in both modes; extended 9-file SHM/fastpath/memory suite passes **62/62** (fastpath) and **59 passed, 3 skipped** (fallback, 3 native-C-only tests skipped cleanly). macOS and Linux remain untested locally. |
| **6** | Clean Test Accounting & Pre-Existing vs Newly Added Inventory | **VERIFIED** | Non-overlapping exact counts confirmed via `git diff` + `pytest --collect-only` + direct runs: Observer suite comprises **43 pre-existing `def test_*`** (43 items) + **25 newly added `def test_*`** (46 items with parameterization) = **68 `def test_*` / 89 pytest items**, all passing with zero double-counting. Core SHM/hardening suites verified cleanly per disjoint file set. |
| **7** | Git Hygiene, Protected Branch & Historical Evidence Integrity | **VERIFIED** | `maintenance/architecture-pruning-v608-clean` untouched at `38ec051`; `ACCEPTANCE_REPORT.md` and all 10 `audit/observer/sample_exports/*.jsonl` files retain original `2026-11-20` timestamps and byte-identical SHA-256 checksums. |

---

## Detailed Audit Findings

### 1. Public API Import Restriction (`external_sidecar/mdrap_observer/observer/`)

**Verdict:** **PARTIALLY VERIFIED**

An automated Python `ast` import walk across every `.py` file under `external_sidecar/mdrap_observer/` yielded the following exact import inventory for the `observer` package:

| File | `mdrap.*` Imports | Other Imports |
| :--- | :--- | :--- |
| [__init__.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/__init__.py) | *None* | *None* |
| [cli.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/cli.py) | *None* | stdlib (`argparse`, `signal`, `sys`, `threading`, `time`, `typing`) + relative `.client`, `.dashboard`, `.exporter`, `.state` |
| [client.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/client.py#L10-L11) | `from mdrap.service import StreamClient`<br>`from mdrap.shm import ReaderState, SHMReader` | stdlib (`logging`, `threading`, `time`, `typing`) |
| [dashboard.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/dashboard.py) | *None* | stdlib (`os`, `sys`, `time`, `typing`) + `.state` + `rich.*` |
| [exporter.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/exporter.py) | *None* | stdlib (`json`, `logging`, `os`, `queue`, `threading`, `time`, `typing`) |
| [state.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/state.py) | *None* | stdlib (`collections`, `math`, `os`, `re`, `time`, `dataclasses`, `enum`, `typing`) + optional `psutil` |

*(Outside `observer/`, [run_soak.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/run_soak.py#L10-L11) imports `MarketDataDaemon` and `RawEvent`, and test files under `external_sidecar/mdrap_observer/tests/` import `MarketDataDaemon`, `RawEvent`, `SHMWriter`, `SHMReader`, and SHM constants solely as test/soak harnesses.)*

#### Evaluation of `ReaderState` in `observer/client.py`
- **Public vs Internal Coupling:** In [src/mdrap/shm.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/shm.py#L59-L65), `ReaderState` is a public `class ReaderState(str, Enum)` (`DETACHED`, `ATTACHED`, `INVALIDATED`, `REATTACHING`) inside a module marked `__stability__ = "stable"` (`line 97`). It is the explicit enum type of `SHMReader.state` (`lines 734, 780, ...`). Furthermore, `observer/client.py` accesses **zero** private (`_...`) attributes or methods on `SHMReader` or `StreamClient` (calling only `is_writer_alive()`, `epoch_id`, `earliest_available_seq()`, `overrun_stats`, `stream()`, `state`, `check_epoch_valid()`, `close()`, `connect()`).
- **Documentation & Scope Mismatch:** Neither `SHMReader`, `StreamClient`, nor `ReaderState` appears in `mdrap/__init__.py`'s `__all__` (`src/mdrap/__init__.py:83-134`), and `src/mdrap/shm.py` defines no `__all__`. Meanwhile, [external_sidecar/mdrap_observer/README.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/README.md#L7-L13) explicitly states: *"Uses only `mdrap.shm.SHMReader` and `mdrap.service.StreamClient`. No internal modules are imported."* The Phase 2 diff in `observer/client.py:11` added `ReaderState` solely for `reader.state != ReaderState.ATTACHED` (`line 179`), which is a benign public enum import (not internal coupling), but does not match the strict 2-symbol statement in `README.md` (notably, `ReaderState` subclasses `str`, so comparing `reader.state != "ATTACHED"` or updating `README.md` would resolve the literal discrepancy).

---

### 2. Read-Only Invariant (No Publisher Mutation, Trading, Order Routing, Execution, Broker Connectivity, or Live-Feed Activation)

**Verdict:** **VERIFIED**

Line-by-line review of `git diff external_sidecar/ src/mdrap/shm.py` (15 modified files, `+2,384 / -338` lines) and regex/AST scans across `external_sidecar/mdrap_observer/` confirm:
- **Zero SHM Publisher Mutation in `observer/`:** No file under `external_sidecar/mdrap_observer/observer/` imports `SHMWriter`, opens `SharedMemory(..., create=True)`, or writes to shared memory buffers. All `SHMWriter` references in `external_sidecar/mdrap_observer/` occur exclusively in `tests/test_observer_shm.py` and `tests/test_observer_resilience.py` as local test producers.
- **Zero Trading / Execution / Order Routing / Broker Connectivity:** No order submission, execution hooks, portfolio/risk engines, exchange API credentials, or broker adapters exist anywhere in `external_sidecar/mdrap_observer/` or in the `src/mdrap/shm.py` diff.
- **Zero Live-Feed Activation:** No `use_live=True`, `LiveConnector`, or outbound exchange URL calls exist anywhere in `external_sidecar/mdrap_observer/` or `src/mdrap/shm.py`. Both `run_soak.py:39` and `tests/test_observer_e2e.py:42` explicitly construct `MarketDataDaemon(..., use_live=False)`.

---

### 3. Safe Subprocess, Filesystem, and Network Behavior

**Verdict:** **PARTIALLY VERIFIED**

- **Subprocess & `os.system` Audit:**
  - Newly added/modified lines in `observer/{cli,client,exporter,state}.py` contain **zero** `subprocess`, `os.system`, `os.popen`, `eval`, or `exec` calls.
  - **Pre-existing `os.system` calls:** [observer/dashboard.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/dashboard.py#L155-L163) contains two pre-existing calls to `os.system("cls" if os.name == "nt" else "clear")` (at lines 155 and 163, unchanged from `HEAD`). Both pass constant literal strings (`"cls"` or `"clear"`), so there is **no shell injection vector**, though invoking `os.system` spawns a shell process on every render cycle instead of using Rich's `Console.clear()` or ANSI escape sequences.
  - [tests/test_observer_e2e.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/tests/test_observer_e2e.py#L288-L304) invokes `subprocess.run([sys.executable, "-m", "observer.cli", ...], check=True)` with `shell=False` (list arguments) strictly inside an automated E2E CLI test.
- **Network Audit:**
  - `ObserverClient` ([client.py:25-26](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/client.py#L25-L26)) defaults to loopback `host="127.0.0.1"`, `port=9000`. There are no hardcoded external hosts/IPs and no outbound HTTP/WebSocket clients anywhere in `external_sidecar/mdrap_observer/`.
- **Memory & Disk Bounds Audit:**
  - `ObserverExporter` ([exporter.py:46](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/exporter.py#L46)) uses a bounded `queue.Queue(maxsize=queue_size)` (default `10000`) and drops excess items non-blockingly (`dropped_records += 1`). However, JSONL files (`events_<session_id>.jsonl`, `health_<session_id>.jsonl`) are opened in append mode (`"a"`) without size-based file rotation, so disk usage grows linearly with runtime and event rate.
  - `ObserverState` bounds `_event_timestamps` (`maxlen=5000`), `trades[asset]` (`maxlen=max_trades`, default `50`), and `VenueHealth.latencies_us` (`maxlen=1000`).
  - **Pre-existing Unbounded Map Caveat:** In [observer/state.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer/state.py#L448-L575), `VenueHealth.channels` (`dict[str, ChannelSequenceState]`) is populated in `process_event()` (`line 791`) **before** core-asset filtering (`line 801`), keyed by `f"{gateway_id or 'default'}:{symbol or 'ALL'}"` with no eviction cap. An upstream stream injecting unbounded distinct `(gateway_id, symbol)` pairs on a valid venue still grows `channels` $O(C)$ in memory (pre-existing in `HEAD`, unchanged by Phase 2).

---

### 4. Core API Contract Preservation (`src/mdrap/shm.py`)

**Verdict:** **FAILED**

#### Preserved Invariants
- Wire-layout constants unchanged: `MAGIC == b"MDRP"`, `VERSION == 3`, `HEADER_SIZE == 128`, `SLOT_SIZE == 128`, `DEFAULT_SLOT_COUNT == 16384`.
- Existing class/method parameter signatures on `SHMWriter` and `SHMReader` are preserved; new symbols are additive (`CANONICAL_SOURCE_TO_WIRE_V3`, `WIRE_TO_CANONICAL_SOURCE_V3`, `SHM_SOURCE_WIRE_LIMIT`, `SHM_SOURCE_RESERVED_PREFIX`, `encode_shm_source`, `decode_shm_source`, `SHMReader.earliest_available_seq`, `SHMReader._find_first_committed_seq`).
- `SHMReader.__init__` adds a defensive `ValueError` when `epoch_id == 0` ([src/mdrap/shm.py:767-769](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/shm.py#L767-L769)), rejecting uninitialized/poisoned segments during `SHMWriter` reset windows rather than valid active segments.

#### Failing Contract Change: `SHMWriter.write_tick()` via `encode_shm_source()`
- **Previous Contract (`HEAD`):** `SHMWriter.write_tick(..., source: str, ...)` accepted arbitrary `str` `source` values. `_fast_encode_sym_src(symbol, source)` encoded `source` with `errors="replace"` and truncated to 8 bytes (`src_b[:8]`, setting truncation bit `2` in `trunc`), and `fastpath.native_shm_write_tick` likewise sliced `[:8]`. It **never** raised `ValueError` on `source`.
- **New Behavior (Working Tree):** [src/mdrap/shm.py:494](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/shm.py#L494) calls `wire_source = encode_shm_source(source)` before both the native C fastpath and Python slot write. [encode_shm_source()](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/shm.py#L251-L279) raises `ValueError` for:
  1. Any ASCII `source` > 8 bytes that is **not** in the hardcoded 57-entry `CANONICAL_SOURCE_TO_WIRE_V3` table (`lines 187-245`),
  2. Any non-ASCII `source`,
  3. Any `source` starting with `"@MDRP"`.
- **Empirical Reproduction of Caller Contract Impact:**
  1. `src/mdrap/live.py` generates simulated fallback events with `source="EQUITIES (SIM)"` (lines 642, 648) and `source="CRYPTO (SIM)"` (line 699). **Neither string is in `CANONICAL_SOURCE_TO_WIRE_V3`.**
  2. Reproducing `MarketDataDaemon(..., use_live=False, enable_shm=True)` with `RawEvent(source="DATABENTO", ...)` followed by `RawEvent(source="EQUITIES (SIM)", ...)`:
     - `daemon._total_broadcast == 2` (TCP broadcast succeeds for both),
     - SHM tick write raises `ValueError: Unregistered SHM source 'EQUITIES (SIM)' (14 bytes) exceeds 8-byte v3 wire limit`,
     - `MarketDataDaemon._process_and_broadcast()` ([src/mdrap/service.py:1063-1069](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/service.py#L1063-L1069)) catches the exception, logs `[mdrap SERVICE WARNING] SHM tick write failed: ...`, increments `daemon._shm_errors == 1`, and **silently drops slot 2 from SHM** (`SHM latest_seq: 1`, `slot2: None`).
  3. Furthermore, [src/mdrap/cli/operations.py:1821](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/cli/operations.py#L1821) and [src/mdrap/replay.py:460](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/replay.py#L460) invoke `shm_writer.write_tick(..., source=ev.source)` **without `try/except`**, so any unregistered >8-byte `source` (including `"EQUITIES (SIM)"`, `"CRYPTO (SIM)"`, or any custom venue name >8 chars) will crash those pipelines with an unhandled `ValueError`.
  4. Existing test suite literals `"DIFF_TEST"` (`tests/test_phase7_verification.py:303`) and `"POST_TEST"` (`tests/test_plugin_conformance.py:498`) are also >8 bytes and unregistered (currently masked only because those two tests do not invoke `SHMWriter.write_tick()`).

---

### 5. Fastpath-Enabled vs Pure-Python Fallback (`MDRAP_DISABLE_FASTPATH=1`) Parity

**Verdict:** **VERIFIED** (Windows 11) / **NOT TESTED** (macOS, Linux)

Confirmed native C fastpath active on default runs (`HAS_FASTPATH == True`, `has_native_shm() == True`, `native_shm_write_tick` and `native_shm_read_slot` bound). Direct side-by-side execution under both modes:

| Test Scope | Default (Native C Fastpath Enabled) | `MDRAP_DISABLE_FASTPATH=1` (Pure-Python Fallback) | Parity Result |
| :--- | :--- | :--- | :--- |
| **Observer Suite** (`external_sidecar/mdrap_observer/tests`) | **89 passed**, 0 failed, 0 skipped (`19.79s`) | **89 passed**, 0 failed, 0 skipped (`18.70s`) | **100% Equivalent** |
| **Core `test_shm*.py`** (6 files) | **40 passed**, 0 failed, 0 skipped (`3.65s`) | **40 passed**, 0 failed, 0 skipped (`3.82s`) | **100% Equivalent** |
| **Extended SHM + Fastpath + Native Memory** (9 files, Agent 1 scope) | **62 passed**, 0 failed, 0 skipped (`5.35s`) | **59 passed, 3 skipped**, 0 failed (`5.91s`) | **Equivalent** (3 skips are C-library-only tests: `test_native_c_library_loaded`, `test_sbe_bounds_checking_truncated_and_corrupt`, `test_fastpath_evaluate_batch_scratch_reuse`) |

*(Note: macOS and Ubuntu Linux were not tested in this Windows 11 environment and are classified as **NOT TESTED**.)*

---

### 6. Clean Test Accounting & Pre-Existing vs Newly Added Inventory

**Verdict:** **VERIFIED**

#### A. Complete Observer Test File Inventory (`external_sidecar/mdrap_observer/tests/`)
Comparing `git show HEAD:<file>` against the working tree across all 9 test modules (zero tests removed):

| Test File | Pre-Existing `def test_*` (`HEAD`) | Newly Added `def test_*` (Diff) | Total `def test_*` | Collected Pytest Items (with Param.) | Notes on Added Tests / Parameterization |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `test_observer_adversarial.py` | 3 | 3 | 6 | 26 | Added `test_micro_price_negative_and_non_finite_guards`, `test_atomic_rejection_of_invalid_numeric_inputs` (21 param cases), `test_partial_updates_and_large_finite_values` |
| `test_observer_e2e.py` | 1 | 3 | 4 | 4 | Added `test_cli_health_snapshot_and_stale_transition`, `test_cli_subprocess_emits_health_jsonl`, `test_dashboard_renders_stale_status_clearly` |
| `test_observer_export.py` | 3 | 4 | 7 | 7 | Added `test_exporter_midstream_write_oserror`, `test_exporter_midstream_flush_oserror`, `test_exporter_fsync_on_flush`, `test_exporter_clean_shutdown_drain` |
| `test_observer_resilience.py` | 2 | 1 | 3 | 3 | Added `test_shm_client_stale_heartbeat_recovery_and_interruptible_stop` |
| `test_observer_sequence_domains.py` | 6 | 1 | 7 | 7 | Added `test_stream_out_of_order_and_duplicate_reject_quote_mutation_when_feed_seq_unavailable` |
| `test_observer_shm.py` | 3 | 8 | 11 | 12 | Added 8 tests incl. `test_observer_shm_10000_events_five_venues_databento_parity[False/True]` (2 param cases) & `test_shm_source_rejects_unregistered_and_reserved_prefix` |
| `test_observer_state.py` | 7 | 3 | 10 | 10 | Added `test_non_core_wrapped_and_perp_symbols_do_not_pollute_core_books`, `test_stale_epoch_out_of_order_and_duplicate_do_not_poison_quotes_or_nbbo`, `test_explicit_zero_sizes_preserved_in_process_event` |
| `test_sequence_heuristic_attack_phase25.py` | 10 | 0 | 10 | 10 | Untouched from `HEAD` |
| `test_venue_sequence_remediation.py` | 8 | 2 | 10 | 10 | Added `test_channel_sequence_dispositions_and_epoch_zero`, `test_independent_gateway_channel_domains` |
| **Total Observer Suite** | **43** | **25** | **68** | **89** | **89/89 passed** (both fastpath & fallback) |

#### B. Core SHM & Regression Suites (Disjoint Accounting, Zero Double-Counting)
1. **Dedicated Core SHM Suite** (`test_shm.py` [9], `test_shm_decoupled.py` [8], `test_shm_drainer.py` [2], `test_shm_fuzz.py` [12], `test_shm_publisher_crash.py` [4], `test_shm_watermark.py` [5]): **40 passed / 40 collected** (both fastpath & `MDRAP_DISABLE_FASTPATH=1`).
2. **Additional Disjoint Core SHM/Transport/Hardening Files** (`test_failure_modes.py` [5], `test_transport_hardening.py` [3], `test_hardening_m1_m4.py` [3], `test_closure_verification_v608.py` [5], `test_sidecar_integration_v607.py` [5]): **21 passed / 21 collected** (verified within the 53-item run alongside 32 items from 5 of the 6 `test_shm*.py` files: `32 + 21 = 53 passed`).
3. **Native Memory Safety & Fastpath Parity** (`test_phase9_native_memory_safety.py` [4], `test_fastpath.py` [13]): **17 passed / 17 collected** (fastpath enabled) and **14 passed, 3 skipped** (`MDRAP_DISABLE_FASTPATH=1`) — verified within the 62-item run (`40 [test_shm*.py] + 5 [test_sidecar_integration_v607.py] + 17 = 62`).
4. **Additional Facade/CLI/Roadmap/Release Regression Files** (`test_phase1_roadmap_verification.py` [10], `test_phase2_roadmap_verification.py` [9], `test_phase3_facade_and_cli.py` [13], `test_phase3_phase4_native_dispatch.py` [2], `test_release_readiness_v608.py` [4]): **37 passed, 1 skipped / 38 collected** (run alongside `test_shm_decoupled.py` [8] = `45 passed, 1 skipped / 46 collected`; skipped test is pre-existing `test_2_6_tcp_gateway_non_blocking_broadcast_and_queue_isolation`).
5. **Phase 7 Verification & Plugin Conformance** (`test_phase7_verification.py` [9], `test_plugin_conformance.py` [11]): **17 passed, 3 skipped / 20 collected**.

All counts reconcile exactly without double-counting overlapping invocations.

---

### 7. Git Workspace Status, Protected Branch & Historical Evidence Integrity

**Verdict:** **VERIFIED**

- **`git status --short`:**
  - Modified (Observer & SHM scope, 15 files): `external_sidecar/mdrap_observer/README.md`, `observer/{cli,client,dashboard,exporter,state}.py`, 8 `external_sidecar/mdrap_observer/tests/*.py` files, and `src/mdrap/shm.py`.
  - Modified (unrelated pre-existing benchmark test): `tests/test_honest_benchmarks.py`.
  - Untracked: `audit/benchmark/...`, `audit/observer/...`, `benchmarks/stage_c/`.
- **Protected Branch (`maintenance/architecture-pruning-v608-clean`):** Untouched at commit `38ec051e0958c2199268a03afb54f6f24b89cd58` (`docs(sdk): replace placeholder admin token with generic placeholder`).
- **Historical Evidence Integrity:**
  - [audit/observer/ACCEPTANCE_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/ACCEPTANCE_REPORT.md): unmodified (`16,185` bytes, `2026-11-20 20:26:42 UTC`, SHA-256 `F5001BA9BF6F00796D3AF5E4C9106DAE0A457DCDE84B00BA60328086502F7D6D`).
  - `audit/observer/sample_exports/*.jsonl` (10 files): all unmodified (`2026-11-20 18:27–20:25 UTC`), with all 10 SHA-256 digests matching [OBSERVER_EVIDENCE_INTEGRITY_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_EVIDENCE_INTEGRITY_REPORT.md) byte-for-byte.
