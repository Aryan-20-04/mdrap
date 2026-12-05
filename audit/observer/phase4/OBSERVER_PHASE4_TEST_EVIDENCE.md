# MDRAP Observer — Phase 4 Independent Verification & Test Evidence

**Audit Date:** 2026-11-25  
**Audited Revision:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (uncommitted Phase 4 changes)  
**Host Environment:** Windows 11 (`win32`), Python `3.13.1`, `pytest 9.2.0`, `GCC (mingw64)`  
**Platform Scope:** **Windows 11 verified. macOS and Ubuntu remain unverified.**

---

## 1. Suite Reconciliation Against Reported Windows 11 Results

All four targeted suites and modes were independently re-executed read-only during this audit (`task-105197`), and the full core suite log from the identical post-edit source revision (`task-105138`) was reconciled directly:

| Suite | Mode | Command Executed | Exit Code | Expected / Reported | Independently Observed Result | Duration |
| :--- | :--- | :--- | :---: | :--- | :--- | :---: |
| **Observer** (`external_sidecar/mdrap_observer/tests/`, 9 files) | Native C | `pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` | `0` | `103 passed` | **103 passed, 1 warning** | `33.47s` |
| **Observer** (`external_sidecar/mdrap_observer/tests/`, 9 files) | Fallback (`MDRAP_DISABLE_FASTPATH="1"`) | `$env:MDRAP_DISABLE_FASTPATH="1"; pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` | `0` | `103 passed` | **103 passed, 1 warning** | `29.44s` |
| **Core SHM** (6 `tests/test_shm*.py` files) | Native C | `pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py -v --tb=short` | `0` | `40 passed` | **40 passed, 1 warning** | `3.48s` |
| **Core SHM** (6 `tests/test_shm*.py` files) | Fallback (`MDRAP_DISABLE_FASTPATH="1"`) | `$env:MDRAP_DISABLE_FASTPATH="1"; pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py -v --tb=short` | `0` | `40 passed` | **40 passed, 1 warning** | `3.03s` |
| **Extended SHM/Fastpath/Memory** (9 files) | Native C | `pytest tests/test_shm.py tests/test_shm_decoupled.py tests/test_shm_drainer.py tests/test_shm_fuzz.py tests/test_shm_publisher_crash.py tests/test_shm_watermark.py tests/test_fastpath.py tests/test_fastpath_differential.py tests/test_phase9_native_memory_safety.py -v --tb=short` | `0` | `61 passed` | **61 passed, 1 warning** | `4.69s` |
| **Extended SHM/Fastpath/Memory** (9 files) | Fallback (`MDRAP_DISABLE_FASTPATH="1"`) | `$env:MDRAP_DISABLE_FASTPATH="1"; pytest tests/test_shm*.py tests/test_fastpath.py tests/test_fastpath_differential.py tests/test_phase9_native_memory_safety.py -v --tb=short` | `0` | `58 passed, 3 skipped` | **58 passed, 3 skipped, 1 warning** | `4.05s` |
| **Full Core Suite** (`tests/`) | Native C | `pytest tests/ -q --timeout=120 --tb=short` *(pre-audit post-edit run `task-105138`)* | `0` | `1,545 passed, 32 skipped, 29 deselected` | **1,545 passed, 32 skipped, 29 deselected, 3 warnings** | `448.32s` |

*(Note: Combined `pytest external_sidecar/... tests/...` in one invocation fails collection due to duplicate top-level `tests` package naming, so both trees are verified as separate disjoint pytest runs.)*

### 1.1 Exact Warning, Skip & Deselection Breakdown
- **Pytest Startup Config Notice (all runs):** `configfile: pytest.ini (WARNING: ignoring pytest config in pyproject.toml!)`
- **Warning #1 (1 warning in every Observer, Core SHM, Extended 9-file, and Full Core run):**
  - `C:\Users\KIIT0001\AppData\Roaming\Python\Python313\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.`
- **Warnings #2 & #3 (2 additional warnings in Full Core `tests/test_sdk_commercial.py::test_sdk_health_and_feeds`):**
  - `websockets\legacy\__init__.py:6: DeprecationWarning: websockets.legacy is deprecated`
  - `uvicorn\protocols\websockets\websockets_impl.py:16: DeprecationWarning: websockets.server.WebSocketServerProtocol is deprecated`
- **Extended 9-File Fallback Skips (3 skipped when `MDRAP_DISABLE_FASTPATH="1"`):**
  1. `tests/test_fastpath.py::test_fastpath_evaluate_batch_scratch_reuse`
  2. `tests/test_phase9_native_memory_safety.py::test_native_c_library_loaded`
  3. `tests/test_phase9_native_memory_safety.py::test_sbe_bounds_checking_truncated_and_corrupt`
- **Full Core Suite `29 deselected`:** Enforced by [pytest.ini](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pytest.ini) `addopts = -m "not slow and not network"`. `32 skipped` reflect platform/optional dependency guards.
- **Fallback Env Flag Architecture Observation:** Under `$env:MDRAP_DISABLE_FASTPATH="1"`, `mdrap.fastpath._NATIVE_LIB` is `None` and `HAS_FASTPATH` is `False`, whereas `mdrap.fastpath._C_EXT` (`_fastpath_c`) still loads unless `shm_mod.fastpath = None` is patched (which `test_observer_shm.py` does explicitly for pure-Python parity assertions).

---

## 2. Independent Workstream A Stress Metrics (`task-105182`)

Three independent iterations of 6 concurrent threads (`2` writers injecting `10,000` events each across normalized/unnormalized symbols and `20` gateways/writer + `4` continuous readers calling `snapshot_health()`, `snapshot_dashboard_data()`, `get_consolidated_nbbo()`/`get_throughput_eps()`, and `check_all_stale()` plus returned-dict mutation probes):

| Iteration | Threads | Total Events | `snapshot_health` | `snapshot_dashboard_data` | NBBO+EPS | Stale Checks | Duration | Deadlocks / Exceptions | `stream.events` / `sum(venue.events)` |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **1** | `6` (`2W+4R`) | `20,000` | `17,673` | `15,051` | `2,916` | `484` | `11.693s` | `False` / `[]` | `20,000` / `20,000` |
| **2** | `6` (`2W+4R`) | `20,000` | `14,658` | `11,922` | `3,107` | `393` | `8.100s` | `False` / `[]` | `20,000` / `20,000` |
| **3** | `6` (`2W+4R`) | `20,000` | `60,285` | `51,137` | `5,086` | `1,226` | `38.827s` | `False` / `[]` | `20,000` / `20,000` |
| **Total** | **6 concurrent / iter** | **60,000** | **92,616** | **78,110** | **11,109** | **2,103** | **58.620s** | **0 / 0** | **Exact 100% match** |

---

## 3. Independent Workstream B 12-Attack Reproduction Matrix (`task-105182`)

| Case | Scenario | State Before Attack | State After Attack | Assessment |
| :---: | :--- | :--- | :--- | :--- |
| **BASE** | COINBASE `ep=2, feed_seq=100, seq=1`, `60000/60004` | Clean | `status=CONNECTED, ch_ep=2, ch_last=100, ch_max=100, bid=60000, ask=60004, micro=60002.0` | Valid baseline |
| **1** | Stale epoch `ep=1, feed_seq=None` | `status=CONNECTED, stale_ep=0, bid=60000` | `stale_ep=1, ch_ep=2, ch_last=100, bid=60000, ask=60004, last_seen_ts` unchanged | Rejected atomically |
| **2** | Stale epoch snapshot `ep=1, is_snapshot=True, feed_seq=None` | `stale_ep=1, bid=60000` | `stale_ep=2, ch_ep=2, ch_last=100, bid=60000, ask=60004, last_seen_ts` unchanged | Rejected atomically |
| **3** | Invalid numeric `bid=NaN, ep=99, feed_seq=1` | `inv_num=0, ch_ep=2, ch_last=100` | `inv_num=1, ch_ep=2, ch_last=100, bid=60000, stream_ev=1` | Epoch/seq/quotes preserved |
| **4** | Invalid numeric `bid=-5.0` on `STALE` venue | `status=STALE, inv_num=1, last_seen_ts` fixed | `status=STALE, inv_num=2, last_seen_ts` unchanged, `bid=60000` | Did NOT revive `STALE` |
| **11** | Rejected packets followed by valid `ep=2, feed_seq=101, seq=2` | `status=STALE, bid=60000` | `status=CONNECTED, ch_last=101, ch_max=101, bid=60010, ask=60012` | Clean recovery |
| **8** | Duplicate `ep=2, feed_seq=101, bid=1, ask=2` | `dup=0, bid=60010` | `dup=1, bid=60010, ask=60012` | Rejected atomically |
| **9** | Out-of-order `ep=2, feed_seq=99, bid=1, ask=2` | `ooo=0, bid=60010` | `ooo=1, bid=60010, ask=60012` | Rejected atomically |
| **10** | Previous epoch `ep=1, feed_seq=105, seq=500` on `STALE` venue | `status=STALE, stale_ep=2, bid=60010, stream_ev=2, stream_gaps=0` | `status=STALE, stale_ep=3, bid=60010, last_seen_ts` unchanged; transport `stream_ev=3, stream_gaps=497` | Venue/book preserved; transport stream gap logged |
| **6 & 7** | KRAKEN `XBT/USD` `ep=2, seq=100` -> `XBT-USD` unscoped `feed_seq=1` | `ch_ep=2, ch_max=100, deg_rst=0` | `ep_unavail=1, deg_rst=0, ch_ep=2, ch_last=100, ch_max=100, keys=['default:BTC-USD']` | Unified channel & blocked unscoped `seq=1` |
| **5** | BINANCE unscoped `100 -> 50 -> 51` | `ch_ep=None, ch_last=100, ch_max=100, bid=65000` | `ooo=2, ch_last=51, ch_max=100, bid=65000, ask=65002` | Rewind `50 -> 51` blocked cleanly |
| **12** | Overflow `VenueQuote(bid=1e308, ask=1e308, sizes=1e308)` | — | `mid=1e308, micro=1e308, spread_bps=0.0, all_finite=True` | Zero `inf`/`NaN` overflow |

---

## 4. Independent Workstream C SHM ABI & 61-Source Matrix

### 4.1 Verified SHM v3 Layout & C Struct Offsets
- `VERSION = 3`, `HEADER_SIZE = 128`, `SLOT_SIZE = 128`, `PAYLOAD_STRUCT.size = 120`, `sizeof(NativeShmSlotV3) = 128`:
  - `commit_seq (0, 8)`, `event_type (8, 1)`, `status (9, 1)`, `is_crossed (10, 1)`, `present (11, 1)`, `trunc (12, 1)`, `pad1 (13, 3)`
  - `exchange_ts (16, 8)`, `ingest_ts (24, 8)`, `broadcast_ts (32, 8)`, `engine_us (40, 4)`, `pad2 (44, 4)`
  - `price (48, 8)`, `size (56, 8)`, `bid (64, 8)`, `ask (72, 8)`, `bid_sz (80, 8)`, `ask_sz (88, 8)`
  - `symbol (96, 16)`, `source (112, 8)`, `pad3 (120, 8)`
- Python `len(CANONICAL_SOURCE_TO_WIRE_V3) == 61`, C `len(SHM3_SOURCE_MAP) == 61`, `canon_len` mismatches `[]`, exact dict equality `True`.

### 4.2 Complete 61-Source Round-Trip Matrix (`py` = Pure Python `SHMWriter/Reader`, `cext` = `_fastpath_c`, `ct` = C DLL `fastpath_shm_*` + `ctypes`)

| # | Canonical Source | Expected Wire | Observed Wire | `py` / `cext` / `ct` | Result |
| ---: | :--- | :--- | :--- | :--- | :---: |
| 01 | `DATABENTO` | `@MDRP001` | `@MDRP001` | All exact match | PASS |
| 02 | `COINBASE_PRO` | `@MDRP002` | `@MDRP002` | All exact match | PASS |
| 03 | `NASDAQ_ITCH` | `@MDRP003` | `@MDRP003` | All exact match | PASS |
| 04 | `NASDAQ_ITCH50` | `@MDRP004` | `@MDRP004` | All exact match | PASS |
| 05 | `NYMEX_FUTURES` | `@MDRP005` | `@MDRP005` | All exact match | PASS |
| 06 | `OPRA_CHICAGO` | `@MDRP006` | `@MDRP006` | All exact match | PASS |
| 07 | `FEED_ROTATING` | `@MDRP007` | `@MDRP007` | All exact match | PASS |
| 08 | `PRIMARY_FEED` | `@MDRP008` | `@MDRP008` | All exact match | PASS |
| 09 | `STANDBY_FEED` | `@MDRP009` | `@MDRP009` | All exact match | PASS |
| 10 | `DATABENTO-GLBX` | `@MDRP010` | `@MDRP010` | All exact match | PASS |
| 11 | `EXCHANGE_A` | `@MDRP011` | `@MDRP011` | All exact match | PASS |
| 12 | `EXCHANGE_FEED` | `@MDRP012` | `@MDRP012` | All exact match | PASS |
| 13 | `EXCHANGE_SOAK` | `@MDRP013` | `@MDRP013` | All exact match | PASS |
| 14 | `FEED_ADVERSARIAL` | `@MDRP014` | `@MDRP014` | All exact match | PASS |
| 15 | `FEED_BID_ONLY` | `@MDRP015` | `@MDRP015` | All exact match | PASS |
| 16 | `FEED_BURST` | `@MDRP016` | `@MDRP016` | All exact match | PASS |
| 17 | `FEED_CHAOS` | `@MDRP017` | `@MDRP017` | All exact match | PASS |
| 18 | `FEED_EXCHANGE` | `@MDRP018` | `@MDRP018` | All exact match | PASS |
| 19 | `FEED_HMAC` | `@MDRP019` | `@MDRP019` | All exact match | PASS |
| 20 | `FEED_LEADER` | `@MDRP020` | `@MDRP020` | All exact match | PASS |
| 21 | `FEED_SHARED` | `@MDRP021` | `@MDRP021` | All exact match | PASS |
| 22 | `FEED_TEST` | `@MDRP022` | `@MDRP022` | All exact match | PASS |
| 23 | `AUDIT_FEED` | `@MDRP023` | `@MDRP023` | All exact match | PASS |
| 24 | `BURST_FEED` | `@MDRP024` | `@MDRP024` | All exact match | PASS |
| 25 | `CLEAN_FEED` | `@MDRP025` | `@MDRP025` | All exact match | PASS |
| 26 | `FAULT_FEED` | `@MDRP026` | `@MDRP026` | All exact match | PASS |
| 27 | `LIVE_FEED` | `@MDRP027` | `@MDRP027` | All exact match | PASS |
| 28 | `MALFORMED_FEED` | `@MDRP028` | `@MDRP028` | All exact match | PASS |
| 29 | `METAMORPHIC_FEED` | `@MDRP029` | `@MDRP029` | All exact match | PASS |
| 30 | `SECURE_FEED` | `@MDRP030` | `@MDRP030` | All exact match | PASS |
| 31 | `SLOW_FEED` | `@MDRP031` | `@MDRP031` | All exact match | PASS |
| 32 | `TEST_FEED` | `@MDRP032` | `@MDRP032` | All exact match | PASS |
| 33 | `TEST_EXCHANGE` | `@MDRP033` | `@MDRP033` | All exact match | PASS |
| 34 | `TEST_EXCH` | `@MDRP034` | `@MDRP034` | All exact match | PASS |
| 35 | `TEST_VENUE` | `@MDRP035` | `@MDRP035` | All exact match | PASS |
| 36 | `HOOK_VENUE` | `@MDRP036` | `@MDRP036` | All exact match | PASS |
| 37 | `UNKNOWN_EXCHANGE` | `@MDRP037` | `@MDRP037` | All exact match | PASS |
| 38 | `SIMULATOR` | `@MDRP038` | `@MDRP038` | All exact match | PASS |
| 39 | `REPLAY_SIM` | `@MDRP039` | `@MDRP039` | All exact match | PASS |
| 40 | `LOCAL_DAEMON` | `@MDRP040` | `@MDRP040` | All exact match | PASS |
| 41 | `GATEWAY_RECV` | `@MDRP041` | `@MDRP041` | All exact match | PASS |
| 42 | `POLYGON-AGG` | `@MDRP042` | `@MDRP042` | All exact match | PASS |
| 43 | `POLYGON-FINRA_TRF` | `@MDRP043` | `@MDRP043` | All exact match | PASS |
| 44 | `POLYGON-NASDAQ` | `@MDRP044` | `@MDRP044` | All exact match | PASS |
| 45 | `POLYGON_EQUITIES` | `@MDRP045` | `@MDRP045` | All exact match | PASS |
| 46 | `POLYGON_EXCHANGE_MAP` | `@MDRP046` | `@MDRP046` | All exact match | PASS |
| 47 | `CLOCK_REPRO` | `@MDRP047` | `@MDRP047` | All exact match | PASS |
| 48 | `CRASH_REPRO` | `@MDRP048` | `@MDRP048` | All exact match | PASS |
| 49 | `CRASH_TEST` | `@MDRP049` | `@MDRP049` | All exact match | PASS |
| 50 | `POISON_REPRO` | `@MDRP050` | `@MDRP050` | All exact match | PASS |
| 51 | `NON_DICT_REPRO` | `@MDRP051` | `@MDRP051` | All exact match | PASS |
| 52 | `SHM_FEED_1` | `@MDRP052` | `@MDRP052` | All exact match | PASS |
| 53 | `PUBLISHER_MAP` | `@MDRP053` | `@MDRP053` | All exact match | PASS |
| 54 | `HOST_SYS_CLOCK` | `@MDRP054` | `@MDRP054` | All exact match | PASS |
| 55 | `MDRAP_PROVENANCE_RETRY` | `@MDRP055` | `@MDRP055` | All exact match | PASS |
| 56 | `SECURITY_REJECT` | `@MDRP056` | `@MDRP056` | All exact match | PASS |
| 57 | `ALLOWED_VENUES` | `@MDRP057` | `@MDRP057` | All exact match | PASS |
| 58 | `EQUITIES (SIM)` | `@MDRP058` | `@MDRP058` | All exact match | PASS |
| 59 | `CRYPTO (SIM)` | `@MDRP059` | `@MDRP059` | All exact match | PASS |
| 60 | `DIFF_TEST` | `@MDRP060` | `@MDRP060` | All exact match | PASS |
| 61 | `POST_TEST` | `@MDRP061` | `@MDRP061` | All exact match | PASS |

- Symbol boundary & collision probes (`task-105194`): `"BTC€"` (`6B`) and `"€€€€€A"` (`16B`) round-tripped verbatim with `"EQUITIES (SIM)"` / `"CRYPTO (SIM)"`; `"AAAAABBBBBCCCCCD1"`, `"AAAAABBBBBCCCCCD2"`, and `"AAAAAAAAAAAAAA€"` (`17B`) rejected cleanly with `ValueError`.

---

## 5. Independent Workstream D 10-Scenario Exporter Probe (`task-105189`)

| Scenario | Trigger | `drained` / `timed_out` | `submitted` | `accepted` | `written` | `flushed` | `fsynced` | `failed` | `write_errors` | `abandoned` |
| :---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **1, 2, 3** | Slow `fsync` + `>5s` work (`10.96s` default `stop()`) | `True` / `False` | `51` | `51` | `51` | `51` | `51` | `0` | `0` | `0` |
| **4 (at timeout)** | Blocked stream + `stop(timeout_s=0.05)` | `False` / `True` (`worker_alive=True`) | `10` | `10` | `0` | `0` | `0` | `0` | `0` | `9` (`rem_q=9`) |
| **4 (+0.6s unblocked)** | Daemon worker left running in live process | `worker_alive=False` | `10` | `10` | `10` | `10` | `0` | `0` | `0` | `9` *(stale snap attr)* |
| **5** | Write `OSError` on calls 2 & 4 (`5` records) | `True` / `False` | `5` | `5` | `3` | `3` | `3` | `2` | `2` | `0` |
| **6** | Flush `OSError` on events stream (`5` records) | `True` / `False` | `5` | `5` | `5` | `0` | `0` | `0` | `3` | `0` |
| **7** | `os.fsync` `OSError` (`fsync_on_flush=True`) | `True` / `False` | `5` | `5` | `5` | `5` | `0` | `0` | `6` | `0` |
| **8** | `fp.close` `OSError` (`5` records) | `True` / `False` | `5` | `5` | `5` | `5` | `5` | `0` | `1` | `0` |
| **9** | `queue_size in (0, -1, -50, False, 1.5)` | — | — | — | — | — | — | — | — | `ValueError` raised on all `5` |
| **10** | Worker `RuntimeError` during `write()` (`5` records) | `True` / `False` | `5` | `5` | `4` | `4` | `4` | `1` | `1` | `0` |
