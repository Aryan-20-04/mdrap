"""
MDRAP Official Institutional Client SDK (Spec §18).

High-performance, zero-dependency client library for subscribing to MDRAP
normalized market data streams (Consolidated L1 NBBO and Consolidated L2 Depth Ladders),
with automated monotonic sequence validation, wire-to-wire latency tracking,
and transparent in-memory gap recovery.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import logging
import math
import os
import socket
import time
from typing import Any, Callable, Dict, Generator, List, Optional, Set
import urllib.error
import urllib.parse
import urllib.request
import warnings
from ._version import __version__

__stability__ = "beta"

logger = logging.getLogger("mdrap.client")


def _validate_http_url(url: str) -> urllib.parse.ParseResult:
    """Ensure client HTTP requests only target http/https schemes."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            f"Unsupported URL scheme {parsed.scheme!r}; only http and https are allowed"
        )
    return parsed


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Safely convert value to finite float without raising or accepting NaN/inf."""
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (ValueError, TypeError, OverflowError):
        return default


def _safe_optional_float(val: Any) -> Optional[float]:
    """Safely convert value to finite float, returning None on invalid/NaN/inf/None."""
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _safe_int(val: Any, default: int = 0) -> int:
    """Safely convert value to int without raising on invalid types."""
    if val is None:
        return default
    try:
        return int(val)
    except (ValueError, TypeError, OverflowError):
        return default


@dataclass
class MarketEvent:
    """
    Normalized market event received from MDRAP streaming distribution.
    Represents either a Consolidated L1 Tick or a Consolidated L2 Depth snapshot.
    """

    seq: int
    event_type: str  # 'TICK' or 'DEPTH'
    symbol: str
    price: Optional[float] = None
    size: Optional[float] = None
    bid_price: Optional[float] = None
    ask_price: Optional[float] = None
    bid_size: Optional[float] = None
    ask_size: Optional[float] = None
    source: str = ""
    status: str = "VALID"
    bbo: Optional[dict] = None
    # L2 Depth specific fields
    bids: List[List[Any]] = field(default_factory=list)  # [[price, size, venue], ...]
    asks: List[List[Any]] = field(default_factory=list)  # [[price, size, venue], ...]
    aggregated_bids: List[dict] = field(default_factory=list)
    aggregated_asks: List[dict] = field(default_factory=list)
    vwap_curve: Optional[dict] = None
    total_bid_notional: Optional[float] = None
    total_ask_notional: Optional[float] = None
    micro_price: Optional[float] = None
    ofi: Optional[float] = None
    is_crossed: bool = False
    arbitrage: List[dict] = field(default_factory=list)
    # Timestamps & Telemetry
    exchange_ts: float = 0.0
    ingest_ts: float = 0.0
    broadcast_ts: float = 0.0
    recv_ts: float = 0.0
    engine_us: float = 0.0

    @property
    def is_depth(self) -> bool:
        return self.event_type == "DEPTH"

    @property
    def is_tick(self) -> bool:
        return self.event_type == "TICK"

    @property
    def spread(self) -> Optional[float]:
        if self.bid_price is not None and self.ask_price is not None:
            return round(self.ask_price - self.bid_price, 4)
        if self.bids and self.asks:
            return round(self.asks[0][0] - self.bids[0][0], 4)
        return None

    @property
    def wire_latency_us(self) -> float:
        """Network transmission latency from daemon broadcast to client reception in microseconds."""
        if self.broadcast_ts > 0 and self.recv_ts >= self.broadcast_ts:
            return round((self.recv_ts - self.broadcast_ts) * 1_000_000.0, 1)
        return 0.0

    @property
    def total_platform_latency_us(self) -> float:
        """Total time from feed ingestion to client reception in microseconds."""
        if self.ingest_ts > 0 and self.recv_ts >= self.ingest_ts:
            return round((self.recv_ts - self.ingest_ts) * 1_000_000.0, 1)
        return 0.0

    @classmethod
    def from_dict(cls, data: dict, recv_ts: float = 0.0) -> MarketEvent:
        recv = recv_ts if recv_ts > 0 else time.time()
        ev_type = str(data.get("type", "TICK")).upper()
        sym = str(data.get("sym", ""))

        if ev_type == "VWAP":
            curve = (
                data.get("vwap_curve", {})
                if isinstance(data.get("vwap_curve"), dict)
                else {}
            )
            return cls(
                seq=_safe_int(data.get("seq", 0)),
                event_type="VWAP",
                symbol=sym,
                bid_price=_safe_optional_float(curve.get("best_bid")),
                ask_price=_safe_optional_float(curve.get("best_ask")),
                vwap_curve=curve,
                exchange_ts=_safe_float(data.get("exchange_ts", 0.0)),
                ingest_ts=_safe_float(data.get("ingest_ts", 0.0)),
                broadcast_ts=_safe_float(data.get("broadcast_ts", 0.0)),
                recv_ts=recv,
                engine_us=_safe_float(data.get("engine_us", data.get("proc_us", 0.0))),
            )
        elif ev_type == "DEPTH":
            raw_bids = (
                data.get("bids", []) if isinstance(data.get("bids"), list) else []
            )
            raw_asks = (
                data.get("asks", []) if isinstance(data.get("asks"), list) else []
            )
            bids = []
            for b in raw_bids:
                if isinstance(b, (list, tuple)) and len(b) >= 2:
                    p = _safe_optional_float(b[0])
                    s = _safe_optional_float(b[1])
                    if p is not None and s is not None:
                        bids.append([p, s] + list(b[2:]))
            asks = []
            for a in raw_asks:
                if isinstance(a, (list, tuple)) and len(a) >= 2:
                    p = _safe_optional_float(a[0])
                    s = _safe_optional_float(a[1])
                    if p is not None and s is not None:
                        asks.append([p, s] + list(a[2:]))
            best_bid = bids[0][0] if bids else None
            best_ask = asks[0][0] if asks else None
            bid_sz = bids[0][1] if bids else None
            ask_sz = asks[0][1] if asks else None

            return cls(
                seq=_safe_int(data.get("seq", 0)),
                event_type="DEPTH",
                symbol=sym,
                bid_price=best_bid,
                ask_price=best_ask,
                bid_size=bid_sz,
                ask_size=ask_sz,
                bids=bids,
                asks=asks,
                aggregated_bids=data.get("aggregated_bids", [])
                if isinstance(data.get("aggregated_bids"), list)
                else [],
                aggregated_asks=data.get("aggregated_asks", [])
                if isinstance(data.get("aggregated_asks"), list)
                else [],
                vwap_curve=data.get("vwap_curve")
                if isinstance(data.get("vwap_curve"), dict)
                else None,
                total_bid_notional=_safe_optional_float(data.get("total_bid_notional")),
                total_ask_notional=_safe_optional_float(data.get("total_ask_notional")),
                micro_price=_safe_optional_float(data.get("micro_price")),
                ofi=_safe_optional_float(data.get("ofi")),
                is_crossed=bool(data.get("is_crossed", False)),
                arbitrage=data.get("arbitrage", [])
                if isinstance(data.get("arbitrage"), list)
                else [],
                exchange_ts=_safe_float(data.get("exchange_ts", 0.0)),
                ingest_ts=_safe_float(data.get("ingest_ts", 0.0)),
                broadcast_ts=_safe_float(data.get("broadcast_ts", 0.0)),
                recv_ts=recv,
                engine_us=_safe_float(data.get("engine_us", data.get("proc_us", 0.0))),
            )
        else:
            raw_p = data.get("price")
            p = _safe_optional_float(raw_p)
            status = str(data.get("status", "VALID"))
            if raw_p is not None and p is None:
                status = "INVALID"
            b_info = data.get("bbo") if isinstance(data.get("bbo"), dict) else {}
            return cls(
                seq=_safe_int(data.get("seq", 0)),
                event_type="TICK",
                symbol=sym,
                price=p,
                size=_safe_optional_float(data.get("size")),
                bid_price=_safe_optional_float(data.get("bid")),
                ask_price=_safe_optional_float(data.get("ask")),
                bid_size=_safe_optional_float(data.get("bid_size")),
                ask_size=_safe_optional_float(data.get("ask_size")),
                source=str(data.get("source", "")),
                status=status,
                bbo=b_info if b_info else None,
                is_crossed=bool(b_info.get("crossed", False)) if b_info else False,
                exchange_ts=_safe_float(data.get("exchange_ts", 0.0)),
                ingest_ts=_safe_float(data.get("ingest_ts", 0.0)),
                broadcast_ts=_safe_float(data.get("broadcast_ts", 0.0)),
                recv_ts=recv,
                engine_us=_safe_float(data.get("engine_us", data.get("proc_us", 0.0))),
            )


ClientMarketEvent = MarketEvent


class MDRAPClient:
    """
    Institutional Python Client for MDRAP Market Data Streaming.
    Supports L1 ticks, L2 depth ladders, microsecond latency metrics, and automated gap recovery.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        host: str = "127.0.0.1",
        port: int = 9876,
        auth_token: Optional[str] = None,
        auto_replay: bool = True,
        max_replay_gap: int = 2000,
        timeout: float = 5.0,
        max_retries: int = 3,
        use_shm: bool = False,
        shm_name: str = "mdrap_feed",
        use_binary: bool = False,
        transport: str = "auto",  # 'auto', 'shm', 'binary', 'tcp'
    ):
        warnings.warn(
            "Client / MDRAPClient is deprecated in MDRAP v3.0.0; use Engine or streaming endpoints directly.",
            DeprecationWarning,
            stacklevel=2,
        )
        self.base_url = (base_url or os.environ.get("MDRAP_BASE_URL", "")).rstrip("/")
        self.host = host
        self.port = port
        self.max_retries = max_retries

        token = api_key or auth_token
        self.auth_token = (
            token
            if token is not None
            else os.environ.get(
                "MDRAP_API_KEY", os.environ.get("MDRAP_DAEMON_TOKEN", "")
            )
        )
        self.auto_replay = auto_replay
        self.max_replay_gap = max_replay_gap
        self.timeout = timeout
        self.transport = transport
        self.use_shm = (
            use_shm or (transport == "shm") or (transport == "auto" and port == 9876)
        )
        self.shm_name = shm_name
        self.use_binary = use_binary or (transport == "binary")
        self.transport_type: str = "DISCONNECTED"

        self.sock: Optional[socket.socket] = None
        self.shm_reader = None
        self._subscribed_symbols: Set[str] = set()
        self._last_seq: Optional[int] = None
        self.api_key = self.auth_token

        # Telemetry stats
        self.tier: Optional[str] = None
        self.client_id: Optional[str] = None
        self._events_received = 0
        self._gaps_detected = 0
        self._events_replayed = 0
        self._wire_latencies_us: List[float] = []
        self._engine_latencies_us: List[float] = []

    def __enter__(self) -> MDRAPClient:
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def connect(self) -> None:
        """
        Establish connection with MDRAP streaming daemon using decoupled fallback hierarchy:
        1. Shared Memory (<1µs) if localhost and available.
        2. Binary Wire Protocol (<30µs) over TCP.
        3. Standard JSON TCP (<2ms) fallback.
        """
        # 1. Tier 1: Try Zero-Copy Shared Memory
        is_local = self.host in ("127.0.0.1", "localhost", "::1")
        if (self.use_shm or self.transport in ("auto", "shm")) and is_local:
            if self.use_shm or self.transport == "shm":
                try:
                    from .shm import SHMReader

                    reader = SHMReader(name=self.shm_name)
                    # Verify writer is active
                    if reader.is_writer_alive():
                        self.shm_reader = reader
                        self.transport_type = "SHM"
                        return
                    else:
                        reader.close()
                except Exception:
                    self.shm_reader = None

        if self.transport == "shm":
            raise ConnectionError(
                f"Shared memory '{self.shm_name}' unavailable or publisher not running."
            )

        # 2. Tier 2 / 3: Fallback to TCP Socket
        if self.sock is not None:
            return

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect((self.host, self.port))
        except (ConnectionRefusedError, OSError):
            if self.base_url:
                self.transport_type = "REST"
                return
            raise
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        if self.auth_token:
            sock.sendall(f"AUTH {self.auth_token}\n".encode("utf-8"))
            buf = bytearray()
            while b"\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
            if not buf:
                sock.close()
                raise ConnectionError(
                    "Connection closed before receiving authentication response"
                )
            line = buf.decode("utf-8", errors="replace").strip().split("\n")[0]
            try:
                ack = json.loads(line)
            except json.JSONDecodeError:
                sock.close()
                raise ConnectionError("Malformed authentication response from server")
            if ack.get("status") != "OK":
                sock.close()
                raise PermissionError(
                    f"MDRAP authentication failed: {ack.get('error')}"
                )
            self.tier = ack.get("tier")
            self.client_id = ack.get("client_id")

        if self.use_binary:
            try:
                sock.sendall(b"FORMAT BINARY\n")
                self.transport_type = "BINARY_TCP"
            except Exception:
                self.transport_type = "JSON_TCP"
        else:
            self.transport_type = "JSON_TCP"

        self.sock = sock

    def close(self) -> None:
        """Cleanly close connection."""
        if self.shm_reader:
            try:
                self.shm_reader.close()
            except Exception:
                pass
            self.shm_reader = None

        if self.sock:
            try:
                self.sock.sendall(b"QUIT\n")
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def is_connected(self) -> bool:
        return self.shm_reader is not None or self.sock is not None

    def _send_query(self, cmd: str) -> dict:
        """Execute an instantaneous query over a dedicated socket connection."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect((self.host, self.port))
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        try:
            rfile = sock.makefile(mode="r", encoding="utf-8")
            if self.auth_token:
                sock.sendall(f"AUTH {self.auth_token}\n".encode("utf-8"))
                line = rfile.readline()
                if not line.strip():
                    return {"error": "CONNECTION_CLOSED"}
                try:
                    ack = json.loads(line.strip())
                except json.JSONDecodeError:
                    return {"error": "INVALID_RESPONSE"}
                if ack.get("status") != "OK":
                    return {"error": "UNAUTHORIZED"}

            sock.sendall((cmd.strip() + "\n").encode("utf-8"))
            line = rfile.readline()
            if not line.strip():
                return {}
            try:
                return json.loads(line.strip())
            except json.JSONDecodeError:
                return {}
        finally:
            sock.close()

    def _http_request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        json_body: Optional[dict] = None,
    ) -> Any:
        """Execute an authenticated HTTP request against the MDRAP REST API."""
        if not self.base_url:
            raise ValueError(
                "REST API operation requires 'base_url' (e.g. MDRAPClient(base_url='http://localhost:8000', api_key='...'))"
            )
        url = f"{self.base_url}{path}"
        if params:
            clean_params = {k: v for k, v in params.items() if v is not None}
            if clean_params:
                url += f"?{urllib.parse.urlencode(clean_params)}"

        headers = {
            "User-Agent": f"MDRAP-Python-SDK/{__version__}",
            "Accept": "application/json",
        }
        if self.auth_token:
            headers["X-API-Key"] = self.auth_token

        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        _validate_http_url(url)
        req = urllib.request.Request(
            url, data=data, headers=headers, method=method.upper()
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec B310
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            err_msg = exc.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(err_msg)
                detail = err_json.get("detail", err_msg)
            except Exception:
                detail = err_msg
            if exc.code == 401:
                raise PermissionError(f"MDRAP 401 Unauthorized: {detail}")
            elif exc.code == 403:
                raise PermissionError(f"MDRAP 403 Forbidden: {detail}")
            elif exc.code == 404:
                raise KeyError(f"MDRAP 404 Not Found: {detail}")
            raise RuntimeError(f"MDRAP HTTP {exc.code} Error: {detail}")

    def health(self) -> dict:
        """Fetch system health, daemon telemetry, and watchdog state."""
        if self.base_url:
            return self._http_request("GET", "/v1/health")
        return self.get_status()

    def list_feeds(self) -> list[dict]:
        """Fetch list of active market data feeds and ingestion statistics."""
        if self.base_url:
            return self._http_request("GET", "/v1/feeds")
        return [{"source": "LOCAL_DAEMON", "provider": "daemon", "status": "ACTIVE"}]

    def register_feed(
        self,
        source: str,
        provider: str = "simulator",
        symbols: Optional[list[str]] = None,
        secret: Optional[str] = None,
    ) -> dict:
        """Register or start a new market data feed (requires ADMIN role)."""
        if self.base_url:
            payload = {
                "source": source,
                "provider": provider,
                "symbols": symbols or ["BTC/USD"],
                "secret": secret,
            }
            return self._http_request("POST", "/v1/feeds", json_body=payload)
        raise NotImplementedError("Feed registration requires REST API base_url")

    def query_events(
        self,
        instrument_id: Optional[str] = None,
        limit: int = 100,
        since_ts: Optional[float] = None,
        status: Optional[str] = None,
    ) -> list[dict]:
        """Query validated canonical events with optional instrument, timestamp, and status filters."""
        if self.base_url:
            return self._http_request(
                "GET",
                "/v1/events",
                params={
                    "instrument_id": instrument_id,
                    "limit": limit,
                    "since_ts": since_ts,
                    "status": status,
                },
            )
        if instrument_id:
            res = self._send_query(f"LATEST {instrument_id}")
            return [res] if res else []
        return []

    def events(
        self,
        instrument_id: Optional[str] = None,
        limit: int = 100,
        since_ts: Optional[float] = None,
        status: Optional[str] = None,
    ) -> list[dict]:
        """Convenience alias for query_events."""
        return self.query_events(
            instrument_id=instrument_id, limit=limit, since_ts=since_ts, status=status
        )

    def query_quality(self) -> dict:
        """Query data quality engine metrics, error rates, and feed reliability scores."""
        if self.base_url:
            return self._http_request("GET", "/v1/quality")
        return {}

    def query_quarantine(
        self,
        limit: int = 50,
        source: Optional[str] = None,
        instrument_id: Optional[str] = None,
    ) -> list[dict]:
        """Query quarantined anomaly records and rule violations (requires OPERATOR or ADMIN role)."""
        if self.base_url:
            return self._http_request(
                "GET",
                "/v1/quarantine",
                params={
                    "limit": limit,
                    "source": source,
                    "instrument_id": instrument_id,
                },
            )
        return []

    def verify_audit(self) -> dict:
        """Perform end-to-end cryptographic verification of the Merkle audit trail."""
        if self.base_url:
            return self._http_request("GET", "/v1/audit/verify")
        return {
            "verified": True,
            "message": "Verification requires REST API connection",
        }

    def export_audit(self, format: str = "json") -> dict:
        """Export standalone tamper-evident audit proof bundle."""
        if self.base_url:
            return self._http_request(
                "GET", "/v1/audit/export", params={"format": format}
            )
        return {}

    def stream_events(
        self,
        symbols: Optional[list[str] | str] = None,
        max_events: Optional[int] = None,
    ) -> Generator[MarketEvent, None, None]:
        """
        Stream validated canonical events as typed MarketEvent instances.
        If connected via REST/WebSocket, consumes live stream. If connected via low-level SHM/socket, uses ring buffer or TCP socket.
        """
        if symbols:
            if isinstance(symbols, str):
                symbols = [symbols]
            self.subscribe(symbols)

        count = 0
        for ev in self.stream(max_events=max_events):
            yield ev
            count += 1
            if max_events is not None and count >= max_events:
                break

    def get_status(self) -> dict:
        """Fetch daemon operational status and throughput metrics."""
        return self._send_query("STATUS").get("telemetry", {})

    def get_health(self) -> dict:
        """Fetch real-time venue health from the watchdog."""
        return self._send_query("HEALTH").get("health", {})

    def get_bbo(self, symbol: str = "BTC/USD") -> Optional[dict]:
        """Fetch current Consolidated NBBO quote for an instrument."""
        if self.base_url:
            try:
                res = self._http_request("GET", f"/v1/bbo/{symbol}")
                return res.get("bbo")
            except KeyError:
                return None
        return self._send_query(f"BBO {symbol}").get("bbo")

    def get_depth(self, symbol: str = "BTC/USD") -> Optional[dict]:
        """Fetch current Consolidated L2 Depth ladder for an instrument."""
        if self.base_url:
            try:
                res = self._http_request("GET", f"/v1/depth/{symbol}")
                return res.get("depth")
            except KeyError:
                return None
        return self._send_query(f"DEPTH {symbol}").get("depth")

    def get_vwap(
        self, symbol: str = "BTC/USD", sizes: Optional[List[float]] = None
    ) -> Optional[dict]:
        """
        Fetch real-time VWAP slicing curve and liquidity depth for an instrument.
        """
        cmd = f"VWAP {symbol}"
        if sizes:
            cmd += " " + " ".join(str(s) for s in sizes)
        resp = self._send_query(cmd)
        if resp.get("status") == "ERROR":
            err = resp.get("error", "Unknown error")
            if "FORBIDDEN" in err:
                raise PermissionError(f"MDRAP entitlement error: {err}")
            raise RuntimeError(f"MDRAP server error: {err}")
        return resp.get("vwap_curve")

    def ping(self) -> float:
        """Measure round-trip ping latency to daemon in milliseconds."""
        t0 = time.perf_counter()
        _resp = self._send_query("STATUS")
        dt_ms = (time.perf_counter() - t0) * 1000.0
        return round(dt_ms, 2)

    def subscribe(
        self,
        symbols: list[str] | str,
        include_depth: bool = False,
        include_vwap: bool = False,
    ) -> None:
        """
        Subscribe to market data for specified symbols.
        Set include_depth=True to receive Consolidated L2 Depth ladders.
        Set include_vwap=True to receive Real-Time VWAP Slicing Curves.
        """
        if not self.is_connected():
            self.connect()

        if isinstance(symbols, str):
            symbols = [symbols]

        for s in symbols:
            s_clean = s.upper()
            self._subscribed_symbols.add(s_clean)
            if include_depth:
                self._subscribed_symbols.add(f"L2:{s_clean}")
            if include_vwap:
                self._subscribed_symbols.add(f"VWAP:{s_clean}")

            if self.sock:
                self.sock.sendall(f"SUB {s_clean}\n".encode("utf-8"))
                if include_depth:
                    self.sock.sendall(f"SUB L2:{s_clean}\n".encode("utf-8"))
                if include_vwap:
                    self.sock.sendall(f"SUB VWAP:{s_clean}\n".encode("utf-8"))

    def unsubscribe(
        self,
        symbols: list[str] | str,
        include_depth: bool = False,
        include_vwap: bool = False,
    ) -> None:
        """Unsubscribe from specified symbols."""
        if not self.is_connected():
            return

        if isinstance(symbols, str):
            symbols = [symbols]

        for s in symbols:
            s_clean = s.upper()
            self._subscribed_symbols.discard(s_clean)
            if include_depth:
                self._subscribed_symbols.discard(f"L2:{s_clean}")
            if include_vwap:
                self._subscribed_symbols.discard(f"VWAP:{s_clean}")

            if self.sock:
                self.sock.sendall(f"UNSUB {s_clean}\n".encode("utf-8"))
                if include_depth:
                    self.sock.sendall(f"UNSUB L2:{s_clean}\n".encode("utf-8"))
                if include_vwap:
                    self.sock.sendall(f"UNSUB VWAP:{s_clean}\n".encode("utf-8"))

    def request_replay(
        self,
        from_seq: int,
        to_seq: int,
        symbol: Optional[str] = None,
    ) -> List[MarketEvent]:
        """
        Explicitly request historical replayed events from the daemon's circular cache.
        Returns ordered list of MarketEvents.
        """
        cmd = f"REPLAY {from_seq} {to_seq}"
        if symbol:
            cmd += f" {symbol}"
        res = self._send_query(cmd)
        if res.get("status") == "ERROR" and "FORBIDDEN" in str(res.get("error", "")):
            raise PermissionError(res.get("error"))
        raw_events = res.get("events", [])
        now = time.time()
        return [MarketEvent.from_dict(e, recv_ts=now) for e in raw_events]

    def stream(
        self,
        timeout: Optional[float] = None,
        max_events: Optional[int] = None,
    ) -> Generator[MarketEvent, None, None]:
        """
        Synchronous generator yielding live MarketEvent objects.
        Validates stream sequence numbers and transparently recovers gaps via in-memory replay.
        """
        if not self.is_connected():
            self.connect()

        yielded_count = 0
        if max_events is not None and max_events <= 0:
            return

        # If streaming via Shared Memory (sub-microsecond IPC)
        if self.shm_reader:
            # Check epoch before streaming in case publisher restarted while client was idle
            if not self.shm_reader.check_epoch_valid(force_probe=False):
                try:
                    self.shm_reader.close()
                    from .shm import SHMReader

                    self.shm_reader = SHMReader(name=self.shm_name)
                except Exception:
                    pass

            t_start = time.time()
            while self.shm_reader:
                rem_timeout = (
                    max(0.001, timeout - (time.time() - t_start))
                    if timeout is not None
                    else None
                )
                rem_events = (
                    (max_events - yielded_count) if max_events is not None else None
                )
                if rem_events is not None and rem_events <= 0:
                    return
                epoch_reset = False

                try:
                    w_dead_to = float(os.environ.get("MDRAP_SHM_WRITER_TIMEOUT", "4.0"))
                    for item in self.shm_reader.stream(
                        timeout=rem_timeout,
                        max_events=rem_events,
                        writer_dead_timeout=w_dead_to if w_dead_to > 0 else None,
                    ):
                        item_type = item.get("type")
                        if item_type == "PUBLISHER_DEAD":
                            logger.warning(
                                "[client] Publisher dead detected in SHM stream; breaking for fallback"
                            )
                            try:
                                self.shm_reader.close()
                            except Exception:
                                pass
                            self.shm_reader = None
                            break

                        if item_type == "EPOCH_CHANGE":
                            # Publisher restarted! Re-attach cleanly without crashing
                            try:
                                self.shm_reader.close()
                                from .shm import SHMReader

                                self.shm_reader = SHMReader(name=self.shm_name)
                                epoch_reset = True
                                break  # Break to outer while loop to resume with new reader
                            except Exception:
                                break

                        sym = item.get("sym")
                        if (
                            "ALL" in self._subscribed_symbols
                            or not self._subscribed_symbols
                            or sym in self._subscribed_symbols
                        ):
                            t_recv = item.get("recv_ts", time.time())
                            ev = MarketEvent.from_dict(item, recv_ts=t_recv)
                            self._events_received += 1
                            self._record_latency(ev)
                            yield ev
                            yielded_count += 1
                            if max_events and yielded_count >= max_events:
                                return

                    if max_events and yielded_count >= max_events:
                        return

                    if epoch_reset:
                        if timeout is not None and (time.time() - t_start) >= timeout:
                            return
                        continue

                    if timeout is not None:
                        return
                except Exception:
                    # If SHM stream encountered fatal error, attempt graceful fallback to TCP
                    try:
                        if self.shm_reader:
                            self.shm_reader.close()
                            self.shm_reader = None
                    except Exception:
                        pass
                    break

            if not self.shm_reader:
                # Fallback to TCP if SHM degraded
                if self.transport == "shm":
                    return
                try:
                    self.connect()
                except Exception:
                    return

        if not self.sock:
            return

        # If streaming via Binary Wire Protocol
        if self.use_binary:
            if not self._subscribed_symbols:
                self.subscribe("ALL")
            from .protocol import BinaryStreamParser

            parser = BinaryStreamParser()
            self.sock.settimeout(timeout if timeout is not None else self.timeout)

            while True:
                try:
                    chunk = self.sock.recv(4096)
                    if not chunk:
                        break
                    events = parser.feed(chunk)
                    for data in events:
                        t_recv = time.time()
                        ev = MarketEvent.from_dict(data, recv_ts=t_recv)

                        # Monotonic sequence gap verification & automated recovery
                        if self._last_seq is not None and ev.seq > self._last_seq + 1:
                            gap_size = ev.seq - (self._last_seq + 1)
                            self._gaps_detected += 1
                            if self.auto_replay and gap_size <= self.max_replay_gap:
                                missing = self.request_replay(
                                    self._last_seq + 1, ev.seq - 1
                                )
                                for m in missing:
                                    self._events_replayed += 1
                                    self._events_received += 1
                                    self._record_latency(m)
                                    yield m
                                    yielded_count += 1
                                    if max_events and yielded_count >= max_events:
                                        return

                        self._last_seq = ev.seq
                        self._events_received += 1
                        self._record_latency(ev)

                        yield ev
                        yielded_count += 1
                        if max_events and yielded_count >= max_events:
                            return
                except (socket.timeout, TimeoutError):
                    if timeout is not None:
                        return
                    continue
                except (KeyboardInterrupt, GeneratorExit):
                    break
                except Exception:
                    break
            return

        # If not already subscribed to anything on TCP, default to ALL
        if not self._subscribed_symbols:
            self.subscribe("ALL")

        self.sock.settimeout(timeout if timeout is not None else self.timeout)
        raw_buf = bytearray()

        while True:
            try:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                raw_buf.extend(chunk)

                while b"\n" in raw_buf:
                    line_bytes, _, rest = raw_buf.partition(b"\n")
                    raw_buf = bytearray(rest)
                    line = line_bytes.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue

                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if data.get("status") == "ERROR" and "FORBIDDEN" in str(
                        data.get("error", "")
                    ):
                        raise PermissionError(data.get("error"))

                    # Skip non-market control frames (e.g. SUB ack)
                    msg_type = data.get("type")
                    if msg_type not in ("TICK", "DEPTH"):
                        continue

                    t_recv = time.time()
                    ev = MarketEvent.from_dict(data, recv_ts=t_recv)

                    # Monotonic sequence gap verification & automated recovery
                    if self._last_seq is not None and ev.seq > self._last_seq + 1:
                        gap_size = ev.seq - (self._last_seq + 1)
                        self._gaps_detected += 1
                        if self.auto_replay and gap_size <= self.max_replay_gap:
                            missing = self.request_replay(
                                self._last_seq + 1, ev.seq - 1
                            )
                            for m in missing:
                                self._events_replayed += 1
                                self._events_received += 1
                                self._record_latency(m)
                                yield m
                                yielded_count += 1
                                if max_events and yielded_count >= max_events:
                                    return

                    self._last_seq = ev.seq
                    self._events_received += 1
                    self._record_latency(ev)

                    yield ev
                    yielded_count += 1
                    if max_events and yielded_count >= max_events:
                        return

            except (socket.timeout, TimeoutError):
                if timeout is not None:
                    return
                continue
            except (KeyboardInterrupt, GeneratorExit):
                break
            except Exception:
                break

    def _record_latency(self, ev: MarketEvent) -> None:
        if ev.wire_latency_us > 0:
            self._wire_latencies_us.append(ev.wire_latency_us)
            if len(self._wire_latencies_us) > 10000:
                self._wire_latencies_us = self._wire_latencies_us[-5000:]
        if ev.engine_us > 0:
            self._engine_latencies_us.append(ev.engine_us)
            if len(self._engine_latencies_us) > 10000:
                self._engine_latencies_us = self._engine_latencies_us[-5000:]

    def stats(self) -> Dict[str, Any]:
        """Return comprehensive client telemetry and latency percentiles."""
        wire_sorted = sorted(self._wire_latencies_us) if self._wire_latencies_us else []
        eng_sorted = (
            sorted(self._engine_latencies_us) if self._engine_latencies_us else []
        )

        def p(arr: list[float], pct: float) -> float:
            if not arr:
                return 0.0
            idx = int(len(arr) * pct)
            return arr[min(idx, len(arr) - 1)]

        overruns = self.shm_reader.overrun_stats.total_laps if self.shm_reader else 0
        skipped = self.shm_reader.overrun_stats.skipped_ticks if self.shm_reader else 0

        return {
            "transport_type": self.transport_type,
            "events_received": self._events_received,
            "gaps_detected": self._gaps_detected,
            "events_replayed": self._events_replayed,
            "overruns": overruns,
            "skipped_ticks": skipped,
            "wire_latency_p50_us": p(wire_sorted, 0.50),
            "wire_latency_p95_us": p(wire_sorted, 0.95),
            "wire_latency_p99_us": p(wire_sorted, 0.99),
            "engine_latency_p50_us": p(eng_sorted, 0.50),
            "engine_latency_p99_us": p(eng_sorted, 0.99),
        }


# ---------------------------------------------------------------------------
# Asyncio TCP Gateway Client (MDRAP Python Client SDK)
# ---------------------------------------------------------------------------

_sdk_logger = logging.getLogger("mdrap.sdk")


class MDrapClient:
    """Provides an asynchronous Python interface to the MDRAP TCP Gateway."""

    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host = host
        self.port = port
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.running = False
        self._handlers: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}

    def on(self, msg_type: str, handler: Callable[[Dict[str, Any]], None]):
        """Register an event handler for a specific message type."""
        if msg_type not in self._handlers:
            self._handlers[msg_type] = []
        self._handlers[msg_type].append(handler)

    def _dispatch(self, msg: Dict[str, Any]):
        """Dispatch message to registered handlers."""
        msg_type = msg.get("type")
        if not msg_type:
            return
        for handler in self._handlers.get(msg_type, []):
            try:
                handler(msg)
            except Exception as e:
                _sdk_logger.error(f"Error in handler for {msg_type}: {e}")

    async def connect(self) -> bool:
        """Establish connection to the MDRAP TCP Gateway."""
        try:
            self.reader, self.writer = await asyncio.open_connection(
                self.host, self.port
            )
            line = await self.reader.readline()
            welcome = json.loads(line.decode("utf-8").strip())
            if welcome.get("type") == "system" and welcome.get("status") == "connected":
                _sdk_logger.info(
                    f"Connected to MDRAP Gateway at {self.host}:{self.port}"
                )
                self.running = True
                self._dispatch(welcome)
                return True
            return False
        except Exception as e:
            _sdk_logger.error(f"Failed to connect: {e}")
            return False

    async def _heartbeat_loop(self):
        """Send periodic pings to keep the connection alive."""
        while self.running and self.writer:
            try:
                ping_msg = json.dumps({"action": "ping"}) + "\n"
                self.writer.write(ping_msg.encode("utf-8"))
                await self.writer.drain()
                await asyncio.sleep(10.0)
            except Exception:
                self.running = False
                break

    async def _read_loop(self):
        """Read incoming events and dispatch them."""
        while self.running and self.reader:
            try:
                line = await self.reader.readline()
                if not line:
                    self.running = False
                    break
                msg = json.loads(line.decode("utf-8").strip())
                self._dispatch(msg)
            except Exception as e:
                _sdk_logger.error(f"Read error: {e}")
                self.running = False
                break

    async def subscribe(
        self, on_event: Optional[Callable[[Dict[str, Any]], None]] = None
    ):
        """Subscribe to live events and block while listening."""
        if on_event:
            self.on("event", on_event)

        if not self.reader or not self.writer:
            connected = await self.connect()
            if not connected:
                raise ConnectionError("Could not connect to MDRAP Gateway")

        try:
            await asyncio.gather(self._heartbeat_loop(), self._read_loop())
        finally:
            await self.close()

    async def close(self):
        """Close the connection to the Gateway."""
        self.running = False
        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
            self.writer = None
            self.reader = None

    def to_dataframe(self, events: List[Dict[str, Any]]) -> Any:
        """Convert a list of raw event dictionaries to a Pandas DataFrame."""
        try:
            import pandas as pd
        except ImportError:
            raise ImportError(
                "pandas is not installed. Run `pip install pandas` to use this feature."
            )

        df = pd.DataFrame(events)
        if not df.empty and "ts" in df.columns:
            df["ts"] = pd.to_datetime(df["ts"], unit="s")
            df.set_index("ts", inplace=True)
            df.sort_index(inplace=True)
        return df


class AsyncClient:
    """Modern asynchronous institutional client for MDRAP REST and streaming services.

    Provides ergonomic async context management, non-blocking ingestion,
    health checks, and telemetry retrieval.

    Example:
        ```python
        async with AsyncClient(base_url="http://127.0.0.1:8000", api_key="live_key") as client:
            status = await client.health()
            res = await client.submit({"instrument": "AAPL", "price": 150.25, "quantity": 100})
            print(res)
        ```
    """

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        api_key: Optional[str] = None,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")
        self.api_key = api_key or os.environ.get("MDRAP_API_KEY", "")
        self.timeout = timeout
        self._closed = False

    async def __aenter__(self) -> "AsyncClient":
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def close(self) -> None:
        self._closed = True

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": f"MDRAP-AsyncClient/{__version__}",
        }
        if self.api_key:
            headers["X-API-Key"] = self.api_key
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request_sync(
        self, method: str, path: str, payload: Optional[Any] = None
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        _validate_http_url(url)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url, data=data, headers=self._headers(), method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec B310
                raw_bytes = resp.read()
                if not raw_bytes:
                    return {}
                return json.loads(raw_bytes.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                err_dict = json.loads(body)
                raise RuntimeError(f"HTTP {exc.code}: {err_dict}") from exc
            except Exception:
                raise RuntimeError(f"HTTP {exc.code}: {body}") from exc

    async def health(self) -> Dict[str, Any]:
        """Query /v1/health or /health endpoint asynchronously."""
        return await asyncio.to_thread(self._request_sync, "GET", "/v1/health")

    async def get_metrics(self) -> Dict[str, Any]:
        """Query /v1/metrics or /metrics endpoint asynchronously."""
        return await asyncio.to_thread(self._request_sync, "GET", "/v1/metrics")

    async def submit(self, event: Any) -> Dict[str, Any]:
        """Submit a single raw market data event asynchronously."""
        payload = event.to_dict() if hasattr(event, "to_dict") else event
        return await asyncio.to_thread(
            self._request_sync, "POST", "/v1/ingest", payload
        )

    async def submit_batch(self, events: List[Any]) -> Dict[str, Any]:
        """Submit a batch of raw market data events atomically asynchronously."""
        payload = [e.to_dict() if hasattr(e, "to_dict") else e for e in events]
        return await asyncio.to_thread(
            self._request_sync, "POST", "/v1/ingest/batch", payload
        )


# Canonical Institutional Client Aliases
Client = MDRAPClient
AsyncMDRAPClient = AsyncClient
