# Agent 09: Systematic Portfolio — Implementation Notes

**Prompt:** [PROMPTS/AGENTS/AGENT_09_systematic_portfolio.md](../PROMPTS/AGENTS/AGENT_09_systematic_portfolio.md)

## What Was Implemented

### Strategies (Option A: Single-Market)

- **systematic_risk_parity** ([`systematic_risk_parity_strategy.py`](../src/polytrader/signals/polymarket/strategies/systematic_risk_parity_strategy.py))  
  Multi-horizon, ex-ante Sharpe strength, optional min Sharpe and high-edge uncap. **Asymmetric risk controls:** stop -10%, take-profit +40%, trailing 8%. Context: skip when available capital &lt; min_capital_pct or positions ≥ max_positions_for_signal.

- **regime_adaptive_systematic** ([`regime_adaptive_systematic_strategy.py`](../src/polytrader/signals/polymarket/strategies/regime_adaptive_systematic_strategy.py))  
  Same risk-parity logic; **no signal in range regime** (`skip_range_regime=True`). High-vol scale-down, high-edge uncap. Same asymmetric bands and context checks.

- **thorp_quantitative** ([`thorp_quantitative_strategy.py`](../src/polytrader/signals/polymarket/strategies/thorp_quantitative_strategy.py))  
  **Multi-horizon** (short/medium), medium alignment, Thorp/Kelly edge proxy from medium window. High-edge uncap. Same asymmetric bands and context checks.

### Registration

- **register_agent09_strategies** ([`register_agent09_strategies.py`](../src/polytrader/signals/polymarket/strategies/register_agent09_strategies.py)) registers all three strategies in a `StrategyRegistry`.
- **register_agent_09.py** ([`scripts/agents/register_agent_09.py`](../scripts/agents/register_agent_09.py)) runs strategy registration then registers the **systematic_portfolio** agent with `strategy_names = ["systematic_risk_parity", "regime_adaptive_systematic", "thorp_quantitative"]`.
- **register_agents.py** keeps `systematic_portfolio.strategy_names = []` so the central script (which uses a fresh empty registry) does not require Agent 09 strategies to be pre-registered. Use **register_agent_09.py** to register strategies and the agent with the two strategy names.

### Data and Design

- **Data:** See [AGENT_09_DATA_REQUIREMENTS.md](AGENT_09_DATA_REQUIREMENTS.md). Strategies use single-market OHLCV only; volatility and returns are computed in-strategy (ex-ante). No multi-market or correlation API required for this implementation.
- **Architecture:** Option A — portfolio as allocator on top of signals. Strategies remain single-market; a future portfolio layer can apply risk parity / rebalancing across markets.

### Risk Controls (competition tuning)

- **Asymmetric bands:** Stop-loss -10%, take-profit +40% (let winners run, cut losers).
- **Optional vol-scaled stop** (systematic_risk_parity): Set `use_vol_scaled_stop=True`; stop scales with ex-ante volatility from signal metadata. See [AGENT_09_IMPROVEMENT_PLAN.md](AGENT_09_IMPROVEMENT_PLAN.md).
- Trailing stop 8%; time-based exit 24h.
- Implemented in each strategy’s `get_risk_controls_for_signal()`.

### Bias Prevention

- No look-ahead: only past OHLCV (e.g. last `lookback_bars`) used for volatility and return.
- Outcome ID from `market_data.all_outcomes[0].id` (per roadblocks).
- Defensive handling: missing OHLCV, no outcomes, or insufficient bars return empty `StrategyResult`.

## How to Run

1. **Register Agent 09 (strategies + agent)**  
   ```bash
   python3 scripts/agents/register_agent_09.py
   ```

2. **Unit tests**  
   ```bash
   python3 -m pytest tests/unit/signals/test_agent09_systematic_risk_parity.py tests/unit/signals/test_agent09_thorp_quantitative.py -v
   ```

4. **Backtest / walk-forward / bias**  
   - Backtest and walk-forward require a DB and a strategy registry that includes Agent 09 strategies (e.g. call `register_agent09_strategies(registry)` before creating `AgentStrategyRegistry(strategy_registry=registry)` and running the backtest).
   - Run walk-forward and bias detection (e.g. `BiasDetector(min_trades=50, min_days=90)`) as per the prompt and [docs/BIAS_PREVENTION_GUIDE.md](BIAS_PREVENTION_GUIDE.md). Target: overfitting_score < 1.5, ≥50 trades, ≥90 days, pass all bias checks.

## Tuning and validation (post-audit)

See [AGENT_09_IMPROVEMENT_PLAN.md](AGENT_09_IMPROVEMENT_PLAN.md) and [AGENT_09_EXPERT_PANEL_AUDIT.md](AGENT_09_EXPERT_PANEL_AUDIT.md).

- **Regime scale vs skip:** Regime-adaptive strategy supports `skip_range_regime=False` (default True). When False, in range regime strength is scaled by `range_regime_scale` instead of no signal. Backtest both modes across trend/range periods to choose.
- **Entry bar:** Tune `min_abs_return_for_signal` (default 1.5%) and optional `min_sharpe_for_signal` with walk-forward; higher values reduce trades and may improve Sharpe.
- **Edge/caps:** Tune `max_strength`, `max_strength_high_edge`, Thorp `kelly_fraction` and `max_edge_for_cap` with backtest; validate high-edge uncap does not overbet when edge proxy is noisy.
- **Param tuning:** Use [scripts/agents/tune_agent09_params.py](scripts/agents/tune_agent09_params.py) to run backtest with param overrides, or pass overrides via backtest CLI if supported.

## Limitations and Next Steps

- **Portfolio layer:** Multi-asset risk parity and rebalancing are not implemented; strategies emit per-market signals. Design: [AGENT_09_PORTFOLIO_LAYER_DESIGN.md](AGENT_09_PORTFOLIO_LAYER_DESIGN.md). A future portfolio layer can consume these signals and apply risk parity / rebalancing.
- **Correlation:** Not used in this version; can be added later (e.g. rolling return correlation from OHLCV) in a portfolio layer.
- **Success criteria:** Sharpe > 1.5, max drawdown < 15%, alpha > 6%, top 6 rank, overfitting < 1.5, and bias checks must be validated by running full backtest and bias pipeline once data and registry are wired.
