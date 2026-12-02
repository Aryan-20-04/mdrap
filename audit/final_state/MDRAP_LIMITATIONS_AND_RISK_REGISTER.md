# MDRAP — Remaining Limitations & Risk Register

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`

---

## 1. Consolidated Risk & Limitations Register

| # | Area | Current Limitation | Evidence & Impact Boundary |
| :---: | :--- | :--- | :--- |
| **1** | **Platform** | **macOS not tested** | Zero Phase 3–6D tests compiled or executed on Darwin (`arm64`/`x86_64`); Darwin `31`-char `shm_open` limit, `.dylib` compilation, and BSD signals remain unverified locally. |
| **2** | **Platform** | **Bare-metal Ubuntu not tested** | All Linux runs executed inside Windows WSL2 (`6.18.58.1-microsoft-standard-WSL2`); bare-metal kernel scheduling, physical NICs, and host `tmpfs`/`/dev/shm` sizing are unverified. |
| **3** | **Python** | **Ubuntu Python 3.11+ not tested** | Local WSL2 host contained only `Python 3.10.12`; Linux execution on Python `3.11`–`3.13` and `deploy_pilot.py` `>=3.11` pass path on Linux are unverified locally. |
| **4** | **Runtime** | **No production readiness claim** | MDRAP is a read-only market-data prototype; prior v5 `"PRODUCTION READY"` banners were obsolete and removed/flagged; multi-hour production certification has not occurred. |
| **5** | **Market data** | **No real-exchange feed certification** | Observer Phases 2–6D and Phase 6 benchmark runs used synthetic/local loopback streams; real WAN packet loss, exchange protocol churn, and live L2 book drops are uncertified. |
| **6** | **Reliability** | **No universal zero-loss guarantee** | Both SHM v3 fixed ring slots (`65,536` / `4,096`) overwrite slow readers (`overrun_laps`) and `ObserverExporter` bounded `queue.Queue` drops excess records (`dropped_records`). Losses are explicitly counted, never zero under unbounded bursts. |
| **7** | **Latency** | **Synthetic and local benchmark evidence only** | Measured micro/loopback timings exclude WAN jitter, physical switch serialization, and OS hypervisor tail spikes (`F-01` reached `36.19%`–`40.15%` p50 drift on shared WSL2 suites). |
| **8** | **Memory** | **Dynamic channel state is `O(C)`** | `VenueHealth.channels` (`observer/state.py:302,389`) grows unbounded linearly with distinct `(gateway_id, asset)` pairs observed (`5,000` distinct pairs = `5,000` objects, `+0.59 MiB` measured). |
| **9** | **Exporter** | **`fsync` and crash-durability boundaries & post-timeout daemon drain** | Abrupt `SIGKILL`/power loss loses queued or cached records between `fsync`s. On `ObserverExporter.stop(timeout_s=...)` expiration, the `daemon=True` worker stays alive: if process stays up it drains post-timeout queued items; if process exits immediately queued items are lost (`abandoned_on_timeout` retains timeout snapshot). |
| **10** | **Concurrency** | **`RLock` fairness is not guaranteed** | Under artificial tight zero-sleep reader spins on Ubuntu Python `3.10.12` (`task-105281`), `ObserverState._lock` starved writer threads (`197k–255k` reader acquisitions over `60s`), whereas paced `2,000 Hz` and `2–10 Hz` readers completed cleanly (`0` deadlocks/errors). |
| **11** | **Security** | **Scanner-only dependency findings (`filelock==4.1.0`)** | Python `3.10` `[audit]` / `requirements-audit.txt` pulls `pip-audit==2.10.1 -> CacheControl==0.15.0 -> filelock==4.1.0` (`17` CVEs; fixed `4.2.1+` requires Python `>=3.11`). Zero exposure in shipped runtime/wheel/sdist, but Python `3.10` CI virtualenvs running `.[dev,audit]` are not CVE-free. |
| **12** | **Deployment** | **Explicitly unauthorized and unverified** | Deployment scripts (`deploy_pilot.py`), broker interfaces, live feed trading, and exchange routing remain strictly forbidden and uncertified. |
| **13** | **Telemetry** | **Stale NBBO quote retention & unsupported per-venue drops/reconnects** | `ObserverState.get_consolidated_nbbo()` still blends quotes from `STALE` venues until overwritten/cleared; `VenueHealth.drops` & `reconnects` remain `None` (`*_supported=False`); `VenueHealth.latencies_us` deque is unpopulated by `process_event()`. |
| **14** | **SHM Direct Callers** | **Unregistered `>8B` source callers & legacy binary debris on disk** | `cli/operations.py:1821` and `replay.py:460` remain unguarded if handed arbitrary unregistered `>8`-byte source names (`SHMWriter` raises explicit `ValueError`). `src/mdrap/` retains `.old` Windows backups and `src/` has older Oct-2026 `.dll`/`.pyd` copies (shadowed by `src/mdrap/`). |
| **15** | **Soak Coverage** | **Historical 30-min & 2-hr soaks `NOT RUN`** | Retained `END_TO_END_RESULTS.md` §4 confirms only a `301.096s` local TCP soak ran (`30m`/`2h` `NOT RUN`), contradicting `BENCHMARK_REPORT.md` §1 scorecard. |
