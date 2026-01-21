# Agent 15: Microstructure & Strategy Enhancement

## Mission
Enhance orderbook microstructure analysis and integrate advanced signals into strategy selection. Build visualization tools and improve strategy comparison framework.

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For VALUE strategies, recommended risk profile:**
- **Stop-loss**: -15% (only exit if thesis invalidated)
- **Take-profit**: +50% to +100% (wait for value realization)
- **Time exit**: None (hold to resolution - value takes time)
- **Trailing stop**: Optional (can add after 25%+ profit)

**Rationale**: Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- Competitive gap: Few builders offer deep orderbook analysis beyond basic spread/volume
- We have sophisticated orderbook_analyzer.py but signals aren't fully leveraged
- PolyTraderPro dominates execution, but lacks intelligence layer
- Opportunity: Combine our microstructure analysis with strategy selection

## 📊 Historical Data Available

**IMPORTANT: Large backfill completed!**

You now have access to **190,000+ OHLCV bars** covering 11,000+ markets:
- **Timeframe**: 5-minute bars
- **Coverage**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 markets with data
- **Quality**: Sufficient for microstructure analysis

**How to Access**:
1. **In Backtests**: Data automatically loaded by `BacktestEngine`
2. **In Strategies**: Use `market_data.ohlcv_data` (pandas DataFrame)
3. **Direct Queries**: Use `OHLCVBarRepository` from database

**See**: `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for complete examples

**Limitations**:
- 5-minute bars only (no tick data yet)
- 2-day window (47 hours)
- **No orderbook snapshots yet** (critical for full microstructure analysis)
- Real-time orderbook collection infrastructure ready but not started

**Note**: Orderbook history is essential for full microstructure strategies. Current OHLCV data enables basic pattern analysis but not bid/ask spread dynamics or order flow analysis.

## Key Files
- `src/polytrader/signals/polymarket/orderbook_analyzer.py` - Microstructure signals (670 lines)
- `src/polytrader/signals/polymarket/strategy_selector.py` - Strategy selection (342 lines)
- `src/polytrader/analytics/ic_calculator.py` - Information coefficient calculation
- `src/polytrader/analytics/factors/factor_calculator.py` - Factor engineering

## Requirements

### 1. Enhanced Orderbook Microstructure Signals

Expand `OrderbookSignals` with:
- **Liquidity Events**: Detect sudden liquidity additions/removals (>10% change)
- **Hidden Order Detection**: Infer iceberg orders from fill patterns
- **Order Flow Toxicity**: Calculate adverse selection probability
- **Microstructure Noise**: Estimate bid-ask bounce vs true price moves
- **Market Impact Models**: Predict slippage for various trade sizes

Add methods to `OrderbookAnalyzer`:
```python
def detect_liquidity_events(self, lookback_window: int = 10) -> List[LiquidityEvent]
def estimate_market_impact(self, trade_size: Decimal, side: str) -> Decimal
def calculate_flow_toxicity(self, recent_trades: List[Trade]) -> float
def detect_hidden_orders(self) -> List[HiddenOrderSignal]
```

### 2. Microstructure-Based Strategy Signals

Create new strategy signals from microstructure:
- **Imbalance Reversal**: Trade against extreme order imbalances (mean reversion)
- **Informed Flow Following**: Trade with direction of informed orders (large, aggressive)
- **Liquidity Provision**: Provide liquidity when spreads widen (market making)
- **Quote Stuffing Detection**: Avoid markets with manipulative order activity

Implement in new file `src/polytrader/signals/polymarket/microstructure_strategies.py`

### 3. Strategy Comparison Framework

Enhance strategy selector with:
- **Live Backtesting**: Compare strategy performance over recent period
- **Risk-Adjusted Metrics**: Sharpe, Sortino, Calmar ratios per strategy
- **Drawdown Analysis**: Max drawdown, recovery time per strategy
- **Factor Attribution**: Which factors drive each strategy's returns
- **Regime Detection**: Identify when market regime shifts (trending vs mean-reverting)

Add to `StrategySelector`:
```python
def compare_strategies_live(self, lookback_days: int = 30) -> StrategyComparison
def calculate_strategy_metrics(self, strategy_name: str) -> StrategyMetrics
def detect_regime_shift(self) -> MarketRegime
def recommend_strategy_mix(self, market_conditions: Dict) -> Dict[str, float]
```

### 4. Advanced Factor Engineering

Add microstructure factors to `factor_calculator.py`:
- Price impact asymmetry (buy vs sell impact)
- Effective spread (actual transaction costs)
- Realized spread (informed vs uninformed trading)
- Quote slope (depth curve steepness)
- Order flow correlation across outcomes

### 5. Visualization & Diagnostics

Create visualization utilities:
- Depth chart rendering (SVG/ASCII for logs)
- Order flow heatmaps over time
- Strategy performance comparison charts
- Factor importance plots
- Regime transition diagrams

New file: `src/polytrader/signals/polymarket/microstructure_viz.py`

### 6. Strategy Metadata & Documentation

For each strategy in strategy selector, add:
```python
@dataclass
class StrategyMetadata:
    name: str
    description: str
    best_market_conditions: List[str]  # ["high_volume", "trending", "pre_resolution"]
    typical_hold_period: str  # "minutes", "hours", "days"
    risk_level: str  # "low", "medium", "high"
    required_signals: List[str]  # ["orderbook", "whale_activity"]
    historical_sharpe: Optional[float]
    win_rate: Optional[float]
    avg_trade_duration: Optional[timedelta]
```

## Testing Requirements

- Unit tests for new microstructure calculations
- Backtests comparing strategies on historical data
- Integration tests with live orderbook data
- Performance tests (signal calculation latency)
- Validation tests (signal ranges, correlations)

## Configuration

Add to settings:
```python
# Microstructure
orderbook_snapshot_interval_seconds: int = 10
liquidity_event_threshold_pct: float = 0.10
flow_toxicity_window_trades: int = 50
market_impact_model: str = "linear"  # "linear", "sqrt", "powerlaw"

# Strategy comparison
strategy_evaluation_window_days: int = 30
min_trades_for_evaluation: int = 10
regime_detection_lookback_days: int = 7
```

## Integration Points

- Feed microstructure signals into `signal_generator.py`
- Use in `strategy_selector.py` for adaptive strategy selection
- Expose via intelligence API for frontend display
- Log to TimescaleDB for historical analysis

## Success Metrics

- Microstructure signals calculated within 100ms of orderbook update
- Strategy comparison provides clear winner 80%+ of time
- Factor attribution explains >60% of strategy returns
- Regime detection accuracy >70% (validated on historical data)

## Priority

**P1 - High** - Differentiates from execution-only tools and leverages our quantitative advantage.

## References

- Academic: Market Microstructure Theory (O'Hara), Trading and Exchanges (Harris)
- Practical: Our existing `orderbook_analyzer.py` as foundation
- Competitive: PolyTraderPro's execution focus vs our intelligence focus
