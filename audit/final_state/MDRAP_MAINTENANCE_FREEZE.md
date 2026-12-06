# MDRAP — Maintenance Freeze Policy & Authorization Boundaries

**Effective Date:** 2026-11-26  
**Target Branch Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (+ consolidated Phase 2–6D working tree)  
**Protected Snapshot:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58`  

---

## 1. Purpose of Maintenance Freeze

Following completion of Observer Phases 3–6D and Windows 11 / Ubuntu 22.04 WSL2 stabilization, MDRAP enters a **controlled maintenance freeze**. The objective is to preserve verified prototype behavior, safeguard evidence integrity across the `audit/` trail, and prevent unverified architectural drift prior to any future release, CI push, or cross-platform testing on bare-metal Linux or macOS.

This freeze is **an operational governance control, not a permanent prohibition** against future engineering work. Any code modification outside read-only verification requires explicit authorization naming scope, verification criteria, and target platforms.

---

## 2. Activities Permitted Without Broad New Authorization

1. **Read-only code & configuration review:** Inspecting source trees, build scripts, manifests, and tests without modifying repository state.
2. **Executing existing verification suites:** Running pytest suites (core native, core genuine fallback with `MDRAP_DISABLE_FASTPATH=1 -m "not slow and not network and not native"`, Observer suites, Gate 8 dependency scans, docs/claims checks) inside isolated temporary sandboxes or without committing/altering code.
3. **Reviewing and indexing audit evidence:** Examining reports, raw JSON artifacts, and JUnit XMLs under `audit/`.
4. **Reproducing a confirmed regression:** Running targeted read-only diagnostic scripts or isolated test reproductions and documenting raw findings.
5. **Updating evidence-backed audit reports:** Recording newly executed test results (e.g., future macOS or bare-metal Linux execution) in `audit/` reports with exact commands and exit codes.
6. **Strict-criteria documentation cleanup:** Removing documentation strictly verified to satisfy all Section 11.4 deletion rules (`tracked`, `unmodified`, `0` active consumers, `0` unique evidence, non-legal/non-essential) with written cleanup audit records.

---

## 3. Activities Explicitly NOT Authorized Under This Freeze

1. **New runtime features or modules:** No additions to `src/mdrap/`, `external_sidecar/`, `contrib/`, `compat/`, or public SDKs.
2. **Architecture redesigns:** No rewrites of ingestion, reconciliation, SHM v3 ABI, WAL/SQLite projection, or Observer threading.
3. **Performance optimization campaigns:** No speculative micro-optimizations, C kernel rewrites, or threshold changes (`<= 35%` drift, `< 0.05s` where active).
4. **Unrelated dependency upgrades:** No package version bumps unless specifically scoped to remediate a confirmed vulnerability finding (e.g., future dedicated Python `>=3.11` scanner venv separation).
5. **New market-data connectors:** No additional exchange WebSocket, FIX, ITCH, or binary feed handlers.
6. **Live-feed testing:** No connection to live exchange market feeds (`use_live=True`) or production API credentials.
7. **Deployment:** No packaging publication to PyPI, container rollout, service installation, or downstream consumer deployment.
8. **Git history or branch mutations:** No `git commit`, `git push`, `git tag`, `git merge`, `git rebase`, `git reset`, branch switching, or touching `maintenance/architecture-pruning-v608-clean`.

---

## 4. Re-Entry Protocol for Future Work

Any future engineering change requires:
- Explicit coordinator/user authorization specifying the narrow component and file paths in scope.
- Regression verification covering **both Native C and Genuine Pure-Python Fallback (`MDRAP_DISABLE_FASTPATH=1`)** on Windows 11 and Ubuntu Linux (`macOS` / bare-metal Linux explicitly marked `NOT TESTED` until executed there).
- Preservation of `audit/` historical evidence and read-only governance boundaries.
