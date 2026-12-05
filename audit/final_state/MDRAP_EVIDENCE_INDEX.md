# MDRAP — Master Audit Evidence Index & Provenance Classification

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (`maintenance/architecture-pruning-v608-clean` @ `38ec051e` untouched)  

Every verification claim in `audit/final_state/` maps to one of four epistemic categories below. Zero historical audit reports or evidence files were overwritten or deleted.

---

## Category A — Independently Inspected in the Current Repository

*(Directly executed, read, verified, or measured against current code & logs during Phases 5–6D and Final Consolidation.)*

| Evidence Target | Artifact Path | What It Establishes |
| :--- | :--- | :--- |
| **Git State, Diffs & Protected Release Branch** | `main @ 04dba772`, `maintenance/architecture-pruning-v608-clean @ 38ec051e` | Confirmed untouched release snapshot, exact `38` modified tracked files, `5` unstaged obsolete doc deletions, and host compilers (`GCC 14.2.0`, `GCC 11.4.0`, `Py 3.13.1`, `Py 3.10.12`). |
| **Core Runtime, Packaging & Fallback Isolation** | [pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pyproject.toml), [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt), [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt), [src/mdrap/fastpath.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/fastpath.py) | `mdrap-core` has `0` runtime dependencies; `_is_fastpath_disabled()` clears both `_NATIVE_LIB` & `_C_EXT`; `.whl`/`.tar.gz` exclude compiled binaries and scanner tools. |
| **Read-Only / Non-Trading Static Scan** | [src/mdrap/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap), [external_sidecar/mdrap_observer/observer/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/observer) | Zero order-routing/submission/broker-execution APIs; `broker` hits limited to attribution/abstract commentary; `use_live` unused in Observer workflows. |
| **Phase 6D Windows & Ubuntu Final Verification** | [PHASE6D_FINAL_VERDICT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/PHASE6D_FINAL_VERDICT.md), [PHASE6D_FULL_FALLBACK_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/PHASE6D_FULL_FALLBACK_TEST_EVIDENCE.md) | Windows 11 full Native (`1,549`) & Fallback (`1,507`); Ubuntu WSL2 full Native (`1,548`) & Fallback (`1,506`); Observer `103/103` (both OSes, both modes); OPS-02 `20/20` x4; F-01 `10/10` x2 Ubuntu. |
| **Phase 6D JUnit XML & Console Evidence** | [ubu_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.xml), [ubu_final_native.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_native.xml), [win_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/win_final_fallback.xml), [win_final_native.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/win_final_native.xml), [ubu_final_fallback.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.log) | Exact JUnit counts (`1,561` fallback / `1,581` native), pass statuses, durations, and warning captures across final runs. |
| **Phase 6C Timing Investigation & `cProfile`** | [PHASE6C_TIMING_FAILURE_ANALYSIS.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/PHASE6C_TIMING_FAILURE_ANALYSIS.md), [PHASE6C_NATIVE_FALLBACK_COMPARISON.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/PHASE6C_NATIVE_FALLBACK_COMPARISON.md), [ubuntu_full_fallback_p6c.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/evidence/ubuntu_full_fallback_p6c.log) | Proof that `PrometheusExporter.render()` is non-blocking; `MagicMock` lazy attrs (`34,355` calls vs `971`) + contention caused 50ms breaches in both native & fallback; PyPI `RemoteDisconnected` handled fail-closed. |
| **Phase 6–6B Provenance & Gate 8 Audits** | [PHASE6_DEPENDENCY_PROVENANCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/PHASE6_DEPENDENCY_PROVENANCE.md), [PHASE6B_SCANNER_TOOLCHAIN_SECURITY.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/closeout/PHASE6B_SCANNER_TOOLCHAIN_SECURITY.md), [DEPENDENCY_AUDIT.json](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json) | Complete `filelock==4.1.0` `17`-CVE chain (`pip-audit -> CacheControl`), wheel/sdist isolation proof, and Gate 8 `requirements.txt` clean results. |
| **Post-Cleanup Doc & Claims Guardrails** | [tools/check_docs.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tools/check_docs.py), [tests/test_docs_verification.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_docs_verification.py), [tests/test_claims_verification.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_claims_verification.py) | Verified `327` relative links, `5` doc-tests, version badge (`6.0.8`), benchmark sync, and `13/13` pytest doc/claims checks pass cleanly after deleting 5 obsolete docs. |

---

## Category B — Previously Reported and Supported by Retained Evidence

*(Executed in prior audited Phases 1–5B on Windows 11 or Ubuntu WSL2, with full reports and/or raw JSON/Markdown artifacts retained on disk.)*

| Evidence Domain | Retained Reports & Artifacts | Scope / Caveats |
| :--- | :--- | :--- |
| **Observer Phase 3 Independent Audit** | [OBSERVER_PHASE3_FINAL_VERDICT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_FINAL_VERDICT.md), [OBSERVER_PHASE3_DEFECT_CLOSURE_MATRIX.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PHASE3_DEFECT_CLOSURE_MATRIX.md), Agent 1–4 reports under `audit/observer/` | Windows 11 audit identifying thread-safety, epoch bypass, `SHMWriter` truncation/caller, and `_fastpath_c` bugs closed in Phase 4. |
| **Observer Phase 4 Closure** | [OBSERVER_PHASE4_FINAL_VERDICT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase4/OBSERVER_PHASE4_FINAL_VERDICT.md), [OBSERVER_PHASE4_REMEDIATION_SUMMARY.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase4/OBSERVER_PHASE4_REMEDIATION_SUMMARY.md), [OBSERVER_PHASE4_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase4/OBSERVER_PHASE4_TEST_EVIDENCE.md), [OBSERVER_PHASE4_REMAINING_LIMITATIONS.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase4/OBSERVER_PHASE4_REMAINING_LIMITATIONS.md) | Verified 61-source C/Python parity, 12 sequence/epoch probes, 10 exporter timeout/error drills, 6-thread concurrency on Windows 11. |
| **Observer Phase 5 & 5B Linux Triage** | [OBSERVER_PHASE5_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase5/OBSERVER_PHASE5_TEST_EVIDENCE.md), [OBSERVER_PHASE5_FINAL_VERDICT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/phase5/OBSERVER_PHASE5_FINAL_VERDICT.md), `OBSERVER_PHASE5_*.md` | Verified Ubuntu WSL2 POSIX `/dev/shm` `0o600` mode, `chmod 0o400` exporter failure, `11.54s` slow `fsync`, and tight-spin `RLock` starvation contrast vs 2,000 Hz paced readers. |
| **Observer Sequence Domain & Corrected Performance Soaks** | [ACCEPTANCE_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/ACCEPTANCE_REPORT.md), [OBSERVER_PERFORMANCE_AND_MEMORY_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/observer/OBSERVER_PERFORMANCE_AND_MEMORY_REPORT.md) | Explained 114,777 phantom gaps (`StreamHealth` vs `VenueHealth` vs `SymbolHealth`); recorded corrected monotonic/reservoir TCP (`5.5s`/`20.5s`/`45.5s`) and SHM (`10k`) soaks + `O(C)` channel proof on Windows 11. |
| **Core Benchmarks & Honest JSON** | [honest_benchmarks.json](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/benchmarks/results/honest_benchmarks.json), [CORE_RESULTS.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark/CORE_RESULTS.md), [END_TO_END_RESULTS.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark/END_TO_END_RESULTS.md), `audit/benchmark/raw/*.json` | Windows 11 (`51f99e8e` / `3c91964e`) synthetic core boundaries, WAL fsync policies, and 301s local TCP run (`293,120` events). |
| **macOS F-01 CI Remediation History** | [MACOS_BENCHMARK_REPRODUCIBILITY_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark/final_assessment/MACOS_BENCHMARK_REPRODUCIBILITY_REPORT.md) | Pre-Phase-4 (`04dba772`) CI investigation explaining why `gc.disable()` caused `mmap` page-fault drift (`49.98%` / `78.62%`). |
| **Historical v5.3.0 Deliverables** | [audit/v5.3.0-remediation/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/v5.3.0-remediation) (`FINAL_VERIFICATION_REPORT.md`, `TEST_RESULTS.json`, `ARTIFACT_MANIFEST.json`, XMLs) | Preserved v5.3.0 baseline audit archive (superseded by v6.0.8 architecture and Phase 3–6D work). |

---

## Category C — Previously Reported Without Full Retained Post-Edit Execution Output

| Item | Report Reference | Evidence Status |
| :--- | :--- | :--- |
| **Windows 11 Phase 6 Preflight / Java SDK / Isolated Wheel batch** | [PHASE6_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/PHASE6_TEST_EVIDENCE.md) | Executed on Windows in Phase 6 (`task-105441`, `10/10` passed in combined `111.76s` run with Gate 8); later verified via full core native/fallback suites (`win_final_*.xml`), though standalone combined sub-timing was `NOT RECORDED`. |
| **Windows 11 Standalone `10/10` `F-01` Sweep** | Prompt Reference Section 5 | Phase 6D full Windows suites (`win_final_native.xml`, `win_final_fallback.xml`) ran and passed `test_f01_benchmark_reproducibility`; a standalone `10/10` Windows repetition script was not executed in Phase 6D (`10/10` ran on Ubuntu WSL2). |
| **Historical `BENCHMARK_REPORT.md` 30-minute & 2-hour Soak Summary Claims** | [BENCHMARK_REPORT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark/BENCHMARK_REPORT.md) §1 vs [END_TO_END_RESULTS.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/benchmark/END_TO_END_RESULTS.md) §4 | Unsubstantiated by retained artifacts; `END_TO_END_RESULTS.md` §4 and `BENCHMARK_REPORT.md` §5 both explicitly record `NOT RUN`. Treated as **NOT RUN / NOT VERIFIED**. |

---

## Category D — Not Tested

- **macOS (`Darwin`, Apple Silicon / x86_64):** `NOT TESTED` across Phases 4–6D.
- **Bare-Metal Ubuntu Linux (non-WSL2):** `NOT TESTED`.
- **Ubuntu Linux Python `3.11+` (`3.11`, `3.12`, `3.13`):** `NOT TESTED` locally (`3.10.12` only).
- **Live Exchange Feeds (`use_live=True` production streaming), Order Routing, Broker Execution, & Deployment:** `NOT TESTED` and strictly unauthorized.
