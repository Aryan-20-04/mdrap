# MDRAP Observer — Phase 5 Cross-Platform Build & ABI Validation Evidence

**Audit Date:** 2026-11-25  
**Source Baseline:** Branch `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1` (uncommitted Phase 4 changes; no source files modified in Phase 5)

---

## 1. Host & Target Platform Inventory

### 1.1 Control Host (Where Phase 5 Audit Was Orchestrated)
- **OS & Architecture:** `Microsoft Windows NT 10.0.26200.0`, `AMD64`
- **Python & Compiler:** `Python 3.13.1`, `gcc.exe (Rev2, Built by MSYS2 project) 14.2.0`
- **Git State:** Branch `main`, `HEAD` `04dba772e76a15ce81f4b147de34706c2a1348a1`; protected clean branch `maintenance/architecture-pruning-v608-clean` @ `38ec051e0958c2199268a03afb54f6f24b89cd58`

### 1.2 Ubuntu Linux x86_64 Execution Environment (WSL2 Isolated ext4 Sandbox `/var/tmp/mdrap_phase5`)
- **Kernel & Distro:** `Linux KIIT00001 6.18.58.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Tue Oct 27 00:24:11 UTC 2026 x86_64` — `Ubuntu 22.04.5 LTS`
- **Python & Test Venv:** `Python 3.10.12` (`/var/tmp/mdrap_u_venv/bin/python`, `pytest 9.2.0`, `Python.h` at `/usr/include/python3.10/Python.h`)
- **C Compiler:** `gcc (Ubuntu 11.4.0-1ubuntu1~22.04.3) 11.4.0`
- **Shared Memory Filesystem:** `none` on `/dev/shm` (`3.9G`, mode `1777` tmpfs)

### 1.3 macOS Environment
- **Status:** **`NOT TESTED`** — unavailable on local host (no macOS runner/VM present).

---

## 2. Ubuntu Linux x86_64 Build Output (`python src/mdrap/build_fastpath.py`)

Exact command executed in `/var/tmp/mdrap_phase5`:
```bash
/var/tmp/mdrap_u_venv/bin/python src/mdrap/build_fastpath.py
```

Observed output (`BUILD_EXIT=0`):
```text
[build] Compiling fastpath.c -> /var/tmp/mdrap_phase5/src/mdrap/_fastpath_native.so using gcc
[build] SUCCESS! Compiled /var/tmp/mdrap_phase5/src/mdrap/_fastpath_native.so (69,456 bytes)
[build] Compiling mdrap_core.c -> /var/tmp/mdrap_phase5/src/mdrap/mdrap-core using gcc
[build] SUCCESS! Compiled /var/tmp/mdrap_phase5/src/mdrap/mdrap-core (25,672 bytes)
[build] Compiling _fastpath_c.c -> /var/tmp/mdrap_phase5/src/mdrap/_fastpath_c.cpython-310-x86_64-linux-gnu.so using gcc
[build] SUCCESS! Compiled /var/tmp/mdrap_phase5/src/mdrap/_fastpath_c.cpython-310-x86_64-linux-gnu.so (91,648 bytes)
BUILD_EXIT=0
```

Compiled ELF binary inventory:
- `src/mdrap/_fastpath_native.so`: `69,456` bytes
- `src/mdrap/mdrap-core`: `25,672` bytes
- `src/mdrap/_fastpath_c.cpython-310-x86_64-linux-gnu.so`: `91,648` bytes

*(Windows working tree `src/mdrap/` was not overwritten; Ubuntu binaries were built and removed cleanly inside `/var/tmp/mdrap_phase5`.)*

---

## 3. Native Extension Import & SHM v3 ABI Verification (Ubuntu Linux x86_64)

Command executed:
```bash
PYTHONPATH=/var/tmp/mdrap_phase5/src:/var/tmp/mdrap_phase5 /var/tmp/mdrap_u_venv/bin/python - <<'PY'
import ctypes, mdrap.shm as s, mdrap.fastpath as f
...
PY
```

Observed results (`EXIT=0`):
- `Native HAS_FASTPATH`: `True`
- `Native _NATIVE_LIB`: `<CDLL '/var/tmp/mdrap_phase5/src/mdrap/_fastpath_native.so'>`
- `Native _C_EXT`: `<module 'mdrap._fastpath_c' from '/var/tmp/mdrap_phase5/src/mdrap/_fastpath_c.cpython-310-x86_64-linux-gnu.so'>`
- `Native has_native_shm`: `True`
- `VERSION`: `3`
- `HEADER_SIZE`: `128`
- `SLOT_SIZE`: `128`
- `PAYLOAD_STRUCT.size`: `120`
- `ctypes.sizeof(f.NativeShmSlotV3)`: `128`

Exact `NativeShmSlotV3` field offsets & sizes on Linux x86_64 (LP64 ABI, identical to Windows LLP64):
- `commit_seq`: `offset=0, size=8`
- `event_type`: `offset=8, size=1`
- `status`: `offset=9, size=1`
- `is_crossed`: `offset=10, size=1`
- `present`: `offset=11, size=1`
- `trunc`: `offset=12, size=1`
- `pad1`: `offset=13, size=3`
- `exchange_ts`: `offset=16, size=8`
- `ingest_ts`: `offset=24, size=8`
- `broadcast_ts`: `offset=32, size=8`
- `engine_us`: `offset=40, size=4`
- `pad2`: `offset=44, size=4`
- `price`: `offset=48, size=8`
- `size`: `offset=56, size=8`
- `bid`: `offset=64, size=8`
- `ask`: `offset=72, size=8`
- `bid_sz`: `offset=80, size=8`
- `ask_sz`: `offset=88, size=8`
- `symbol`: `offset=96, size=16`
- `source`: `offset=112, size=8`
- `pad3`: `offset=120, size=8`

---

## 4. macOS Build Evidence
- **Status:** **`NOT TESTED`** (macOS compiler/SDK/Darwin host unavailable).
