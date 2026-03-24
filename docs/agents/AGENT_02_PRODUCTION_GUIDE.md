# Agent 02 - Production Deployment Guide

## Quick Start

### Register Agent 02

```bash
cd /Users/florianschabus/polytrader
python3 scripts/register_agent_02.py
```

### Validate Installation

```bash
python3 scripts/validate_agent_02.py
```

### Run Test Suite

```bash
python3 scripts/test_agent_02_strategies.py
```

---

## Production Configuration

### Strategy Parameters

Copy these configurations to your production environment:

```python
from decimal import Decimal
from polytrader.signals.polymarket.strategies import (
    SentimentDivergenceStrategy,
    ContrarianStrategy,
    SentimentMeanReversionStrategy,
    VolatilitySentimentStrategy,
)

# Production-ready configurations
PRODUCTION_STRATEGIES = {
    "sentiment_divergence": SentimentDivergenceStrategy(
        divergence_threshold=0.15,
        min_confidence=0.65,
        min_liquidity=Decimal("5000"),
        use_sentiment_engine=True,
        use_orderbook_confirmation=True,
    ),
    
    "contrarian_reversal": ContrarianStrategy(
        extreme_threshold_high=0.80,
        extreme_threshold_low=0.20,
        require_rsi_confirmation=True,
        rsi_overbought=70,
        rsi_oversold=30,
        min_liquidity=Decimal("5000"),
    ),
    
    "sentiment_mean_reversion": SentimentMeanReversionStrategy(
        lookback_period=20,
        std_multiplier=2.0,
        min_z_score=1.2,
        require_sentiment_alignment=True,
        min_sentiment_divergence=0.2,
        use_orderbook_pressure=True,
        min_liquidity=Decimal("5000"),
    ),
    
    "volatility_sentiment": VolatilitySentimentStrategy(
        min_vol_divergence=0.15,
        spread_threshold_tight=0.03,
        spread_threshold_wide=0.10,
        lookback_period=20,
        min_liquidity=Decimal("5000"),
    ),
}
```

---

## Risk Management

### Per-Strategy Limits

```python
RISK_LIMITS = {
    "sentiment_divergence": {
        "max_position_size": Decimal("1000"),
        "max_concurrent_positions": 5,
        "max_daily_loss": Decimal("500"),
    },
    "contrarian_reversal": {
        "max_position_size": Decimal("800"),   # Higher risk strategy
        "max_concurrent_positions": 3,
        "max_daily_loss": Decimal("400"),
    },
    "sentiment_mean_reversion": {
        "max_position_size": Decimal("1200"),  # Lower risk strategy
        "max_concurrent_positions": 7,
        "max_daily_loss": Decimal("600"),
    },
    "volatility_sentiment": {
        "max_position_size": Decimal("1000"),
        "max_concurrent_positions": 5,
        "max_daily_loss": Decimal("500"),
    },
}
```

### Agent-Level Limits

```python
AGENT_RISK_LIMITS = {
    "max_total_exposure": Decimal("3000"),
    "max_daily_loss": Decimal("1500"),
    "max_drawdown_percent": 15.0,
    "required_sharpe_ratio": 1.5,
}
```

---

## Data Requirements

### 1. OHLCV Data
- **Minimum bars:** 20 (for Bollinger Bands)
- **Timeframe:** 1-hour or 4-hour bars
- **Update frequency:** Every bar close

### 2. Sentiment Divergence Data
- **Source:** `SentimentDivergenceCalculator`
- **Required fields:**
  - `divergence` (float, -1 to 1)
  - `confidence` (float, 0 to 1)
  - `whale_flow`, `retail_flow`, `total_volume`
- **Update frequency:** Real-time or every 15 minutes

### 3. External Sentiment Data
- **Source:** `SentimentEngine`
- **Required fields:**
  - `score` (float, -1 to 1)
  - `confidence` (float, 0 to 1)
- **Update frequency:** Every 1-6 hours (news/social media)

### 4. Orderbook Data
- **Source:** `OrderbookAnalyzer`
- **Required fields:**
  - `spread` (Decimal)
  - `depth_imbalance` (float)
  - `bid_depth`, `ask_depth` (Decimal)
- **Update frequency:** Real-time or every 5 minutes

---

## Monitoring & Alerts

### Key Metrics to Track

```python
MONITORING_METRICS = [
    "signal_generation_rate",      # Signals per hour
    "signal_quality_score",        # Avg confidence of signals
    "win_rate",                    # % of profitable trades
    "sharpe_ratio",                # Risk-adjusted returns
    "max_drawdown",                # Maximum peak-to-trough decline
    "avg_trade_duration",          # Hours per trade
    "strategy_correlation",        # Cross-strategy correlation
]
```

### Alert Thresholds

```python
ALERTS = {
    "low_signal_rate": {
        "threshold": 0.5,  # signals per hour
        "severity": "warning",
    },
    "high_loss_rate": {
        "threshold": 0.6,  # 60% losing trades
        "severity": "critical",
    },
    "max_drawdown_breach": {
        "threshold": 0.15,  # 15% drawdown
        "severity": "critical",
        "action": "halt_trading",
    },
    "low_sharpe_ratio": {
        "threshold": 1.0,
        "severity": "warning",
    },
}
```

---

## Troubleshooting

### Issue: No Signals Generated

**Possible Causes:**
1. Insufficient liquidity (check `min_liquidity` parameter)
2. Missing sentiment/orderbook data (check data pipeline)
3. Thresholds too high (temporarily lower for testing)
4. No extreme market conditions (sentiment strategies need volatility)

**Solution:**
```python
# Temporarily lower thresholds for diagnostics
diagnostic_strategy = SentimentDivergenceStrategy(
    divergence_threshold=0.10,
    min_confidence=0.50,
    min_liquidity=Decimal("100"),
)
```

### Issue: Low Win Rate (<50%)

**Possible Causes:**
1. Parameters not optimized for current market regime
2. Insufficient backtesting
3. Look-ahead bias in data
4. Execution slippage not accounted for

**Solution:**
- Run walk-forward validation
- Adjust risk controls (tighter stop-loss)
- Add slippage buffer to entry prices
- Review recent losing trades for patterns

### Issue: High Correlation Between Strategies

**Possible Causes:**
1. Strategies triggering on same market conditions
2. Similar underlying data sources
3. Parameter overlap

**Solution:**
- Adjust strategy parameters to reduce overlap
- Implement correlation monitoring
- Reduce position sizes when correlation > 0.7

### Issue: Pydantic Validation Errors

**Cause:** Metadata values not converted to strings

**Solution:**
```python
# All metadata MUST be strings
metadata = {
    "confidence": str(confidence),  # NOT confidence
    "price": str(price),            # NOT price
    "is_extreme": str(True),        # NOT True
}
```

---

## Maintenance Schedule

### Daily
- ✅ Check signal generation rates
- ✅ Monitor win/loss ratios
- ✅ Review risk limit breaches
- ✅ Verify data pipeline health

### Weekly
- ✅ Analyze strategy performance trends
- ✅ Review correlation matrices
- ✅ Check for parameter drift
- ✅ Update market conditions assessment

### Monthly
- ✅ Run comprehensive backtests
- ✅ Perform walk-forward validation
- ✅ Review and adjust risk limits
- ✅ Optimize strategy parameters
- ✅ Audit trade history for anomalies

---

## Performance Benchmarks

### Expected Performance (Production)

| Metric | Target | Acceptable | Critical |
|--------|--------|------------|----------|
| Win Rate | 60%+ | 55-60% | <55% |
| Sharpe Ratio | 2.0+ | 1.5-2.0 | <1.5 |
| Max Drawdown | <10% | 10-15% | >15% |
| Avg Trade Duration | 3-5 days | 2-7 days | >10 days |
| Signal Quality (Confidence) | 0.75+ | 0.65-0.75 | <0.65 |

### Strategy-Specific Expectations

**Sentiment Divergence:**
- Signal Rate: High (5-10% of markets)
- Win Rate: 55-65%
- Best Market Type: High-volume political/economic markets

**Contrarian Reversal:**
- Signal Rate: Medium (3-5% of markets)
- Win Rate: 60-70%
- Best Market Type: Emotional/news-driven markets

**Sentiment Mean Reversion:**
- Signal Rate: Low (1-3% of markets)
- Win Rate: 65-75% (highly selective)
- Best Market Type: Range-bound markets with clear sentiment

**Volatility-Sentiment:**
- Signal Rate: Medium (3-7% of markets)
- Win Rate: 55-65%
- Best Market Type: Markets with unclear outcomes

---

## Deployment Checklist

### Pre-Deployment
- [ ] All strategies compile without errors
- [ ] Validation tests pass
- [ ] Backtest results meet performance targets
- [ ] Walk-forward validation completed
- [ ] Risk limits configured
- [ ] Data pipeline verified
- [ ] Monitoring dashboard ready
- [ ] Alert system configured

### Deployment
- [ ] Register Agent 02 in production
- [ ] Start with small position sizes (10% of target)
- [ ] Monitor for 24 hours
- [ ] Gradually increase position sizes
- [ ] Full deployment after 1 week of stable operation

### Post-Deployment
- [ ] Daily performance review for first week
- [ ] Weekly optimization for first month
- [ ] Monthly comprehensive audit

---

## Contact & Support

For issues or questions:
1. Check this guide and `AGENT_02_OPTIMIZATION_RESULTS.md`
2. Review strategy code comments
3. Check logs in `polytrader/logs/`
4. Run diagnostic tests: `python3 scripts/test_agent_02_strategies.py`

---

**Created:** January 20, 2026  
**Version:** 1.0  
**Status:** Production Ready
