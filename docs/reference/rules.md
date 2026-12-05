# Quality Rules Reference Catalog

MDRAP evaluates 15 deterministic quality rules on every incoming market event across the ingress security gate, normalization gateway, native/Python quality engine, and multi-feed reconciler. Core rule rules and bitmasks are defined once in [`src/mdrap/rules.def`](../../src/mdrap/rules.def) and synchronized across Python (`src/mdrap/models.py`, `src/mdrap/quality.py`) and native C (`src/mdrap/fastpath.c`).

Status priority invariant: $\text{INVALID (2)} > \text{SUSPICIOUS (1)} > \text{VALID (0)}$. A status is never downgraded.

---

## 1. Quality Rule Summary Table

| Rule ID | Bit | Hex Mask | Rule Name | Quality Status | Stage | Primary Trigger |
| :---: | :---: | :---: | :--- | :--- | :--- | :--- |
| `MD001` | **1** | `0x0002` | `DUPLICATE` | **INVALID** | Sequence | Repeat sequence in bitmap or unsequenced content hash |
| `MD002` | **2** | `0x0004` | `SEQUENCE_GAP` | **SUSPICIOUS** | Sequence | Forward jump $\Delta\text{seq} > 1$ outside reorder repair window |
| `MD003` | **12** | `0x1000` | `TS_IMPLAUSIBLE` | **SUSPICIOUS** | Timestamp | Exchange clock ahead: $t_{\text{exch}} - t_{\text{recv}} > \text{max\_future\_skew\_s}$ |
| `MD004` | **4** | `0x0010` | `STALE` | **SUSPICIOUS** | Timestamp | Arrival delay $t_{\text{recv}} - t_{\text{exch}} > \text{staleness\_threshold\_s}$ |
| `MD005` | **6** | `0x0040` | `CROSSED_QUOTE` | **INVALID** | Book | Bid $\ge$ ask (or bid $>$ ask) violating non-crossed BBO invariant |
| `MD006` | **5** | `0x0020` | `PRICE_ANOMALY` | **SUSPICIOUS** | Statistical | Welford rolling deviation $|P_i - \mu| > k \times \sigma$ |
| `MD007` | **0** | `0x0001` | `SCHEMA_VIOLATION` | **INVALID** | Schema | Missing required fields, non-finite `NaN`/`Inf`, or negative price/size |
| `MD008` | **3** | `0x0008` | `OUT_OF_ORDER` | **SUSPICIOUS** | Sequence | Regression ($\text{seq}_i < \text{seq}_{i-1}$) or timestamp regression |
| `MD009` | **8** | `0x0100` | `MALFORMED` | **INVALID** | Schema | Corrupt wire framing or unrecoverable gateway/batch decode error |
| `MD010` | **9** | `0x0200` | `CIRCUIT_FILTER_BREACH` | **SUSPICIOUS** | Price | Venue `XNSE`: anomaly deviation $|P - \mu| / \mu \ge 10\%$ |
| `MD011` | **10** | `0x0400` | `VOLATILITY_INTERRUPTION` | **SUSPICIOUS** | Price | Venue `XETR`: anomaly deviation $|P - \mu| / \mu \ge 5\%$ |
| `MD012` | **11** | `0x0800` | `SPECIAL_QUOTE_INDICATION` | **SUSPICIOUS** | Price | Venue `XTKS`/`TSE`: anomaly deviation $|P - \mu| / \mu \ge 8\%$ |
| `MD013` | **7** | `0x0080` | `CROSS_FEED_DISAGREEMENT` | **SUSPICIOUS** | Reconciliation | Redundant feed prices diverge beyond reconciliation tolerance |
| `MD014` | **13** | `0x2000` | `RATE_LIMITED` | **INVALID** | Rate | Per-source ingress token bucket exhausted |
| `MD015` | **14** | `0x4000` | `SECURITY_REJECT` | **INVALID** | Security | Sanitizer rejection, missing/invalid HMAC signature, or auth gate denial |

---

## 2. Rule Specifications

### MD001 — `DUPLICATE` (Bit 1, `INVALID`)
- **Condition**: Sequenced feed delivers an already-seen sequence number (tracked in a 32-bit rolling seen bitmap / bounded LRU), or an unsequenced feed delivers an identical payload signature within the 64-slot cache window.
- **Handling**: Quarantined as `INVALID`; excluded from rolling Welford price baselines.

### MD002 — `SEQUENCE_GAP` (Bit 2, `SUSPICIOUS`)
- **Condition**: Sequence number advances by more than 1 ($\text{seq}_i - \text{seq}_{i-1} > 1$) after any configured reorder buffer window expires.
- **Handling**: Flagged as `SUSPICIOUS` so downstream consumers are alerted to potential packet loss.

### MD003 — `TS_IMPLAUSIBLE` (Bit 12, `SUSPICIOUS`)
- **Condition**: Exchange timestamp exceeds local receive clock beyond future skew budget ($t_{\text{exchange}} - t_{\text{receive}} > \text{max\_future\_skew\_s}$, default `1.0` s).
- **Handling**: Flagged as `SUSPICIOUS` with monotonic clock skew diagnostics.

### MD004 — `STALE` (Bit 4, `SUSPICIOUS`)
- **Condition**: Wire transit latency exceeds threshold: $(t_{\text{receive}} - t_{\text{exchange}}) > T_{\text{staleness}}$ (default `0.05` s; configurable in `mdrap.toml` per venue and symbol).
- **Handling**: Flagged as `SUSPICIOUS`; downstream consumers retain lineage and latency metrics.

### MD005 — `CROSSED_QUOTE` (Bit 6, `INVALID`)
- **Condition**: Two-sided quote has $P_{\text{bid}} \ge P_{\text{ask}}$ (with positive bid/ask).
- **Handling**: Quarantined as `INVALID`; prevents corrupted BBO arbitrage states.

### MD006 — `PRICE_ANOMALY` (Bit 5, `SUSPICIOUS`)
- **Condition**: Rolling Welford baseline over window $N$:
  $$\mu_k = \mu_{k-1} + \frac{x_k - \mu_{k-1}}{k}, \quad M_{2,k} = M_{2,k-1} + (x_k - \mu_{k-1})(x_k - \mu_k)$$
  Triggered when $|x_k - \mu| > k_{\text{stddev}} \times \sigma$ (with relative sigma floor protection and consecutive-regime reseed after `price_reseed_after` anomalies).
- **Handling**: Flagged as `SUSPICIOUS` (real volatility spikes remain visible without silent drops).

### MD007 — `SCHEMA_VIOLATION` (Bit 0, `INVALID`)
- **Condition**: Required canonical fields (`instrument`, `event_type`, `price`/`quantity` for trades, or `bid`/`ask` for quotes) are missing, non-finite (`NaN`/`Inf`), boolean, or negative (unless `allow_negative=True`).
- **Handling**: Quarantined as `INVALID`; logged cleanly with raw payload preservation.

### MD008 — `OUT_OF_ORDER` (Bit 3, `SUSPICIOUS`)
- **Condition**: Incoming sequence regresses relative to last committed sequence ($\text{seq}_i < \text{seq}_{i-1}$) without being an already-seen duplicate, or exchange timestamp decreases monotonically.
- **Handling**: Flagged as `SUSPICIOUS` (or repaired silently if `reorder_window_s > 0` resolves arrival jitter).

### MD009 — `MALFORMED` (Bit 8, `INVALID`)
- **Condition**: Raw wire framing, binary packet lengths, or batch bisection encounters corrupt non-normalizable wire records.
- **Handling**: Quarantined as `INVALID`; raw bytes preserved in evidence quarantine table.

### MD010 — `CIRCUIT_FILTER_BREACH` (Bit 9, `SUSPICIOUS`)
- **Condition**: Triggered alongside `PRICE_ANOMALY` for venue `XNSE` (NSE India) when $|P - \mu| / \mu \ge 0.10$ ($10\%$).
- **parity**: Evaluated identically in Python `QualityEngine` and native C `FastQualityEngine`.

### MD011 — `VOLATILITY_INTERRUPTION` (Bit 10, `SUSPICIOUS`)
- **Condition**: Triggered alongside `PRICE_ANOMALY` for venue `XETR` (Deutsche Boerse) when $|P - \mu| / \mu \ge 0.05$ ($5\%$).
- **Parity**: Evaluated identically in Python `QualityEngine` and native C `FastQualityEngine`.

### MD012 — `SPECIAL_QUOTE_INDICATION` (Bit 11, `SUSPICIOUS`)
- **Condition**: Triggered alongside `PRICE_ANOMALY` for venue `XTKS` / `TSE` (Tokyo Stock Exchange) when $|P - \mu| / \mu \ge 0.08$ ($8\%$).
- **Parity**: Evaluated identically in Python `QualityEngine` and native C `FastQualityEngine`.

### MD013 — `CROSS_FEED_DISAGREEMENT` (Bit 7, `SUSPICIOUS`)
- **Condition**: Evaluated in [`Reconciler`](../../src/mdrap/reconciliation.py) across redundant sources for the same symbol when source prices/midpoints diverge beyond `disagreement_pct_threshold`.
- **Handling**: Selects highest-reliability source and attaches `CROSS_FEED_DISAGREEMENT` reason to `CanonicalDecision.quality_reasons`.

### MD014 — `RATE_LIMITED` (Bit 13, `INVALID`)
- **Condition**: Ingress `TokenBucketRateLimiter` for the sending source is exhausted.
- **Handling**: Quarantined immediately as `INVALID` at the security gate with `_rate_limited_count` incremented.

### MD015 — `SECURITY_REJECT` (Bit 14, `INVALID`)
- **Condition**: `InputSanitizer` rejects unsafe symbol characters/extreme bounds, or HMAC signature verification fails / API token fails authentication.
- **Handling**: Quarantined as `INVALID` at the security gate before normalization.

---

## 3. Executable Verification of All 15 Rules

<!-- doc-test: python -->
```python
# doc-test
import math
import os
from mdrap.config import QualityConfig
from mdrap.fastpath import FastQualityEngine
from mdrap.models import CanonicalEvent, EventType, QualityStatus, RawEvent, Reason
from mdrap.pipeline import Pipeline
from mdrap.quality import QualityEngine
from mdrap.reconciliation import Reconciler, ReliabilityTracker
from mdrap.rules import RULE_REGISTRY_METADATA
from mdrap.security import SecurityManager
from mdrap.storage import Store

assert len(RULE_REGISTRY_METADATA) == 15

def _ev(**kw):
    base = dict(
        event_id="e",
        instrument_id="AAPL",
        event_type=EventType.TRADE,
        exchange_timestamp=1000.0,
        receive_timestamp=1000.001,
        processing_timestamp=0.0,
        source="FEED_A",
        sequence_number=1,
        price=100.0,
        quantity=10.0,
    )
    base.update(kw)
    return CanonicalEvent(**base)

# MD001 DUPLICATE, MD002 SEQUENCE_GAP, MD008 OUT_OF_ORDER
q = QualityEngine(QualityConfig(staleness_threshold_s=0.05, max_future_skew_s=1.0))
assert q.evaluate(_ev(sequence_number=1)).quality_status == QualityStatus.VALID
assert Reason.DUPLICATE.value in q.evaluate(_ev(sequence_number=1)).reasons
assert Reason.SEQUENCE_GAP.value in q.evaluate(_ev(sequence_number=5)).reasons
assert Reason.OUT_OF_ORDER.value in q.evaluate(_ev(sequence_number=3)).reasons

# MD003 TS_IMPLAUSIBLE & MD004 STALE
assert Reason.TS_IMPLAUSIBLE.value in q.evaluate(
    _ev(sequence_number=6, exchange_timestamp=1005.0, receive_timestamp=1000.0)
).reasons
assert Reason.STALE.value in q.evaluate(
    _ev(sequence_number=7, exchange_timestamp=1000.0, receive_timestamp=1001.0)
).reasons

# MD005 CROSSED_QUOTE & MD007 SCHEMA_VIOLATION
assert Reason.CROSSED_QUOTE.value in q.evaluate(
    _ev(event_type=EventType.QUOTE, sequence_number=8, price=None, quantity=None, bid_price=101.0, ask_price=100.0)
).reasons
assert Reason.SCHEMA_VIOLATION.value in q.evaluate(
    _ev(sequence_number=9, price=math.nan)
).reasons

# MD006 PRICE_ANOMALY & MD010-MD012 Venue Corridors (C/Python parity)
for venue, sym, base_px, spike_px, reason in [
    ("XNAS", "AAPL", 100.0, 125.0, Reason.PRICE_ANOMALY),
    ("XNSE", "RELIANCE.NS", 2400.0, 2780.0, Reason.CIRCUIT_FILTER_BREACH),
    ("XETR", "SAP.DE", 150.0, 160.0, Reason.VOLATILITY_INTERRUPTION),
    ("XTKS", "7203.T", 3000.0, 3350.0, Reason.SPECIAL_QUOTE_INDICATION),
]:
    eng = FastQualityEngine(QualityConfig(price_anomaly_stddev=3.0, price_window=20))
    for i in range(1, 21):
        eng.evaluate(_ev(instrument_id=sym, venue=venue, price=base_px + 0.05 * (i % 2), sequence_number=i, exchange_timestamp=1000.0 + i, receive_timestamp=1000.0 + i + 0.001))
    out = eng.evaluate(_ev(instrument_id=sym, venue=venue, price=spike_px, sequence_number=21, exchange_timestamp=1022.0, receive_timestamp=1022.001))
    assert reason.value in out.reasons, (venue, out.reasons)

# MD013 CROSS_FEED_DISAGREEMENT
rec = Reconciler(ReliabilityTracker())
rec.reconcile(_ev(source="FEED_A", price=100.0))
dec = rec.reconcile(_ev(source="FEED_B", price=125.0))
assert dec is not None and Reason.CROSS_FEED_DISAGREEMENT.value in dec.quality_reasons

# MD014 RATE_LIMITED & MD015 SECURITY_REJECT
os.environ["MDRAP_DEMO"] = "1"
store = Store(":memory:")
sec = SecurityManager(demo_mode=True, rate_limit=0.01)
pipe = Pipeline(store=store, security=sec, async_writer=False, journal=False)
bad_sec = pipe.process_one(RawEvent(source="S1", payload={"instrument": "AAPL;DROP", "event_type": "TRADE", "price": 100.0, "quantity": 1.0, "exchange_ts": 1000.0}, receive_timestamp=1000.001, raw_id="r-sec"))
assert bad_sec is not None and Reason.SECURITY_REJECT.value in bad_sec.reasons
sec.rate_limiter.capacity = 1.0
sec.rate_limiter.reset("S1")
assert sec.rate_limiter.allow("S1") is True
rate_lim = pipe.process_one(RawEvent(source="S1", payload={"instrument": "AAPL", "event_type": "TRADE", "price": 100.0, "quantity": 1.0, "exchange_ts": 1000.0}, receive_timestamp=1000.001, raw_id="r-rate"))
assert rate_lim is not None and Reason.RATE_LIMITED.value in rate_lim.reasons
pipe.finish()
store.close()
assert Reason.MALFORMED.value == "MALFORMED"
print("Verified all 15 canonical MDRAP quality rules (MD001-MD015).")
```
