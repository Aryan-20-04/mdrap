# MDRAP Installation & Build Guide

This document details the installation options, build requirements, optional dependencies, companion packages, and Docker containerization workflows for MDRAP.

---

## 1. Installing MDRAP

`mdrap` distributes prebuilt native platform wheels for **Linux**, **Windows**, and **macOS** across Python **3.10–3.13** (`pip install mdrap` or via repository releases/source build). No local C compiler is required when installing a prebuilt platform wheel; source installs automatically fall back cleanly to pure Python with a clear warning if no compiler is available.

Python **3.10** or higher is required (tested up to Python 3.13).

---

## 2. Source Installation

To install MDRAP from a local git repository:

```bash
# Clone the repository
git clone https://github.com/Aryan-20-04/mdrap.git
cd mdrap

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\Activate.ps1

# Upgrade packaging tools
python -m pip install --upgrade pip setuptools wheel
```

### Installation Flavors & Extras

MDRAP core follows a **zero-mandatory-dependency** philosophy. The core normalization, quality engine, reconciliation, WAL writer, and basic CLI execute using only Python's standard library. Additional features are activated via optional extras:

| Extra | Dependencies Installed | Purpose |
| --- | --- | --- |
| `pip install -e .` | None (stdlib only) | Core normalization, validation, WAL storage, and baseline CLI. |
| `pip install -e .[api]` | `fastapi`, `uvicorn`, `httpx` | Production REST API and WebSocket streaming server (`mdrap serve`). |
| `pip install -e .[ui]` | `rich` | Rich terminal UI formatting and dashboards. |
| `pip install -e .[config]` | `pyyaml` | Deprecated optional YAML extra (`config.yaml` loader removed; use `mdrap.toml`). |
| `pip install -e .[feeds]` | `websockets` | Live public exchange WebSocket connectors. |
| `pip install -e .[all]` | `rich`, `websockets`, `fastapi`, `uvicorn`, `httpx`, `pyyaml` | Complete runtime features for development and production operations. |
| `pip install -e .[dev]` | `pytest`, `pytest-timeout`, `pytest-asyncio`, `pytest-cov`, `ruff`, `build`, `setuptools`, `wheel` | Test runner, linters, type checks, and wheel builders (`[audit]` adds `pip-audit`). |

---

## 3. Companion Packages & Sidecar Observer

Standalone companion packages reside under `packages/` (`mdrap-analytics`, `mdrap-audit`, `mdrap-enterprise`, `mdrap-options`, `mdrap-strategies`, `mdrap-contrib-vessel`) and remain decoupled from `mdrap` (`mdrap` never imports companion modules).

For real-time multi-venue feed monitoring, install the standalone read-only Observer sidecar in `external_sidecar/mdrap_observer/` (see [MDRAP Observer README](../external_sidecar/mdrap_observer/README.md)):

```bash
cd external_sidecar/mdrap_observer
pip install -e .
```

---

## 4. Native C Hot-Path Kernel Build

MDRAP includes an optional high-performance C kernel (`src/mdrap/fastpath.c`, `src/mdrap/mdrap_core.c`) providing:
- SIMD AVX2-accelerated SBE message decoding.
- Lock-free SPSC shared memory ring buffer with 64-byte cacheline alignment.
- Zero-copy microsecond event normalization and ring buffer publishing.

### Compiling the Native Extension

Compilation requires a platform C compiler (GCC or Clang on Linux/macOS, Microsoft Visual C++ Build Tools on Windows):

```bash
python build_fastpath.py
```

Upon successful compilation, the shared library (`_fastpath.so` or `_fastpath.pyd`) is placed into `src/mdrap/`.

### Pure Python Fallback & Parity Guarantee

Native compilation is strictly optional. If a C compiler is unavailable or if native execution is disabled via the environment variable:

```bash
export MDRAP_DISABLE_FASTPATH="1"  # PowerShell: $env:MDRAP_DISABLE_FASTPATH="1"
```

MDRAP automatically switches to the pure Python implementation with **100% numerical and behavioral parity**. All 15 quality checks, deduplication logic, and validation outcomes produce identical results regardless of whether native acceleration is enabled.

---

## 5. Docker Containerization

A multi-stage, hardened `Dockerfile` is included for containerized environments.

### Building the Docker Image

```bash
docker build -t mdrap:latest .
```

### Running the Container

The default container runs `mdrap serve` listening on port `8000`:

```bash
docker run -d \
  --name mdrap-instance \
  -p 8000:8000 \
  -e MDRAP_API_KEY_SALT="your-cryptographic-salt-min-16-chars" \
  -e MDRAP_INITIAL_ADMIN_KEY="admin-secret-key-token-here" \
  -v mdrap-data:/data \
  mdrap:latest
```

### Multi-Container Compose Setup

Using `docker-compose.yml`:

```bash
docker compose up -d
```

To enable the optional Caddy TLS reverse proxy profile:

```bash
docker compose --profile tls up -d
```

### Container Verification

Check container health status:

```bash
curl -f http://127.0.0.1:8000/v1/health
```

### Container & Self-Hosted Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MDRAP_HOST` | `127.0.0.1` | Host IP for API binding (`0.0.0.0` in Docker). |
| `MDRAP_PORT` | `8000` | Port for REST & WebSocket service. |
| `MDRAP_DB_PATH` | `data/mdrap.db` | Path to persistent SQLite database file. |
| `MDRAP_API_KEY_SALT` | *(required outside demo)* | Cryptographic salt (`>= 16` chars) for salted API key hashing. |
| `MDRAP_INITIAL_ADMIN_KEY` | *(optional)* | Bootstrap ADMIN API token on first boot. |
| `MDRAP_CORS_ORIGINS` | `""` | Allowed CORS origins (comma-separated). |
| `DOMAIN` | *(optional)* | Hostname for Caddy TLS reverse proxy (`docker compose --profile tls up -d`). |
