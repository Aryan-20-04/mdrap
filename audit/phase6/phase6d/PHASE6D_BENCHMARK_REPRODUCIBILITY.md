# MDRAP Phase 6D — Benchmark Reproducibility Verification (`F-01`)

**Date:** 2026-11-26  
**Branch / HEAD:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Test Inspected:** `tests/test_honest_benchmarks.py::test_f01_benchmark_reproducibility` (`<= 35%` drift threshold retained unchanged)

---

## 1. Shared-Resource & Execution Inspection

- Inspected [tests/test_honest_benchmarks.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/tests/test_honest_benchmarks.py) (`L1–L243`) and [src/mdrap/engine.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/engine.py).
- `test_f01_benchmark_reproducibility` constructs a fresh `Engine()`, `SystemClock()`, and in-memory `RawEvent` batches, closing `engine` before exit (`L48-L111`). It uses **no** shared files, sockets, SHM segments, or global caches across tests.
- `Engine.step()` never imports or calls `fastpath`, `_NATIVE_LIB`, or `_C_EXT`; native and fallback runs execute identical Python code, sharing only the host OS CPU scheduler.

---

## 2. Ubuntu `22.04.5 LTS` WSL2 `10x2` Standalone Repetitions

### Genuine Fallback Mode (`MDRAP_DISABLE_FASTPATH=1`, `_NATIVE_LIB is None`, `_C_EXT is None`)

| Run | `p50s` (us) `[r0, r1, r2]` | Mean p50 (us) | Max Drift | `p99s` (us) | `/proc/loadavg` | `vmstat` (`r, in, cs, id, st`) | Pytest Duration / RC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `01` | `[21.815, 20.8645, 20.226]` | `20.9685` | `4.0370%` | `[63.5805, 67.6404, 57.1042]` | `1.05 0.83 0.40 1/322 1095` | `r=0 in=236 cs=148 id=100 st=0` | `0.168s` / `rc=0` |
| `02` | `[18.3145, 19.308, 17.7495]` | `18.4573` | `4.6088%` | `[67.9721, 45.5763, 38.2028]` | `1.05 0.83 0.40 1/320 1106` | `r=0 in=382 cs=384 id=100 st=0` | `0.172s` / `rc=0` |
| `03` | `[18.612, 18.113, 19.5675]` | `18.7642` | `4.2812%` | `[49.2597, 43.5236, 68.8188]` | `0.96 0.81 0.40 1/322 1119` | `r=0 in=180 cs=125 id=100 st=0` | `0.174s` / `rc=0` |
| `04` | `[19.1795, 19.0935, 17.168]` | `18.4803` | `7.1012%` | `[55.2366, 53.6167, 51.4496]` | `0.96 0.81 0.40 1/322 1130` | `r=0 in=223 cs=133 id=100 st=0` | `0.181s` / `rc=0` |
| `05` | `[17.7345, 18.215, 18.927]` | `18.2922` | `3.4705%` | `[65.8204, 42.8621, 55.0904]` | `0.97 0.82 0.40 1/322 1143` | `r=0 in=529 cs=294 id=100 st=0` | `0.167s` / `rc=0` |
| `06` | `[17.762, 16.963, 19.415]` | `18.0467` | `7.5822%` | `[60.8639, 59.6462, 55.6582]` | `0.97 0.82 0.40 1/302 1154` | `r=0 in=185 cs=108 id=100 st=0` | `0.158s` / `rc=0` |
| `07` | `[20.942, 19.7265, 17.9195]` | `19.5293` | `8.2432%` | `[56.1794, 65.4985, 49.196]` | `0.97 0.82 0.40 1/300 1165` | `r=0 in=289 cs=274 id=100 st=0` | `0.156s` / `rc=0` |
| `08` | `[18.8735, 21.2595, 18.687]` | `19.6067` | `8.4300%` | `[48.9814, 68.6933, 49.4136]` | `0.89 0.80 0.40 1/302 1178` | `r=0 in=182 cs=109 id=100 st=0` | `0.157s` / `rc=0` |
| `09` | `[17.788, 17.0995, 22.641]` | `19.1762` | `18.0684%` | `[43.1809, 48.4589, 61.4266]` | `0.89 0.80 0.40 1/302 1189` | `r=0 in=211 cs=133 id=100 st=0` | `0.161s` / `rc=0` |
| `10` | `[17.877, 18.7055, 17.284]` | `17.9555` | `4.1770%` | `[46.2752, 45.2461, 48.7615]` | `0.90 0.81 0.40 1/302 1202` | `r=0 in=217 cs=147 id=100 st=0` | `0.166s` / `rc=0` |

### Native Mode (`_NATIVE_LIB is not None`, `_C_EXT is not None`)

| Run | `p50s` (us) `[r0, r1, r2]` | Mean p50 (us) | Max Drift | `p99s` (us) | `/proc/loadavg` | `vmstat` | Pytest Duration / RC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `01` | `[17.7015, 17.6225, 20.771]` | `18.6983` | `11.0848%` | `[61.9922, 48.3257, 50.6954]` | `0.90 0.81 0.40 2/302 1214` | `r=0 id=100 st=0` | `0.163s` / `rc=0` |
| `02` | `[21.668, 19.615, 19.578]` | `20.2870` | `6.8073%` | `[57.9496, 48.2216, 54.4549]` | `0.90 0.81 0.40 1/300 1225` | `r=0 id=100 st=0` | `0.155s` / `rc=0` |
| `03` | `[18.0275, 18.802, 18.6045]` | `18.4780` | `2.4380%` | `[56.5035, 46.3314, 51.8843]` | `0.83 0.79 0.40 1/302 1238` | `r=0 id=100 st=0` | `0.157s` / `rc=0` |
| `04` | `[18.6425, 20.674, 20.5765]` | `19.9643` | `6.6210%` | `[51.5112, 104.3888, 48.7558]` | `0.83 0.79 0.40 1/300 1249` | `r=0 id=100 st=0` | `0.156s` / `rc=0` |
| `05` | `[21.6045, 21.123, 17.4775]` | `20.0683` | `12.9101%` | `[48.89, 47.9022, 40.4284]` | `0.84 0.80 0.40 1/302 1262` | `r=0 id=100 st=0` | `0.280s` / `rc=0` |
| `06` | `[20.386, 17.873, 17.315]` | `18.5247` | `10.0479%` | `[61.3751, 66.0255, 53.0652]` | `0.84 0.80 0.40 1/302 1273` | `r=0 id=100 st=0` | `0.151s` / `rc=0` |
| `07` | `[22.895, 21.22, 21.432]` | `21.8490` | `4.7874%` | `[66.7272, 60.9321, 90.6789]` | `0.85 0.80 0.41 1/302 1286` | `r=0 id=100 st=0` | `0.149s` / `rc=0` |
| `08` | `[17.857, 17.999, 17.0845]` | `17.6468` | `3.1866%` | `[61.5352, 62.5312, 44.05]` | `0.85 0.80 0.41 1/302 1297` | `r=0 id=100 st=0` | `0.151s` / `rc=0` |
| `09` | `[20.13, 21.441, 21.356]` | `20.9757` | `4.0317%` | `[93.7014, 62.6209, 60.6331]` | `0.85 0.80 0.41 1/302 1310` | `r=0 id=100 st=0` | `0.152s` / `rc=0` |
| `10` | `[19.415, 19.2555, 19.4435]` | `19.3713` | `0.5980%` | `[51.9383, 45.7033, 57.6295]` | `0.79 0.79 0.41 1/302 1321` | `r=0 id=100 st=0` | `0.185s` / `rc=0` |

---

## 3. Historical vs Final Full-Suite Comparison

- **Phase 6 full fallback outlier:** `40.15%` drift (`values: [19.3705, 18.3575, 33.0775]`)
- **Phase 6B full fallback:** **PASSED** (`0.331s`)
- **Phase 6C full fallback outlier:** `36.19%` drift (`values: [20.307, 33.1905, 19.615]`)
- **Phase 6D final full suites:**
  - Ubuntu final fallback (`rc=0`): **PASSED** (`0.347s` in JUnit XML)
  - Ubuntu final native (`rc=0`): **PASSED** (`0.646s` in JUnit XML)
  - Windows final fallback (`rc=0`): **PASSED** (`0.670s` in JUnit XML)
  - Windows final native (`rc=0`): **PASSED** (`0.573s` in JUnit XML)

**Root Cause & Classification:** **ENVIRONMENTAL LIMITATION** — prior full-suite outliers (`36.19%`–`40.15%`) were transient single-batch WSL2 VM CPU frequency/scheduler preemption spikes (`~33 us` vs `~18–20 us`), not a fallback execution-mode regression (`10/10` standalone fallback runs matched `10/10` native runs, and Phase 6D full suites passed cleanly).
