# MDRAP Observer Phase 3 Independent Adversarial Audit — Agent 2 (State Integrity & Input Validation)

**Auditor Role:** Agent 2 — State Integrity and Input Validation Auditor  
**Scope Reviewed (Read-Only):**
- `external_sidecar/mdrap_observer/observer/state.py`
- `external_sidecar/mdrap_observer/tests/test_observer_state.py`
- `external_sidecar/mdrap_observer/tests/test_observer_adversarial.py`
- `external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py`
- `external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py`
- `external_sidecar/mdrap_observer/tests/test_sequence_heuristic_attack_phase25.py`
- `external_sidecar/mdrap_observer/observer/dashboard.py` (context check for Lee-Ready / health display)
- `audit/observer/OBSERVER_AGENT_2_STATE_REMEDIATION.md`

**Governance Compliance:** No source or test files were modified; no probe scripts were left in the repository.

---

## Executive Summary & Requirement Scorecard

| # | Requirement | Classification | Summary Verdict |
|---|-------------|----------------|-----------------|
| 1 | Stale epochs, out-of-order packets, duplicates, and unavailable sequence values receive correct dispositions | **FAILED** | Epoch-scoped checks work when `feed_seq` is present, **but** 4 reproducible state-integrity defects remain: (a) stale-epoch packets/snapshots with `feed_seq=None` bypass epoch validation as `UNAVAILABLE` and mutate quotes; (b) unscoped (`epoch_id=None`) out-of-order packets rewind `last_feed_seq`, allowing delayed packets (`seq+1`) to be `ACCEPTED`; (c) unscoped `seq=1` on an epoch-scoped channel triggers `DEGRADED_UNSCOPED_RESET` and rewinds `last_feed_seq`; (d) raw un-normalized `symbol` in `channel_key` splits alias books (`XBT/USD` vs `XBT-USD`). |
| 2 | Rejected packets cannot mutate quotes, trades, NBBO, microprice, or other book-derived state | **FAILED** | Quotes, `trades`, `_last_trade_price`, `_last_trade_side`, NBBO, and `micro_price` are strictly protected in Stage 5, **but** `VenueHealth.update_sequence()` unconditionally sets `status = "CONNECTED"`, `last_seen_ts = time.time()`, and `feed_type` **before** disposition/numeric rejection (resurrecting `"STALE"` venues on rejected packets), and runs **before** `numeric_valid` check (allowing `bid=NaN` + `epoch_id=99` to poison `current_epoch_id`). |
| 3 | Sequence diagnostics remain correct and do not hide rejected packets | **FAILED** | Core counters track scoped rejections, **but** `stale_epoch_packets` misses `feed_seq=None` stale packets; `gateway_unscoped` has an off-by-one bug and false-triggers on single-gateway multi-symbol feeds; `VenueHealth.last_feed_seq` switches `_last_active_channel` on rejected packets; `subscription_filter` checks un-normalized `parsed.symbol`; and `VenueHealth.drops` is dead (`0`). |
| 4 | NaN, positive/negative infinity, negative prices/sizes, booleans, and malformed numeric strings are rejected | **PARTIALLY VERIFIED** | All tested invalid price/size types (`NaN`, `±inf`, `< 0`, `bool`, malformed strings, `Decimal("NaN"/"Infinity"/-1)`, `complex`, `10**400`, `"1e400"`) are atomically rejected for market fields. **Gaps:** `timestamp=nan/inf/-1/bool/string` is excluded from `numeric_valid` (falls back silently to `now` without incrementing `invalid_numeric_events`); `price=0.0`/`bid=0.0`/`ask=0.0` mutate `last_update_ts`/`sequence` without rejection; `VenueQuote.mid_price` overflows to `inf` at `1e308`. |
| 5 | Explicit zero-size values remain supported where intended | **VERIFIED** | `bid_size=0.0`, `ask_size=0.0`, and `TRADE` `size=0.0` are preserved (`is not None`), missing sizes default as intended (`1.0` for quotes, `0.0` for trades), and `micro_price`/`get_consolidated_nbbo` handle `0.0` sizes properly. |
| 6 | Asset normalization does not merge WBTC, perpetual contracts, USD, and USDT instruments incorrectly | **VERIFIED** | Tokenized lookup + strict 2-part delimiter parsing (`[-/_]`) preserves `BTC-USD`, `BTC-USDT`, `ETH-USD`, `ETH-USDT`, strips/uppercases `" btc-usd "`, and excludes `WBTC-USD`, `BTCUSDT-PERP`, `BTC-PERP`, `BTCUSD-SWAP`, `ETH-USDC`, `CBBTC-USD`, etc. |
| 7 | Lee-Ready remains explicitly documented as heuristic rather than ground truth | **VERIFIED** | Both `ObserverState` and `_infer_aggressor_side_lee_ready` docstrings explicitly document Lee-Ready as a heuristic estimate rather than exchange-reported truth (minor operational note: explicit `"side"` on incoming trade dicts is ignored, no-quote fallback defaults to `"SELL"`, and `dashboard.py` titles the table `"Recent Verified Trades"`). |

---

## Reproducible Verification Evidence

### 1. Existing Pytest Runs
1. **Assigned Agent 2 Suite:**
   ```powershell
   pytest external_sidecar/mdrap_observer/tests/test_observer_state.py external_sidecar/mdrap_observer/tests/test_observer_adversarial.py external_sidecar/mdrap_observer/tests/test_observer_sequence_domains.py external_sidecar/mdrap_observer/tests/test_venue_sequence_remediation.py -v --tb=short
   ```
   **Observed Result:** `53 passed, 1 warning in 2.02s`.

2. **Phase 2.5 Legacy Sequence Heuristic Suite:**
   ```powershell
   pytest external_sidecar/mdrap_observer/tests/test_sequence_heuristic_attack_phase25.py -v --tb=short
   ```
   **Observed Result:** `10 passed, 1 warning in 0.75s`.

---

## Detailed Adversarial Audit by Requirement

### Requirement 1: Epoch, Out-of-Order, Duplicate, and Unavailable Sequence Dispositions — **FAILED**

#### Verified Behavior
- `_compare_epochs()` (`state.py:103-125`): Correctly parses integer strings (`_compare_epochs("2", "10") == -1`, `_compare_epochs("10", "2") == 1`), matches mixed `int`/`str` (`_compare_epochs(2, "2") == 0`), preserves `epoch_id=0` (`_parse_event` only clears `""` to `None`), and orders ISO-8601 timestamps (`"2026-11-24T19:00:00Z"` < `"...01Z"`).
- When `feed_seq` is present (`seq is not None`), `ChannelSequenceState.update()` (`state.py:168-205`) validates `epoch_id` **before** `is_snapshot`: a delayed `is_snapshot=True` with stale `epoch_id` returns `SequenceDisposition.STALE_EPOCH` without rewinding `current_epoch_id` or `last_feed_seq`.
- Within an explicit epoch, `DUPLICATE` (`seq == last_feed_seq`) and `OUT_OF_ORDER` (`seq < last_feed_seq`) never rewind `last_feed_seq`.
- `feed_seq=None` returns `SequenceDisposition.UNAVAILABLE` (`state.py:563-565`); when `feed_seq` is `UNAVAILABLE` and `stream_seq` is `OUT_OF_ORDER` or `DUPLICATE`, `process_event()` rejects quote/trade mutation (`state.py:808-809`).
- When `stream_seq` is `OUT_OF_ORDER` (`seq=8` after `10`) across two gateways while `feed_seq` is monotonic/accepted on `gw_b` (`feed_seq=1`), `process_event()` accepts `gw_b` because `feed_disposition == ACCEPTED` (`state.py:806-809`).

#### Reproducible Defects & Edge-Case Flaws
1. **Stale-epoch packet/snapshot with `feed_seq=None` bypasses epoch validation (CRITICAL):**
   - *Source:* `VenueHealth.update_sequence()` (`state.py:563-565`) returns `SequenceDisposition.UNAVAILABLE` immediately if `seq is None`, never delegating `epoch_id` to `ChannelSequenceState.update()` (which itself also returns `UNAVAILABLE` at `state.py:160-161` before epoch validation).
   - *Observed Probe:* Establishing `COINBASE` `BTC-USD` at `epoch_id=2, feed_seq=100, bid=60000.0`, then sending `{"venue": "COINBASE", "symbol": "BTC-USD", "epoch_id": 1, "is_snapshot": True, "bid": 1000.0, "ask": 1001.0}` (no `feed_seq`) resulted in `bid: 1000.0, ask: 1001.0, stale_epoch_packets: 0`.
2. **Unscoped (`epoch_id=None`) out-of-order rewind allows delayed-packet quote poisoning (HIGH):**
   - *Source:* `ChannelSequenceState.update()` (`state.py:244-246`) executes `self.last_feed_seq = seq` on unscoped out-of-order packets (`seq != 0`, not reset `seq == 1 and last > 10`) for legacy test compatibility.
   - *Observed Probe:* After `feed_seq=100` (`bid=60000.0`), sending `feed_seq=50` (`bid=10000.0`) rejected the packet (`OUT_OF_ORDER`) **but rewound `last_feed_seq = 50`**. Sending delayed `feed_seq=51` (`bid=10001.0`) then returned `ACCEPTED` and overwrote `bid=10001.0`.
3. **Unscoped packet (`epoch_id=None`) on an already epoch-scoped channel triggers `DEGRADED_UNSCOPED_RESET` (HIGH):**
   - *Source:* `ChannelSequenceState.update()` (`state.py:195-242`) does not block `epoch_id=None` packets when `self.current_epoch_id is not None`.
   - *Observed Probe:* On a channel at `epoch_id=2, last_feed_seq=100, bid=60000.0`, sending `{"feed_seq": 1, "bid": 1000.0}` (no `epoch_id`) triggered `DEGRADED_UNSCOPED_RESET`, rewound `last_feed_seq = 1` (keeping `current_epoch_id = 2`), and overwrote `bid = 1000.0`.
4. **Channel scoping splits canonical books across raw symbol aliases and gateway transitions (MEDIUM):**
   - *Source:* `ObserverState.process_event()` passes un-normalized `parsed.symbol` to `VenueHealth.update_sequence()` (`state.py:797`), producing `channel_key = f"{gateway_id or 'default'}:{symbol or 'ALL'}"` (`state.py:570`), while `self.quotes[asset][venue]` (`state.py:817`) is a single shared object per canonical `(asset, venue)`.
   - *Observed Probe:* Sending `KRAKEN` `"XBT/USD"` at `epoch_id=2, feed_seq=100, bid=60000.0`, followed by `"XBT-USD"` at `epoch_id=1, feed_seq=1, bid=1000.0`, created two channels (`['default:XBT/USD', 'default:XBT-USD']`) and overwrote `quotes["BTC-USD"]["KRAKEN"].bid_price = 1000.0`. Similarly, changing `gateway_id` from `gw_a` to `gw_b` starts a fresh `ChannelSequenceState` that can overwrite `quotes[asset][venue]` with older prices, and `feed_seq=None` + `stream_seq=0` (or `-1`) skips `StreamHealth.update()` (`state.py:786`) and is `ACCEPTED` even after `stream_seq=10`.
5. **Negative `feed_seq` breaks uninitialized sentinel (`last_feed_seq < 0`) (LOW):**
   - *Source:* `ChannelSequenceState.update()` (`state.py:208`).
   - *Observed Probe:* `ch.update(-5)` followed by `ch.update(-5)` returned `(ACCEPTED, ACCEPTED)` with `feed_duplicates == 0` because `-5 < 0` kept re-entering the initialization branch.
6. **`_compare_epochs()` edge cases (LOW):**
   - *Observed Probe:* `_compare_epochs("02", "2") == -1`; `_compare_epochs("ep2", "ep10") == 1` (lexicographic); `_compare_epochs(10, "ep2") == -1` (mixed int/non-int falls back to `str` compare); `_compare_epochs(9, "100-abc") == 1`; `_compare_epochs(1.2, 1.10) == 1` (`int()` truncates floats to `1 == 1` then compares `"1.2" > "1.10"`). Also `epoch_id="   "` (whitespace) is not normalized to `None`, and `bool` (`True`/`False`) is accepted as `int`.

---

### Requirement 2: Rejected Packets Cannot Mutate State — **FAILED**

#### Verified Behavior
- `VenueQuote.bid_price`, `ask_price`, `bid_size`, `ask_size`, `last_update_ts`, `sequence`, `trades`, `_last_trade_price`, `_last_trade_side`, `get_consolidated_nbbo()`, and `micro_price` are mutated exclusively in Stage 5 (`state.py:817-849`), after all sequence disposition and `numeric_valid` guards.

#### Reproducible Defects
1. **Rejected packets resurrect `"STALE"` venues back to `"CONNECTED"` and update `last_seen_ts` (HIGH):**
   - *Source:* `VenueHealth.update_sequence()` (`state.py:558-561`) unconditionally mutates:
     ```python
     self.events_received += 1
     self.last_seen_ts = time.time()
     self.status = "CONNECTED"
     self.feed_type = feed_type
     ```
     before checking `disposition` or `parsed.numeric_valid`.
   - *Observed Probe:* After `KRAKEN` transitioned to `status == "STALE"`, sending either a rejected `STALE_EPOCH` packet (`epoch_id=1`) or a rejected `invalid_numeric` packet (`bid=float("nan")`) mutated `status` back to `"CONNECTED"` and advanced `last_seen_ts` (`last_seen_changed=True`). It also overwrites `feed_type` if `raw_source` contains `"SIM"`/`"TEST"`.
2. **Invalid-numeric packets poison channel `current_epoch_id` and `last_feed_seq` before rejection (HIGH):**
   - *Source:* `ObserverState.process_event()` calls `self.health[venue].update_sequence(...)` at `state.py:791` **before** checking `if not parsed.numeric_valid:` at `state.py:812`.
   - *Observed Probe:* On `COINBASE` at `epoch_id=2, feed_seq=10, bid=60000.0`, sending `{"venue": "COINBASE", "symbol": "BTC-USD", "epoch_id": 99, "feed_seq": 1, "bid": float("nan")}` incremented `invalid_numeric_events = 1` **and** transitioned `current_epoch_id` to `99` (`last_feed_seq = 1`). A subsequent valid packet at `epoch_id=2, feed_seq=11, bid=60050.0` was then falsely rejected as `STALE_EPOCH` (`bid` stuck at `60000.0`, `stale_epoch_packets = 1`)!
3. **Rejected and unknown-venue events inflate throughput timestamps (LOW):**
   - *Source:* `self._event_timestamps.append(now)` (`state.py:773`) executes at the top of `process_event()` before venue matching, sequence rejection, or numeric validation.

---

### Requirement 3: Sequence Diagnostics Accuracy — **FAILED**

#### Verified Behavior
- `stale_epoch_packets`, `feed_duplicates`, `feed_out_of_order`, `feed_gaps`, `feed_snapshots`, `feed_resets`, `degraded_resets`, `epoch_unavailable`, `feed_seq_unavailable`, `invalid_numeric_events`, and `StreamHealth` metrics accurately capture standard scoped and transport rejections.

#### Reproducible Defects
1. **`stale_epoch_packets` omits stale-epoch packets lacking `feed_seq`:** (`state.py:563-565` returns `UNAVAILABLE` without updating `stale_epoch_packets`; observed `0`).
2. **`gateway_unscoped` off-by-one and multi-symbol false positive (`state.py:567`):**
   - *Source:* `if gateway_id is None and len(self.channels) > 1: self.gateway_unscoped += 1`
   - *Observed Probe:* With 1 existing gateway channel (`gw_a:BTCUSDT`), the first unscoped packet (`gateway_id=None`) sees `len(channels) == 1` and logs `gateway_unscoped = 0` (missed!). Conversely, a single unscoped gateway (`gateway_id=None`) trading 2 symbols (`BTC-USD`, `ETH-USD`) produces `len(channels) == 2` and increments `gateway_unscoped = 1` on the third packet even though no multi-gateway ambiguity exists.
3. **`VenueHealth.last_feed_seq` switches `_last_active_channel` on rejected packets (`state.py:573`):**
   - *Observed Probe:* With `gw_a` active at `feed_seq=101` and `gw_b` at `50`, a rejected `STALE_EPOCH` packet on `gw_b` caused `vh.last_feed_seq` to flip from `101` to `50`.
4. **`subscription_filter` compares against un-normalized `parsed.symbol` (`state.py:787`):**
   - *Observed Probe:* With `ObserverState(subscription_filter="BTC-USDT")`, sending `BINANCE` `"BTCUSDT"` with `seq=1` then `seq=3` set `is_filtered=True`, recording `stream_health.gaps == 0` and `filtered_events == 1` for a subscribed symbol's transport gap.
5. **Unscoped OOO rewind causes phantom forward gaps:** As proven in `test_sequence_heuristic_attack_phase25.py` and Probe 1e, `seq=100 -> seq=50 (OOO) -> seq=101` produces a phantom gap of `50`.
6. **Unused/skipped diagnostics:** `VenueHealth.drops` (`state.py:441`) is never incremented anywhere in `state.py`; `invalid_numeric_events` is skipped when `asset not in self.quotes` (`state.py:801-803` returns before `812`).

---

### Requirement 4: Numeric Validation — **PARTIALLY VERIFIED**

#### Verified Behavior
- `_parse_optional_nonneg_finite_float()` (`state.py:66-85`) returns `(None, False)` for `float("nan")`, `float("inf")`, `float("-inf")`, `-1.0`, `True`, `False`, `"not_a_float"`, `""`, `Decimal("NaN")`, `Decimal("Infinity")`, `Decimal("-1")`, `complex(1, 2)`, `10**400` (`OverflowError`), and `"1e400"`, while accepting valid `Decimal("60000.5")` (`(60000.5, True)`), `0.0`, and finite non-negative floats.
- Mixed valid+invalid market fields (`bid`, `ask`, `price`, `size`, `bid_size`, `ask_size`) are atomically blocked from mutating quotes/trades and increment `invalid_numeric_events`.

#### Gaps & Edge-Case Flaws
1. **`timestamp=nan / +inf / -inf / negative / bool / malformed` is NOT rejected:**
   - *Source:* `state.py:711-714` computes `ts_val, ts_ok = _parse_optional_nonneg_finite_float(raw_ts)` and falls back to `now` when `not ts_ok`, **omitting `ts_ok` from `numeric_valid`**.
   - *Observed Probe:* Sending `{"bid": 60010.0, "ask": 60012.0, "timestamp": float("nan")}` updated `bid_price` to `60010.0` with `invalid_numeric_events == 0` and `last_update_ts == now`. While this avoids storing `NaN` in `last_update_ts`, corrupted timestamps are never flagged or rejected.
2. **`price=0.0`, `bid=0.0`, `ask=0.0` partially mutate quote metadata without rejection:**
   - *Source:* `_parse_optional_nonneg_finite_float(0.0)` returns `(0.0, True)`, so Stage 5 updates `quote.last_update_ts` and `quote.sequence` (`state.py:818-819`) even though `> 0.0` guards (`state.py:821,824,828`) ignore `0.0` prices, with `invalid_numeric_events == 0`.
3. **`VenueQuote.mid_price` overflows to `inf` on extreme finite floats (`1e308`):**
   - *Source:* `state.py:341` evaluates `(self.bid_price + self.ask_price) / 2.0`. For `bid_price=1e308, ask_price=1e308`, `mid_price` returned `inf` (while `micro_price` safely returned `1e308` via its overflow fallback).
4. **Crossed books (`bid > ask` with valid positive floats):** Accepted into `VenueQuote` (`is_crossed=True`, `spread=-1000.0`) and reflected in `get_consolidated_nbbo()` (`(61000.0, 1.0, 60000.0, 1.0)`), consistent with `test_crossed_book_detection` but unflagged at NBBO level.
5. **Dict `"type"` vs `"event_type"` mismatch:** `_parse_event` (`state.py:646`) checks `("event", "event_type")` and ignores `"type"`, so `{"type": "TRADE", "price": 60000.0, ...}` is parsed as `"TICK"` (`trades` remains empty).

---

### Requirement 5: Explicit Zero-Size Support — **VERIFIED**

- **Observed Probe & Tests:**
  - `bid_size=0.0` and `ask_size=0.0` (with positive `bid`/`ask`) are preserved as `0.0` on `VenueQuote` (`state.py:823,826` use `is not None`), whereas omitted sizes default to `1.0`.
  - `TRADE` events with `size=0.0` (or `quantity=0.0`) produce `TradePrint(..., size=0.0)` (`state.py:833`), and missing trade size defaults to `0.0`.
  - Object-attribute events (`CanonicalEvent`-style dataclass with `bid_size=0.0, ask_size=0.0, quantity=0.0, sequence_number=0, epoch_id=0`) also preserve all zero values accurately.
  - `get_consolidated_nbbo()` preserves `0.0` top-of-book sizes (`(60000.0, 0.0, 60002.0, 0.0)`), and `VenueQuote.micro_price` handles one-sided and two-sided zero sizes accurately.
- **Minor Boundary Note:** Sending `bid_size=0.0` in a partial update where `bid=None` (omitted) leaves `quote.bid_size` unchanged because `state.py:821` gates size updates on `parsed.bid is not None and parsed.bid > 0.0`.

---

### Requirement 6: Asset Normalization Isolation — **VERIFIED**

- **Observed Probe (`normalize_asset`):**
  - Core spot mappings: `'BTC-USD' -> 'BTC-USD'`, `'BTCUSDT' -> 'BTC-USDT'`, `'XBT/USD' -> 'BTC-USD'`, `'ETH/USDT' -> 'ETH-USDT'`, `' btc-usd ' -> 'BTC-USD'`.
  - Non-core / derivatives / wrapped / other-quote exclusions (preserved verbatim and rejected from `self.quotes`): `'WBTC-USD'`, `'BTCUSDT-PERP'`, `'BTC-PERP'`, `'BTCUSD-SWAP'`, `'ETH-USDC'`, `'CBBTC-USD'`, `'BTC:USD'`, `'BTC-USD-241227'`, `'XBT-USD-SWAP'`.
  - `BTC-USD` and `BTC-USDT` remain isolated in `ObserverState.quotes` and `get_consolidated_nbbo()`, with USDT FX scaling applied only when `usdt_fx_rate` is explicitly supplied.

---

### Requirement 7: Lee-Ready Heuristic Documentation — **VERIFIED**

- **Source & Probe Verification:**
  - `ObserverState` docstring (`state.py:612-616`) and `_infer_aggressor_side_lee_ready` docstring (`state.py:745-748`) both explicitly document Lee-Ready as a heuristic estimate derived from top-of-book quotes and tick rule rather than guaranteed exchange-reported aggressor-side truth.
- **Minor Operational Notes:**
  - `_parse_event` / `process_event` (`state.py:829`) does not read an explicit `"side"` field if provided on incoming trades, always overwriting it with the Lee-Ready heuristic; when no quote or prior trade exists, `_infer_aggressor_side_lee_ready` defaults to `"SELL"` (`state.py:761`) rather than `"UNKNOWN"`.
  - `external_sidecar/mdrap_observer/observer/dashboard.py:126` renders these trades under the table title `"Recent Verified Trades"` without a heuristic qualifier.

---

## Missing Adversarial Test Cases Recommended

1. **Stale-epoch packet/snapshot with `feed_seq=None`** — asserting `STALE_EPOCH` disposition, `stale_epoch_packets` increment, and zero quote mutation.
2. **Invalid-numeric packet (`bid=NaN` or `"bad"`) carrying a higher `epoch_id` or `feed_seq`** — asserting `current_epoch_id` and `last_feed_seq` are NOT mutated before numeric validation passes.
3. **Rejected packet (`STALE_EPOCH`, `OUT_OF_ORDER`, `DUPLICATE`, `invalid_numeric`) arriving on a `"STALE"` venue** — asserting `status` remains `"STALE"` and `last_seen_ts` does not advance.
4. **Unscoped (`epoch_id=None`) out-of-order sequence followed by `seq + 1` (`100 -> 50 -> 51`), and unscoped `seq=1` arriving on an epoch-scoped channel** — asserting delayed packets cannot poison live quotes.
5. **Cross-alias stale-epoch poisoning (`"XBT/USD"` epoch 2 followed by `"XBT-USD"` epoch 1 on `KRAKEN`)** — asserting channel keying uses canonical normalized `asset` rather than raw `parsed.symbol`.
6. **`gateway_unscoped` accuracy** — 1 existing gateway + 1st `gateway_id=None` event (`== 1`), and single `gateway_id=None` across 2 symbols (`== 0`).
7. **`timestamp=nan/inf/-1/bool/string`, `price=0.0`, `10**400`, `Decimal`, `complex`, and `1e308` `mid_price` overflow** — explicit boundary assertions.
8. **`subscription_filter="BTC-USDT"` with raw `"BTCUSDT"` gap** — asserting `StreamHealth.gaps` (not `filtered_events`) increments.
9. **Non-dict object (`CanonicalEvent`-like) ingestion** — covering `epoch_id=0`, `sequence_number=0`, `bid_size=0.0`, `ask_size=0.0`, `quantity=0.0`, and `NaN` fields.
