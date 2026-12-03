# Implementing Custom Feed Adapters

Market data originates from diverse sources: binary multicast lines (NASDAQ ITCH, CME SBE), FIX streams, WebSockets, and REST endpoints. MDRAP standardizes ingestion via the [`FeedAdapter`](../../src/mdrap/adapters/__init__.py) protocol.

---

## The FeedAdapter Protocol

Defined in [`src/mdrap/adapters/__init__.py`](../../src/mdrap/adapters/__init__.py):

```python
from typing import Protocol, runtime_checkable
from mdrap.models import CanonicalEvent, RawEvent

@runtime_checkable
class FeedAdapter(Protocol):
    """Protocol for external exchange feed ingest adapters."""

    def connect(self) -> None: ...
    def disconnect(self) -> None: ...
    def receive(self) -> RawEvent | None: ...
    def normalize(self, raw: RawEvent) -> CanonicalEvent: ...
    def health(self) -> dict: ...

    # Legacy stream-iterator adapters also satisfy FeedAdapter via __subclasshook__
    def open(self) -> None: ...
    def close(self) -> None: ...
```

Any class implementing either the modern pair (`connect`, `receive`, plus `disconnect`, `normalize`, `health`) **or** the streaming iterator interface (`open`, `__iter__`, `close`) satisfies `isinstance(adapter, FeedAdapter)` structurally.

```mermaid
flowchart LR
    A["Exchange Feed"] -->|"connect() / open()"| B["FeedAdapter"]
    B -->|"receive() / __iter__()"| C["RawEvent"]
    C -->|"Engine.submit()"| D["Quality + WAL"]
    B -.->|"Teardown"| E["disconnect() / close()"]
```

---

## 1. Implementing a Pull or Stream Adapter

Adapters yield [`RawEvent`](../../src/mdrap/models.py) objects capturing raw payloads and optional wire bytes. MDRAP's normalization gateway maps standard key aliases (`symbol`/`instrument`, `qty`/`quantity`, `bid_sz`/`bid_size`).

Minimal custom venue template (see [`src/mdrap/adapters/template.py`](../../src/mdrap/adapters/template.py) and [`src/mdrap/adapters/reference.py`](../../src/mdrap/adapters/reference.py)):

<!-- doc-test: python -->
```python
# doc-test
from __future__ import annotations

import itertools
import time
from typing import Any, Iterator

from mdrap import Engine
from mdrap.adapters import FeedAdapter
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent


class CustomCsvVenueAdapter:
    """Example custom feed adapter implementing the MDRAP FeedAdapter protocol."""

    def __init__(self, lines: list[str], venue: str = "MY_EXCHANGE") -> None:
        self._lines = lines
        self.venue = venue
        self._open = False
        self._cursor = 0
        self._raw_counter = itertools.count(1)

    def connect(self) -> None:
        self._open = True
        self._cursor = 0

    def disconnect(self) -> None:
        self._open = False

    def receive(self) -> RawEvent | None:
        if not self._open or self._cursor >= len(self._lines):
            return None
        line = self._lines[self._cursor].strip()
        self._cursor += 1
        recv_ts = time.time()
        parts = line.split(",")
        raw_id = f"raw-{next(self._raw_counter)}"
        if len(parts) < 5:
            # Return invalid payload to pipeline quarantine rather than crashing
            return RawEvent(source=self.venue, payload={"raw": line}, receive_timestamp=recv_ts, raw_id=raw_id, wire=line)
        return RawEvent(
            source=self.venue,
            payload={
                "seq": int(parts[0]),
                "event_type": "TRADE",
                "instrument": parts[1],
                "price": float(parts[2]),
                "quantity": float(parts[3]),
                "exchange_ts": float(parts[4]),
            },
            receive_timestamp=recv_ts,
            raw_id=raw_id,
            wire=line,
        )

    def normalize(self, raw: RawEvent) -> CanonicalEvent:
        p: dict[str, Any] = raw.payload if isinstance(raw.payload, dict) else {}
        return CanonicalEvent(
            event_id=raw.raw_id or "ev-0",
            instrument_id=str(p.get("instrument", "UNKNOWN")),
            event_type=EventType.TRADE,
            exchange_timestamp=float(p.get("exchange_ts", raw.receive_timestamp)),
            receive_timestamp=raw.receive_timestamp,
            processing_timestamp=time.time(),
            source=raw.source,
            sequence_number=p.get("seq"),
            price=p.get("price"),
            quantity=p.get("quantity"),
            raw_id=raw.raw_id,
        )

    def health(self) -> dict[str, Any]:
        return {"connected": self._open, "venue": self.venue, "cursor": self._cursor}

    def __iter__(self) -> Iterator[RawEvent]:
        while (ev := self.receive()) is not None:
            yield ev


now = time.time()
adapter = CustomCsvVenueAdapter([f"1,AAPL,150.25,100,{now - 0.001}"])
assert isinstance(adapter, FeedAdapter)
with Engine() as engine:
    adapter.connect()
    decisions = [engine.submit(raw) for raw in adapter]
    adapter.disconnect()
assert len(decisions) == 1
assert decisions[0].canonical_event is not None
assert decisions[0].canonical_event.instrument_id == "AAPL"
assert decisions[0].quality_status == QualityStatus.VALID
print("Verified custom FeedAdapter protocol conformance.")
```

---

## 2. Entry-Point Plugin Discovery

To register an external package adapter for `discover_adapters()` and `mdrap plugins`, declare an entry point under `mdrap.adapters` in your plugin's `pyproject.toml`:

```toml
[project.entry-points."mdrap.adapters"]
custom_csv = "my_package.adapter:CustomCsvVenueAdapter"
```

Discover installed adapters at runtime:

```python
from mdrap.adapters import discover_adapters

adapters = discover_adapters()
print(sorted(adapters.keys()))
```

---

## Source References

- [`src/mdrap/adapters/__init__.py`](../../src/mdrap/adapters/__init__.py): `FeedAdapter` protocol and `discover_adapters()`.
- [`src/mdrap/adapters/base.py`](../../src/mdrap/adapters/base.py): `BaseFeedAdapter`, `AdapterCapabilities`, `SequenceTracker`, `ReconnectTracker`.
- [`src/mdrap/adapters/template.py`](../../src/mdrap/adapters/template.py): Minimal stream-iterator template.
- [`src/mdrap/adapters/reference.py`](../../src/mdrap/adapters/reference.py): Complete pull-based reference implementation.
- [`src/mdrap/models.py`](../../src/mdrap/models.py): `RawEvent` and `CanonicalEvent` models.
- [`src/mdrap/gateway.py`](../../src/mdrap/gateway.py): Feed ingestion normalization rules.
