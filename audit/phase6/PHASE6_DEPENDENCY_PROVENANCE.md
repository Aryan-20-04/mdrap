# MDRAP Phase 6 — Dependency Provenance Report

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Protected Release Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e` (untouched)  
**Platforms Inspected:** Windows 11 (`AMD64`, Python `3.13.1`) and Ubuntu `22.04.5 LTS` WSL2 (`x86_64`, Python `3.10.12`)

---

## 1. Objective

Establish exact dependency provenance for `filelock` across every installation tier of MDRAP and separate scanner-only tooling dependencies (`pip-audit`) from shipped runtime, optional application, and developer test manifests without suppressing vulnerabilities or altering core/Observer architecture.

---

## 2. Provenance Breakdown by Installation Tier

| Installation Tier | Manifest / Extra | Resolution Result (`filelock`) | Notes |
| --- | --- | --- | --- |
| Core runtime package | `pyproject.toml` `[project].dependencies` (`mdrap-core 6.0.8`) | **None (`0` external deps)** | Pure Python stdlib-only core runtime |
| Optional application extras | `rich`, `websockets`, `fastapi`, `uvicorn`, `httpx`, `duckdb`, `pyarrow`, `pyyaml` | **None** (`filelock=[]`, `parents=[]`) | Checked via isolated resolution |
| Core developer & test dependencies | `requirements.txt` (`pytest>=9.0.3`, `pytest-timeout`, `pytest-asyncio`, `pytest-cov`, `psutil`, `setuptools`, `build`, `wheel`, `ruff`, etc.) | **None** (`filelock=[]`, `parents=[]`) | Scanner removed from `requirements.txt` and `[dev]`/`[test]` |
| Contrib & Observer sidecar manifests | `contrib/pyproject.toml`, `external_sidecar/mdrap_observer/pyproject.toml` | **None** | Verified free of `filelock` |
| Isolated security-scanner toolchain | `requirements-audit.txt` / `[project.optional-dependencies].audit` (`pip-audit>=2.7.0,<3.0.0`) | **Yes on Python `<3.11`: `filelock==4.1.0`** via `CacheControl[filecache]>=0.13.0 -> pip-audit<3.0.0,>=2.7.0` | Upstream `filelock` PyPI `requires_python`: `4.1.0` requires `>=3.10`; `4.2.1` and `4.3.1` require `>=3.11` |

---

## 3. Root Cause Summary

1. `pip-audit` depends transitively on `CacheControl[filecache]` -> `filelock>=3.8.0`.
2. Upstream `filelock` releases `4.2.1`+ (which fix 17 reported CVEs in `4.1.0`: `CVE-2026-112906` through `CVE-2026-112941`) dropped Python `3.10` support and declare `requires-python >=3.11`.
3. Consequently, installing `pip-audit` on Python `3.10.12` forces pip resolution onto `filelock==4.1.0`, even though neither `mdrap-core`, `external_sidecar/mdrap_observer`, optional extras, nor test runners depend on `filelock`.
4. Prior to Phase 6, `pip-audit>=2.7.0,<3.0.0` was listed inside `requirements.txt` and `[project.optional-dependencies]` `test`/`dev`, conflating security-scanner tooling with shipped/developer dependencies.

---

## 4. Remediation Applied

- Extracted `pip-audit>=2.7.0,<3.0.0` out of [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt) into dedicated [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt) with explicit non-shipped scoping comments.
- Preserved `pyarrow>=20.0.0`, `pytest>=9.0.3`, and existing core/optional/test constraints in [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt) (`scripts/release_gate.py` dependency hygiene contract intact).
- Moved `pip-audit>=2.7.0,<3.0.0` in [pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pyproject.toml) from `test`/`dev` into a separate `audit` optional dependency group while preserving `requires-python = ">=3.10"`.
- Updated [ci.yml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/.github/workflows/ci.yml) to install `.[dev,audit]` explicitly for CI Gate 8 execution.
