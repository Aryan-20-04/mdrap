"""Reusable adapter contract and protocol conformance tests."""

from __future__ import annotations

import itertools
import time
from typing import Any, Iterator

from mdrap.adapters import (
    AdapterCapabilities,
    BaseFeedAdapter,
    BinanceAdapter,
    DatabentoAdapter,
    FeedAdapter,
    ITCHAdapter,
    KrakenAdapter,
    ReferenceFeedAdapter,
    TemplateCustomVenueAdapter,
)
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent
from mdrap.pipeline import Pipeline
from mdrap.storage import Store


def verify_adapter_contract(adapter: Any) -> None:
    """Assert structural FeedAdapter conformance for built-in or user adapters."""
    assert isinstance(adapter, FeedAdapter)
    has_pull = all(hasattr(adapter, m) for m in ("connect", "receive", "disconnect"))
    has_stream = all(hasattr(adapter, m) for m in ("open", "__iter__", "close"))
    assert has_pull or has_stream


class _CustomStreamAdapter:
    def __init__(self, source: str = "CUSTOM_STREAM") -> None:
        self.source = source
        self._opened = False

    def open(self) -> None:
        self._opened = True

    def __iter__(self) -> Iterator[RawEvent]:
        if not self._opened:
            raise RuntimeError("not opened")
        now = time.time()
        for seq in (1, 2):
            yield RawEvent(
                source=self.source,
                payload={
                    "seq": seq,
                    "event_type": "TRADE",
                    "instrument": "BTC/USD",
                    "price": 65000.0 + seq,
                    "quantity": 0.5,
                    "exchange_ts": now - 0.001,
                },
                receive_timestamp=now,
                raw_id=f"c-{seq}",
            )

    def close(self) -> None:
        self._opened = False


class _CustomPullAdapter:
    def __init__(self) -> None:
        self._queue: list[RawEvent] = []
        self._connected = False
        self._counter = itertools.count(1)

    def connect(self) -> None:
        self._connected = True
        now = time.time()
        self._queue = [
            RawEvent(
                source="CUSTOM_PULL",
                payload={
                    "seq": 1,
                    "event_type": "TRADE",
                    "instrument": "AAPL",
                    "price": 190.5,
                    "quantity": 10.0,
                    "exchange_ts": now - 0.001,
                },
                receive_timestamp=now,
                raw_id=f"p-{next(self._counter)}",
            )
        ]

    def receive(self) -> RawEvent | None:
        return self._queue.pop(0) if (self._connected and self._queue) else None

    def normalize(self, raw: RawEvent) -> CanonicalEvent:
        p = raw.payload
        return CanonicalEvent(
            event_id=raw.raw_id or "p-0",
            instrument_id=p["instrument"],
            event_type=EventType.TRADE,
            exchange_timestamp=float(p["exchange_ts"]),
            receive_timestamp=raw.receive_timestamp,
            processing_timestamp=time.time(),
            source=raw.source,
            sequence_number=int(p["seq"]),
            price=float(p["price"]),
            quantity=float(p["quantity"]),
            raw_id=raw.raw_id,
        )

    def health(self) -> dict[str, Any]:
        return {"connected": self._connected, "queued": len(self._queue)}

    def disconnect(self) -> None:
        self._connected = False
        self._queue.clear()


def test_builtin_and_base_adapters_meet_contract() -> None:
    for adapter in (
        ReferenceFeedAdapter("REF"),
        TemplateCustomVenueAdapter("TPL"),
        BinanceAdapter("BTCUSDT"),
        KrakenAdapter("ETH/USD"),
        DatabentoAdapter("ES.FUT"),
        ITCHAdapter("AAPL"),
    ):
        verify_adapter_contract(adapter)
        if isinstance(adapter, BaseFeedAdapter):
            caps = adapter.capabilities()
            assert isinstance(caps, AdapterCapabilities)
            assert caps.venue


def test_custom_stream_adapter_end_to_end_pipeline() -> None:
    adapter = _CustomStreamAdapter()
    verify_adapter_contract(adapter)
    store = Store(":memory:")
    pipe = Pipeline(store=store, async_writer=False, journal=False)
    try:
        adapter.open()
        events = [pipe.process_one(raw) for raw in adapter]
        adapter.close()
        assert len(events) == 2
        assert all(
            ev is not None and ev.quality_status == QualityStatus.VALID for ev in events
        )
    finally:
        pipe.finish()
        store.close()


def test_custom_pull_adapter_end_to_end_pipeline() -> None:
    adapter = _CustomPullAdapter()
    verify_adapter_contract(adapter)
    adapter.connect()
    assert adapter.health()["connected"] is True
    raw = adapter.receive()
    assert raw is not None
    canon = adapter.normalize(raw)
    assert canon.instrument_id == "AAPL"

    store = Store(":memory:")
    pipe = Pipeline(store=store, async_writer=False, journal=False)
    try:
        res = pipe.process_one(raw)
        assert res is not None and res.quality_status == QualityStatus.VALID
    finally:
        adapter.disconnect()
        pipe.finish()
        store.close()
