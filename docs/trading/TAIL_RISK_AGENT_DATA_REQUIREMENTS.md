# Tail Risk Agent (Universa) – Data Requirements and Feasibility

## Phase 0 Summary

This document records what data is available for the Universa Tail Risk agent and which tail signals are feasible with the current database (no external fear index or extreme-events DB).

## Data Check

- **Script**: `scripts/monitoring/check_historical_data.py`
- **OHLCV**: Available by timeframe (1m, 5m, 1h, 1d). Use for realized volatility and regime detection.
- **Resolution**: `Market.resolution_date`, `Market.resolved_outcome_id`; `Outcome.resolved_price`, `Outcome.is_winning`. Backtest data provider prefetches markets and outcomes; resolution is known only after the fact—**do not use for ex-ante signals**.
- **Outcomes**: `market_data.all_outcomes` with `Outcome.id`, `Outcome.price` (current). Use `outcome.id` for signals, not `market.id`.

## Feasible Tail Signals (Ex-Ante Only)

1. **Tail outcome = low price**  
   Outcome with price below a threshold (e.g. &lt; 0.10) is a “tail” bet: low implied probability, high payoff if it wins (e.g. 1/price).

2. **Optionality**  
   Payoff multiplier = 1 / price (binary outcome pays 1). Require multiplier ≥ `optionality_multiplier` (e.g. 10x → price ≤ 0.10).

3. **Realized volatility**  
   From `market_data.ohlcv` (DataFrame: open, high, low, close, volume). Compute rolling std of returns; use for volatility regime (e.g. `VolatilityRegimeDetector`) or to gate/scale tail bets (e.g. only when vol is elevated).

4. **Liquidity / volume**  
   `Market.liquidity`, `Market.volume_24h` — ex-ante filters only.

5. **Time to resolution**  
   `Market.end_date` — ex-ante; e.g. prefer markets with sufficient time to resolution.

## Not Available (Out of Scope for v1)

- Historical “extreme events” database.
- Fear/greed index or external tail risk indicators.
- Volatility surface or implied vol.
- Cross-market stress indicators.

## Backtest Data Flow

- `DataProvider.prefetch_market_data()` loads markets, outcomes, OHLCV per outcome, orderbook.
- `BacktestEngine._build_market_data()` builds `MarketData(market=..., ohlcv=DataFrame, orderbook=..., all_outcomes=outcomes)`.
- Strategies must use `market_data.all_outcomes[i].id` for `Signal.outcome_id`.

## Validation Before Competition

- **Walk-forward**: Use `polytrader.backtest.walk_forward.WalkForwardAnalyzer`; target `overfitting_score < 1.5`.
- **Bias detection**: Use `polytrader.backtest.bias_detection.BiasDetector.detect_all_biases(backtest_result=..., walk_forward_result=...)`; ensure no survivorship, look-ahead, or insufficient sample (≥50 trades, ≥90 days).
- **Ex-ante filters only**: Liquidity, volume, time-to-close, current volatility; no future resolution or performance.
