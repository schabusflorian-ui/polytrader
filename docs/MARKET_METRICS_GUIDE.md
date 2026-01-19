# Market Metrics Guide

Complete guide to using calculated metrics in the Polytrader system.

## Overview

The market metrics system calculates comprehensive analytics for prediction markets, similar to fundamental analysis in stock trading. Just as stock traders use P/E ratios, ROI, and volatility to find opportunities, prediction market traders can use **value ratios**, **edge calculations**, and **Kelly fractions** to identify profitable trades.

## Table of Contents

1. [Metric Categories](#metric-categories)
2. [Stock Market Equivalents](#stock-market-equivalents)
3. [Using the Analyzer](#using-the-analyzer)
4. [Metric Interpretation](#metric-interpretation)
5. [Example Workflows](#example-workflows)
6. [Troubleshooting](#troubleshooting)

---

## Metric Categories

### 1. Liquidity Metrics

Measure how easily you can trade without moving the market.

| Metric | Description | Range | Good Value |
|--------|-------------|-------|------------|
| **spread_bps** | Bid-ask spread in basis points | 0-10000+ | < 100 bps |
| **liquidity_score** | Combined liquidity rating | 0-100 | > 60 |
| **market_depth** | Total size within 5% of mid | 0+ | > $10,000 |
| **market_impact_1k** | Price impact for $1000 trade | 0-1 | < 0.01 (1%) |

**Why it matters**: High liquidity means you can enter and exit positions quickly without significantly affecting the price.

### 2. Volatility Metrics

Measure price movement and momentum.

| Metric | Description | Range | Interpretation |
|--------|-------------|-------|----------------|
| **atr_14** | 14-period Average True Range | 0+ | Higher = more volatile |
| **volatility_30d** | 30-day annualized volatility | 0+ | Stock-like: 0.1-0.5 |
| **price_velocity** | Rate of price change | Any | Positive = uptrend |
| **momentum_score** | Trend strength | -100 to +100 | > 50 = strong uptrend |

**Why it matters**: Volatility indicates risk and opportunity. High momentum suggests continuation of trends.

### 3. Value Metrics

**Most important for finding opportunities** - like P/E ratios for stocks.

| Metric | Description | Range | What to Look For |
|--------|-------------|-------|------------------|
| **implied_probability** | Market price (what crowd thinks) | 0-1 | Current market belief |
| **true_probability_estimate** | Model's estimate (what we think) | 0-1 | Our estimated true odds |
| **value_ratio** | true_prob / implied_prob | 0+ | **> 1.15 = undervalued** |
| **edge** | Expected profit after costs | -1 to 1 | **> 0.05 = profitable** |
| **mispricing_score** | Confidence in mispricing | 0-100 | > 70 = high confidence |

**Value Ratio** is like the P/E ratio for prediction markets:
- **Value Ratio = 1.25**: Market is 25% undervalued (like a stock with P/E of 8 when industry average is 10)
- **Value Ratio = 0.80**: Market is 20% overvalued (avoid)
- **Value Ratio ≈ 1.00**: Fairly priced

### 4. Efficiency Metrics

Measure how well the market processes information.

| Metric | Description | Interpretation |
|--------|-------------|----------------|
| **information_ratio** | Signal to noise ratio | Higher = clearer trend |
| **price_discovery_speed** | How fast price adjusts | Higher = more efficient |
| **arbitrage_opportunity** | Cross-market arbitrage potential | Higher = more opportunity |

### 5. Risk Metrics

Measure downside risk and optimal position sizing.

| Metric | Description | Interpretation |
|--------|-------------|----------------|
| **var_95** | Value at Risk (95%) | Max expected loss |
| **cvar_95** | Conditional VaR | Tail risk beyond VaR |
| **sharpe_ratio** | Risk-adjusted return | > 1.0 = good, > 2.0 = excellent |
| **sortino_ratio** | Downside risk-adjusted return | Focus on downside only |
| **max_drawdown** | Maximum historical drop | Lower = less risky |
| **kelly_fraction** | Optimal bet size | **Use this for position sizing** |

**Kelly Fraction** is critical:
- **0.15 (15%)**: Bet 15% of your bankroll for maximum long-term growth
- **0.05 (5%)**: Smaller opportunity, smaller bet
- **0.25 (25%)**: Large opportunity, but DON'T exceed 25% (fractional Kelly)

### 6. Resolution Metrics

Measure uncertainty and time to resolution.

| Metric | Description | Use Case |
|--------|-------------|----------|
| **calibration_accuracy** | Historical accuracy | Trust model predictions |
| **category_win_rate** | Category-specific success rate | Category expertise |
| **resolution_confidence** | Confidence in prediction | Higher near resolution |
| **days_to_resolution** | Time until market resolves | Opportunity cost |

---

## Stock Market Equivalents

| Stock Metric | Prediction Market Metric | Purpose |
|--------------|--------------------------|---------|
| **P/E Ratio** | **Value Ratio** | Identify undervalued assets |
| **PEG Ratio** | Value Ratio / Momentum | Growth-adjusted value |
| **ROI** | **Edge** | Expected return |
| **Beta** | Market Correlation | Portfolio risk |
| **Sharpe Ratio** | **Sharpe Ratio** | Risk-adjusted performance |
| **VaR** | **VaR** | Downside risk |
| **Volume** | **Liquidity Score** | Trading ease |
| **RSI/Momentum** | **Momentum Score** | Trend strength |

---

## Using the Analyzer

### Quick Start

```python
from polytrader.data.metrics.analyzer import MetricsAnalyzer

analyzer = MetricsAnalyzer()
```

### Find Undervalued Markets (Like Low P/E Stocks)

```python
# Find markets that are 15%+ undervalued with good liquidity
opportunities = analyzer.get_undervalued_markets(
    min_value_ratio=1.15,  # 15% undervalued
    min_liquidity=60,       # Good liquidity
    min_edge=0.05,          # 5% edge minimum
    limit=10                # Top 10 opportunities
)

for opp in opportunities:
    print(f"Question: {opp['question']}")
    print(f"Value Ratio: {opp['value_ratio']:.2f} (undervalued by {(opp['value_ratio'] - 1) * 100:.1f}%)")
    print(f"Edge: {opp['edge'] * 100:.1f}%")
    print(f"Kelly Bet: {opp['kelly_fraction'] * 100:.1f}% of bankroll")
    print()
```

### Get Optimal Position Sizes (Kelly Criterion)

```python
# Get markets with optimal Kelly bet sizes
recommendations = analyzer.get_kelly_recommendations(
    max_kelly=0.25,    # Max 25% of bankroll (fractional Kelly)
    min_edge=0.05,      # Minimum 5% edge
    min_liquidity=50,   # Decent liquidity
    limit=10
)

for rec in recommendations:
    print(f"{rec['question']}")
    print(f"Bet Size: {rec['kelly_percentage']:.1f}% of bankroll")
    print(f"Edge: {rec['edge'] * 100:.1f}%")
    print(f"Implied Prob: {rec['implied_probability']:.1%}")
    print(f"True Prob: {rec['true_probability_estimate']:.1%}")
    print()
```

### Find High Momentum Markets

```python
# Trend-following opportunities
momentum_markets = analyzer.get_high_momentum_markets(
    min_momentum=50,    # Strong positive momentum
    min_liquidity=50,
    limit=10
)

for market in momentum_markets:
    print(f"{market['question']}")
    print(f"Momentum: {market['momentum_score']:.1f}")
    print(f"Volatility: {market['volatility_30d']:.1%}")
    print()
```

### Get Market Dashboard (Like a Stock Quote Page)

```python
# Comprehensive view of a single market
dashboard = analyzer.get_market_dashboard(
    market_id="0x...",
    outcome_id="0x..."
)

print(f"Question: {dashboard['question']}")
print(f"Category: {dashboard['category']}")
print(f"\nValue Metrics:")
print(f"  Value Ratio: {dashboard['value_ratio']:.2f}")
print(f"  Edge: {dashboard['edge']:.1%}")
print(f"  Mispricing Score: {dashboard['mispricing_score']:.0f}/100")
print(f"\nRisk Metrics:")
print(f"  Kelly Fraction: {dashboard['kelly_fraction']:.1%}")
print(f"  Sharpe Ratio: {dashboard['sharpe_ratio']:.2f}")
print(f"  Max Drawdown: {dashboard['max_drawdown']:.1%}")
print(f"\nLiquidity:")
print(f"  Liquidity Score: {dashboard['liquidity_score']:.0f}/100")
print(f"  Spread: {dashboard['spread_bps']:.0f} bps")
```

### Compare Multiple Markets

```python
# Side-by-side comparison
markets = analyzer.compare_markets([
    "0xmarket1...",
    "0xmarket2...",
    "0xmarket3..."
])

import pandas as pd
df = pd.DataFrame(markets)
print(df[['question', 'value_ratio', 'edge', 'kelly_fraction', 'liquidity_score']])
```

---

## Metric Interpretation

### What is a "Good" Value?

#### Value Ratio
- **1.0-1.1**: Fairly priced, no clear edge
- **1.1-1.2**: Slightly undervalued, worth considering
- **1.2-1.3**: Undervalued, good opportunity
- **1.3+**: Significantly undervalued, **strong opportunity** (verify liquidity)
- **< 0.9**: Overvalued, avoid or consider shorting

#### Edge
- **< 0**: Negative edge, unprofitable (avoid)
- **0-0.03**: Marginal edge, transaction costs may eat profits
- **0.03-0.05**: Small positive edge, viable for large bankrolls
- **0.05-0.10**: Good edge, **profitable opportunity**
- **0.10+**: Excellent edge, **strong opportunity** (verify model confidence)

#### Kelly Fraction
- **0-0.05**: Small opportunity, bet 0-5% of bankroll
- **0.05-0.15**: Moderate opportunity, bet 5-15%
- **0.15-0.25**: Strong opportunity, bet 15-25%
- **> 0.25**: **DON'T BET MORE** than 25% even if Kelly suggests it (use fractional Kelly for safety)

#### Liquidity Score
- **0-30**: Poor liquidity, wide spreads, hard to trade
- **30-50**: Moderate liquidity, acceptable for small positions
- **50-70**: Good liquidity, suitable for most trades
- **70-100**: Excellent liquidity, **institutional-grade**

#### Momentum Score
- **< -50**: Strong downtrend, avoid longs
- **-50 to -20**: Weak downtrend
- **-20 to +20**: Neutral, no clear trend
- **+20 to +50**: Weak uptrend
- **> +50**: Strong uptrend, **momentum opportunity**

#### Sharpe Ratio
- **< 0**: Losing money
- **0-1**: Positive but poor risk-adjusted returns
- **1-2**: Good risk-adjusted returns
- **2-3**: Excellent risk-adjusted returns
- **> 3**: Outstanding (rare, verify data quality)

---

## Example Workflows

### Workflow 1: Value Investing (Like Warren Buffett)

```python
analyzer = MetricsAnalyzer()

# 1. Find undervalued markets
opportunities = analyzer.get_undervalued_markets(
    min_value_ratio=1.20,  # 20% undervalued
    min_liquidity=60,
    min_edge=0.07,         # 7% edge
    limit=20
)

# 2. Filter for high confidence
high_confidence = [
    opp for opp in opportunities
    if opp['mispricing_score'] > 75  # High confidence
    and opp['liquidity_score'] > 70   # Good liquidity
]

# 3. Get Kelly recommendations for position sizing
for opp in high_confidence:
    dashboard = analyzer.get_market_dashboard(
        market_id=opp['market_id'],
        outcome_id=opp['outcome_id']
    )
    
    kelly = dashboard['kelly_fraction']
    # Use fractional Kelly (0.25x for safety)
    bet_size = min(kelly * 0.25, 0.25)  # Max 25% of bankroll
    
    print(f"Market: {opp['question']}")
    print(f"Bet: {bet_size * 100:.1f}% of bankroll")
    print(f"Expected Edge: {opp['edge'] * 100:.1f}%")
    print()
```

### Workflow 2: Momentum Trading

```python
# 1. Find high momentum markets
momentum_ops = analyzer.get_high_momentum_markets(
    min_momentum=60,
    min_liquidity=50,
    limit=10
)

# 2. Verify trend strength
for opp in momentum_ops:
    dashboard = analyzer.get_market_dashboard(
        market_id=opp['market_id'],
        outcome_id=opp['outcome_id']
    )
    
    # Strong momentum + positive edge = go
    if dashboard['edge'] > 0.03 and dashboard['momentum_score'] > 60:
        print(f"Trend Trade: {opp['question']}")
        print(f"Momentum: {opp['momentum_score']:.0f}")
        print(f"Edge: {dashboard['edge'] * 100:.1f}%")
        print()
```

### Workflow 3: Risk-Managed Portfolio

```python
# 1. Get Kelly recommendations
recommendations = analyzer.get_kelly_recommendations(
    max_kelly=0.20,
    min_edge=0.05,
    min_liquidity=60
)

# 2. Diversify across categories
by_category = {}
for rec in recommendations:
    category = rec['category']
    if category not in by_category:
        by_category[category] = []
    by_category[category].append(rec)

# 3. Allocate capital
total_capital = 100000  # $100k bankroll
portfolio = []

for category, recs in by_category.items():
    # Max 30% per category for diversification
    category_allocation = min(0.30, sum(r['kelly_fraction'] for r in recs))
    category_capital = total_capital * category_allocation
    
    for rec in recs:
        weight = rec['kelly_fraction'] / sum(r['kelly_fraction'] for r in recs)
        position_size = category_capital * weight
        
        portfolio.append({
            'question': rec['question'],
            'category': category,
            'position_size': position_size,
            'edge': rec['edge'],
            'kelly_fraction': rec['kelly_fraction']
        })

# 4. Display portfolio
import pandas as pd
df = pd.DataFrame(portfolio)
print(df)
print(f"\nTotal Allocated: ${df['position_size'].sum():,.0f}")
print(f"Portfolio Edge: {(df['edge'] * df['position_size']).sum() / df['position_size'].sum():.2%}")
```

---

## Troubleshooting

### No Metrics for Market

**Problem**: `get_market_dashboard()` returns empty metrics.

**Solutions**:
1. Check if OHLCV bars exist: Need at least 30 bars for meaningful metrics
2. Run backfill script: `python scripts/backfill_market_metrics.py --market-id <id>`
3. Wait for real-time collection: New bars trigger automatic calculation

### Metrics Seem Wrong

**Problem**: Value ratio of 10.0 or edge of 50%.

**Likely Causes**:
1. **Insufficient data**: Need 50+ bars for accurate risk metrics
2. **Low volume market**: Sparse data leads to noisy estimates
3. **Model uncertainty**: True probability estimates are simplified

**Solutions**:
1. Filter by `liquidity_score > 60` to avoid low-quality markets
2. Cross-check with market fundamentals
3. Use `mispricing_score` as confidence indicator

### Kelly Fraction Too High

**Problem**: Kelly suggests betting 40% of bankroll.

**Explanation**: Full Kelly is aggressive. Use fractional Kelly.

**Solution**:
```python
kelly = dashboard['kelly_fraction']
bet_size = kelly * 0.25  # Quarter Kelly (safer)
bet_size = min(bet_size, 0.25)  # Never exceed 25%
```

### Slow Query Performance

**Problem**: `get_undervalued_markets()` takes > 1 second.

**Solutions**:
1. Check database indexes: Run migration 016
2. Reduce lookback window: Filter recent metrics only
3. Use specific timeframe: `timeframe='5m'` is fastest

### Metrics Not Updating

**Problem**: Latest metrics are hours old.

**Check**:
1. Cron job running: `crontab -l | grep collect_trades`
2. Check logs: `tail -f logs/trades_collection_*.log`
3. Database trigger working: New OHLCV bars should trigger metrics

---

## Advanced Usage

### Custom Metric Thresholds

```python
# Aggressive trader (high risk, high reward)
aggressive_ops = analyzer.get_undervalued_markets(
    min_value_ratio=1.10,  # Lower threshold
    min_liquidity=40,      # Accept lower liquidity
    min_edge=0.03,         # Lower edge requirement
    limit=30
)

# Conservative trader (low risk, steady returns)
conservative_ops = analyzer.get_undervalued_markets(
    min_value_ratio=1.25,  # Higher threshold
    min_liquidity=70,      # High liquidity only
    min_edge=0.08,         # Strong edge required
    limit=10
)
```

### Time-Based Filtering

```python
from datetime import datetime, timedelta

# Markets resolving soon (higher urgency)
opportunities = analyzer.get_undervalued_markets(min_value_ratio=1.15)

soon = [
    opp for opp in opportunities
    if opp.get('days_to_resolution', 999) < 30  # Within 30 days
]

# Markets resolving later (lower opportunity cost)
later = [
    opp for opp in opportunities
    if opp.get('days_to_resolution', 0) > 90  # 90+ days out
]
```

---

## Best Practices

1. **Always check liquidity** before trading (min 60 score recommended)
2. **Use fractional Kelly** (0.25x multiplier) for safety
3. **Diversify across categories** (max 30% per category)
4. **Verify model confidence** with `mispricing_score`
5. **Monitor Sharpe ratio** for risk-adjusted performance
6. **Set stop-losses** using `max_drawdown` as guide
7. **Respect max position size** (never > 25% of bankroll)
8. **Cross-check fundamentals** before large bets
9. **Track resolution accuracy** to calibrate model
10. **Review portfolio regularly** (weekly rebalancing)

---

## References

- [Kelly Criterion](https://en.wikipedia.org/wiki/Kelly_criterion)
- [Sharpe Ratio](https://en.wikipedia.org/wiki/Sharpe_ratio)
- [Value Investing](https://en.wikipedia.org/wiki/Value_investing)
- [Technical Analysis](https://en.wikipedia.org/wiki/Technical_analysis)

---

**Next Steps**:
1. Run `python scripts/backfill_market_metrics.py --all` to populate historical metrics
2. Review `tests/integration/test_market_metrics.py` for code examples
3. Check Prometheus metrics at `/api/metrics` for monitoring
4. Read `ARCHITECTURE.md` for system design details
