# Claims Verification & Manifest Provenance

MDRAP validates public test-count claims in [`README.md`](../README.md) and [`docs/status.md`](status.md) against [`audit/claims_manifest.json`](../audit/claims_manifest.json) via [`scripts/gen_claims.py`](../scripts/gen_claims.py) (`--check`) and [`scripts/claims_scanner.py`](../scripts/claims_scanner.py).

## 1. Manifest-Commit Contract

- **Canonical Identifier**: `audit/claims_manifest.json` must record a full 40-character lowercase Git SHA-1 object ID (`[0-9a-f]{40}`) in `"commit"`. Legacy short hashes (such as 7-character abbreviations), refs (`HEAD`), placeholder strings (`unknown`), and non-commit Git object IDs (`blob`, `tree`) are rejected.
- **Read-Only Ancestry Validation**: In `--check` mode, `gen_claims.py` does not require `manifest["commit"] == HEAD` (which cannot hold once the manifest itself is committed or followed by subsequent commits). Instead, it runs strictly read-only Git queries (`git rev-parse`, `git cat-file -t`, and `git merge-base --is-ancestor <commit> HEAD`) to prove that `manifest["commit"]` is an existing commit object in the repository's ancestry leading to `HEAD`.
- **Count Policy & Scope**: Baseline counts in `audit/claims_manifest.json` cover the core `tests/` suite executed with `-m "not slow and not network and not timing"`. `--check` enforces `failed == 0`, `errors == 0` (if present), and `passed` within the 50-test bucket corresponding to `"verified_claim"`, without comparing platform-sensitive `skipped`, `total`, or `deselected` counts. The external observer sidecar suite (`external_sidecar/mdrap_observer/tests/`) is tracked separately at **117 collected (96 test functions, parametrized)**.

## 2. Why CI Uses `fetch-depth: 0`

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) sets `fetch-depth: 0` on `actions/checkout@v4` in the `test` job. Default shallow checkouts (`fetch-depth: 1`) truncate repository history so `manifest["commit"]` (and its ancestry chain to `HEAD` or synthetic PR merge commits) can be absent locally. Because `gen_claims.py --check` explicitly fails when a shallow repository prevents establishing commit ancestry, full Git history (`fetch-depth: 0`) is mandatory in CI.

## 3. Merge-Commit-Only Rule for PRs Touching the Manifest

Pull requests that regenerate or rely on `audit/claims_manifest.json` **must be merged with "Create a merge commit"**. Squash-merging or rebasing onto `main` rewrites commits into new SHAs, leaving `manifest["commit"]` pointing at a pre-rebase or pre-squash commit that is missing or not an ancestor of `main` (`git merge-base --is-ancestor` exits `1`/`128`), which fails claims verification on `main`.

## 4. The 1,600 Bump Rule

`gen_claims.py` rounds `passed` down to a 50-test floor via `(passed // 50) * 50`. Under the current `"1,550+ core test suite passed cleanly"` claim, observed passing counts in the inclusive range `[1550, 1599]` pass `--check`. If core passing tests drop below `1,550` or reach `1,600` (`>= 1,600`), `--check` fails out-of-range and maintainers must explicitly regenerate the manifest (`python scripts/gen_claims.py`) and bump the documented `"1,550+"` claim in `README.md` and [`docs/status.md`](status.md) to `"1,600+"`.
