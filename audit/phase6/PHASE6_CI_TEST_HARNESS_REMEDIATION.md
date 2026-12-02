# MDRAP Phase 6 — CI & Test Harness Remediation Summary

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772`  
**Workstreams Completed:** A (Gate 8 & Manifests), B (Py3.10 Preflight Contract), C (Java SDK Isolation), D (PEP 517 Wheel Isolation), E (Genuine Fallback Parity & `native` Marker Selection)

---

## 1. Workstream Changes Overview

### Workstream A — Dependency & Gate 8 Manifest Hygiene
- [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt), [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt), [pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pyproject.toml), [.github/workflows/ci.yml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/.github/workflows/ci.yml), [scripts/check.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/scripts/check.py), [tests/test_gate8_dependency_audit.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_gate8_dependency_audit.py).
- Separated `pip-audit` into `requirements-audit.txt` / `[audit]` extra, eliminated stale JSON reuse via temp-output atomic replacement, and preserved hard failures on shipped/app/test CVEs.

### Workstream B — Python 3.10 Deployment-Preflight Contract
- [tests/test_phase5_pilot.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_phase5_pilot.py).
- Preserved `pyproject.toml` `requires-python = ">=3.10"` for core library compatibility and preserved `scripts/deploy_pilot.py` `python_version_ge_3_11` enforcement (`sys.version_info >= (3, 11)`).
- Updated `test_deployment_preflight_automation` to verify explicit deployment refusal on `<3.11` (`Fatal: prerequisite 'python_version_ge_3_11' failed.`, returns `False`, does not create `pilot_stage`) and added deterministic `test_deployment_preflight_python_version_contract` testing both `(3, 10, 12)` refusal and `(3, 11, 0)` pass paths.

### Workstream C — Java SDK Test Artifact Isolation
- [tests/test_phase3_sdk_conformance.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_phase3_sdk_conformance.py).
- Updated `test_java_consumer_sdk_execution(tmp_path)` to compile `.java` sources fresh from `sdk/java/src` into an isolated `tmp_path / "java_build"` output directory (never reusing tracked/pre-built `sdk/java/build`), record exact `javac`/`java` versions, and raise an explicit prerequisite error if JDK tools are absent.

### Workstream D — PEP 517 Wheel Build Isolation
- [tests/test_wheel_binary_exclusion.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_wheel_binary_exclusion.py).
- Removed `--no-isolation` from `python -m build --wheel` so standard PEP 517 build-system isolation runs reliably regardless of host environment site-packages while retaining strict checks for `py3-none-any` tagging and zero compiled `.dll`/`.so`/`.pyd`/`.dylib` artifacts.

### Workstream E — Genuine Pure-Python Fallback & `native` Test Marker
- [src/mdrap/fastpath.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/fastpath.py): Extracted `_is_fastpath_disabled()` helper and applied it before importing `_fastpath_c` (`_C_EXT`) as well as inside `_load_native_lib()`, ensuring `MDRAP_DISABLE_FASTPATH=1` disables **both** `_NATIVE_LIB` and `_C_EXT` cleanly (`_NATIVE_LIB is None`, `_C_EXT is None`, `has_native_shm() == False`, `is_available() == False`) without needing any external `sitecustomize` hook.
- [pytest.ini](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pytest.ini): Registered `native` pytest marker (`native: marks tests that inherently require compiled native C fastpath/SHM binaries`).
- Marked native-inherent tests without altering native assertions:
  - [tests/test_fastpath_differential.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_fastpath_differential.py) (`pytestmark = pytest.mark.native`)
  - [tests/test_fastpath_capacity_override.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_fastpath_capacity_override.py) (`pytestmark = pytest.mark.native`)
  - [tests/test_fastpath_spsc_atomics.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_fastpath_spsc_atomics.py) (`pytestmark = pytest.mark.native`)
  - [tests/test_fastpath.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_fastpath.py) (`@pytest.mark.native` on `test_fastpath_evaluate_batch_scratch_reuse`)
  - [tests/test_phase9_native_memory_safety.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_phase9_native_memory_safety.py) (`@pytest.mark.native` on `test_native_c_library_loaded` and `test_sbe_bounds_checking_truncated_and_corrupt`)
  - [tests/test_shm_decoupled.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_shm_decoupled.py) (`@pytest.mark.native` on `test_native_fastpath_read_consistency`)
  - [tests/test_tier3_performance_and_storage.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_tier3_performance_and_storage.py) (`@pytest.mark.native` on `test_fastpath_capacity_overflow_diagnostics`)
