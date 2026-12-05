# Operations & Maintenance Guide

## Goal
Deploy, configure, monitor, and maintain MDRAP in production single-node environments, ensuring service health, crash-safe SQLite WAL backup and recovery, and zero silent data corruption.

## Prerequisites
- Python 3.10+
- Production host or container environment: Verified on Windows 11 (x86_64); Linux x86_64 (Ubuntu 22.04+) and macOS verification pending CI. Windows Server, Debian/RHEL, and ARM64 are unverified in local test runs.
- Core package and optional API dependencies installed: `pip install -e ".[api]"`

## Steps

### Step 1: Secure Configuration
Configure cryptographic environment variables before launching the service:

```bash
# Generate a cryptographically secure 32-byte salt
export MDRAP_API_KEY_SALT=$(python -c "import secrets; print(secrets.token_hex(16))")
export MDRAP_INITIAL_ADMIN_KEY="prod-admin-bootstrap-token"

# Optional path to system configuration file
export MDRAP_CONFIG_FILE="/etc/mdrap/mdrap.toml"
```

### Step 2: Launch the API Daemon
Start the production service listening on loopback or your private overlay network:

```bash
mdrap serve --host 127.0.0.1 --port 8000 --db /var/lib/mdrap/mdrap.db
```

### Step 3: Monitor Health & Liveness
Configure container orchestrators or monitoring agents to query the standardized health endpoints:

```bash
# Liveness probe (verifies process responsiveness)
curl -f http://127.0.0.1:8000/v1/liveness

# Readiness probe (verifies WAL write access and SQLite availability)
curl -f http://127.0.0.1:8000/v1/readiness

# Comprehensive health status
curl -s http://127.0.0.1:8000/v1/health
```

### Step 4: Scrape Prometheus Metrics
MDRAP exposes Prometheus-compatible metrics on `/metrics`:

```bash
curl -s http://127.0.0.1:8000/metrics
```

Key operational metrics include:
- `mdrap_events_ingested_total`: Total events received at the gateway.
- `mdrap_quality_invalid_total`: Count of quarantined invalid events.
- `mdrap_wal_fsync_duration_seconds`: Histogram of disk sync latency.
- `mdrap_shm_drop_count`: Counter for socket/ring backpressure evictions.

### Step 5: Online SQLite WAL Backup & Restore
Use the zero-downtime SQLite backup and integrity verification scripts rather than copying database files directly:

```bash
# Create an online backup with page and audit-chain verification
python scripts/backup.py --db /var/lib/mdrap/mdrap.db --out-dir /var/backups/mdrap/

# Restore atomically from a verified backup
python scripts/restore.py --backup /var/backups/mdrap/mdrap_backup_latest.db --db /var/lib/mdrap/mdrap.db
```

See the [Backup & Restore Guide](../backup-restore.md) for compression, retention, and disaster recovery details.

### Step 6: Run Environment Diagnostics
Execute the built-in diagnostic tool to verify compiler acceleration and hardware profile:

```bash
mdrap doctor --json
```

## Expected Output
```json
{
  "status": "HEALTHY",
  "native_c_accelerator": "COMPILED (AVX2/Native)",
  "storage_io": {
    "disk_sync_speed_mbps": 195.9,
    "fsync_latency_ms": 5.1
  }
}
```

## Infrastructure Sizing & Hardware Recommendations

| Workload Tier | Daily Events | CPU Cores | RAM | Storage Type | Recommended Instance |
|---|---|---|---|---|---|
| **Standard Evaluation** | < 5,000,000 | 4 cores | 8 GB | Standard SSD | AWS `c6i.xlarge` / GCP `c2-standard-4` |
| **Institutional Desk** | 5M – 50M *(upper bound scoped to isolated C kernel / hardware tiers)* | 8–16 cores | 32 GB | NVMe SSD | AWS `c6i.4xlarge` / GCP `c2-standard-16` |
| **High-Frequency Multi-Venue** | > 100,000,000 *(isolated C kernel / hardware-accelerated tiers)* | 32+ cores | 64 GB+ | Direct-Attached NVMe | Dedicated Bare-Metal with Linux kernel >= 6.0 |

- **Scope Note**: The `50M+` upper tiers reflect isolated native C kernel / hardware-accelerated scopes (`isolated-c-kernel`); single-process Python `FastQualityEngine.process_sbe_stream()` throughput is roughly **10M–13M EPS** (measured **9.0M–11.06M EPS** with per-call buffer allocation and **13.19M–13.87M EPS** with preallocated `out=` buffers on Windows 11 AMD64).

- **Filesystem**: `ext4` or `xfs` with `noatime` mount option recommended on Linux.
- **SQLite WAL**: Writes are batched using `executemany` with `PRAGMA synchronous = NORMAL`; NVMe drives keep checkpoints in single-digit milliseconds.

## Container Deployment (Docker Compose)

MDRAP runs as a self-hosted single-node sidecar with no external SaaS or database dependencies (`docker-compose.yml`, `Dockerfile`):

```bash
# Set required security variables in .env before starting
docker compose up -d
```

- Persistent data is stored in the `mdrap-data` Docker volume (`/data/mdrap.db`).
- The API binds loopback on the host (`127.0.0.1:8000:8000`) by default and exposes healthcheck `GET /v1/health`.

## TLS Termination via Reverse Proxy

To enable automated HTTPS and TLS 1.3 termination using the included `Caddyfile`:

1. Configure `DOMAIN` and `MDRAP_API_KEY_SALT` in `.env`:
   ```bash
   DOMAIN=mdrap.internal.firm.com
   ```
2. Start containers with the `tls` (or `production`) profile enabled:
   ```bash
   docker compose --profile tls up -d
   ```

Caddy provisions internal or public ACME certificates and proxies HTTP and WebSocket traffic to `mdrap-core:8000`.

## Environment Variables Reference

| Variable | Default | Purpose |
|---|---|---|
| `MDRAP_API_KEY_SALT` | *(required)* | Hex/secret salt (16+ chars) for API key hashing. |
| `MDRAP_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Host IP for API binding. |
| `MDRAP_PORT` | `8000` | Port for REST & WebSocket service. |
| `MDRAP_DB_PATH` | `data/mdrap.db` | Path to persistent SQLite database file. |
| `MDRAP_INITIAL_ADMIN_KEY` | *(auto-generated)* | Bootstrap master ADMIN API token on first boot. |
| `MDRAP_CORS_ORIGINS` | `""` | Allowed CORS origin domains (comma-separated). |
| `MDRAP_METRICS_AUTH` | `1` | Require authentication on `/metrics` endpoint. |
| `POLYGON_API_KEY` | `""` | API key for Polygon.io market data feed. |
| `DATABENTO_API_KEY` | `""` | API key for Databento market data feed. |
| `COINBASE_API_KEY` | `""` | API credentials for Coinbase market data feed. |
| `BINANCE_API_KEY` | `""` | API key for Binance WebSocket feed. |

## Troubleshooting
- **Error: `MDRAP_API_KEY_SALT must be set`**: The API server refuses to boot without a salt to prevent insecure token hashing. Export `MDRAP_API_KEY_SALT` with at least 16 characters.
- **SQLite Database Locked**: MDRAP configures SQLite WAL mode with a busy timeout. Ensure only one writer process connects to a given SQLite database file.

## Next Steps
- Review all configuration flags in the [Configuration Reference](../reference/config.md).
- Inspect command-line options in the [CLI Reference](../reference/cli.md).
