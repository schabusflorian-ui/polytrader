# Agent 07 – Cross-Market (Cross-Venue) Arbitrage

## Purpose

Avoid over-allocating to markets that are being arbitraged across venues (e.g. Polymarket vs Kalshi vs PredictIt). When capital flows between platforms, prices track each other and our edge is limited.

## Rule (from improvement plan 3.5)

**Skip when**: there is a similar market on another venue and the price is **within 2%** of our market’s price.

- Same event, different venue → prices tend to track.
- Within 2% → cross-venue arbitrage is active; we avoid or reduce size.

## Implementation

- **Module**: `AntiArbitrageFilter.detect_cross_market_arbitrage()` in  
  `src/polytrader/signals/polymarket/anti_arbitrage_filter.py`.
- **Signature**:  
  `detect_cross_market_arbitrage(market, external_price=None, our_price=None, within_pct_threshold=0.02)`  
  Returns `True` if cross-market arbitrage is detected (skip), `False` otherwise.
- **Behavior**:
  - If `external_price` is `None`, returns `False` (no external data).
  - If `our_price` is not provided, attempts to use `market.outcomes[0].price` when available.
  - If both prices are available, returns `True` when  
    `abs(our_price - external_price) <= within_pct_threshold` (default 2%).

## Production (when Kalshi/PredictIt APIs are available)

1. **Resolve similar markets**: Query Kalshi/PredictIt for the same or closely related event.
2. **Compare prices**: Fetch external price and our orderbook mid (or outcome price).
3. **Apply rule**: Call `detect_cross_market_arbitrage(market, external_price=..., our_price=...)`; if `True`, skip or reduce size for that market.
4. **Optional**: Detect “instant corrections” when our price and external price diverge then snap back (further evidence of cross-venue arbitrage).

## Usage in strategies

- Strategies or the market filter can call `detect_cross_market_arbitrage()` when external prices are available (e.g. from a separate Kalshi/PredictIt feed).
- When `True`, treat the market as arbitrage-dominated for that check and apply the same skip/reduce logic as for other arbitrage filters.
