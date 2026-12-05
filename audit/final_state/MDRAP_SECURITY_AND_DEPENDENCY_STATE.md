# MDRAP — Security & Dependency State Report

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Audit Tooling Verified:** `pip-audit 2.10.1` across Python `3.13.1` (Windows 11) and Python `3.10.12` (Ubuntu `22.04.5` WSL2)

---

## 1. Six-Tier Dependency Separation

| Tier | Manifest / Extra | Dependencies & `filelock` Status | Runtime / Release Exposure |
| :--- | :--- | :--- | :--- |
| **1. Runtime Core** | [pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/pyproject.toml) `[project].dependencies` | **`[]` (0 external packages)**; `filelock` absent | Shipped in `mdrap_core-6.0.8-py3-none-any.whl` (`0` unconditional `Requires-Dist`) |
| **2. Optional App Extras** | `[project.optional-dependencies]` (`api`, `ui`, `config`, `yaml`, `feeds`, `all`) | `rich`, `fastapi`, `uvicorn`, `httpx`, `websockets`, `pyyaml` (`filelock=[]`) | Opt-in only; `0` CVEs in Gate 8 scans |
| **3. Observer Sidecar** | [external_sidecar/mdrap_observer/pyproject.toml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/external_sidecar/mdrap_observer/pyproject.toml) | `mdrap-core>=6.0.8`, `rich>=13.0.0` (`filelock` absent) | Detached local sidecar only |
| **4. Dev & Test Tooling** | [requirements.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements.txt), `[dev]`, `[test]` | `pytest>=9.0.3`, `pytest-timeout`, `pytest-asyncio`, `pytest-cov`, `psutil`, `ruff`, `duckdb`, `pyarrow` (`filelock=[]`) | Not shipped in runtime wheel/sdist; `0` CVEs (`34` deps Win, `36` deps Ubuntu) |
| **5. Build Tooling** | `[build-system]` | `setuptools>=61.0`, `wheel>=0.40.0`, `build>=1.0.0` | Isolated PEP 517 wheel builds (`test_wheel_binary_exclusion` passes both OSes) |
| **6. Audit Tooling** | [requirements-audit.txt](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/requirements-audit.txt), `[audit]` extra | `pip-audit>=2.7.0,<3.0.0` -> `CacheControl[filecache]>=0.13.0` (`0.15.0`) -> **`filelock==4.1.0` on Python `3.10`** | Excluded from runtime/wheel/sdist; co-resident in CI venv when `pip install -e ".[dev,audit]"` is run (`.github/workflows/ci.yml:28`) |

---

## 2. Python 3.10 `filelock==4.1.0` Scanner Provenance & Vulnerability Enumeration

1. **Why Python 3.10 Resolves `filelock==4.1.0`:**
   - Upstream `filelock` PyPI metadata: `4.1.0` requires `>=3.10`, while fixed `4.2.1`+ require `>=3.11`. Thus `mdrap-core`'s `requires-python = ">=3.10"` forces `CacheControl[filecache]` onto `filelock==4.1.0` whenever `pip-audit` is installed in a Python `3.10` environment.
2. **Exact `17` Advisories Reported in Python `3.10.12` (`pip-audit -r requirements-audit.txt --format json`, exit `1`):**
   - Package/Version: `filelock==4.1.0` (`fix_versions=['4.2.1']`).
   - Exact CVE IDs (`17`): `CVE-2026-112906` (`GHSA-2g95-wg33-c5x2`), `CVE-2026-112907` (`GHSA-567q-5qvw-pf92`), `CVE-2026-112908` (`GHSA-6627-m3xw-93mp`), `CVE-2026-112909` (`GHSA-69hj-f68j-2879`), `CVE-2026-112910` (`GHSA-8mx5-7m5m-r77g`), `CVE-2026-112911` (`GHSA-9c4x-gm8v-wgc4`), `CVE-2026-112912` (`GHSA-9j6q-wvj5-jgjg`), `CVE-2026-112913` (`GHSA-9vhv-jxww-xfm5`), `CVE-2026-112914` (`GHSA-crv4-6mhj-j5jh`), `CVE-2026-112915` (`GHSA-cwqr-hh33-gh44`), `CVE-2026-112934` (`GHSA-fj95-fr6c-h845`), `CVE-2026-112935` (`GHSA-fq56-3cx3-fjxp`), `CVE-2026-112937` (`GHSA-jqc4-5cvw-7w85`), `CVE-2026-112938` (`GHSA-m462-7rxw-wvpg`), `CVE-2026-112939` (`GHSA-rfpc-qcw5-3pc4`), `CVE-2026-112940` (`GHSA-v4x8-3wr5-3wq8`), `CVE-2026-112941` (`GHSA-wfhq-q4j2-c37m`). *(Note: `pip-audit --format json` omits CVSS severity strings.)*
3. **Strict Truthfulness Disclosure:**
   - These `17` CVEs remain **UNFIXED inside any Python 3.10 virtual environment where `pip-audit` is installed** (including CI runners invoking `pip install -e ".[dev,audit]"`).
   - **The overall Python 3.10 CI environment is NOT vulnerability-free.** A clean application scan (`requirements.txt`: `36` deps, `0` vulns) applies strictly to shipped/app/test manifests, not to the Python 3.10 audit toolchain.

---

## 3. Gate 8 Integrity & Fail-Closed Scan Protections ([scripts/check.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/scripts/check.py))

1. **Temp-Output & Atomic Replacement:** `_run_pip_audit_manifest()` writes each scan to a unique temporary `.tmp` path (`-o`), parses/validates JSON structure, rejects exit code `1` with `len(vulnerabilities) == 0`, and replaces `audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json` atomically (`os.replace`) only on clean validation.
2. **Fail-Closed Remote Disconnection Proof (Phase 6C/6D):** When upstream PyPI raised `RemoteDisconnected` inside `pip-audit` during Phase 6C full fallback execution, `_run_pip_audit_manifest()` saw no temp file, preserved prior reports intact, and raised an explicit `RuntimeError` instead of reporting `0` vulnerabilities.
3. **Separate Transparent Tracking:** `audit_tool_environment` preserves all `17` findings (`"shipped_to_runtime": false`) with zero `--ignore-vuln` flags, while shipped/app/test CVEs in `requirements.txt` trigger hard failure (`MDRAP_STRICT_AUDIT_TOOL=1` optionally hard-fails on tool CVEs too). Gate 8 regression suite (`8/8` tests) passed on both Windows 11 and Ubuntu WSL2.

---

## 4. Packaging Isolation Proof (Phase 6B Inspection)

- `mdrap_core-6.0.8-py3-none-any.whl`: `0` leaked files matching `filelock`, `cachecontrol`, `pip_audit`, or `requirements-audit`; `0` compiled `.dll`/`.so`/`.pyd`/`.dylib` binaries; `pip-audit` gated strictly under `; extra == "audit"`.
- `mdrap_core-6.0.8.tar.gz` (`119` files): `0` `requirements*.txt` or `filelock` files present.
- Architectural note for future hardening: eliminating `filelock==4.1.0` inside CI requires resolving `requirements.txt` for Python `3.10` and running `pip-audit --no-deps --disable-pip` from a separate Python `>=3.11` scanner venv (not yet implemented).
