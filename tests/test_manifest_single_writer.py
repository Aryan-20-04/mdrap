"""Regression tests: scripts/gen_claims.py is the ONLY writer of the claims manifest.

Background: scripts/check.py used to rewrite audit/claims_manifest.json with a
different schema (``errors`` instead of ``deselected``), a 7-char commit taken from
``mdrap._version.__commit__`` and ``// 100`` rounding. Any manifest it produced
failed ``gen_claims.py --check``.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

import scripts.check as check
from mdrap import _version

_FULL_SHA1 = re.compile(r"[0-9a-f]{40}")
_REPO = Path(__file__).resolve().parent.parent

_JUNIT = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<testsuites><testsuite name="pytest" errors="0" failures="0" '
    'skipped="1" tests="4"></testsuite></testsuites>'
)


def test_consolidate_test_results_does_not_touch_claims_manifest(tmp_path, monkeypatch):
    """check.py must write TEST_RESULTS.json but never audit/claims_manifest.json."""
    repo = tmp_path / "repo"
    artifact_dir = repo / "audit" / "v5.3.0-remediation"
    artifact_dir.mkdir(parents=True)
    for name in ("core", "integration", "security", "differential"):
        (artifact_dir / f"junit_{name}_tests.xml").write_text(_JUNIT, encoding="utf-8")

    manifest = repo / "audit" / "claims_manifest.json"
    manifest.write_text('{"sentinel": true}', encoding="utf-8")
    before_bytes = manifest.read_bytes()
    before_mtime = manifest.stat().st_mtime_ns

    monkeypatch.setattr(check, "_REPO_ROOT", repo)
    monkeypatch.setattr(check, "_ARTIFACT_DIR", artifact_dir)

    check.consolidate_test_results()

    assert (artifact_dir / "TEST_RESULTS.json").exists()
    assert manifest.read_bytes() == before_bytes
    assert manifest.stat().st_mtime_ns == before_mtime


def test_consolidate_test_results_does_not_create_missing_manifest(
    tmp_path, monkeypatch
):
    """If no manifest exists, check.py must not invent one."""
    repo = tmp_path / "repo"
    artifact_dir = repo / "audit" / "v5.3.0-remediation"
    artifact_dir.mkdir(parents=True)

    monkeypatch.setattr(check, "_REPO_ROOT", repo)
    monkeypatch.setattr(check, "_ARTIFACT_DIR", artifact_dir)

    check.consolidate_test_results()

    assert not (repo / "audit" / "claims_manifest.json").exists()


@pytest.mark.skipif(
    shutil.which("git") is None or not (_REPO / ".git").exists(),
    reason="requires a git checkout with the git CLI available",
)
def test_detect_commit_returns_full_sha(monkeypatch):
    """__commit__ must be the full 40-hex SHA, never ``--short`` output."""
    monkeypatch.delenv("MDRAP_BUILD_COMMIT", raising=False)
    commit = _version._detect_commit()
    assert _FULL_SHA1.fullmatch(commit), f"expected 40-hex SHA, got {commit!r}"


def test_detect_commit_env_override_is_passed_through(monkeypatch):
    """Release builds may inject the SHA via MDRAP_BUILD_COMMIT."""
    sha = "a" * 40
    monkeypatch.setenv("MDRAP_BUILD_COMMIT", sha)
    assert _version._detect_commit() == sha
