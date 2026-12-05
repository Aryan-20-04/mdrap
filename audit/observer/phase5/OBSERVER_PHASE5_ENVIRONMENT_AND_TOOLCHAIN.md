# MDRAP Observer — Phase 5B Environment, Toolchain & Inventory Record

**Audit Date:** 2026-11-25

---

## 1. Repository & Control-Host State
- **Branch:** `main`
- **HEAD:** `04dba772e76a15ce81f4b147de34706c2a1348a1`
- **Protected Clean Release Branch:** `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58` (untouched)
- **Control Host OS / Toolchain:** Windows 11 (`Microsoft Windows NT 10.0.26200.0`, `AMD64`), Python `3.13.1`, GCC `14.2.0` (`MSYS2`)

### 1.1 Complete `git status --short` List
- **Modified Observer & SHM Remediation Files (Phase 2–4, unchanged during Phase 5/5B — 19 files):**
  - `M external_sidecar/mdrap_observer/README.md`
  - `M external_sidecar/mdrap_observer/observer/cli.py`
  - `M external_sidecar/mdrap_observer/observer/client.py`
  - `M external_sidecar/mdrap_observer/observer/dashboard.py`
  - `M external_sidecar/mdrap_observer/observer/exporter.py`
  - `M external_sidecar/mdrap_observer/observer/state.py`
  - `M external_sidecar/mdrap_observer/run_soak.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_adversarial.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_e2e.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_export.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_resilience.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_shm.py`
  - `M external_sidecar/mdrap_observer/tests/test_observer_state.py`
  - `M external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py`
  - `M src/mdrap/_fastpath_c.c`
  - `M src/mdrap/fastpath.c`
  - `M src/mdrap/fastpath.py`
  - `M src/mdrap/shm.py`
- **Unrelated / Test Side-Effect Files:**
  - `M tests/test_honest_benchmarks.py` *(pre-existing benchmark modification)*
  - `M audit/v5.3.0-remediation/DEPENDENCY_AUDIT.json` *(only `"scanned_at"` timestamp updated `2026-11-23T20:51:53` -> `2026-11-25T05:26:25` during Phase 4 Windows full-core Gate 8 run; untouched during Phase 5/5B)*
  - `?? audit/benchmark/...` & `?? benchmarks/stage_c/` *(pre-existing benchmark evidence)*
  - `?? audit/observer/` *(Phase 1–5B Observer audit reports & sample exports; Phase 5B updated only `audit/observer/phase5/`)*

---

## 2. Ubuntu 22.04 WSL2 Verification Environment Record
- **OS:** `Ubuntu 22.04.5 LTS` (Jammy Jellyfish)
- **Kernel & Architecture:** `Linux KIIT00001 6.18.58.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Tue Oct 27 00:24:11 UTC 2026 x86_64`
- **Python Interpreter:** `Python 3.10.12` (`/usr/bin/python3` -> `python3.10`; **no Python `3.11+` installed**)
- **C Compiler:** `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- **Java Runtime / Compiler:** `openjdk version "17.0.21.1"`, `javac 17.0.21.1`
- **Pytest:** `pytest 9.2.0`
- **Shared Memory Mount:** `/dev/shm` (`none`, `3.9G`, `1777` tmpfs; POSIX segments verified created with `0o600` and unlinked on `writer.close()`)
- **Virtualization Scope Disclaimer:** All Linux runs executed inside **Ubuntu 22.04.5 LTS under Windows WSL2** on isolated temporary `/var/tmp/` ext4 directories (subsequently cleaned up). **This is WSL2 evidence, not bare-metal Ubuntu hardware.**
- **macOS:** **`NOT TESTED`** (unavailable locally; zero macOS claims made).

---

## 3. Compiled Build Artifacts & Native/Fallback Identity Summary (Ubuntu WSL2)
- `build_fastpath.py` (`EXIT=0` in Ubuntu `/var/tmp/mdrap_phase5`):
  - `_fastpath_native.so`: `69,456` bytes
  - `mdrap-core`: `25,672` bytes
  - `_fastpath_c.cpython-310-x86_64-linux-gnu.so`: `91,648` bytes
- Native Backend Identity: `HAS_FASTPATH=True`, `_NATIVE_LIB=<CDLL .../_fastpath_native.so>`, `_C_EXT=<module 'mdrap._fastpath_c'>`, `has_native_shm()=True`
- Genuine Fallback Backend Identity (with `/var/tmp/mdrap_pyonly_hook/sitecustomize.py` blocking `_fastpath_c` when `MDRAP_DISABLE_FASTPATH=1`): `HAS_FASTPATH=False`, `_NATIVE_LIB=None`, `_C_EXT=None`, `has_native_shm()=False`
