# MDRAP Observer — Phase 5B Failure Triage & Side-Effect Analysis

**Audit Date:** 2026-11-25  
**Audited Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Original Ubuntu Full-Core Run (`task-105319`):** `1519 passed, 4 failed, 54 skipped, 29 deselected, 2 warnings in 339.25s (0:05:39)` (`EXIT=1`)

---

## 1. Detailed Triage of the Four Ubuntu Full-Core Failures

### Failure A: `tests/test_phase5_pilot.py::test_deployment_preflight_automation`
- **Relevant Output / Assertion:**
  - `tests/test_phase5_pilot.py:29`: `assert checks["python_version_ge_3_11"] is True` -> `AssertionError: assert False is True`
- **Root Cause Evidence (Code + Host Check):**
  - `pyproject.toml:10` explicitly declares `requires-python = ">=3.10"` (and `ruff` target `py310`, `mypy` `python_version = "3.10"`, `requirements.txt:34` `tomli; python_version<'3.11'`).
  - Conversely, `scripts/deploy_pilot.py:28` checks `"python_version_ge_3_11": sys.version_info >= (3, 11)` and `test_phase5_pilot.py:29` hard-asserts `True`.
  - Ubuntu 22.04.5 LTS system interpreter is `Python 3.10.12`, and diagnostic inspection (`which python3.11 python3.12 python3.13`) confirmed **`NO_PY311_PLUS`** on Ubuntu WSL2.
- **Classification:** **Environment / Test-Prerequisite Mismatch** (documented deployment preflight gate requires Python `>=3.11`, stricter than core MDRAP's `requires-python = ">=3.10"`).
- **Product / Observer Implicated?** **No** (MDRAP core & Observer support Python 3.10; `deploy_pilot.py` + `test_phase5_pilot.py` impose a Python `>=3.11` deployment policy).
- **Further Testing Required?** Re-run `test_phase5_pilot.py` if Python `3.11+` is provisioned on Ubuntu.

---

### Failure B: `tests/test_phase3_sdk_conformance.py::test_java_consumer_sdk_execution`
- **Relevant Output / Traceback:**
  ```text
  Error: LinkageError occurred while loading main class com.mdrap.client.examples.ConsumerExample
      java.lang.UnsupportedClassVersionError: com/mdrap/client/examples/ConsumerExample has been compiled by a more recent version of the Java Runtime (class file version 64.0), this version of the Java Runtime only recognizes class file versions up to 61.0
  subprocess.CalledProcessError: Command '['/usr/bin/java', '-cp', '/var/tmp/mdrap_phase5/sdk/java/build', 'com.mdrap.client.examples.ConsumerExample']' returned non-zero exit status 1.
  ```
- **Root Cause Evidence (Provenance + Code + Diagnostic Rebuild):**
  - Workspace `sdk/java/build` (`Oct 9 14:12`) contained prebuilt `.class` files compiled on Windows JDK 20 (class file version `64.0`), whereas Ubuntu WSL2 has `openjdk version "17.0.21.1"` (`javac 17.0.21.1`, max class version `61.0`).
  - `tests/test_phase3_sdk_conformance.py:93` skips compilation whenever `sdk/java/build` exists (`if not os.path.exists(java_cp):`), executing stale JDK 20 bytecode under OpenJDK 17.
  - **Diagnostic Verification (`task-105354`):** Direct compilation of `sdk/java/src/**/*.java` using Ubuntu `javac 17.0.21.1` and execution in clean staging (`/var/tmp/mdrap_diag_repo` excluding prebuilt `sdk/java/build`) produced:
    `[MDRAP Java SDK] All assertions passed successfully! Consumed: 2, Gaps: 1, Missing: 4` and `pytest tests/test_phase3_sdk_conformance.py -k test_java_consumer_sdk_execution` **PASSED (`1 passed, 2 deselected in 1.33s`, `EXIT=0`)**.
- **Classification:** **Test-Harness Artifact Reuse + Host Toolchain Version Mismatch** (stale prebuilt Windows JDK 20 artifacts reused without `javac` target check).
- **Product / Observer Implicated?** **No** (Java SDK source compiles and passes cleanly under OpenJDK 17).
- **Further Testing Required?** No functional gap remains; clean builds verify Java SDK compatibility on Ubuntu OpenJDK 17.

---

### Failure C: `tests/test_gate8_dependency_audit.py::test_gate8_real_execution` *(Previously UNRESOLVED — Now Forensically Resolved)*
- **Original Run Output (`task-105319`):**
  ```text
  scripts/check.py:378: RuntimeError: pip-audit found 0 known vulnerabilities in dependencies
  [VULNERABILITY DETECTED] Gate 8: Found 0 vulnerabilities in dependencies:
  ```
- **Diagnostic Reproduction Output (`task-105354`, clean `/var/tmp/mdrap_diag_venv` with `pip-audit 2.10.1`, `build`, `wheel`):**
  - Command executed by `scripts/check.py:270-280`:
    `/var/tmp/mdrap_diag_venv/bin/python -m pip_audit -r requirements.txt -f json -o /var/tmp/mdrap_diag_repo/audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json`
  - Direct run result: `PIP_AUDIT_RC=1`, `stderr: Found 17 known vulnerabilities in 1 package`, JSON output `361,487` bytes (`55` dependencies audited):
    - **Vulnerable Package:** **`filelock == 4.1.0`** — **`17` known CVEs** (`CVE-2026-112906`..`CVE-2026-112941`), **Fix Version: `4.2.1`**!
  - PyPI Metadata Check (`https://pypi.org/pypi/filelock/json`):
    - `filelock 4.1.0`: `requires_python = '>=3.10'`
    - `filelock 4.2.1`: `requires_python = '>=3.11'`
    - `filelock 4.3.1`: `requires_python = '>=3.11'` (which is what Windows Python `3.13.1` resolved cleanly!)
  - **Why `task-105319` printed `Found 0 vulnerabilities`:** In `task-105319` (`/var/tmp/mdrap_u_venv`), `wheel` was missing so `pip-audit` failed resolution with exit code `1` before overwriting the copied Windows `DEPENDENCY_AUDIT.json` (`0` vulns). `scripts/check.py:365` (`if len(vulnerabilities) > 0 or res.returncode == 1:`) then read the pre-existing `0`-vuln JSON file and raised `pip-audit found 0 known vulnerabilities in dependencies`!
- **Classification:** **Two-Part Genuine Finding:**
  1. **Genuine Python 3.10 Supply-Chain Dependency Conflict (`requirements.txt` resolution under Python 3.10):** Transitive `filelock` resolves to `4.1.0` on Python `3.10.12` (carrying `17` CVEs) because patched `filelock >= 4.2.1` dropped Python `3.10` (`>=3.11`). Cannot pass cleanly on Python 3.10 while scanning upstream advisories.
  2. **Gate 8 Harness Logic Defect (`scripts/check.py:365`):** Treating `res.returncode == 1` over a stale pre-existing `DEPENDENCY_AUDIT.json` without checking whether the output file was freshly written turns an aborted exit-1 `pip-audit` run into a confusing `Found 0 vulnerabilities` message.
- **Product / Observer Implicated?** Observer runtime (`external_sidecar/mdrap_observer/`) is **not** implicated (zero dependency on `filelock`). Gate 8 script (`scripts/check.py`) and Python `3.10` dependency resolution in `requirements.txt` **are** implicated.
- **Further Testing Required?** Re-run Gate 8 on Ubuntu only with Python `>=3.11` (or after `scripts/check.py` / dependency audit scope review).

---

### Failure D: `tests/test_wheel_binary_exclusion.py::test_pure_wheel_contains_no_compiled_binaries`
- **Relevant Output / Error:**
  ```text
  Command: /var/tmp/mdrap_u_venv/bin/python -m build --wheel --no-isolation --outdir ...
  ERROR Unmet dependencies (checked against /var/tmp/mdrap_u_venv/bin/python):
      wheel>=0.40.0
          wanted: >=0.40.0
          found: not installed
  ```
- **Root Cause Evidence (`pyproject.toml`, test inspection, diagnostic run):**
  - `pyproject.toml:2` **complete**: `requires = ["setuptools>=61.0", "wheel>=0.40.0"]` (and `[project.optional-dependencies]` `test`/`dev`/`all` include `wheel>=0.40.0`).
  - `tests/test_wheel_binary_exclusion.py:19-28` intentionally passes `--no-isolation`, disabling PEP 517 temporary build environment provisioning so `wheel` must already be installed in `sys.executable`.
  - **Diagnostic Verification (`task-105354`):** Once `wheel` was installed in `/var/tmp/mdrap_diag_venv`, `pytest tests/test_wheel_binary_exclusion.py -v` **PASSED (`1 passed, 1 warning in 1.52s`, `WHEEL_TEST_RC=0`)**.
- **Classification:** **Test-Prerequisite Omission in Disposable Ubuntu Venv** (`pyproject.toml` declarations are complete; `--no-isolation` requires `wheel` installed).
- **Product / Observer Implicated?** **No**.
- **Further Testing Required?** None (already confirmed passing with `wheel` present).

---

## 2. Ubuntu Full-Core Warnings Verification

Exact `2` warnings recorded in Ubuntu full-core `pytest tests/ -q --timeout=120 --tb=short` (`task-105319`):
1. `tests/test_api_auth.py:22`:
   `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead.`
2. `tests/test_phase3_security.py::test_request_body_size_limits` (`/var/tmp/mdrap_u_venv/lib/python3.10/site-packages/fastapi/routing.py:372`):
   `StarletteDeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated. Use 'HTTP_413_CONTENT_TOO_LARGE' instead.`
*(Plus pytest startup notice: `configfile: pytest.ini (WARNING: ignoring pytest config in pyproject.toml!)`.)*

---

## 3. Side-Effect Inspection: `audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json`

- **Exact `git diff -- audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json` Result:**
  ```diff
  -    "scanned_at": "2026-11-23T20:51:53.752646+00:00",
  +    "scanned_at": "2026-11-25T05:26:25.044623+00:00",
  ```
- **Did file contents change?** **No** dependency list entries, versions (`54` deps, `filelock == 4.3.1`), or vulnerabilities (`0` vulns, `"fixes": []`) changed — **only the `"scanned_at"` metadata timestamp** on line 279!
- **Which test caused it?** `tests/test_gate8_dependency_audit.py::test_gate8_real_execution` calls `scripts/check.py:gate_dependency_vulnerability_scan()`, which writes directly to `_ARTIFACT_DIR / "DEPENDENCY_AUDIT.json"` (`audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json`) during live execution. That timestamp (`2026-11-25T05:26:25+00:00` = `10:56:25+05:30`) was written during the **Windows Phase 4** full core run (`task-105138`), **NOT during Phase 5** (Phase 5 executed in `/var/tmp/mdrap_phase5` on WSL2 and modified zero tracked or untracked source/test/config files on Windows).
- **Files Changed During Phase 5 / Phase 5B:** **Only** files created/updated under `audit/observer/phase5/`. Existing `M` and `??` items in `git status --short` match Phase 4 pre-Phase-5 baseline.
