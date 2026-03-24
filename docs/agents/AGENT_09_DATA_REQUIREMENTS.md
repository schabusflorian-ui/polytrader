# Agent 09: Systematic Portfolio — Data Requirements and Design

**Document:** Phase 0 output for [AGENT_09_systematic_portfolio.md](../PROMPTS/AGENTS/AGENT_09_systematic_portfolio.md).

## 1. Data Check

- **Script:** `python3 scripts/monitoring/check_historical_data.py`
- **Result:** Database connects; markets and OHLCV tables exist. Script reports total markets and OHLCV bar counts per timeframe (1m, 5m, 1h, 1d). For implementation we rely on:
  - Historical OHLCV available via backtest data provider.
  - Roadblocks doc: 190k+ OHLCV bars and 11k+ markets with 47+ hours of data have been reported in the past; strategies must work with whatever the check script and backtest provider expose.

## 2. Multi-Market and Correlation

- **Multi-market:** Backtest engine calls `analyze(market, market_data, context)` per market. There is no single “portfolio view” call in the current contract. Portfolio logic (risk parity, rebalancing) is implemented as **Option A**: single-market strategies that emit signals per market; a future portfolio layer can aggregate and apply risk parity / rebalancing.
- **Correlation:** No dedicated correlation API required for the first strategies. Correlation can be computed later from historical OHLCV (rolling return correlations) in a portfolio layer if needed. Agent 09’s first strategies use only single-market OHLCV (e.g. volatility, returns) at decision time.

## 3. Risk Metrics

- **Source:** Computed from OHLCV in the strategy: e.g. rolling standard deviation of returns (volatility), recent return. No external risk API required for Phase 1.

## 4. Historical Portfolio Data

- **Status:** Not required for Phase 1. First version uses backtest engine’s position/PnL as the portfolio state. No separate historical portfolio DB.

## 5. Architecture Decision: Option A

- **Choice:** **Option A — Portfolio as allocator on top of signals.**
- Strategies remain **single-market**, returning `StrategyResult` per market. Risk-parity style is reflected in **signal strength** (e.g. inverse volatility) and **portfolio-style risk controls** (stop -12% to -15%, take-profit +25% to +40%, time exit). A future portfolio layer can consume these signals and apply multi-asset risk parity and rebalancing; current backtest runs each strategy per market as today.

## 6. Ex-Ante Only

- All inputs are from **current or past** data only: OHLCV up to “now”, no future prices, no resolution outcomes, no filters based on historical win rates or “markets that worked well.”
