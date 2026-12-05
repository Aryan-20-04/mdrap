# MDRAP Phase 6D — Gate 8 Network Failure & Independent Audit Verification

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`

---

## 1. Phase 6C `RemoteDisconnected` Traceback Investigation

Inspected exact failure output captured in [ubuntu_full_fallback_p6c.log](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/phase6/phase6c/evidence/ubuntu_full_fallback_p6c.log#L25-L160):
- Upstream failure inside `pip_audit._service.pypi.PyPIService.query`:
  `requests.exceptions.ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))` (`urllib3.exceptions.ProtocolError` at `pip_audit/_service/pypi.py:64`).
- Expected temp `-o` file `/var/tmp/mdrap_p6c_linux/audit/v5.3.0-remediation/.DEPENDENCY_AUDIT.requirements_txt.525_1795674708053905994.tmp` was not created; `pip-audit` exited `1`.
- **Verification of Phase 6 Protections in `scripts/check.py`:**
  1. Unique `.tmp` `-o` file check triggered (`fresh audit output JSON missing or empty`) and raised an explicit `RuntimeError`.
  2. Atomic `os.replace(stage_json, audit_json)` never ran, preserving any prior `DEPENDENCY_AUDIT.json` untouched without interpreting it as a fresh scan.
  3. Zero false `0`-vulnerability pass was produced when the remote vulnerability index disconnected (also covered by unit tests `test_gate8_unexpected_scanner_error`, `test_gate8_interrupted_scan_and_stale_report_rejected`, `test_gate8_malformed_json_rejected_and_preserves_prior_report`).

---

## 2. Independent Gate 8 Re-Verification (Phase 6D)

| Platform | Command / Check | Scanner | Shipped Manifest (`requirements.txt`) | Audit Toolchain Manifest (`requirements-audit.txt`) | Exit Code |
| --- | --- | --- | --- | --- | --- |
| **Ubuntu `22.04.5` WSL2 (`Python 3.10.12`)** | `pytest tests/test_gate8_dependency_audit.py -v --tb=short` | `pip-audit 2.10.1` | `8 passed in 25.32s` | Included in `8 passed` | `0` |
| **Ubuntu `22.04.5` WSL2 (`Python 3.10.12`)** | `gate_dependency_vulnerability_scan()` | `pip-audit 2.10.1` | `36` deps scanned, **`0` vulns** (`rc=0`) | `27` deps scanned, **`17` findings** (`filelock==4.1.0`: `CVE-2026-112906`..`CVE-2026-112941`, `rc=1`, `shipped_to_runtime=False`) | `0` |
| **Windows 11 (`Python 3.13.1`)** | `pytest tests/test_gate8_dependency_audit.py -v --tb=short` | `pip-audit 2.10.1` | `8 passed in 125.01s` | Included in `8 passed` (`26` deps, `0` vulns on `3.13.1`) | `0` |

- Also verified `test_gate8_real_execution` **PASSED** inside all 4 post-edit full-suite runs (`ubu_final_fallback.xml` `20.396s`, `ubu_final_native.xml` `35.944s`, `win_final_fallback.xml` `94.140s`, `win_final_native.xml` `91.920s`).
- All `17` scanner-only `filelock==4.1.0` vulnerabilities remain transparently recorded in `DEPENDENCY_AUDIT.json["audit_tool_environment"]` without suppression or allowlisting.

**Classification:** **VERIFIED CLOSED** (transient Phase 6C upstream PyPI disconnect handled fail-closed; independent and full-suite Gate 8 scans passed cleanly).
