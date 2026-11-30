"""Claim Verification & Universal Quality Gate Tests (C-01 .. C-05).

Ensures documentation claims, version strings, architectural boundaries,
and generated test manifests are synchronized and truthful.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_c04_version_consistency():
    """Verify version is synchronized across code, configurations, and docs."""
    from mdrap._version import __version__

    assert __version__ == "6.0.8"

    compat_toml = (REPO_ROOT / "compat" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "6.0.8"' in compat_toml

    contrib_toml = (REPO_ROOT / "contrib" / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert 'version = "6.0.8"' in contrib_toml

    cargo_toml = (REPO_ROOT / "sdk" / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    assert (
        'version = "4.0.0"' in cargo_toml
        or 'version = "4.0.1"' in cargo_toml
        or 'version = "5.3.0"' in cargo_toml
    )


def test_c01_readme_and_manifest_alignment():
    """Verify README Mode A test count claim matches audit/claims_manifest.json."""
    manifest_file = REPO_ROOT / "audit" / "claims_manifest.json"
    if not manifest_file.exists():
        pytest.skip("audit/claims_manifest.json not yet generated")

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    verified_claim = manifest["verified_claim"]

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert verified_claim in readme, (
        f"README.md does not contain verified manifest claim: '{verified_claim}'"
    )


def test_c02_forbidden_claims_scan():
    """Scan documentation to ensure no unqualified distributed HA / consensus claims exist."""
    forbidden_unqualified = [
        re.compile(r"\bmulti-datacenter active-active\b", re.IGNORECASE),
        re.compile(r"\bbyzantine fault tolerant\b", re.IGNORECASE),
        re.compile(r"\bzero-loss distributed failover\b", re.IGNORECASE),
    ]

    docs_to_check = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "docs" / "status.md",
        REPO_ROOT / "docs" / "product" / "scope-and-guarantees.md",
    ]

    for doc_path in docs_to_check:
        if not doc_path.exists():
            continue
        text = doc_path.read_text(encoding="utf-8")
        for pattern in forbidden_unqualified:
            match = pattern.search(text)
            assert not match, (
                f"Found unqualified forbidden claim '{match.group(0)}' in {doc_path}"
            )


def test_c05_single_node_consensus_disclosure():
    """Verify consensus module is completely pruned from read-only core."""
    with pytest.raises(ModuleNotFoundError):
        import mdrap.consensus  # noqa: F401


def test_x01_call_site_review_record():
    """Verify zero eval, exec, pickle, shell=True, and non-test assert in src/ (X-01)."""
    disallowed_patterns = {
        "eval": re.compile(r"\beval\s*\("),
        "exec": re.compile(r"\bexec\s*\("),
        "pickle": re.compile(r"\bpickle\b"),
        "shell_true": re.compile(r"shell\s*=\s*True"),
        "assert": re.compile(r"^\s*assert\b"),
    }
    src_dir = REPO_ROOT / "src"
    violations = []
    for py_file in src_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8", errors="ignore")
        for line_no, line in enumerate(content.splitlines(), 1):
            for pat_name, pattern in disallowed_patterns.items():
                if pattern.search(line):
                    violations.append(
                        f"{py_file.name}:{line_no} [{pat_name}]: {line.strip()}"
                    )

    assert not violations, f"Found disallowed call sites in src/: {violations}"


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    if check and res.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed ({res.returncode}): {res.stdout}\n{res.stderr}"
        )
    return res


def _init_isolated_git_repo(repo_root: Path, commit_count: int = 1) -> list[str]:
    """Initialize an isolated Git repository with `commit_count` linear commits."""
    _git(repo_root, "init")
    _git(repo_root, "config", "user.email", "test@example.com")
    _git(repo_root, "config", "user.name", "MDRAP Test")

    commits: list[str] = []
    marker = repo_root / "REPO_MARKER.txt"
    for idx in range(1, commit_count + 1):
        marker.write_text(f"revision {idx}\n", encoding="utf-8")
        _git(repo_root, "add", "REPO_MARKER.txt")
        _git(repo_root, "commit", "-m", f"commit {idx}")
        commits.append(_git(repo_root, "rev-parse", "HEAD").stdout.strip())
    return commits


def _prepare_isolated_claims_fixture(
    tmp_path: Path,
    manifest_data: dict | None = None,
    *,
    init_git: bool = True,
    commit_count: int = 1,
) -> tuple[Path, list[str]]:
    """Create an isolated mini repo fixture for testing scripts/gen_claims.py --check."""
    tests_dir = tmp_path / "tests"
    docs_dir = tmp_path / "docs"
    audit_dir = tmp_path / "audit"
    tests_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    (tests_dir / "test_sample.py").write_text(
        "def test_one():\n    assert 1 + 1 == 2\n\n"
        "def test_two():\n    assert 2 + 2 == 4\n",
        encoding="utf-8",
    )
    (docs_dir / "status.md").write_text(
        "| **Mode A** | Isolated Fixture | 0+ core test suite passed cleanly | Verified |\n",
        encoding="utf-8",
    )
    commits = (
        _init_isolated_git_repo(tmp_path, commit_count=commit_count) if init_git else []
    )
    payload = (
        manifest_data
        if manifest_data is not None
        else _expected_fixture_manifest(commit=commits[-1] if commits else "a" * 40)
    )
    manifest_path = audit_dir / "claims_manifest.json"
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    # Pin an older deterministic mtime so any rewrite or touch is detectable
    os.utime(manifest_path, (1_700_000_000, 1_700_000_000))
    return manifest_path, commits


def _expected_fixture_manifest(commit: str = "a" * 40) -> dict:
    from mdrap._version import __version__

    return {
        "mdrap_version": __version__,
        "commit": commit,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 2,
            "skipped": 0,
            "deselected": 0,
            "failed": 0,
            "total": 2,
        },
        "verified_claim": "0+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }


def _snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _run_gen_claims_check_cli(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "gen_claims.py"),
            "--check",
            "--repo-root",
            str(tmp_path),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
    )


def test_gen_claims_check_leaves_manifest_bytes_and_mtime_unchanged(tmp_path):
    """A: gen_claims.py --check must not modify or touch an existing manifest."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_mismatch_fails_without_modifying_manifest(tmp_path):
    """B: Mismatched manifest fails nonzero in --check mode without repairing or rewriting."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    mismatched = _expected_fixture_manifest(commit=commits[-1])
    mismatched["test_counts"]["passed"] = 999
    mismatched["test_counts"]["total"] = 999
    mismatched["verified_claim"] = "950+ core test suite passed cleanly"
    manifest_path.write_text(json.dumps(mismatched, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_000, 1_700_000_000))

    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "mismatch" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_matching_manifest_succeeds_without_rewrite(tmp_path):
    """C: Valid manifest with distinct formatting and older timestamp passes cleanly unchanged."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    manifest = _expected_fixture_manifest(commit=commits[-1])
    # Write compact non-pretty JSON to ensure --check never normalizes formatting
    manifest_path.write_text(
        json.dumps(manifest, separators=(",", ":")), encoding="utf-8"
    )
    os.utime(manifest_path, (1_700_000_123, 1_700_000_123))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
    assert "(read-only)" in res.stdout
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_creates_no_unintended_files(tmp_path):
    """D: Check mode creates zero extra files, temp manifests, or reports in fixture root."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    before_tree = _snapshot_tree(tmp_path)

    res_match = _run_gen_claims_check_cli(tmp_path)
    assert res_match.returncode == 0, f"{res_match.stdout}\n{res_match.stderr}"
    assert _snapshot_tree(tmp_path) == before_tree

    # Also verify missing manifest fails without creating audit/claims_manifest.json or temp files
    manifest_path.unlink()
    before_missing_tree = _snapshot_tree(tmp_path)

    res_missing = _run_gen_claims_check_cli(tmp_path)
    assert res_missing.returncode != 0
    assert _snapshot_tree(tmp_path) == before_missing_tree


def test_gen_claims_check_ancestor_commit_different_from_head_succeeds(tmp_path):
    """Valid manifest referencing an ancestor commit different from HEAD passes without modifying manifest."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path, commit_count=3)
    ancestor_commit = commits[0]
    head_commit = commits[-1]
    assert ancestor_commit != head_commit

    manifest = _expected_fixture_manifest(commit=ancestor_commit)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_200, 1_700_000_200))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_current_head_commit_succeeds(tmp_path):
    """Valid manifest referencing current HEAD commit passes without modifying manifest."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path, commit_count=2)
    manifest = _expected_fixture_manifest(commit=commits[-1])
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_300, 1_700_000_300))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


@pytest.mark.parametrize(
    "bad_commit",
    [
        "unknown",
        "",
        "abc1234",
        "HEAD",
        "z" * 40,
        "A" * 40,
        "0" * 39,
        "0" * 41,
    ],
)
def test_gen_claims_check_invalid_commit_format_fails(tmp_path, bad_commit):
    """Malformed, non-SHA-1, or placeholder commit strings must fail without rewriting manifest."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    manifest = _expected_fixture_manifest(commit=bad_commit)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_400, 1_700_000_400))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "sha-1" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_missing_commit_object_fails(tmp_path):
    """Well-formed 40-char SHA-1 that does not exist in Git must fail without rewriting manifest."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    missing_sha = ("1" if commits[-1][0] != "1" else "2") + "0" * 39
    manifest = _expected_fixture_manifest(commit=missing_sha)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_500, 1_700_000_500))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "missing git commit" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_unrelated_commit_fails(tmp_path):
    """Existing commit object on an unrelated orphan history must fail ancestry check."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    main_branch = _git(tmp_path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    _git(tmp_path, "checkout", "--orphan", "unrelated-history")
    (tmp_path / "UNRELATED.txt").write_text("unrelated\n", encoding="utf-8")
    _git(tmp_path, "add", "UNRELATED.txt")
    _git(tmp_path, "commit", "-m", "unrelated root")
    unrelated_sha = _git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    _git(tmp_path, "checkout", "-f", main_branch)
    assert unrelated_sha != commits[-1]

    manifest = _expected_fixture_manifest(commit=unrelated_sha)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_600, 1_700_000_600))
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "not an ancestor" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_missing_git_history_fails(tmp_path):
    """Directory without .git repository metadata fails explicitly without modifying manifest."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path, init_git=False)
    before_bytes = manifest_path.read_bytes()
    before_mtime_ns = manifest_path.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "git history unavailable" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_shallow_history_limitation_fails(tmp_path):
    """Shallow clone missing manifest commit reports shallow-history limitation explicitly."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _, commits = _prepare_isolated_claims_fixture(upstream, commit_count=3)
    ancestor_commit = commits[0]

    # Set manifest in upstream commit c3 referencing ancestor c1, then shallow-clone depth=1
    manifest_in_upstream = upstream / "audit" / "claims_manifest.json"
    manifest_in_upstream.write_text(
        json.dumps(_expected_fixture_manifest(commit=ancestor_commit), indent=2),
        encoding="utf-8",
    )
    _git(
        upstream,
        "add",
        "tests/test_sample.py",
        "docs/status.md",
        "audit/claims_manifest.json",
    )
    _git(upstream, "commit", "-m", "commit manifest pointing to c1")

    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "--depth=1", upstream.as_uri(), str(shallow))
    assert (
        _git(shallow, "rev-parse", "--is-shallow-repository").stdout.strip().lower()
        == "true"
    )

    shallow_manifest = shallow / "audit" / "claims_manifest.json"
    os.utime(shallow_manifest, (1_700_000_700, 1_700_000_700))
    before_bytes = shallow_manifest.read_bytes()
    before_mtime_ns = shallow_manifest.stat().st_mtime_ns

    res = _run_gen_claims_check_cli(shallow)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "shallow" in combined.lower()
    assert shallow_manifest.read_bytes() == before_bytes
    assert shallow_manifest.stat().st_mtime_ns == before_mtime_ns


def _write_manifest_pinned(manifest_path: Path, payload: dict) -> tuple[bytes, int]:
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.utime(manifest_path, (1_700_000_800, 1_700_000_800))
    return manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns


def _write_count_fixture(
    tmp_path: Path,
    *,
    observed_passed: int,
    observed_skipped: int = 0,
    observed_failed: int = 0,
    manifest_payload: dict,
    doc_claim: str = "1,550+ core test suite passed cleanly",
) -> tuple[Path, bytes, int]:
    if not (tmp_path / ".git").exists():
        manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    else:
        manifest_path = tmp_path / "audit" / "claims_manifest.json"
    lines = [
        "import pytest",
        "",
        f"@pytest.mark.parametrize('i', range({observed_passed}))",
        "def test_ok(i):",
        "    assert True",
    ]
    if observed_skipped > 0:
        lines.extend(
            [
                "",
                f"@pytest.mark.parametrize('j', range({observed_skipped}))",
                "def test_skip(j):",
                "    pytest.skip('platform skip')",
            ]
        )
    if observed_failed > 0:
        lines.extend(
            [
                "",
                f"@pytest.mark.parametrize('k', range({observed_failed}))",
                "def test_fail(k):",
                "    assert False",
            ]
        )
    (tmp_path / "tests" / "test_sample.py").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    (tmp_path / "docs" / "status.md").write_text(
        f"| **Mode A** | Isolated Fixture | {doc_claim} | Verified |\n",
        encoding="utf-8",
    )
    before_bytes, before_mtime_ns = _write_manifest_pinned(
        manifest_path, manifest_payload
    )
    return manifest_path, before_bytes, before_mtime_ns


def test_gen_claims_check_main_short_commit_7492928_fails(tmp_path):
    """Regression for main's legacy 7-char short commit '7492928': fails with format error."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    manifest = _expected_fixture_manifest(commit="7492928")
    before_bytes, before_mtime_ns = _write_manifest_pinned(manifest_path, manifest)

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert "40-character lowercase git sha-1" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


@pytest.mark.parametrize(
    "object_spec,expected_kind",
    [("HEAD^{tree}", "tree"), ("HEAD:REPO_MARKER.txt", "blob")],
)
def test_gen_claims_check_non_commit_git_objects_rejected(
    tmp_path, object_spec, expected_kind
):
    """Tree and blob SHA-1 object IDs in manifest commit must be rejected cleanly."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    obj_sha = _git(tmp_path, "rev-parse", object_spec).stdout.strip()
    manifest = _expected_fixture_manifest(commit=obj_sha)
    before_bytes, before_mtime_ns = _write_manifest_pinned(manifest_path, manifest)

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert f"git {expected_kind} object, not a commit" in combined.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_rebased_old_commit_fails(tmp_path):
    """Manifest pointing at a pre-rebase feature SHA fails after rebase onto main."""
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    base_branch = _git(tmp_path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    _git(tmp_path, "checkout", "-b", "feature")
    (tmp_path / "FEATURE.txt").write_text("feature work\n", encoding="utf-8")
    _git(tmp_path, "add", "FEATURE.txt")
    _git(tmp_path, "commit", "-m", "feature commit")
    old_feature_sha = _git(tmp_path, "rev-parse", "HEAD").stdout.strip()

    _git(tmp_path, "checkout", base_branch)
    (tmp_path / "MAIN.txt").write_text("main advance\n", encoding="utf-8")
    _git(tmp_path, "add", "MAIN.txt")
    _git(tmp_path, "commit", "-m", "main commit")

    _git(tmp_path, "checkout", "feature")
    _git(tmp_path, "rebase", base_branch)
    rebased_sha = _git(tmp_path, "rev-parse", "HEAD").stdout.strip()
    assert rebased_sha != old_feature_sha
    assert old_feature_sha != commits[-1]

    manifest = _expected_fixture_manifest(commit=old_feature_sha)
    before_bytes, before_mtime_ns = _write_manifest_pinned(manifest_path, manifest)

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert (
        "not an ancestor" in combined.lower()
        or "missing git commit" in combined.lower()
    )
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_squash_merged_commit_fails(tmp_path):
    """Manifest pointing at pre-squash feature commit fails after squash merge onto main."""
    manifest_path, _ = _prepare_isolated_claims_fixture(tmp_path)
    base_branch = _git(tmp_path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

    _git(tmp_path, "checkout", "-b", "feature-squash")
    (tmp_path / "SQUASH_FEAT.txt").write_text("feature change\n", encoding="utf-8")
    _git(tmp_path, "add", "SQUASH_FEAT.txt")
    _git(tmp_path, "commit", "-m", "feature work before squash")
    feature_sha = _git(tmp_path, "rev-parse", "HEAD").stdout.strip()

    _git(tmp_path, "checkout", base_branch)
    _git(tmp_path, "merge", "--squash", "feature-squash")
    _git(tmp_path, "commit", "-m", "squash merge feature")
    assert _git(tmp_path, "rev-parse", "HEAD").stdout.strip() != feature_sha

    manifest = _expected_fixture_manifest(commit=feature_sha)
    before_bytes, before_mtime_ns = _write_manifest_pinned(manifest_path, manifest)

    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert (
        "not an ancestor" in combined.lower()
        or "missing git commit" in combined.lower()
    )
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_count_policy_in_bucket_and_old_schema_pass(tmp_path):
    """1553 vs 1580, skipped/total drift, and legacy manifest lacking deselected all pass --check."""
    from mdrap._version import __version__

    # Observed 1553 passed / 32 skipped vs existing legacy manifest (1580 passed / 25 skipped / errors=0, no deselected)
    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    old_style_manifest = {
        "mdrap_version": __version__,
        "commit": commits[-1],
        "generated_at": "2026-11-23T20:52:03.635747+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 1580,
            "skipped": 25,
            "failed": 0,
            "errors": 0,
            "total": 1605,
        },
        "verified_claim": "1,550+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }
    manifest_path, before_bytes, before_mtime_ns = _write_count_fixture(
        tmp_path,
        observed_passed=1553,
        observed_skipped=32,
        manifest_payload=old_style_manifest,
    )
    res_1553 = _run_gen_claims_check_cli(tmp_path)
    assert res_1553.returncode == 0, f"{res_1553.stdout}\n{res_1553.stderr}"
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns

    # Now flip: observed 1580 passed vs existing 1553 passed / 99 skipped / mismatched total
    flipped_dir = tmp_path / "flipped"
    flipped_dir.mkdir()
    _, flipped_commits = _prepare_isolated_claims_fixture(flipped_dir)
    flipped_manifest = {
        "mdrap_version": __version__,
        "commit": flipped_commits[-1],
        "generated_at": "2026-11-27T19:01:16+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 1553,
            "skipped": 99,
            "deselected": 7,
            "failed": 0,
            "total": 9999,
        },
        "verified_claim": "1,550+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }
    f_path, f_bytes, f_mtime = _write_count_fixture(
        flipped_dir,
        observed_passed=1580,
        observed_skipped=10,
        manifest_payload=flipped_manifest,
    )
    res_1580 = _run_gen_claims_check_cli(flipped_dir)
    assert res_1580.returncode == 0, f"{res_1580.stdout}\n{res_1580.stderr}"
    assert f_path.read_bytes() == f_bytes
    assert f_path.stat().st_mtime_ns == f_mtime


@pytest.mark.parametrize("bad_passed", [1549, 1600])
def test_gen_claims_check_count_policy_out_of_bucket_fails(tmp_path, bad_passed):
    """passed=1549 and passed=1600 must both fail when manifest claims '1,550+'."""
    from mdrap._version import __version__

    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    manifest = {
        "mdrap_version": __version__,
        "commit": commits[-1],
        "generated_at": "2026-11-27T19:01:16+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 1553,
            "skipped": 0,
            "deselected": 0,
            "failed": 0,
            "total": 1553,
        },
        "verified_claim": "1,550+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }
    manifest_path, before_bytes, before_mtime_ns = _write_count_fixture(
        tmp_path,
        observed_passed=bad_passed,
        manifest_payload=manifest,
    )
    res = _run_gen_claims_check_cli(tmp_path)
    assert res.returncode != 0
    combined = f"{res.stdout}\n{res.stderr}"
    assert str(bad_passed) in combined
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns


def test_gen_claims_check_count_policy_failed_and_errors_nonzero_fail(tmp_path):
    """failed=1 in observed suite and errors=1 in existing manifest both fail --check."""
    from mdrap._version import __version__

    manifest_path, commits = _prepare_isolated_claims_fixture(tmp_path)
    clean_manifest = {
        "mdrap_version": __version__,
        "commit": commits[-1],
        "generated_at": "2026-11-27T19:01:16+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 1553,
            "skipped": 0,
            "failed": 0,
            "errors": 1,
            "total": 1553,
        },
        "verified_claim": "1,550+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }
    manifest_path, before_bytes, before_mtime_ns = _write_count_fixture(
        tmp_path,
        observed_passed=1553,
        manifest_payload=clean_manifest,
    )
    res_err = _run_gen_claims_check_cli(tmp_path)
    assert res_err.returncode != 0
    combined_err = f"{res_err.stdout}\n{res_err.stderr}"
    assert "errors" in combined_err.lower()
    assert manifest_path.read_bytes() == before_bytes
    assert manifest_path.stat().st_mtime_ns == before_mtime_ns

    # Now test observed failed=1
    fail_dir = tmp_path / "obs_fail"
    fail_dir.mkdir()
    _, fail_commits = _prepare_isolated_claims_fixture(fail_dir)
    ok_manifest = {
        "mdrap_version": __version__,
        "commit": fail_commits[-1],
        "generated_at": "2026-11-27T19:01:16+00:00",
        "install_command": "pip install -e .",
        "test_counts": {
            "passed": 1553,
            "skipped": 0,
            "failed": 0,
            "total": 1553,
        },
        "verified_claim": "1,550+ core test suite passed cleanly",
        "scope": "Single-Node Process & IPC (Mode A)",
    }
    f_path, f_bytes, f_mtime = _write_count_fixture(
        fail_dir,
        observed_passed=1553,
        observed_failed=1,
        manifest_payload=ok_manifest,
    )
    res_fail = _run_gen_claims_check_cli(fail_dir)
    assert res_fail.returncode != 0
    assert f_path.read_bytes() == f_bytes
    assert f_path.stat().st_mtime_ns == f_mtime


def test_compare_manifests_count_policy_and_missing_keys_unit():
    """Unit test for compare_manifests(): range [1550, 1599], failed/errors, and missing keys."""
    from mdrap._version import __version__
    from scripts.gen_claims import compare_manifests

    sha = "a" * 40

    def _base(
        passed: int,
        *,
        failed: int = 0,
        errors: int | None = None,
        deselected: int | None = 29,
    ) -> dict:
        counts: dict = {
            "passed": passed,
            "skipped": 32,
            "failed": failed,
            "total": passed + 32 + failed,
        }
        if deselected is not None:
            counts["deselected"] = deselected
        if errors is not None:
            counts["errors"] = errors
        return {
            "mdrap_version": __version__,
            "commit": sha,
            "generated_at": "2026-11-27T19:01:16+00:00",
            "install_command": "pip install -e .",
            "test_counts": counts,
            "verified_claim": "1,550+ core test suite passed cleanly",
            "scope": "Single-Node Process & IPC (Mode A)",
        }

    # 1553 vs 1580, differing skipped/total, lacking deselected -> clean pass
    assert compare_manifests(_base(1553), _base(1580, errors=0, deselected=None)) == []

    # 1549 and 1600 with verified_claim '1,550+' -> fail naming range [1550, 1599]
    errs_low = compare_manifests(_base(1549), _base(1553))
    assert any("passed" in e and "1549" in e and "[1550, 1599]" in e for e in errs_low)

    errs_high = compare_manifests(_base(1600), _base(1553))
    assert any("passed" in e and "1600" in e and "[1550, 1599]" in e for e in errs_high)

    # failed=1 and errors=1 fail cleanly
    errs_failed = compare_manifests(_base(1553), _base(1553, failed=1))
    assert any("failed" in e and "observed 1" in e for e in errs_failed)
    errs_errors = compare_manifests(_base(1553), _base(1553, errors=1))
    assert any("errors" in e and "observed 1" in e for e in errs_errors)

    # Missing keys in either manifest must never raise
    partial_a = {"test_counts": {"skipped": 5}}
    partial_b = {"mdrap_version": __version__}
    res_missing_a = compare_manifests(partial_a, partial_b)
    res_missing_b = compare_manifests(partial_b, {})
    assert isinstance(res_missing_a, list) and len(res_missing_a) > 0
    assert isinstance(res_missing_b, list) and len(res_missing_b) > 0
