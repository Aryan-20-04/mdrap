# MDRAP — Cross-Platform Verification Matrix

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Important Platform Scope Rule:** **Ubuntu verification is WSL2 verification, not bare-metal Ubuntu verification.** `macOS`, `bare-metal Ubuntu`, and `Ubuntu Python 3.11+` remain **`NOT TESTED`**.

---

## 1. Windows 11 (`AMD64`, `Python 3.13.1`, GCC `14.2.0` MSYS2)

All Phase 6D suites executed after the final edit to `tests/test_phase19_operability.py`; selected Phase 6 targeted suites executed prior to that edit (which only touched `test_phase19_operability.py`).

| Suite | Exact Command / Marker Selection | Backend Identity Asserted | Exit Code | Counts (`P / F / S / D`) | Warnings & Duration | Retained Evidence |
| --- | --- | --- | :---: | --- | --- | --- |
| **Full core native** | `pytest tests/ -q --timeout=120 --tb=short --junitxml=...` | `_NATIVE_LIB` + `_C_EXT` active (`True, True`) | `0` | `1,549 / 0 / 32 / 29` | `3` warnings; `458.04s` (`xml: 455.662s`) | [win_final_native.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/win_final_native.xml) |
| **Full core genuine fallback** | `$env:MDRAP_DISABLE_FASTPATH='1'; pytest tests/ -q --timeout=120 --tb=short -m "not slow and not network and not native" --junitxml=...` | `_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() is False`, `is_available() is False` | `0` | `1,507 / 0 / 54 / 46` | `3` warnings; `434.11s` (`xml: 432.565s`) | [win_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/win_final_fallback.xml) |
| **Observer native** | `pytest external_sidecar/mdrap_observer/tests -q --tb=short` | Native (`_NATIVE_LIB`, `_C_EXT` active) | `0` | `103 / 0 / 0 / 0` | `1` warning; `40.21s` | Phase 6D run log (`task-105636`) |
| **Observer genuine fallback** | `$env:MDRAP_DISABLE_FASTPATH='1'; pytest external_sidecar/mdrap_observer/tests -q --tb=short` | Pure-Python (`_NATIVE_LIB is None`, `_C_EXT is None`) | `0` | `103 / 0 / 0 / 0` | `1` warning; `41.41s` | Phase 6D run log (`task-105636`) |
| **Prometheus deterministic test (fallback & native)** | `pytest tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking -q --tb=short` (`20x` each) | Fallback (`True, True` None) & Native (`True, True` loaded) | `0` | `20/20` fallback; `20/20` native (`3 passed` full file both modes) | `1` warning; `0.190s–0.439s` per run; full file `1.56s` / `1.78s` | `win_ops02_fb_r*.xml`, `win_ops02_nat_r*.xml` in [phase6d/evidence/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence) |
| **Benchmark reproducibility (`F-01`)** | In full fallback & native runs (Phase 6D) + `20x` pre-edit OPS-02 baseline | Fallback (`False` fastpath) & Native | `0` | Passed inside full suites (`0.670s` fb, `0.573s` nat); `10/10` standalone Win series: `NOT RECORDED` in Phase 6D *(Ubuntu executed `10/10` both; Phase 6B reported `10/10` for Win `1,507` full pass + Phase 6C `20/20` OPS-02)* | See Phase 6D XMLs | [PHASE6D_BENCHMARK_REPRODUCIBILITY.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/PHASE6D_BENCHMARK_REPRODUCIBILITY.md) |
| **Gate 8 dependency audit tests** | `pytest tests/test_gate8_dependency_audit.py -v --tb=short` | N/A (Manifest/CLI scan) | `0` | `8 / 0 / 0 / 0` | `1` warning; `125.01s` (`pip-audit 2.10.1`, `34` reqs `0` vulns) | [PHASE6D_GATE8_NETWORK_VERIFICATION.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/PHASE6D_GATE8_NETWORK_VERIFICATION.md) |
| **Preflight / Java SDK / Wheel (Phase 6)** | `pytest tests/test_phase5_pilot.py tests/test_phase3_sdk_conformance.py tests/test_wheel_binary_exclusion.py -v --tb=short` | Native (`True, True`) | `0` *(Phase 6 target run before OPS-02 test edit)* | `10 / 0 / 0 / 0` (`111.76s` combined batch w/ Gate 8; also passed in post-edit full suites) | `1` warning; individual duration inside combined run `NOT RECORDED` | [PHASE6_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/PHASE6_TEST_EVIDENCE.md) |
| **Docs & Claims Guardrails (Post-Cleanup)** | `python tools/check_docs.py` & `pytest tests/test_docs_verification.py tests/test_claims_verification.py -v --tb=short` | N/A | `0` | `327` links, `5` doc-tests; `13 / 0 / 0 / 0` | `1` warning; `2.59s` | Task `105744` cleanup verification |

*Windows Observed Pytest Warnings (`3` max):* `anyio` `CallSpec2` `PytestRemovedIn10Warning`, `websockets.legacy` `DeprecationWarning`, and `uvicorn` `WebSocketServerProtocol` `DeprecationWarning` (plus `pytest.ini` overrides `pyproject.toml` notice).

---

## 2. Ubuntu `22.04.5 LTS` — WSL2 (`x86_64`, `Python 3.10.12`, GCC `11.4.0`, OpenJDK `17.0.21.1`)

Executed inside staged ext4 Linux sandbox (`/var/tmp/mdrap_p6d_linux` with `.git` and freshly compiled `.so` binaries), cleaned afterwards with logs/XMLs preserved under [audit/phase6/phase6d/evidence/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence).

| Suite | Exact Command / Marker Selection | Backend Identity Asserted | Exit Code | Counts (`P / F / S / D`) | Warnings & Duration | Retained Evidence |
| --- | --- | --- | :---: | --- | --- | --- |
| **Full core native** | `pytest tests/ -q --timeout=120 --tb=short --junitxml=...` | `_fastpath_native.so` (`69,456B`), `_fastpath_c.cpython-310-x86_64-linux-gnu.so` (`91,648B`) | `0` | `1,548 / 0 / 33 / 29` | `2` warnings; `408.25s` (`xml: 408.239s`) | [ubu_final_native.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_native.xml), [ubu_final_native.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_native.log) |
| **Full core genuine fallback** | `MDRAP_DISABLE_FASTPATH=1 pytest tests/ -q --timeout=120 --tb=short -m "not slow and not network and not native" --junitxml=...` | `FALLBACK_BACKEND_OK: True True False False` (`_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() is False`, `is_available() is False`) | `0` | `1,506 / 0 / 55 / 46` | `2` warnings; `422.95s` (`xml: 422.925s`) | [ubu_final_fallback.xml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.xml), [ubu_final_fallback.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_final_fallback.log) |
| **Observer native** | `pytest external_sidecar/mdrap_observer/tests -q --tb=short` | Native `.so` (`_NATIVE_LIB`, `_C_EXT` active) | `0` | `103 / 0 / 0 / 0` | `0` runtime warnings; `44.00s` | Phase 6D Batch 2 (`task-105653`) |
| **Observer genuine fallback** | `MDRAP_DISABLE_FASTPATH=1 pytest external_sidecar/mdrap_observer/tests -q --tb=short` | Pure-Python (`_NATIVE_LIB is None`, `_C_EXT is None`) | `0` | `103 / 0 / 0 / 0` | `0` runtime warnings; `41.90s` | Phase 6D Batch 2 (`task-105653`) |
| **Prometheus deterministic test (fallback & native)** | `pytest tests/test_phase19_operability.py::test_ops_02_prometheus_audit_verification_non_blocking -q --tb=short` (`20x` each) | Fallback (`True, True`) & Native (`True, True`) | `0` | `20/20` fallback; `20/20` native (`3 passed` full file both modes) | `0` warnings; `0.002s–0.006s` (fb), `0.002s–0.004s` (nat); full file `0.29s`/`0.33s` | `ubu_ops02_fb_r*.xml`, `ubu_ops02_nat_r*.xml`, [ubu_ops02_fb.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence/ubu_ops02_fb.log) |
| **Benchmark reproducibility (`F-01`)** | `pytest tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility -q --tb=short` (`10x` each) | Fallback (`True, True`) & Native (`True, True`) | `0` | `10/10` fallback (`drift 3.47%–18.07%`); `10/10` native (`drift 0.60%–12.91%`) | `0` warnings; `0.149s–0.280s` per run | `f01_fallback_r*.xml`, `f01_native_r*.xml` in [phase6d/evidence/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/evidence) |
| **Gate 8 dependency audit tests** | `pytest tests/test_gate8_dependency_audit.py -v --tb=short` | N/A | `0` | `8 / 0 / 0 / 0` | `0` warnings; `25.32s` (`pip-audit 2.10.1`, `36` reqs `0` vulns) | [PHASE6D_GATE8_NETWORK_VERIFICATION.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6d/PHASE6D_GATE8_NETWORK_VERIFICATION.md) |
| **Preflight / Java SDK / Wheel (Phase 6)** | `pytest tests/test_phase5_pilot.py tests/test_phase3_sdk_conformance.py tests/test_wheel_binary_exclusion.py -v --tb=short` | Native `.so` | `0` | `10 / 0 / 0 / 0` (also passed inside Phase 6D native/fallback full suites) | `0` warnings; `6.39s` | [PHASE6_TEST_EVIDENCE.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/PHASE6_TEST_EVIDENCE.md) |

*Ubuntu Observed Pytest Warnings (`2` max in full suite):* `StarletteDeprecationWarning` (`tests/test_api_auth.py:22` and `fastapi/routing.py:372`).

---

## 3. Reconciliation Notes & Untested Environments

1. **Prompt Reference Discrepancy Note (`Windows F-01 10/10`):** While the Phase 6D user prompt summary referenced `"Benchmark reproducibility: 10/10 passed on fallback and native"` on Windows 11, Phase 6D actually ran the dedicated `10/10` `F-01` sweep on **Ubuntu WSL2 (`10/10` fallback + `10/10` native)** (after Windows 11 passed `test_f01_benchmark_reproducibility` inside both full suites `0.670s` fb / `0.573s` nat and ran `20/20` `OPS-02` on Windows 11). This report preserves the exact observed separation rather than backfilling unrun Windows standalone trials.
2. **Untested Targets (`NOT TESTED`):**
   - **macOS (`Darwin`, arm64 / x86_64):** `NOT TESTED` (no local Apple hardware; historical CI reports do not substitute for post-Phase-4 execution).
   - **Bare-Metal Ubuntu Linux:** `NOT TESTED` (all Ubuntu verification ran under Windows WSL2 virtualization).
   - **Ubuntu Linux Python `3.11+`:** `NOT TESTED` (only Python `3.10.12` present in local WSL2 host).
