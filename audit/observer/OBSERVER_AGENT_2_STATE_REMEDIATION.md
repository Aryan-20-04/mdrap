# MDRAP Observer Phase 2 Remediation Report — Agent 2 (Order-Book State Integrity & Input Validation)

## Scope & Modified Files
Strictly edited only the files assigned to Agent 2:
- `external_sidecar/mdrap_observer/observer/state.py`
- `external_sidecar/mdrap_observer/tests/test_observer_state.py`
- `external_sidecar/mdrap_observer/tests/test_observer_adversarial.py`
- `external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py`
- `external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py`
- `audit/observer/OBSERVER_AGENT_2_STATE_REMEDIATION.md`

---

## 1. Cleanup & Typing Fix
- Added missing `Optional` import (`from typing import Any, Optional`) along with `math`, `re`, and `Enum` in `external_sidecar/mdrap_observer/observer/state.py`.
- Verified runtime type hint resolution via `typing.get_type_hints()` on `ChannelSequenceState.update` and `VenueHealth.update_sequence`.

---

## 2. Findings A & B — Stale-Epoch and Out-of-Order Quote Poisoning

### Root Cause
1. `ChannelSequenceState.update()` and `VenueHealth.update_sequence()` previously returned `None`, so `ObserverState.process_event()` had no signal to reject stale-epoch, out-of-order, or duplicate packets before mutating `VenueQuote` (`bid_price`, `ask_price`, `bid_size`, `ask_size`, `last_update_ts`, `sequence`) and `trades`.
2. In `ChannelSequenceState.update()`, `is_snapshot` ran before explicit epoch validation, allowing a delayed snapshot from an older epoch (`epoch_id=1`) to rewind `current_epoch_id` (`2 -> 1`).
3. `StreamHealth.update()` previously rewound `last_seq` on out-of-order packets and returned `None`, leaving `feed_seq=None` events vulnerable to duplicate/out-of-order transport replay.
4. `epoch_id` extraction used `or` truthiness, which dropped valid `epoch_id=0` to `None`.

### Remediation Implemented
- Added `SequenceDisposition(str, Enum)` with values `"ACCEPTED"`, `"STALE_EPOCH"`, `"OUT_OF_ORDER"`, `"DUPLICATE"`, and `"UNAVAILABLE"`.
- Refactored `ObserverState.process_event()` into explicit ordered stages:
  1. **Stage 1 (`_parse_event`)**: Immutable extraction into `_ParsedEvent` without mutating state; preserves `epoch_id=0` and `0.0` sizes.
  2. **Stage 2 (`_match_venue`, `normalize_asset`)**: Venue matching (`feed_type`, `matched_venue`) and canonical instrument resolution.
  3. **Stage 3 & 4 (`StreamHealth.update`, `VenueHealth.update_sequence`, `ChannelSequenceState.update`)**:
     - Explicit epoch validation now precedes `is_snapshot` handling so stale-epoch snapshots are rejected as `STALE_EPOCH` without rewinding `current_epoch_id` or `last_feed_seq`.
     - Epoch-scoped out-of-order and duplicate packets never rewind `last_feed_seq`.
     - Unscoped `epoch_id is None` preserves backward-compatible `last_feed_seq` behavior for existing unscoped tests (`test_feed_sequence_integrity_gaps_duplicates_out_of_order` and `test_sequence_heuristic_attack_phase25`) while returning `OUT_OF_ORDER` so `process_event()` still blocks quote/trade mutation.
     - `StreamHealth.update()` returns `SequenceDisposition` and no longer rewinds `last_seq` on out-of-order packets; when `feed_seq` is `UNAVAILABLE`, `STALE_EPOCH`/`OUT_OF_ORDER`/`DUPLICATE` on `stream_health` also rejects quote/trade mutation.
  4. **Stage 5**: Atomic market-state mutation of `VenueQuote` and `TradePrint` tape, executed only when sequence/epoch and numeric validation both pass.

### Edge Cases Verified
- Epoch 2 quotes on `COINBASE` and `KRAKEN` remain untouched (quotes, microprice, NBBO, trade tape) when Epoch 1 quotes or Epoch 1 snapshots arrive (`stale_epoch_packets` incremented).
- Lower `feed_seq` within Epoch 2 increments `out_of_order`, preserves `last_feed_seq`, and leaves quotes/NBBO unchanged.
- Duplicate `feed_seq` increments `duplicates` and leaves quotes and `trades` unchanged.
- Independent venue and gateway channel domains (`gw_a` vs `gw_b`, `COINBASE` vs `KRAKEN`) do not poison each other.
- `epoch_id=0` is preserved and transitions cleanly to `epoch_id=1`.

---

## 3. Finding C — Numeric Input Validation & Microprice Guards

### Root Cause
1. `_safe_float()` previously coerced `NaN`, `+inf`, `-inf`, and unparseable strings to `0.0` (or passed `NaN`/`inf` through via `float("nan")`), and `process_event()` did not reject negative prices/sizes or unparseable numeric strings atomically.
2. `0.0` for `bid_size`/`ask_size` was lost in `or` chains or defaulted to `1.0` when falsy.
3. `VenueQuote.micro_price` checked only `total_size > 0`, allowing negative sizes (e.g., `bid_size=-5.0, ask_size=10.0`) or non-finite values to skew microprice outside `[bid_price, ask_price]` or emit `NaN`/`Inf`.

### Remediation Implemented
- Added `_parse_optional_nonneg_finite_float()` returning `(parsed_value, is_valid)`: accepts `None` (absent field for partial updates) and finite floats `>= 0.0`; rejects `bool`, unparseable strings, `NaN`, `+inf`, `-inf`, and negative values (`< 0.0`).
- Added `invalid_numeric_events: int = 0` to `VenueHealth`.
- In `ObserverState.process_event()`, if any supplied market numeric field (`price`, `size`, `bid`, `ask`, `bid_size`, `ask_size`) fails validation, `VenueHealth.events_received` and `VenueHealth.invalid_numeric_events` are incremented and the event is atomically rejected before any mutation to `VenueQuote` or `trades`.
- Preserved explicit `0.0` for `bid_size` and `ask_size` using `is not None` checks instead of truthy `or` fallbacks.
- Hardened `VenueQuote.micro_price` (and `mid_price`) to fall back to `mid_price` whenever `bid_size < 0`, `ask_size < 0`, any price/size is non-finite, or `total_size <= 0`, with an overflow-safe fallback for extreme finite floats.

### Edge Cases Verified
- `NaN`, `+inf`, `-inf`, negative prices, negative `bid_size`/`ask_size`/`size`, booleans, and invalid strings (`"not_a_float"`) are atomically rejected (including mixed valid+invalid payloads like valid `bid` with negative `ask_size`).
- `VenueHealth.events_received` and `VenueHealth.invalid_numeric_events` increment on valid-venue malformed payloads (`test_corrupted_and_missing_payload_fields`).
- Explicit `bid_size=0.0`, `ask_size=0.0`, both zero, partial `bid=None` updates, and large finite values (`1e12`) work accurately.
- `VenueQuote.micro_price` matches exact formula `(P_ask * Q_bid + P_bid * Q_ask) / (Q_bid + Q_ask)` and falls back to `mid_price` on negative, non-finite, or zero total sizes.

---

## 4. Finding D — Symbol Normalization & Lee-Ready Heuristic Documentation

### Root Cause
`normalize_asset()` used substring checks (`"BTC" in s or "XBT" in s`), causing wrapped tokens (`WBTC-USD`), perpetual derivatives (`BTCUSDT-PERP`), and forks (`ETHW-USD`) to be misclassified into spot `BTC-USD` / `BTC-USDT` / `ETH-USD` order books.

### Remediation Implemented
- Replaced substring checks in `normalize_asset()` with explicit canonical lookup (`_CONCAT_SYMBOL_MAP`) and strict 2-token `[-/_]` pair parsing (`_BASE_ALIAS_MAP` + `_SPOT_QUOTES = {"USD", "USDT"}`).
- Documented Lee-Ready trade aggressor classification in `ObserverState` class docstring and `_infer_aggressor_side_lee_ready()` docstring as a heuristic estimate rather than guaranteed exchange aggressor-side truth.

### Edge Cases Verified
- `BTCUSDT`, `BTC-USDT`, `BTC/USDT`, `BTC_USDT`, `XBTUSDT`, `XBT-USDT`, `XBT/USDT`, `XBT_USDT` -> `"BTC-USDT"`.
- `BTC-USD`, `BTC/USD`, `BTC_USD`, `BTCUSD`, `XBT/USD`, `XBT-USD`, `XBT_USD`, `XBTUSD`, `BTC`, `XBT` -> `"BTC-USD"`.
- Same exact spot pair rules for `ETH` (`ETH-USDT`, `ETH-USD`).
- Preserved unchanged (and excluded from core spot books): `WBTC-USD`, `WBTCUSDT`, `BTCUSDT-PERP`, `BTC-USD-PERP`, `ETHW-USD`, `BTC-EUR`, `BTC-USDC`, `SOL-USD`.

---

## Verification

### Assigned Test Suite
Command:
```powershell
pytest external_sidecar/mdrap_observer/tests/test_observer_state.py external_sidecar/mdrap_observer/tests/test_observer_adversarial.py external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py -v --tb=short
```
Observed Result: **`53 passed, 1 warning in 2.43s`**

### Full Observer Test Suite
Command:
```powershell
pytest external_sidecar/mdrap_observer/tests/ -v --tb=short
```
Observed Result: **`89 passed, 1 warning in 19.06s`**
