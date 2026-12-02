# MDRAP Phase 6 — Security & Gate 8 Dependency Audit Report

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772`  
**Scope:** Gate 8 (`gate_dependency_vulnerability_scan` in [scripts/check.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/scripts/check.py)) and [tests/test_gate8_dependency_audit.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_gate8_dependency_audit.py)

---

## 1. Defects Closed in Gate 8 Scanner Mechanics

1. **Stale artifact / interrupted scan safety:** Replaced static reuse of `DEPENDENCY_AUDIT.json` with `_run_pip_audit_manifest()` writing to a unique temporary `.tmp` `-o` file, validating JSON schema structure, capturing `returncode`/`stdout`/`stderr`, and atomically replacing `audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json` only after validation succeeds.
2. **Silent nonzero exit guard:** Explicitly raises `RuntimeError` if `pip-audit` exits with code `1` while reporting `len(vulnerabilities) == 0` in JSON output.
3. **Tuple vs `sys.version_info` resilience:** Used index access (`sys.version_info[0]`, `sys.version_info[1]`, `sys.version_info[2]`) in scanner metadata and advisory messages so monkeypatched tuple mocks do not raise `AttributeError`.
4. **Honest audit-tool tracking without CVE suppression:** When `requirements-audit.txt` exists, Gate 8 executes a second `pip-audit` scan over the isolated scanner manifest and records all findings in `DEPENDENCY_AUDIT.json["audit_tool_environment"]` with `"shipped_to_runtime": false`. No `--ignore-vuln` flags or CVE allowlists are applied. On Python `<3.11`, known `filelock==4.1.0` findings via `pip-audit` are documented transparently as scanner-only exposure (`MDRAP_STRICT_AUDIT_TOOL=1` remains available to force hard failure on scanner-tool findings too), whereas any vulnerability in `requirements.txt` (shipped/app/test manifests) remains an unconditional hard failure.

---

## 2. Observed Real-Scan Results (Post-Remediation)

| Environment | Scanner | Manifest Scanned | Dependencies | Findings | Outcome |
| --- | --- | --- | --- | --- | --- |
| Windows 11 (`Python 3.13.1`) | `pip-audit 2.10.1` | `requirements.txt` | `34` | `0` vulnerabilities | PASS |
| Windows 11 (`Python 3.13.1`) | `pip-audit 2.10.1` | `requirements-audit.txt` | `26` | `0` vulnerabilities (`filelock>=4.2.1` resolves on `3.13`) | PASS |
| Ubuntu `22.04.5 LTS` WSL2 (`Python 3.10.12`) | `pip-audit 2.10.1` | `requirements.txt` | `36` | `0` vulnerabilities | PASS |
| Ubuntu `22.04.5 LTS` WSL2 (`Python 3.10.12`) | `pip-audit 2.10.1` | `requirements-audit.txt` | Scanner toolchain | `17` findings (`filelock==4.1.0` via `pip-audit`, upstream fix `4.2.1+` requires Python `>=3.11`, `shipped_to_runtime=false`) | Recorded transparently; shipped audit CLEAN |

---

## 3. Gate 8 Unit & Integration Tests (`tests/test_gate8_dependency_audit.py`)

All 8 tests passed on both **Windows 11 (`58.16s`)** and **Ubuntu `22.04.5 LTS` WSL2 (`32.82s`)**:
- `test_gate8_scanner_unavailable`
- `test_gate8_clean_audit`
- `test_gate8_vulnerabilities_detected`
- `test_gate8_unexpected_scanner_error`
- `test_gate8_interrupted_scan_and_stale_report_rejected`
- `test_gate8_malformed_json_rejected_and_preserves_prior_report`
- `test_gate8_isolated_audit_tool_policy_distinguishes_py310_filelock`
- `test_gate8_real_execution`
