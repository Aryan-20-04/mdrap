"""
MDRAP Central Platform Configuration Models and Defaults.

Defines typed configuration dataclasses (`QualityConfig`, `PlatformConfig`, etc.)
used across the engine, quality pipeline, and `mdrap.config_loader` (`mdrap.toml`).
Legacy `config.yaml` loading has been removed; use `mdrap config migrate` and
`mdrap.config_loader.load_config()` instead.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

__stability__ = "stable"


# ---------------------------------------------------------------------------
# Platform Configuration Defaults (Spec §26)
# ---------------------------------------------------------------------------
DEFAULT_STALENESS_THRESHOLD_S: float = 0.05
DEFAULT_PRICE_ANOMALY_STDDEV: float = 6.0
DEFAULT_PRICE_WINDOW: int = 50
DEFAULT_PRICE_MIN_SAMPLES: int = 20
DEFAULT_PRICE_RESEED_AFTER: int = 8
DEFAULT_PRICE_SIGMA_FLOOR_REL: float = 2e-4
DEFAULT_PRICE_RESEED_BAND_REL: float = 0.01
DEFAULT_MAX_FUTURE_SKEW_S: float = 1.0
DEFAULT_SEQ_JUMP_LIMIT: int = 1 << 24
DEFAULT_DEDUP_CACHE_SIZE: int = 200_000

DEFAULT_QUOTE_TTL_S: float = 2.0
DEFAULT_SILENCE_THRESHOLD_S: float = 2.0
DEFAULT_DEGRADATION_THRESHOLD: float = 0.90
DEFAULT_RECOVERY_THRESHOLD: float = 0.93
DEFAULT_STORAGE_BATCH_SIZE: int = 500
DEFAULT_RATE_LIMIT_PER_SEC: float = 20_000.0
DEFAULT_RATE_LIMIT_CAPACITY: float = 40_000.0


DEFAULT_REORDER_WINDOW_S: float = float(os.environ.get("MDRAP_REORDER_WINDOW_S", "0.0"))
DEFAULT_REORDER_MAX_SLOTS: int = int(os.environ.get("MDRAP_REORDER_SLOTS", "32"))

# Standard institutional asset-class profiles (Spec §7, config.yaml)
DEFAULT_ASSET_CLASSES: Dict[str, Dict[str, Any]] = {
    "crypto": {
        "staleness_threshold_s": 2.00,
        "price_anomaly_stddev": 6.0,
        "reorder_window_s": 0.100,
        "compensate_clock_skew": True,
        "max_future_skew_s": 2.0,
        "split_sequence_domains": True,
    },
    "equities": {"staleness_threshold_s": 0.25, "price_anomaly_stddev": 6.0},
    "commodities": {"staleness_threshold_s": 0.50, "allow_negative": True},
}


@dataclass
class QualityConfig:
    staleness_threshold_s: float = DEFAULT_STALENESS_THRESHOLD_S
    price_anomaly_stddev: float = DEFAULT_PRICE_ANOMALY_STDDEV
    price_window: int = DEFAULT_PRICE_WINDOW
    price_min_samples: int = DEFAULT_PRICE_MIN_SAMPLES
    price_reseed_after: int = DEFAULT_PRICE_RESEED_AFTER
    price_sigma_floor_rel: float = DEFAULT_PRICE_SIGMA_FLOOR_REL
    price_reseed_band_rel: float = DEFAULT_PRICE_RESEED_BAND_REL
    max_future_skew_s: float = DEFAULT_MAX_FUTURE_SKEW_S
    seq_jump_limit: int = DEFAULT_SEQ_JUMP_LIMIT
    dedup_cache_size: int = DEFAULT_DEDUP_CACHE_SIZE
    allow_negative: bool = False
    unseq_dup_status: str = "SUSPICIOUS"
    reorder_window_s: float = DEFAULT_REORDER_WINDOW_S
    reorder_max_slots: int = DEFAULT_REORDER_MAX_SLOTS
    session_policy: str = "strict"  # strict, session_marker, auto_detect
    compensate_clock_skew: bool = False
    split_sequence_domains: bool = False
    asset_classes: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def for_instrument(self, instrument_id: str) -> "QualityConfig":
        """Return a tailored QualityConfig instance with asset-class overrides applied."""
        inst = instrument_id.upper()
        # Detect asset class
        if any(c in inst for c in ("BTC", "ETH", "SOL", "DOGE", "XRP", "ADA", "USDT")):
            asset_type = "crypto"
        elif any(
            c in inst
            for c in (
                "AAPL",
                "MSFT",
                "NVDA",
                "TSLA",
                "AMZN",
                "GOOGL",
                "META",
                "SPY",
                "QQQ",
            )
        ):
            asset_type = "equities"
        elif any(
            c in inst
            for c in (
                "CL",
                "WTI",
                "NG",
                "BRENT",
                "CRUDE",
                "OIL",
                "GAS",
                "COMMODITY",
            )
        ):
            asset_type = "commodities"
        else:
            asset_type = "default"

        overrides = dict(self.asset_classes.get(asset_type, {}))
        if asset_type == "commodities" and "allow_negative" not in overrides:
            overrides["allow_negative"] = True

        if not overrides:
            return self

        return QualityConfig(
            staleness_threshold_s=float(
                overrides.get("staleness_threshold_s", self.staleness_threshold_s)
            ),
            price_anomaly_stddev=float(
                overrides.get("price_anomaly_stddev", self.price_anomaly_stddev)
            ),
            price_window=int(overrides.get("price_window", self.price_window)),
            price_min_samples=int(
                overrides.get("price_min_samples", self.price_min_samples)
            ),
            price_reseed_after=int(
                overrides.get("price_reseed_after", self.price_reseed_after)
            ),
            price_sigma_floor_rel=float(
                overrides.get("price_sigma_floor_rel", self.price_sigma_floor_rel)
            ),
            price_reseed_band_rel=float(
                overrides.get("price_reseed_band_rel", self.price_reseed_band_rel)
            ),
            max_future_skew_s=float(
                overrides.get("max_future_skew_s", self.max_future_skew_s)
            ),
            seq_jump_limit=int(overrides.get("seq_jump_limit", self.seq_jump_limit)),
            dedup_cache_size=int(
                overrides.get("dedup_cache_size", self.dedup_cache_size)
            ),
            allow_negative=bool(overrides.get("allow_negative", self.allow_negative)),
            unseq_dup_status=str(
                overrides.get("unseq_dup_status", self.unseq_dup_status)
            ),
            reorder_window_s=float(
                overrides.get("reorder_window_s", self.reorder_window_s)
            ),
            reorder_max_slots=int(
                overrides.get("reorder_max_slots", self.reorder_max_slots)
            ),
            compensate_clock_skew=bool(
                overrides.get("compensate_clock_skew", self.compensate_clock_skew)
            ),
            split_sequence_domains=bool(
                overrides.get("split_sequence_domains", self.split_sequence_domains)
            ),
            asset_classes=self.asset_classes,
        )


@dataclass
class BBOConfig:
    quote_ttl_s: float = DEFAULT_QUOTE_TTL_S


@dataclass
class WatchdogConfig:
    silence_threshold_s: float = DEFAULT_SILENCE_THRESHOLD_S
    degradation_threshold: float = DEFAULT_DEGRADATION_THRESHOLD
    recovery_threshold: float = DEFAULT_RECOVERY_THRESHOLD


@dataclass
class StorageConfig:
    batch_size: int = DEFAULT_STORAGE_BATCH_SIZE
    wal_mode: bool = True
    synchronous: str = "NORMAL"


@dataclass
class SecurityConfig:
    rate_limit_per_sec: float = DEFAULT_RATE_LIMIT_PER_SEC
    rate_limit_capacity: float = DEFAULT_RATE_LIMIT_CAPACITY
    require_hmac: bool = False
    audit_hash_algorithm: str = "sha256"


@dataclass
class DaemonConfig:
    host: str = "127.0.0.1"
    port: int = 9876
    require_auth: bool = False
    auth_token: str = ""


@dataclass
class FeedsConfig:
    default_provider: str = "crypto"
    mock_mode: bool = False
    max_queue_size: int = 50000
    polygon: Dict[str, Any] = field(default_factory=dict)
    databento: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ColumnarConfig:
    enabled: bool = True
    db_path: str = "data/mdrap.duckdb"
    parquet_dir: str = "data/parquet"
    threads: int = 4
    memory_limit: str = "2GB"


@dataclass
class PlatformConfig:
    quality: QualityConfig = field(default_factory=QualityConfig)
    bbo: BBOConfig = field(default_factory=BBOConfig)
    watchdog: WatchdogConfig = field(default_factory=WatchdogConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    daemon: DaemonConfig = field(default_factory=DaemonConfig)
    feeds: FeedsConfig = field(default_factory=FeedsConfig)
    columnar: ColumnarConfig = field(default_factory=ColumnarConfig)


def load_config(config_path: Optional[str] = None) -> PlatformConfig:
    """Removed legacy config.yaml loader; always fails loudly."""
    target = f" ({config_path})" if config_path else ""
    raise RuntimeError(
        f"mdrap.config.load_config(){target} and config.yaml loading have been removed. "
        "Migrate legacy YAML via `mdrap config migrate --file config.yaml --out mdrap.toml`, "
        "then load mdrap.toml using mdrap.config_loader.load_config()."
    )
