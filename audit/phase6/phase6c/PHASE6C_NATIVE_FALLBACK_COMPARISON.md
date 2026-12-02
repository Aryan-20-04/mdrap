# MDRAP Phase 6C — Native vs Genuine Fallback & Cross-OS Comparison

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Platforms Compared:** Ubuntu `22.04.5 LTS` WSL2 (`Python 3.10.12`, `12` vCPUs) and Windows 11 (`AMD64`, `Python 3.13.1`)

---

## 1. Backend Verification Contract

For every run:
- **Genuine Fallback (`MDRAP_DISABLE_FASTPATH=1`):** Asserted `fp._NATIVE_LIB is None`, `fp._C_EXT is None`, `not fp.has_native_shm()`, and `not fp.is_available()`.
- **Native Mode (default):** Asserted `fp._NATIVE_LIB is not None`, `fp._C_EXT is not None`, `fp.has_native_shm()`, and `fp.is_available()`.

---

## 2. Summary Statistics Table (`n=20` per Clean Batch)

| Environment & Condition | Mode | Runs (`n`) | Probe `>= 50 ms` | Wall Median | Wall p95 | Wall Max | Process CPU Median / Max | Pytest Fails (`elapsed >= 0.05s`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Ubuntu WSL2 — Ordinary** | Genuine Fallback | `20` | `0 / 20` | `9.893 ms` | `16.861 ms` | `18.277 ms` | `9.522 ms` / `18.206 ms` | **`0 / 20`** (`0%`) |
| **Ubuntu WSL2 — Ordinary** | Native | `20` | `0 / 20` | `9.352 ms` | `12.044 ms` | `12.644 ms` | `9.176 ms` / `12.260 ms` | **`0 / 20`** (`0%`) |
| **Ubuntu WSL2 — 12x CPU Contention** | Genuine Fallback | `20` | `1 / 20` (`59.950 ms`) | `19.724 ms` | `41.548 ms` | `59.950 ms` | `17.815 ms` / `40.176 ms` | **`0 / 20`** (`0%`) |
| **Ubuntu WSL2 — 12x CPU Contention (early run)** | Native | `13` (stopped at `r13` fail) | `2 / 13` (`65.936 ms`) | `24.362 ms` | `51.745 ms` | `65.936 ms` | `23.638 ms` / `63.988 ms` | **`1 / 13`** (`r13 = 50.917 ms`) |
| **Ubuntu WSL2 — 12x CPU Contention (complete)** | Native | `20` | `2 / 20` (`72.989 ms`) | `30.500 ms` | `57.040 ms` | `72.989 ms` | `21.251 ms` / `37.850 ms` | **`3 / 20`** (`15%`: `75.591 ms`, `54.923 ms`, `50.319 ms`) |
| **Windows 11 — Ordinary** | Genuine Fallback | `20` | `0 / 20` | `7.590 ms` | `16.961 ms` | `17.830 ms` | `0.000 ms`* (`15.625 ms` max) | **`0 / 20`** (`0%`) |
| **Windows 11 — Ordinary** | Native | `20` | `0 / 20` | `7.020 ms` | `12.629 ms` | `14.576 ms` | `15.625 ms`* (`15.625 ms` max) | **`0 / 20`** (`0%`) |

*\*Note: Windows CPython `time.process_time()` / `time.thread_time()` updates in `15.625 ms` (1/64 s) clock-tick increments, producing quantized `0.0` or `0.015625` readings for sub-16 ms calls.*

---

## 3. Key Comparative Conclusions

1. **Parity Between Fallback & Native Uncontended:** On both Ubuntu WSL2 (`9.89 ms` vs `9.35 ms`) and Windows 11 (`7.59 ms` vs `7.02 ms`), genuine fallback and native modes exhibit essentially identical `render()` latencies (`< 0.6 ms` median difference), confirming `MDRAP_DISABLE_FASTPATH=1` adds no overhead to `PrometheusExporter`.
2. **Failure Reproduces in Native Mode Too:** Under 12-worker CPU contention on Ubuntu WSL2, **native mode failed real pytest runs (`1/13` in early batch, `3/20` in full batch, up to `75.591 ms` in pytest and `72.989 ms` in probe)** while fallback also exceeded `50 ms` once in the probe (`59.950 ms`). This rules out any fallback-specific defect.
3. **Process CPU vs Wall-Clock Time:** Under contention, Ubuntu wall-clock spikes come from a combination of `MagicMock` CPU execution (`18–40 ms` thread/process CPU) plus OS scheduling preemption delays (`wall - proc_cpu` up to `~35 ms`, e.g. `72.989 ms` wall vs `37.850 ms` proc_cpu in native contention run 18, and `51.745 ms` wall vs `25.181 ms` proc_cpu in early native contention run 10).
