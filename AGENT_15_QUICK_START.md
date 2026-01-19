# Agent 15: Microstructure Enhancement - Quick Start Guide

## 🚀 Quick Integration (5 Minutes)

### 1. Analyze Orderbook Microstructure

```python
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

# Initialize
analyzer = OrderbookAnalyzer(database=db)

# Get comprehensive signals
signals = analyzer.analyze_order_book(market_id, outcome_id)

# Check key metrics
print(f"Spread: {signals.spread_pct:.2f}%")
print(f"Imbalance: {signals.imbalance_ratio:.2f}")
print(f"Informed Score: {signals.informed_score:.2f}")

# Detect liquidity events
events = analyzer.detect_liquidity_events(market_id, outcome_id)
for event in events:
    if event.is_sustained:
        print(f"⚠️  Sustained {event.event_type}: {event.pct_change:.1f}%")

# Check flow toxicity
toxicity = analyzer.calculate_flow_toxicity(market_id, outcome_id)
if toxicity and toxicity.toxicity_score > 0.7:
    print(f"🚨 High toxicity detected: {toxicity.toxicity_score:.2f}")
```

### 2. Use Microstructure Strategies

```python
from polytrader.signals.polymarket.strategies.microstructure_strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy
)

# Strategy 1: Trade against extreme imbalances
reversion = ImbalanceReversionStrategy(orderbook_analyzer=analyzer)
result = reversion.generate_signal(context, market_data)

# Strategy 2: Follow informed flow
informed = InformedFlowFollowingStrategy(orderbook_analyzer=analyzer)
result = informed.generate_signal(context, market_data)
```

### 3. Compare Strategy Performance

```python
from polytrader.signals.polymarket.strategy_comparison import StrategyComparisonEngine

# Initialize engine
engine = StrategyComparisonEngine(database=db, lookback_days=30)

# Compare strategies
comparison = engine.compare_strategies_live([
    "mean_reversion",
    "trend_following",
    "microstructure_imbalance_reversion",
    "microstructure_informed_flow"
])

# Get recommendations
print(f"Best Strategy: {comparison.best_strategy}")
print(f"Current Regime: {comparison.regime.regime_type}")

for strategy, weight in comparison.recommended_weights.items():
    print(f"  {strategy}: {weight:.1%}")
```

## 📊 Key Features at a Glance

### Liquidity Events
- Detects sudden liquidity additions/removals
- Identifies sustained vs temporary changes
- Tracks price levels and timing

### Hidden Orders
- Infers iceberg orders from fill patterns
- Confidence-scored detection
- Estimates hidden size

### Flow Toxicity
- VPIN calculation
- Adverse selection probability
- Trade imbalance metrics

### Strategy Comparison
- Risk-adjusted metrics (Sharpe, Sortino, Calmar)
- Drawdown analysis
- Regime detection (TRENDING/MEAN_REVERTING/VOLATILE/QUIET)
- Automated portfolio weights

## 🎯 When to Use Each Feature

### Liquidity Events → Avoid Manipulation
```python
events = analyzer.detect_liquidity_events(market_id, outcome_id)
recent_removals = [e for e in events if e.event_type == "REMOVE"]
if recent_removals:
    # Skip trading - possible manipulation
    return None
```

### Flow Toxicity → Risk Management
```python
toxicity = analyzer.calculate_flow_toxicity(market_id, outcome_id)
if toxicity and toxicity.toxicity_score > 0.7:
    # Reduce position size - informed traders active
    position_size *= 0.5
```

### Hidden Orders → Follow Smart Money
```python
hidden_orders = analyzer.detect_hidden_orders(market_id, outcome_id)
aligned_hidden = [h for h in hidden_orders if h.side == "BID" and h.confidence > 0.7]
if aligned_hidden:
    # Boost confidence - whales accumulating
    signal_confidence *= 1.2
```

### Regime Detection → Adaptive Selection
```python
regime = engine.detect_regime_shift()

if regime.regime_type == "TRENDING":
    # Use trend-following strategies
    active_strategies = ["trend", "momentum", "breakout"]
elif regime.regime_type == "MEAN_REVERTING":
    # Use reversion strategies
    active_strategies = ["reversion", "imbalance_reversion"]
```

## ⚡ Performance Tips

1. **Cache Orderbook Analyzer**: Reuse instance across multiple markets
2. **Batch Comparisons**: Compare all strategies together, not individually
3. **Async Operations**: Use async methods in factor calculator
4. **Set Thresholds**: Adjust detection thresholds based on market conditions

## 🔍 Debugging

### No Liquidity Events Detected
- Check `lookback_window` (default: 10 snapshots)
- Lower `threshold_pct` (default: 10%)
- Verify orderbook snapshots exist in database

### Low Confidence Hidden Orders
- Need at least 20 recent trades
- Check refill rate indicators
- Verify orderbook has multiple price levels

### Strategy Comparison Returns Empty
- Need minimum 10 trades per strategy
- Check `lookback_days` parameter
- Verify trade_outcomes table populated

## 📁 File Locations

- **Orderbook Analyzer**: `src/polytrader/signals/polymarket/orderbook_analyzer.py`
- **Microstructure Strategies**: `src/polytrader/signals/polymarket/strategies/microstructure_strategies.py`
- **Strategy Comparison**: `src/polytrader/signals/polymarket/strategy_comparison.py`
- **Factor Calculator**: `src/polytrader/analytics/factors/factor_calculator.py`

## 📖 Full Documentation

See `AGENT_15_MICROSTRUCTURE_IMPLEMENTATION_COMPLETE.md` for:
- Detailed API documentation
- Architecture diagrams
- Configuration options
- Success metrics
- Deployment checklist

## ❓ Common Questions

**Q: How often should I run strategy comparison?**  
A: Daily for portfolio rebalancing, weekly for deep analysis.

**Q: What's a good toxicity threshold?**  
A: < 0.4 = safe, 0.4-0.7 = cautious, > 0.7 = avoid or reduce size.

**Q: Should I always follow hidden orders?**  
A: Only if confidence > 0.6 and direction aligns with other signals.

**Q: How do I know if regime detection is accurate?**  
A: Check `regime.confidence` > 0.7 and `duration_hours` > 12.

---

*Quick Start Guide for Agent 15 Implementation*  
*Last Updated: January 19, 2026*
