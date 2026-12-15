# MDRAP Consumer SDKs (`EXPERIMENTAL`)

**Stability tier: `EXPERIMENTAL`.**

These language-neutral SBE consumer SDK prototypes (C++, Java, Rust) stay in-tree
while the wire contract evolves. They are **not** packaged in `mdrap` Python
wheels, have no stability/ABI guarantee, and are not built as a mandatory part
of the Python release pipeline:

- `cpp/` — C++17 consumer header/source/example (compiled by `tests/test_phase3_sdk_conformance.py` only when `g++` is on `PATH`).
- `java/` — Java consumer source/example (compiled by `tests/test_phase3_sdk_conformance.py` when JDK is installed).
- `rust/` — Rust crate prototype (`Cargo.toml`, `src/`, `examples/`); currently not compiled or tested in pytest.
