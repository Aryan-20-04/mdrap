# MDRAP Phase 6B — Scanner Toolchain Security Boundary Audit

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Audit Host:** Ubuntu `22.04.5 LTS` WSL2 (`x86_64`, Python `3.10.12`) & CI Definition ([.github/workflows/ci.yml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/.github/workflows/ci.yml))

---

## 1. CI Installation Boundary & Virtual Environment Co-Residency

- [.github/workflows/ci.yml](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/.github/workflows/ci.yml) line `28` executes:
  ```bash
  python -m pip install -e ".[dev,audit]"
  ```
- **Observed Fact:** Because both extras (`dev` and `audit`) are passed in a single `pip install` invocation into the same active Python environment, `pip-audit`, `CacheControl`, and `filelock` **ARE installed into the same virtual environment** as project test/dev dependencies (`pytest`, `ruff`, etc.).
- Exact installed versions observed in `/var/tmp/mdrap_p6b_venv` (`Python 3.10.12`):
  - `pip_audit==2.10.1`
  - `CacheControl==0.15.0`
  - `filelock==4.1.0`
  - Co-resident dev/HTTP/test packages: `requests==2.34.2`, `msgpack==1.2.4`, `pytest==9.2.0`, `ruff==0.17.6`, `mdrap-core==6.0.8`.

---

## 2. Complete Dependency Chain Introducing `filelock`

Inspected `importlib.metadata` `Requires-Dist` headers directly from the installed Ubuntu `3.10.12` environment:

```text
mdrap-core==6.0.8 [extra == "audit"]
  └── pip-audit<3.0.0,>=2.7.0 (installed: pip_audit==2.10.1)
        └── CacheControl[filecache]>=0.13.0 (installed: CacheControl==0.15.0)
              └── filelock>=3.8.0 ; extra == 'filecache' (installed: filelock==4.1.0 on Python 3.10.12)
```

Upstream `filelock>=4.2.1` requires `Python >=3.11`, so Python `3.10` pip resolution lands on `filelock==4.1.0`.

---

## 3. Exact 17 Advisories in `filelock==4.1.0` (`requirements-audit.txt`)

Command executed: `python -m pip_audit -r requirements-audit.txt --format json` (exited `1`, stderr: `Found 17 known vulnerabilities in 1 package`).

| # | CVE ID | Aliases | Affected Version | Fix Version | Summary (from `pip-audit` JSON description) |
| --- | --- | --- | --- | --- | --- |
| 1 | `CVE-2026-112906` | `GHSA-2g95-wg33-c5x2` | `filelock==4.1.0` | `4.2.1` | `SoftFileLock` and `MarkerSoftFileLock` unparsable marker eviction |
| 2 | `CVE-2026-112940` | `GHSA-v4x8-3wr5-3wq8` | `filelock==4.1.0` | `4.2.1` | `ReadWriteLock` / `AsyncReadWriteLock` uncontrolled SQLite path name |
| 3 | `CVE-2026-112914` | `GHSA-crv4-6mhj-j5jh` | `filelock==4.1.0` | `4.2.1` | Soft-lock stale break race on recreated successor marker |
| 4 | `CVE-2026-112913` | `GHSA-9vhv-jxww-xfm5` | `filelock==4.1.0` | `4.2.1` | Windows `ReadWriteLock` / `AsyncReadWriteLock` SQLite path connection |
| 5 | `CVE-2026-112937` | `GHSA-jqc4-5cvw-7w85` | `filelock==4.1.0` | `4.2.1` | `ReadWriteLock` / `AsyncReadWriteLock` `.filelock-*` directory removal |
| 6 | `CVE-2026-112907` | `GHSA-567q-5qvw-pf92` | `filelock==4.1.0` | `4.2.1` | Windows soft locks (`SoftFileLock`, `MarkerSoftFileLock`, `SoftFileLease`, etc.) |
| 7 | `CVE-2026-112938` | `GHSA-m462-7rxw-wvpg` | `filelock==4.1.0` | `4.2.1` | `StrictSoftFileLock` / `AsyncStrictSoftFileLock` `<path>.filelock` check |
| 8 | `CVE-2026-112910` | `GHSA-8mx5-7m5m-r77g` | `filelock==4.1.0` | `4.2.1` | Windows `FileLock(path, mode=...)` ignoring `mode` permissions |
| 9 | `CVE-2026-112934` | `GHSA-fj95-fr6c-h845` | `filelock==4.1.0` | `4.2.1` | `SoftReadWriteLock` / `AsyncSoftReadWriteLock` holder record refresh |
| 10 | `CVE-2026-112909` | `GHSA-69hj-f68j-2879` | `filelock==4.1.0` | `4.2.1` | Unix `UnixFileLock` truncating existing regular file at lock path |
| 11 | `CVE-2026-112911` | `GHSA-9c4x-gm8v-wgc4` | `filelock==4.1.0` | `4.2.1` | File-backed state handling in `StrictSoftFileLock` / `SoftReadWriteLock` |
| 12 | `CVE-2026-112939` | `GHSA-rfpc-qcw5-3pc4` | `filelock==4.1.0` | `4.2.1` | Soft lock fallback behavior on `ENOSYS` |
| 13 | `CVE-2026-112915` | `GHSA-cwqr-hh33-gh44` | `filelock==4.1.0` | `4.2.1` | `ReadWriteLock` / `AsyncReadWriteLock` `PRAGMA journal_mode=MEMORY` |
| 14 | `CVE-2026-112935` | `GHSA-fq56-3cx3-fjxp` | `filelock==4.1.0` | `4.2.1` | Shared stale-lock break across soft lock classes |
| 15 | `CVE-2026-112912` | `GHSA-9j6q-wvj5-jgjg` | `filelock==4.1.0` | `4.2.1` | `raise_on_not_writable_file()` pre-attempt permission check |
| 16 | `CVE-2026-112908` | `GHSA-6627-m3xw-93mp` | `filelock==4.1.0` | `4.2.1` | `StrictSoftFileLock` / `AsyncStrictSoftFileLock` `mode` application |
| 17 | `CVE-2026-112941` | `GHSA-wfhq-q4j2-c37m` | `filelock==4.1.0` | `4.2.1` | `SoftReadWriteLock` / `AsyncSoftReadWriteLock` path name check |

*Note on Severity Fields:* `pip-audit --format json` outputs `id`, `aliases`, `fix_versions`, and `description`, and does not include CVSS severity labels in its JSON schema.

---

## 4. Runtime, Wheel, Sdist, and Gate 8 Audit Boundary Proof

Built release artifacts via `python -m build --outdir /tmp/p6b_dist .` in the Ubuntu `3.10.12` sandbox and inspected contents directly:
- **Wheel (`mdrap_core-6.0.8-py3-none-any.whl`):**
  - Unconditional runtime `Requires-Dist`: **none (`0`)**.
  - Optional metadata entry: `Requires-Dist: pip-audit<3.0.0,>=2.7.0; extra == "audit"`. Neither `CacheControl` nor `filelock` appears in `METADATA`, `requires.txt` core deps, `[dev]`, `[test]`, `[all]`, `[api]`, `[ui]`, `[feeds]`, `[config]`, or `[yaml]`.
  - Files inside `.whl` matching `filelock`, `cachecontrol`, `pip_audit`, or `requirements-audit`: **`[]` (0)**.
- **Source Distribution (`mdrap_core-6.0.8.tar.gz`, `119` files):**
  - Files matching `requirements*` or `filelock`: **`[]` (0)**.
- **Gate 8 Execution (`gate_dependency_vulnerability_scan()` on Ubuntu `3.10.12`):**
  - Application audit (`scanner.input == "requirements.txt"`): `36` dependencies scanned, **`0` vulnerabilities**, `exit_code == 0`.
  - Scanner audit (`audit_tool_environment.manifest == "requirements-audit.txt"`): `27` dependencies scanned, **`17` vulnerabilities** (`CVE-2026-112906`..`CVE-2026-112941`), `exit_code == 1`, `shipped_to_runtime == False`.
  - Neither `requirements-audit.txt` CVEs nor the CI `.[dev,audit]` environment are suppressed or hidden; the CI environment on Python `3.10` cannot be labeled vulnerability-free while `pip-audit` is installed there.

**Classification:** **ACCEPTED TOOLCHAIN RISK** (runtime/wheel/sdist artifacts are completely isolated and free of `filelock`, while Python `3.10` CI virtual environments installing `.[dev,audit]` carry `filelock==4.1.0` as scanner tooling).

---

## 5. Design Evaluation: Dedicated Python 3.11+ Scanner Environment (Not Implemented in Phase 6B)

To eliminate `filelock==4.1.0` even inside the CI runner environment while preserving Python 3.10 audit fidelity:
1. **Recommended Pattern:** Remove `.[audit]` from the `Python 3.10` dev/test install step (`pip install -e ".[dev]"`). In the Gate 8 step, resolve `requirements.txt` for target `Python 3.10` into a temporary frozen constraint/requirement file (e.g., via `pip install --dry-run --report` or `pip-compile`/`uv pip compile --python-version 3.10`) using the Python 3.10 interpreter, then invoke `pip-audit -r <frozen-py310.txt> --no-deps --disable-pip` from a **separate Python `>=3.11` scanner venv** (where `pip-audit` resolves `filelock>=4.2.1+`).
2. **Limitations / Tradeoffs:**
   - Running `pip-audit -r requirements.txt` *directly* inside Python `3.11+` without freezing Python `3.10` resolution first would miss `<3.11`-only markers (e.g., `tomli>=1.1.0; python_version < "3.11"`) or Python `3.10`-specific wheel versions.
   - Using `--no-deps` on a frozen Python-3.10 resolution requires CI network/resolver support to produce the transitive closure accurately before scanning.
   - Adds a second Python setup step in GitHub Actions for the `3.10` matrix leg.
