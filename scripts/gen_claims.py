#!/usr/bin/env python3
"""MDRAP Verifiable Claims & Test Manifest Generator (Phase A / Universal Plan).

Executes the baseline core test suite and generates an immutable, reproducible
claims record in audit/claims_manifest.json. Verifies that documentation claims
in README.md and docs/status.md trace to actual test outcomes.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FULL_SHA1_RE = re.compile(r"[0-9a-f]{40}")


def _run_git(
    repo_root: str | os.PathLike[str], *args: str
) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return None


def verify_commit_provenance(
    commit: Any,
    repo_root: str | os.PathLike[str] = _REPO_ROOT,
) -> str | None:
    """Validate manifest commit provenance via full SHA-1 format and Git ancestry.

    Returns None when valid, or a diagnostic error string when invalid or unverifiable.
    Strictly read-only: never fetches, checks out, resets, or mutates Git state.
    """
    if not isinstance(commit, str) or not _FULL_SHA1_RE.fullmatch(commit):
        return (
            "Field 'commit' must be a full 40-character lowercase Git SHA-1 identifier, "
            f"found {commit!r}"
        )

    root_path = Path(repo_root)
    if not (root_path / ".git").exists():
        return (
            f"Git history unavailable at {root_path} (.git not found); "
            f"cannot verify provenance of manifest commit {commit}"
        )

    head_res = _run_git(root_path, "rev-parse", "--verify", "HEAD^{commit}")
    if head_res is None or head_res.returncode != 0:
        return (
            "Git history unavailable: could not resolve current HEAD commit "
            f"to verify manifest commit {commit}"
        )
    resolved_head = head_res.stdout.strip()

    shallow_res = _run_git(root_path, "rev-parse", "--is-shallow-repository")
    is_shallow = (
        shallow_res is not None
        and shallow_res.returncode == 0
        and shallow_res.stdout.strip().lower() == "true"
    )

    obj_res = _run_git(root_path, "cat-file", "-t", commit)
    if obj_res is None or obj_res.returncode != 0 or obj_res.stdout.strip() != "commit":
        if is_shallow:
            return (
                f"Cannot verify ancestry for manifest commit {commit} against HEAD {resolved_head}: "
                "repository is a shallow clone with incomplete Git history; "
                "fetch full history (e.g. fetch-depth: 0)"
            )
        if obj_res is not None and obj_res.returncode == 0:
            return (
                f"Field 'commit' references a Git {obj_res.stdout.strip()} object, "
                f"not a commit: {commit}"
            )
        return f"Field 'commit' references a missing Git commit object: {commit}"

    anc_res = _run_git(root_path, "merge-base", "--is-ancestor", commit, resolved_head)
    if anc_res is None:
        return (
            f"Failed to run Git ancestry check for manifest commit {commit} "
            f"against HEAD {resolved_head}"
        )
    if anc_res.returncode == 0:
        return None
    if anc_res.returncode == 1:
        if is_shallow:
            return (
                f"Cannot verify ancestry for manifest commit {commit} against HEAD {resolved_head}: "
                "shallow repository history prevented establishing full commit ancestry"
            )
        return f"Field 'commit' ({commit}) is not an ancestor of current HEAD ({resolved_head})"
    if is_shallow:
        return (
            f"Cannot verify ancestry for manifest commit {commit} against HEAD {resolved_head}: "
            "shallow repository history is incomplete"
        )
    detail = (anc_res.stderr or anc_res.stdout or "").strip()
    return (
        f"Git ancestry verification failed for manifest commit {commit} "
        f"against HEAD {resolved_head}" + (f": {detail}" if detail else "")
    )


def get_git_commit(repo_root: str | os.PathLike[str] = _REPO_ROOT) -> str:
    root_path = Path(repo_root)
    if not (root_path / ".git").exists():
        return "unknown"
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root_path),
            capture_output=True,
            text=True,
            timeout=2,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return "unknown"


def run_test_count(
    repo_root: str | os.PathLike[str] = _REPO_ROOT, check_only: bool = False
) -> dict[str, Any]:
    """Execute pytest on the baseline suite and extract exact passed/skipped/deselected counts."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "tests/",
        "-m",
        "not slow and not network and not timing",
        "-q",
        "--tb=short",
    ]
    env = None
    if check_only:
        cmd.extend(["-p", "no:cacheprovider"])
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    res = subprocess.run(
        cmd, cwd=str(repo_root), capture_output=True, text=True, env=env
    )
    out = res.stdout + "\n" + res.stderr

    # Parse pytest summary line: e.g. "1404 passed, 25 skipped, 58 deselected"
    counts: dict[str, Any] = {
        "passed": 0,
        "skipped": 0,
        "deselected": 0,
        "failed": 0,
        "total": 0,
    }
    last_line = ""
    for line in out.splitlines():
        line = line.strip()
        if "passed" in line or "failed" in line:
            last_line = line

    passed_m = re.search(r"(\d+)\s+passed", last_line)
    if passed_m:
        counts["passed"] = int(passed_m.group(1))

    skipped_m = re.search(r"(\d+)\s+skipped", last_line)
    if skipped_m:
        counts["skipped"] = int(skipped_m.group(1))

    deselected_m = re.search(r"(\d+)\s+deselected", last_line)
    if deselected_m:
        counts["deselected"] = int(deselected_m.group(1))

    failed_m = re.search(r"(\d+)\s+failed", last_line)
    if failed_m:
        counts["failed"] = int(failed_m.group(1))

    counts["total"] = counts["passed"] + counts["skipped"] + counts["failed"]
    counts["_raw_output"] = out
    return counts


def build_claims_manifest(
    version: str,
    commit: str,
    counts: dict[str, Any],
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Calculate expected claims manifest content in memory without filesystem I/O."""
    passed = int(counts["passed"])
    rounded_baseline = (passed // 50) * 50
    claim_str = f"{rounded_baseline:,}+ core test suite passed cleanly"
    clean_counts = {
        key: value for key, value in counts.items() if not str(key).startswith("_")
    }
    return {
        "mdrap_version": version,
        "commit": commit,
        "generated_at": generated_at
        or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "install_command": "pip install -e .",
        "test_counts": clean_counts,
        "verified_claim": claim_str,
        "scope": "Single-Node Process & IPC (Mode A)",
    }


def _is_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _claim_passed_range(verified_claim: Any) -> tuple[int, int] | None:
    """Return inclusive [low, high] passed-count range parsed from '<N>+' in verified_claim."""
    if not isinstance(verified_claim, str):
        return None
    match = re.search(r"(?<!\d)(\d[\d,]*)\+", verified_claim)
    if not match:
        return None
    low = int(match.group(1).replace(",", ""))
    return low, low + 49


def _validate_counts_entry(
    label: str,
    counts: Any,
    claim_value: Any,
) -> list[str]:
    """Validate failed==0, errors==0, and passed within the verified_claim 50-test bucket."""
    if not isinstance(counts, dict):
        return [
            f"Field 'test_counts' ({label}) must be a mapping, found {type(counts).__name__}"
        ]

    errors: list[str] = []
    if "failed" not in counts:
        errors.append(
            f"Field 'test_counts.failed' ({label}) missing: observed <missing>, allowed 0"
        )
    else:
        failed_val = counts.get("failed")
        if not (_is_non_negative_int(failed_val) and failed_val == 0):
            errors.append(
                f"Field 'test_counts.failed' ({label}) mismatch: observed {failed_val!r}, allowed 0"
            )

    if "errors" in counts:
        errors_val = counts.get("errors")
        if not (_is_non_negative_int(errors_val) and errors_val == 0):
            errors.append(
                f"Field 'test_counts.errors' ({label}) mismatch: observed {errors_val!r}, allowed 0"
            )

    claim_range = _claim_passed_range(claim_value)
    if "passed" not in counts:
        allowed_desc = (
            f"integer in [{claim_range[0]}, {claim_range[1]}]"
            if claim_range is not None
            else "non-negative integer"
        )
        errors.append(
            f"Field 'test_counts.passed' ({label}) missing: observed <missing>, allowed {allowed_desc}"
        )
        return errors

    passed_val = counts.get("passed")
    if not _is_non_negative_int(passed_val):
        allowed_desc = (
            f"integer in [{claim_range[0]}, {claim_range[1]}]"
            if claim_range is not None
            else "non-negative integer"
        )
        errors.append(
            f"Field 'test_counts.passed' ({label}) invalid: observed {passed_val!r}, allowed {allowed_desc}"
        )
        return errors

    if isinstance(claim_value, str):
        rounded_baseline = (passed_val // 50) * 50
        if claim_range is None:
            errors.append(
                f"Field 'test_counts.passed' ({label}) unverifiable against verified_claim {claim_value!r}: "
                f"observed {passed_val}, allowed '<N>+' threshold matching bucket {rounded_baseline:,}+"
            )
        elif not _matches_doc_claim(claim_value, rounded_baseline) or not (
            claim_range[0] <= passed_val <= claim_range[1]
        ):
            errors.append(
                f"Field 'test_counts.passed' ({label}) out of range for verified_claim {claim_value!r}: "
                f"observed {passed_val}, allowed [{claim_range[0]}, {claim_range[1]}]"
            )

    return errors


_OPTIONAL_MANIFEST_FIELDS = frozenset({"platform_counts"})


def _validate_platform_counts(platform_counts: Any) -> list[str]:
    if not isinstance(platform_counts, dict):
        return [
            "Field 'platform_counts' must be a JSON object mapping platform keys to count records"
        ]
    errors: list[str] = []
    for plat, rec in sorted(platform_counts.items()):
        if not isinstance(rec, dict):
            errors.append(f"Field 'platform_counts.{plat}' must be a JSON object")
            continue
        failed_val = rec.get("failed", 0)
        if not (_is_non_negative_int(failed_val) and failed_val == 0):
            errors.append(
                f"Field 'platform_counts.{plat}.failed' mismatch: observed {failed_val!r}, allowed 0"
            )
        passed_val = rec.get("passed")
        if not _is_non_negative_int(passed_val):
            errors.append(
                f"Field 'platform_counts.{plat}.passed' invalid: observed {passed_val!r}, allowed non-negative integer"
            )
    return errors


def compare_manifests(
    expected: dict[str, Any],
    existing: dict[str, Any],
    repo_root: str | os.PathLike[str] | None = None,
) -> list[str]:
    """Compare expected in-memory claims manifest against parsed existing manifest."""
    mismatches: list[str] = []
    if not isinstance(expected, dict):
        return ["Expected manifest root JSON value must be an object"]
    if not isinstance(existing, dict):
        return ["Existing manifest root JSON value must be an object"]

    expected_keys = set(expected.keys()) - _OPTIONAL_MANIFEST_FIELDS
    existing_keys = set(existing.keys()) - _OPTIONAL_MANIFEST_FIELDS
    for missing in sorted(expected_keys - existing_keys):
        mismatches.append(f"Missing manifest field: {missing}")
    for extra in sorted(existing_keys - expected_keys):
        mismatches.append(f"Unexpected manifest field: {extra}")

    if "platform_counts" in existing:
        mismatches.extend(_validate_platform_counts(existing["platform_counts"]))

    generated_at = existing.get("generated_at")
    if not isinstance(generated_at, str) or not generated_at.strip():
        mismatches.append("Field 'generated_at' must be a non-empty timestamp string")

    for field in (
        "mdrap_version",
        "install_command",
        "verified_claim",
        "scope",
    ):
        if existing.get(field) != expected.get(field):
            mismatches.append(
                f"Field '{field}' mismatch: expected {expected.get(field)!r}, found {existing.get(field)!r}"
            )

    commit_val = existing.get("commit")
    if repo_root is not None:
        provenance_err = verify_commit_provenance(commit_val, repo_root=repo_root)
        if provenance_err:
            mismatches.append(provenance_err)
    elif not isinstance(commit_val, str) or not _FULL_SHA1_RE.fullmatch(commit_val):
        mismatches.append(
            "Field 'commit' must be a full 40-character lowercase Git SHA-1 identifier, "
            f"found {commit_val!r}"
        )

    expected_counts = expected.get("test_counts")
    existing_counts = existing.get("test_counts")
    target_claim = existing.get("verified_claim")
    if not isinstance(target_claim, str):
        target_claim = expected.get("verified_claim")

    mismatches.extend(_validate_counts_entry("expected", expected_counts, target_claim))
    mismatches.extend(
        _validate_counts_entry(
            "existing", existing_counts, existing.get("verified_claim")
        )
    )

    return mismatches


def _matches_doc_claim(current_claim: str, rounded_baseline: int) -> bool:
    plain_re = rf"(?<!\d){re.escape(str(rounded_baseline))}\+"
    comma_re = rf"(?<!\d){re.escape(f'{rounded_baseline:,}')}\+"
    return bool(
        re.search(plain_re, current_claim) or re.search(comma_re, current_claim)
    )


def main():
    parser = argparse.ArgumentParser(
        description="Generate and verify MDRAP test and claim manifests"
    )
    parser.add_argument(
        "--check", action="store_true", help="Validate claims against committed docs"
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Update README.md and status.md with generated counts",
    )
    parser.add_argument(
        "--repo-root",
        default=_REPO_ROOT,
        help="Repository root directory containing tests/, docs/, and audit/",
    )
    parser.add_argument(
        "--manifest-path",
        default=None,
        help="Optional path to claims_manifest.json (defaults to <repo-root>/audit/claims_manifest.json)",
    )
    parser.add_argument(
        "--emit-platform-summary",
        default=None,
        help="Optional output path to write a per-platform count summary JSON for CI artifact upload",
    )
    parser.add_argument(
        "--merge-platform-reports",
        default=None,
        help="Optional directory of per-platform summary JSON files to fold into manifest['platform_counts']",
    )
    args = parser.parse_args()

    if args.check and args.update:
        print("[ERROR] --check and --update are mutually exclusive.", file=sys.stderr)
        sys.exit(2)

    repo_root = os.path.abspath(args.repo_root)
    manifest_path = (
        os.path.abspath(args.manifest_path)
        if args.manifest_path
        else os.path.join(repo_root, "audit", "claims_manifest.json")
    )

    from mdrap._version import __version__

    commit = get_git_commit(repo_root)
    print(
        f"Running MDRAP test suite verification (v{__version__}, commit {commit[:8]})..."
    )
    counts = run_test_count(repo_root, check_only=args.check)
    print(
        f"Results: {counts['passed']} passed, {counts['skipped']} skipped, {counts['failed']} failed, {counts['deselected']} deselected"
    )

    raw_out = counts.pop("_raw_output", "")
    if counts["failed"] > 0:
        if raw_out:
            print(raw_out, file=sys.stderr)
        print(
            f"[ERROR] Test suite failed with {counts['failed']} failures! Cannot generate verified claims.",
            file=sys.stderr,
        )
        sys.exit(1)

    manifest = build_claims_manifest(__version__, commit, counts)
    if args.merge_platform_reports and os.path.isdir(args.merge_platform_reports):
        import glob

        merged_plats: dict[str, Any] = {}
        for p_file in sorted(
            glob.glob(
                os.path.join(args.merge_platform_reports, "**", "*.json"),
                recursive=True,
            )
        ):
            try:
                with open(p_file, "r", encoding="utf-8") as pf:
                    pdata = json.load(pf)
                plat_key = pdata.get("platform_key")
                plat_counts = pdata.get("test_counts")
                if isinstance(plat_key, str) and isinstance(plat_counts, dict):
                    merged_plats[plat_key] = plat_counts
            except Exception as exc:
                print(
                    f"[WARN] Skipping malformed platform summary {p_file}: {exc}",
                    file=sys.stderr,
                )
        if merged_plats:
            manifest["platform_counts"] = merged_plats

    if args.emit_platform_summary:
        import platform as _plat

        summary_dir = os.path.dirname(os.path.abspath(args.emit_platform_summary))
        if summary_dir:
            os.makedirs(summary_dir, exist_ok=True)
        plat_payload = {
            "platform_key": f"{sys.platform}-py{sys.version_info.major}.{sys.version_info.minor}-{_plat.machine()}",
            "commit": commit,
            "test_counts": manifest["test_counts"],
        }
        with open(
            args.emit_platform_summary, "w", encoding="utf-8", newline="\n"
        ) as sf:
            json.dump(plat_payload, sf, indent=2)
            sf.write("\n")

    rounded_baseline = (int(counts["passed"]) // 50) * 50
    claim_str = str(manifest["verified_claim"])

    if not args.check:
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
        print(f"Saved claims manifest to: {manifest_path}")
    else:
        if not os.path.exists(manifest_path):
            print(f"[FAIL] Claims manifest not found: {manifest_path}", file=sys.stderr)
            sys.exit(1)
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                existing_manifest = json.load(f)
        except Exception as exc:
            print(
                f"[FAIL] Failed to parse claims manifest {manifest_path}: {exc}",
                file=sys.stderr,
            )
            sys.exit(1)

        mismatches = compare_manifests(manifest, existing_manifest, repo_root=repo_root)
        if mismatches:
            print(
                f"[FAIL] Claims manifest mismatch against computed verification state ({manifest_path}):",
                file=sys.stderr,
            )
            for item in mismatches:
                print(f"  - {item}", file=sys.stderr)
            sys.exit(1)

    # Check or update docs/status.md or README.md
    status_path = os.path.join(repo_root, "docs", "status.md")
    readme_path = os.path.join(repo_root, "README.md")
    candidate_paths = [p for p in (status_path, readme_path) if os.path.exists(p)]

    mode_a_pattern = r"(\|\s*\*\*Mode A\*\*\s*\|\s*[^|]+\|\s*)([^|]+)(\|\s*[^|]+\|)"
    doc_content = ""
    target_path = None
    match = None
    for cand in candidate_paths:
        with open(cand, "r", encoding="utf-8") as f:
            cand_content = f.read()
        cand_match = re.search(mode_a_pattern, cand_content)
        if cand_match:
            target_path = cand
            doc_content = cand_content
            match = cand_match
            break

    if not match or target_path is None:
        print("[INFO] Mode A row not present in docs; skipping tabular row assertion.")
        print("[PASSED] Test count verified.")
        sys.exit(0)

    current_claim = match.group(2).strip()
    if args.check:
        if not _matches_doc_claim(current_claim, rounded_baseline):
            print(
                f"[FAIL] Claim mismatch in {os.path.basename(target_path)}: expected {rounded_baseline:,}+ in '{current_claim}'",
                file=sys.stderr,
            )
            sys.exit(1)
        print(
            f"[PASSED] Verified claims manifest for {claim_str} against {os.path.basename(target_path)} (read-only)."
        )
    elif args.update:
        new_doc = re.sub(mode_a_pattern, rf"\g<1>{claim_str} \g<3>", doc_content)
        with open(target_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_doc)
        print(f"Updated {os.path.basename(target_path)} Mode A row to: '{claim_str}'")


if __name__ == "__main__":
    main()
