# MDRAP Release Checklist & Repository Protection Guide

Checklist for tagging, verifying, and shipping a clean `mdrap` release across Linux, Windows, and macOS.

---

## 1. Pre-Release Quality & Parity Gates

Run every gate cleanly on a **clean working tree** (`git status -sb`):

1. **Code Quality & Formatting**:
   ```bash
   python -m ruff format --check src/
   python -m ruff check src/
   python -m ruff check src/ tests/ scripts/ tools/ benchmarks/ --select F821,F822,E722,E402
   ```
2. **Import Graph & Rule Synchronization**:
   ```bash
   python scripts/verify_import_graph.py
   python tools/gen_reasons.py --check
   ```
3. **Documentation & Doc-Tests**:
   ```bash
   python -m pytest tests/test_docs_verification.py -v
   python tools/check_docs.py
   ```
4. **Full Core & Pure-Python Parity Suites**:
   ```bash
   python build_fastpath.py
   python -m pytest tests/ -v -p no:cacheprovider
   python -m pytest tests/ -m timing -v -p no:cacheprovider
   MDRAP_DISABLE_FASTPATH=1 python -m pytest tests/test_fastpath.py tests/test_multimarket_quality.py tests/test_platform_hardening.py -v
   ```
5. **Packaging & Wheel Matrix**:
   ```bash
   python scripts/verify_release_artifacts.py
   python -m pytest tests/test_wheel_binary_exclusion.py tests/test_packaging_single_source.py -v
   ```
6. **Per-OS Seeded Benchmarks (`seed=42`)**:
   ```bash
   python benchmarks/run_benchmarks.py --events 10000 --seed 42
   ```

---

## 2. GitHub Branch Protection & Merge-Commit Ruleset

Because [`scripts/gen_claims.py`](../scripts/gen_claims.py) enforces Git commit ancestry verification (`git merge-base --is-ancestor <manifest_commit> HEAD`), squashing or rebasing PR commits alters SHAs and breaks manifest provenance checks.

Configure GitHub **Settings -> Rules -> Rulesets -> New branch ruleset** targeting `main`:

1. **Enforcement status**: `Active`
2. **Require pull request before merging**: Enabled (`>= 1` approval recommended)
3. **Allowed merge methods**:
   - **Enable**: `Create a merge commit` **ONLY**
   - **Disable**: `Squash and merge`
   - **Disable**: `Rebase and merge`
4. **Require status checks to pass before merging**:
   - All `CI` matrix jobs (`ubuntu-latest`, `windows-latest`, `macos-latest` across Python `3.10`–`3.13`)
   - `wheels` native wheel build verification
   - **Advisory / Pending Promotion**: `Timing & Latency Threshold Suite` (`pytest tests/ -m timing`) runs visibly on every PR, but must **not** be added to required checks until it passes cleanly across at least 5 CI runs (it becomes a required status check once stable).
5. **Block force pushes & deletions**: Enabled on `main` (`fetch-depth: 0` already configured across workflows).

---

## 3. Dependency Hygiene & Stale Dependabot Cleanup

Scheduled dependency checks run automatically every Monday via [`.github/workflows/ci-latest-deps.yml`](../.github/workflows/ci-latest-deps.yml) (`pip-audit` + unpinned PyPI installs). Legacy open Dependabot branches created before switching to `ci-latest-deps.yml` can be pruned once verified:

- `origin/dependabot/github_actions/actions/checkout-7`
- `origin/dependabot/github_actions/actions/download-artifact-8`
- `origin/dependabot/github_actions/actions/setup-python-7`
- `origin/dependabot/github_actions/actions/upload-artifact-7`
- `origin/dependabot/github_actions/pypa/cibuildwheel-4.2.1`
- `origin/dependabot/pip/fastapi-gte-0.142.2-and-lt-1.0.0`
- `origin/dependabot/pip/openpyxl-gte-3.1.5-and-lt-4.0.0`
- `origin/dependabot/pip/psutil-gte-6.0.0-and-lt-8.0.0`
- `origin/dependabot/pip/pytest-asyncio-gte-0.23.0-and-lt-2.0.0`
- `origin/dependabot/pip/pytest-cov-gte-5.0.0-and-lt-8.0.0`
- `origin/dependabot/pip/pytest-gte-8.4.2-and-lt-10.0.0`
- `origin/dependabot/pip/pyyaml-gte-6.0.3-and-lt-7.0`
- `origin/dependabot/pip/rich-gte-13.0.0-and-lt-16.0.0`
- `origin/dependabot/pip/uvicorn-gte-0.54.0-and-lt-1.0.0`
- `origin/dependabot/pip/websockets-gte-12.0-and-lt-17.0`

---

## 4. Claims Manifest & Release Cut

1. Refresh [`audit/claims_manifest.json`](../audit/claims_manifest.json) ONLY via the single canonical writer after all tests & CI matrix runs succeed:
   ```bash
   python scripts/gen_claims.py --update
   python scripts/gen_claims.py --check
   ```
2. Update [`CHANGELOG.md`](../CHANGELOG.md) with measured per-OS metrics and PR links.
3. Bump `__version__` in [`src/mdrap/_version.py`](../src/mdrap/_version.py) and `pyproject.toml`, verify `README.md` version badge matches via `python tools/check_docs.py`, tag `vX.Y.Z`, and publish wheels from `.github/workflows/wheels.yml`.
