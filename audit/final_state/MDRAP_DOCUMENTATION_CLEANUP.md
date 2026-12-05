# MDRAP — Controlled Documentation Inventory & Cleanup Report

**Date:** 2026-11-26  
**Baseline:** `main` @ `04dba772e76a15ce81f4b147de34706c2a1348a1`  
**Governance:** Strict compliance with Section 11 rules — zero modifications to code/tests/CI/packaging manifests, zero wildcard or recursive deletions, zero deletion of historical `audit/` evidence or modified/untracked files, zero commits.

---

## 1. Documentation Inventory Metrics

- **Total Tracked Non-Audit Documentation Files Inspected (`.md`, `.rst`, `.txt` excluding `audit/`, `.venv*`, `.git/`, `*.egg-info/`):** **`189`**
- **Unmodified Files Removed (` D ` unstaged):** **`5`**
- **Files Intentionally Retained:** **`184`** tracked non-audit docs + **all** historical `audit/` artifacts (`audit/observer/` `40` files, `audit/benchmark/` `108` files, `audit/v5.3.0-remediation/`, `audit/phase6/` `269` files, plus `audit/final_state/`).
- **SHA-256 Exact Duplicate Check Across `189` Files:** **`0` exact byte-for-byte duplicate files found.**

---

## 2. Exact Files Actually Deleted (`5` Files)

All `5` files were verified `tracked=True`, `git_status=''` (unmodified), with `0` references from `src/`, `tests/`, `scripts/`, `tools/`, `packaging`, `.github/`, or any surviving file:

| # | Deleted File Path | Size | Verification & Concrete Reason for Deletion | Surviving Home of Any Useful Context |
| :---: | :--- | :---: | :--- | :--- |
| **1** | `FINAL_V5_PRODUCTION_CERTIFICATION.md` | `10,554 B` | Obsolete v5.3.0 root banner (`Nov 10, 2026`, `d8e5db9`) falsely claiming `">>> PRODUCTION READY <<<"` and `"officially cleared for production deployment in live trading environments"`, contradicting current v6.0.8 read-only prototype governance; **`0` inbound references** across entire repo. | Historical v5.3.0 evidence preserved verbatim under [audit/v5.3.0-remediation/](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/v5.3.0-remediation) (`FINAL_VERIFICATION_REPORT.md`, `TEST_RESULTS.json`, etc.) & [history.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/history.md). |
| **2** | `FINAL_RELEASE_CHECKLIST.md` | `5,993 B` | Obsolete v5 checklist (`audit/v5-final-soak-certification`, `"Before initiating live trading..."`, `"1,735 passing tests"`) contradicted by current v6.0.8 prototype state; its sole repository reference was `FINAL_V5_PRODUCTION_CERTIFICATION.md:75` (deleted alongside it). | Pre-flight & audit trails preserved in `audit/v5.3.0-remediation/` and `history.md`. |
| **3** | `brag-output/brag-plan.md` | `1,274 B` | Generated `/brag` promotional video rubric scratch file claiming superseded metrics (`21M eps`, `47.5 ns`, `1,542 tests`) and referencing local video workflow scratch; **`0` inbound references** across codebase/CI/docs. | Kept `tools/demo/` demo assets (`mdrap_demo.gif`, `CLAIMS.md`, `SCRIPT.md`, `UNVERIFIED.md`) used by `README.md`; media binary files `brag.mp4`/`brag.jpg` untouched. |
| **4** | `brag-output/share-copy.txt` | `3,029 B` | Promotional X/Twitter, LinkedIn, and Reddit marketing post copy containing outdated claims (`"47 ns/tick"`, `"21M eps wire-to-SHM"`, `"1,542 passing unit tests"`); **`0` inbound references** across repo. | Not required; authoritative claims maintained in [README.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/README.md) & [docs/status.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/docs/status.md). |
| **5** | `docs/flow.md` | `3,637 B` | Documents removed `src/mdrap/research.py` (`https://www.sec.gov/...`) SEC EDGAR engine (`RESEARCH_DIR_EXISTS: False`, `0` matches for `research.py` or `sec.gov` in `src/`/`tests/`); `cmd_edgar` (`src/mdrap/cli/integrations.py:422`) explicitly prints `"SEC EDGAR research is out of core scope"`. **`0` inbound references**. | [integrations.py](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/src/mdrap/cli/integrations.py) preserves actual out-of-scope notice. |

*(Distinction Check: These `5` files were **actually deleted** via exact per-path removal leaving unstaged ` D ` entries in `git status --short`. No other files were deleted.)*

---

## 3. Intentionally Retained & Uncertain Candidates (`184` Tracked Non-Audit Docs + `audit/`)

| Directory / File Set | Count | Action | Rationale |
| :--- | :---: | :--- | :--- |
| **Root Core Project Docs** (`README.md`, `CHANGELOG.md`, `history.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `requirements.txt`, `requirements-audit.txt`) | `8` *(7 tracked + 1 untracked)* | **KEEP** | Essential entry points, version/release history, contributor/legal/security governance, CI/Gate 8/packaging consumers. (`CODE_OF_CONDUCT.md` & `SECURITY.md` are standard repository metadata.) |
| **`docs/*.md` Top-Level & Guides/Reference/Specs** (`36` remaining root `docs/*.md`, `docs/guides/*`, `docs/reference/*`, `docs/spec/*`, `docs/security/*`, `docs/legal/*`, `docs/extending/*`, `docs/operations/*`, `docs/product/*`, `docs/decisions/*`, `docs/development/*`, `docs/migration/*`, `docs/protocol/*`) | `~100` | **KEEP** | Referenced directly by `README.md`, `tools/check_docs.py` (`327` links, `5` doc-tests), `tests/test_docs_verification.py`, `tests/test_claims_verification.py`, or serve as current/reference/design-decision specs (`uncertain` historical items retained). |
| **`docs/v5/` (`20` files), `docs/internal/engineering/` (`docs/internal/engineering/defect-ledger.md` recreated; `claim-ledger.md` removed), `docs/internal/research/improvement_roadmap_research.md`, `docs/T0_TO_T1_JOURNEY.md`, `docs/verified-gap-report.md` (removed), `research/product-*.md`** | `38` | **KEEP** | Historical engineering phase reports, v5 architecture alternatives/analysis, T0–T1–T2 FPGA spike lessons, and revalidation ledgers containing unique technical rationale not identically preserved elsewhere. |
| **`business/phase3/` & `business/phase4/`** | `42` | **KEEP** | Unreferenced historical commercial/design-partner records; **uncertain/outside engineering pruning certainty**, intentionally left untouched per Section 11.5. |
| **`contrib/README.md`, `compat/README.md`, `packages/*/README.md`, `external_sidecar/mdrap_observer/README.md` (`MOD`)** | `9` | **KEEP** | Required package metadata for companion/sidecar wheels & Observer (`external_sidecar/mdrap_observer/README.md` is modified user work). |
| **`tools/demo/{CLAIMS,SCRIPT,UNVERIFIED}.md`, `demo/output/report_*.md`, `.github/*.md`** | `7` | **KEEP** | Supporting demo manifests paired with `tools/demo/mdrap_demo.gif` (linked from `README.md`), `.gitignore`-referenced demo output, and GitHub issue/PR templates. |
| **`audit/` (All Historical Audit Directories)** | All | **KEEP** | Protected audit evidence backing Phases 1–6D, benchmarks, v5.3.0 remediation, and `MDRAP_EVIDENCE_INDEX.md`. |

---

## 4. Post-Cleanup Reference & Repository Validation

Executed after deleting the `5` files:
1. `python tools/check_docs.py`: **EXIT `0`** — `[PASS] Version badge matches: 6.0.8`, `[PASS] Benchmark numbers in README match committed JSON (Native C: 43,673,843 EPS, Fanout 10: 624,648 EPS, Python: 13.9 µs)`, `[PASS] Verified 327 relative links`, `[PASS] Executed 5 doc-tests successfully`.
2. `pytest tests/test_docs_verification.py tests/test_claims_verification.py -v --tb=short`: **EXIT `0`** — **`13 passed, 1 warning in 2.59s`**.
3. `git status --short`: Confirmed **only** the exact `5` approved deletions (` D `) were removed; all `38` modified tracked files and all untracked files (`audit/observer/`, `audit/phase6/`, `audit/benchmark/`, `benchmarks/stage_c/`, `requirements-audit.txt`, `audit/final_state/`) remain preserved cleanly.

### Known Non-Blocking Documentation Observation (Not Modified Per Freeze Rules)
- Inside `audit/benchmark/BENCHMARK_REPORT.md` §1 vs §5 (`END_TO_END_RESULTS.md` §4), historical summary prose retains contradictory mention of `30-minute`/`2-hour` soaks vs `NOT RUN`. Historical audit reports are preserved read-only and this discrepancy is explicitly recorded in [MDRAP_PERFORMANCE_CHARACTERIZATION.md](file:///c:/Users/KIIT0001/Desktop/Projects/mdrap/audit/final_state/MDRAP_PERFORMANCE_CHARACTERIZATION.md).
