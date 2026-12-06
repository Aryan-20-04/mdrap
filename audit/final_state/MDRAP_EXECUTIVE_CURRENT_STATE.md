# MDRAP — Executive Current-State Technical Report

**Consolidation Date:** 2026-11-26  
**Repository Branch:** `main`  
**HEAD Commit:** `04dba772e76a15ce81f4b147de34706c2a1348a1` (`2026-11-24T02:28:31+05:30` — *fix(ci): remediate benchmark reproducibility, supervisor health escalation, and Gate 8 dependency audit*)  
**Protected Clean Release Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (`2026-11-20T23:43:29+05:30`, untouched)  
**Host Verification Baseline:** Windows 11 (`10.0.26200-SP0`, `AMD64`, Python `3.13.1`, GCC `14.2.0` MSYS2, Java `20.0.2`) and Ubuntu `22.04.5 LTS` WSL2 (`x86_64`, Python `3.10.12`, GCC `11.4.0`, OpenJDK `17.0.21.1`)  

---

## 1. Authoritative Executive Verdict

**MDRAP is a tested read-only market-data infrastructure prototype with substantial Windows 11 and Ubuntu 22.04 WSL2 verification. It is not certified for production deployment, real-exchange operation, or HFT use. macOS and bare-metal Ubuntu remain unverified.**

All work in this phase establishes a consolidated technical baseline, records verified Windows 11 and Ubuntu WSL2 test evidence, separates application dependencies from scanner tooling exposure, executes a strict 5-file obsolete documentation cleanup, and institutes a **Maintenance Freeze** (`NO` commits, pushes, tags, merges, live feeds, or deployments).

---

## 2. Repository State Snapshot

- **Clean Release Snapshot (`maintenance/architecture-pruning-v608-clean` @ `38ec051e`):** Untouched release anchor representing v6.0.8 prior to local remediation work; does **not** contain Observer Phase 2–4 or Phase 6–6D edits.
- **Working Tree (`main` @ `04dba772`):** Contains `38` modified tracked files across Observer sidecar, core SHM/fastpath, CI/packaging/Gate 8, and test harnesses (`+4,738 / -806` lines pre-cleanup); `5` verified obsolete tracked documentation files (` D ` unstaged) removed in Section 11 cleanup; and preserved untracked evidence/manifests under `audit/`, `benchmarks/stage_c/`, and [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt).

---

## 3. Domain Verdicts Summary (11 Domains)

| # | Evaluation Domain | Authoritative Verdict | Primary Basis |
| :---: | :--- | :--- | :--- |
| **1** | **Architecture & Read-Only Boundary** | **VERIFIED (READ-ONLY PROTOTYPE)** | Strict validation/normalization/quarantine/audit boundary; static scans confirm 0 order routing, 0 broker execution, 0 trading strategy execution, 0 Observer publisher writes. |
| **2** | **Observer Correctness** | **VERIFIED (WINDOWS 11 & UBUNTU WSL2)** | `103/103` Observer tests passing in both Native and Genuine Fallback modes on both platforms; Phase 3–4 state/epoch/SHM/exporter defects closed within documented `O(C)` and timeout boundaries. |
| **3** | **Windows Verification** | **VERIFIED CLOSED (`AMD64`, Py `3.13.1`)** | Post-edit full core `1,549 passed` (Native) and `1,507 passed` (Fallback); Observer `103/103` (both modes); OPS-02 `20/20`; Gate 8 `8/8`. |
| **4** | **Ubuntu WSL2 Verification** | **VERIFIED CLOSED (`WSL2`, `x86_64`, Py `3.10.12`)** | Post-edit full core `1,548 passed` (Native) and `1,506 passed` (Fallback); Observer `103/103` (both modes); OPS-02 `20/20`; F-01 `10/10`; Gate 8 `8/8`. **Ubuntu verification is WSL2 verification, not bare-metal Ubuntu verification.** |
| **5** | **Pure-Python Fallback** | **VERIFIED CLOSED (WIN 11 & WSL2)** | `MDRAP_DISABLE_FASTPATH=1` disables both `_NATIVE_LIB` and `_C_EXT` (`has_native_shm() is False`, `is_available() is False`); `1,507` (Win) and `1,506` (Ubuntu WSL2) full fallback passes with `@pytest.mark.native` selecting `46` native/slow/network exclusions cleanly. |
| **6** | **Native C Backend** | **VERIFIED (WIN 11 & WSL2)** | Fresh GCC builds (`_fastpath_native.dll/.so`, `_fastpath_c.pyd/.so`, `mdrap-core`); 61-source SHM v3 parity verified across Python, `_fastpath_c`, and C DLL/SO. |
| **7** | **Packaging** | **VERIFIED (BUILD & ARTIFACT ISOLATION)** | `mdrap-core` has `0` mandatory external runtime dependencies; `test_wheel_binary_exclusion` passes with PEP 517 isolation (`0` compiled binaries in `py3-none-any` wheel; `0` scanner dependencies in runtime/wheel/sdist). |
| **8** | **Dependency Security** | **PARTIALLY VERIFIED / ACCEPTED TOOLCHAIN RISK** | `requirements.txt` clean (`0` CVEs across `34` deps Win / `36` deps Ubuntu); Python `3.10` `[audit]` / `requirements-audit.txt` carries `pip-audit==2.10.1 -> CacheControl==0.15.0 -> filelock==4.1.0` (`17` scanner-only CVEs tracked without suppression). **Overall Python 3.10 CI env is not vulnerability-free.** |
| **9** | **Performance Characterization** | **PARTIAL / SYNTHETIC & LOCAL ONLY** | Synthetic/loopback telemetry preserved cleanly (`honest_benchmarks.json`, Observer Phase 4 soaks); historical contradictory 30m/2h soak claims explicitly flagged `NOT RUN`; **no real-exchange performance or zero-loss certification**. |
| **10** | **Documentation Cleanup** | **VERIFIED COMPLETED** | `189` non-audit tracked doc files inventoried; `5` strictly verified obsolete files removed; `184` retained; `tools/check_docs.py` (`327` links, `5` doc-tests) & `13` doc/claims pytest checks pass. |
| **11** | **Deployment Readiness** | **NOT READY / UNAUTHORIZED** | `NOT TESTED` on macOS, bare-metal Ubuntu, or Ubuntu Python `3.11+`; uncertified for live exchange feeds, HFT, or production trading. |

---

## 4. Consolidation Report Index (`audit/final_state/`)

1. [MDRAP_EXECUTIVE_CURRENT_STATE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_EXECUTIVE_CURRENT_STATE.md) *(this executive entry report)*
2. [MDRAP_CURRENT_ARCHITECTURE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_CURRENT_ARCHITECTURE.md) — Current codebase modules, transports, SHM v3 ABI, Observer sidecar, CLI/dashboard, packaging, and read-only/non-trading boundary.
3. [MDRAP_VERIFICATION_MATRIX.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_VERIFICATION_MATRIX.md) — Reconciled Windows 11 and Ubuntu 22.04 WSL2 test evidence, commands, backends, warnings, and untested gaps.
4. [MDRAP_PERFORMANCE_CHARACTERIZATION.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_PERFORMANCE_CHARACTERIZATION.md) — Synthetic benchmark taxonomy, methodology limits, loopback soaks, and historical claim reconciliation.
5. [MDRAP_SECURITY_AND_DEPENDENCY_STATE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_SECURITY_AND_DEPENDENCY_STATE.md) — Manifest separation, `filelock==4.1.0` `17`-CVE provenance, Gate 8 fail-closed audit, and CI scanner boundary.
6. [MDRAP_LIMITATIONS_AND_RISK_REGISTER.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_LIMITATIONS_AND_RISK_REGISTER.md) — Explicit cross-cutting risk register covering platform, runtime, memory, durability, concurrency, security, and deployment.
7. [MDRAP_MAINTENANCE_FREEZE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_MAINTENANCE_FREEZE.md) — Authorized vs unauthorized actions and governance rules during maintenance freeze.
8. [MDRAP_FINAL_TECHNICAL_ASSESSMENT.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_FINAL_TECHNICAL_ASSESSMENT.md) — Consolidated Observer Phases 3–6D engineering closure, domain-by-domain verdicts, and final executive statement.
9. [MDRAP_EVIDENCE_INDEX.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_EVIDENCE_INDEX.md) — Traceability catalog classifying every claim across retained evidence reports, JUnit XMLs, logs, and untested boundaries.
10. [MDRAP_DOCUMENTATION_CLEANUP.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_DOCUMENTATION_CLEANUP.md) — Complete `189`-file inventory, exact `5`-file deletion record, reference verification, intentionally retained docs, and post-cleanup validation.
