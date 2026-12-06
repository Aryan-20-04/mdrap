# MDRAP Observer — Functional Verification Report

**Date:** 2026-11-24  
**Verified Platform:** `Windows-11-10.0.26200-SP0 AMD64`, Python `3.13.1`  
**Verification Commands:**
1. `pytest external_sidecar/mdrap_observer/tests/ -v --tb=short` -> `43 passed in 11.99s`
2. `python verify_observer_functional.py` -> Exit code `0`

---

## 1. Public API & Read-Only Contract (`VERIFIED`)

AST inspection of all Python modules under `external_sidecar/mdrap_observer/observer/*.py` confirmed the exact set of `mdrap` imports:
- `client.py`: `from mdrap.service import StreamClient`
- `client.py`: `from mdrap.shm import SHMReader`

Zero internal `mdrap` engine/storage/execution symbols are imported. No order-routing, account-credential, or publisher-mutation paths exist in Observer.

---

## 2. Symbol Normalization (`PARTIALLY VERIFIED`)

Executed `normalize_asset(symbol)` across 14 spot, cross-venue, and derivative/wrapped edge cases:

| Input | Actual Output | Expected Semantic Behavior | Status |
| :--- | :--- | :--- | :--- |
| `"BTCUSDT"` | `"BTC-USDT"` | Separate Tether quote currency | **VERIFIED** |
| `"BTC-USD"` | `"BTC-USD"` | Preserve USD quote currency | **VERIFIED** |
| `"XBT/USD"` / `"xbt/usd"` | `"BTC-USD"` | Kraken XBT alias mapping | **VERIFIED** |
| `"XBT_USDT"` | `"BTC-USDT"` | Kraken XBT/USDT mapping | **VERIFIED** |
| `"ETHUSDT"` | `"ETH-USDT"` | Separate ETH-USDT | **VERIFIED** |
| `"ETH-USD"` | `"ETH-USD"` | Preserve ETH-USD | **VERIFIED** |
| `"BTC"` / `"XBT"` / `"ETH"` | `"BTC-USD"` / `"ETH-USD"` | Bare asset defaults to USD | **VERIFIED** |
| `"SOL-USD"` / `"BTC-EUR"` | `"SOL-USD"` / `"BTC-EUR"` | Unmonitored pairs returned unchanged | **VERIFIED** |
| `"WBTC-USD"` | `"BTC-USD"` | Substring match `"BTC" in s` collides wrapped BTC with spot `BTC-USD` | **DEFECT / LIMITATION** |
| `"BTCUSDT-PERP"` | `"BTC-USDT"` | Substring match `"BTC"` + `"USDT"` strips derivative suffix | **DEFECT / LIMITATION** |

No implicit FX conversion between USD and USDT occurs in `normalize_asset` or `get_consolidated_nbbo` unless `usdt_fx_rate` is explicitly passed (`test_state_currency_pair_isolation_and_fx_conversion`).

---

## 3. Market-Data State & Quote Integrity (`PARTIALLY VERIFIED` — Defect Found)

### 3.1 Verified Behaviors
- **NBBO Selection:** With Coinbase (`60000.0 x 2.0 / 60005.0 x 3.0`), Kraken (`60001.0 x 1.5 / 60004.0 x 0.5`), and Binance (`60010.0 x 5.0 / 60011.0 x 5.0`), `get_consolidated_nbbo("BTC-USD")` returned `(60001.0, 1.5, 60004.0, 0.5)` and `BTC-USDT` returned `(60010.0, 5.0, 60011.0, 5.0)` (**VERIFIED**).
- **Zero Size Preservation:** Explicit `bid_size=0.0, ask_size=0.0` preserved `0.0` (did not fall back to `default=1.0`, because `event.get("bid_size")` returns `0.0` which is not `None`) (**VERIFIED**).
- **Null / Non-Numeric Input:** `process_event(None)`, `{}`, missing venue, `"not_a_float"`, and boolean `feed_seq=True` (`_parse_optional_int(True) -> None`) did not crash and incremented `feed_seq_unavailable = 1` (**VERIFIED**).

### 3.2 Empirically Observed State Defects
1. **Stale-Epoch & Out-of-Order Quote Poisoning (`FAILED` / Defect):**
   - **Observed Test Output:**
     - `COINBASE` was seeded with `epoch_id=2, feed_seq=10, bid=60000.0, ask=60005.0`.
     - A stale packet arrived with `epoch_id=1, feed_seq=5, bid=50000.0, ask=50001.0`.
     - `ChannelSequenceState` incremented `stale_epoch_packets = 1`, **but `ObserverState.process_event()` still fell through (`state.py:554-577`) and overwrote `COINBASE` to `50000.0 / 50001.0`**, corrupting `BTC-USD` NBBO to an artificially crossed `(60001.0, 1.5, 50001.0, 99.0)`.
     - Similarly, an out-of-order `KRAKEN` packet (`epoch_id=2, feed_seq=15` after `feed_seq=20`) incremented `out_of_order = 1`, yet still overwrote KRAKEN's live quote with `55000.0 / 55002.0`.
2. **Non-Finite `Inf` Acceptance (`FAILED` / Defect):**
   - `bid=float("nan")` failed `bid > 0`, leaving `bid_price=0.0`, **but `ask=float("inf")` satisfied `ask > 0` and stored `quote.ask_price = inf`**.
3. **Time-Based Stale Detection Not Wired in CLI (`PARTIALLY VERIFIED`):**
   - `VenueHealth.check_stale()` works cleanly when `state.check_all_stale()` is explicitly called (`test_stale_feed_detection`), **but neither `observer/cli.py` nor `observer/dashboard.py` invokes `check_all_stale()` during execution**.

---

## 4. Microprice Verification (`PARTIALLY VERIFIED`)

- **Formula Checked:** `(P_ask * Q_bid + P_bid * Q_ask) / (Q_bid + Q_ask)`
- **Asymmetric Book (`bid=100.0 x 1.0, ask=104.0 x 3.0`):** Returned `101.0`, matching `(104*1 + 100*3) / 4 = 101.0` (**VERIFIED**).
- **Zero-Size Fallback (`bid=60000.0 x 0.0, ask=60002.0 x 0.0`):** Returned `mid_price = 60001.0` with no `ZeroDivisionError` (**VERIFIED**).
- **One-Sided Quote (`bid=60000.0, ask=0.0`):** Returned `60000.0` (**VERIFIED**).
- **Negative Size Edge Case (`bid=100.0 x -1.0, ask=102.0 x 3.0`):** Because `total_size = 2.0 > 0`, computed `(102 * -1 + 100 * 3) / 2 = 99.0` (below best bid `100.0`) due to missing `bid_size >= 0 and ask_size >= 0` guard (**DEFECT**).

---

## 5. Trade Classification — Lee-Ready Heuristic (`PARTIALLY VERIFIED`)

Verified runtime outputs against seeded quote `100.0 / 104.0` (mid `102.0`):
- Trade `>= ask` (`60004.0 >= 60004.0`): `"BUY"` (**VERIFIED**)
- Trade `<= bid` (`60000.0 <= 60000.0`): `"SELL"` (**VERIFIED**)
- Trade at exact midpoint `102.0` (no prior trade): `"BUY"` (`price >= quote.mid_price` fallback) (**VERIFIED**)
- Zero-tick at `102.0`: `"BUY"` (inherits `_last_trade_side`) (**VERIFIED**)
- Downtick at `101.5`: `"SELL"` (**VERIFIED**)
- Zero-tick at `101.5`: `"SELL"` (**VERIFIED**)
- **Documentation Gap:** Lee-Ready is strictly a heuristic (not guaranteed aggressor-side truth for midpoint dark/iceberg fills or stale top-of-book), **but `observer/state.py` and `README.md` do not explicitly document it as a heuristic**.

---

## 6. Event Integrity & Sequence Domains (`VERIFIED`)

Verified across `test_observer_sequence_domains.py` (6 tests), `test_sequence_heuristic_attack_phase25.py` (10 tests), and `test_venue_sequence_remediation.py` (8 tests) — all 24 sequence-domain/remediation tests passed:
- Separate tracking of transport stream (`StreamHealth`), upstream venue feed (`VenueHealth`), and `(gateway_id, symbol)` channels (`ChannelSequenceState`).
- Sequence `0` supported cleanly without conflating with `None` (`feed_seq_unavailable`).
- Deterministic `epoch_id` transitions reset baselines cleanly (`feed_resets += 1`) and flag prior-epoch packets (`stale_epoch_packets += 1`).
- Unrecognized venues (`UNKNOWN_EXCHANGE`) and unsupported symbols (`SOL-USD`) do not enter `ObserverState.quotes` or crash processing; note that unrecognized symbols on a *known* venue still create entries in `VenueHealth.channels` before the `asset not in self.quotes` early return (`state.py:554-566`).
