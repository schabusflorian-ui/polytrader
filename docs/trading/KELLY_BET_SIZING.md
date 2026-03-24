# Kelly Bet Sizing Engine

## Overview

The Kelly Bet Sizing Engine implements optimal position sizing using the Kelly Criterion, adapted for high-frequency trading on Polymarket prediction markets. It provides portfolio-aware bet sizing that considers correlations between bets, uncertainty in probability estimates, and risk constraints.

## Architecture

The engine consists of several integrated components:

1. **Probability Calibrator**: Calibrates strategy-provided probabilities using historical performance
2. **Correlation Estimator**: Estimates correlation matrix between active bets
3. **Portfolio Optimizer**: Solves for optimal Kelly fractions across all bets simultaneously
4. **Fractional Scaler**: Applies fractional Kelly with adaptive adjustments
5. **Constraint Enforcer**: Enforces risk limits and constraints
6. **Rebalancer**: Manages when to recalculate bet sizes

## Key Features

### Portfolio Optimization

Unlike simple Kelly sizing that treats each bet independently, the engine optimizes across all active bets simultaneously. This accounts for:
- Correlations between bets
- Total exposure limits
- Per-bet maximums
- Covariance in returns

### Probability Calibration

Strategy confidence scores are calibrated using historical win rates:
- Blends strategy probability with historical performance
- Bayesian updating for improved estimates
- Uncertainty quantification for risk adjustment

### Adaptive Scaling

Applies fractional Kelly (default 0.5) with dynamic adjustments:
- **Uncertainty adjustment**: Reduces sizing when probability estimates are uncertain
- **Drawdown adjustment**: Reduces sizing during drawdowns
- **Confidence adjustment**: Scales by strategy confidence

### Constraint Enforcement

Multiple layers of risk management:
- Per-bet maximum (default 7% of bankroll)
- Total exposure limit (default 20% of bankroll)
- Correlation-based exposure caps
- Integration with RiskManager

## Usage

### Basic Usage

```python
from polytrader.risk.polymarket.kelly import KellyBetSizingEngine, KellyConfig
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from polytrader.core.config import get_settings

# Get configuration
settings = get_settings()
config = settings.get_kelly_config()

# Initialize engine
risk_manager = PolymarketRiskManager()
engine = KellyBetSizingEngine(
    config=config,
    risk_manager=risk_manager,
    performance_tracker=performance_tracker,  # Optional
)

# Calculate position size
from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest

request = BetSizingRequest(
    signal=signal,
    strategy_confidence=0.8,
    account_equity=Decimal("10000"),
    market=market,
    current_positions={},
    entry_price=Decimal("0.6"),
)

result = engine.calculate_position_size(request)
print(f"Recommended size: {result.recommended_size}")
print(f"Kelly fraction: {result.kelly_fraction}")
```

### Portfolio Optimization

For multiple simultaneous bets:

```python
requests = [request1, request2, request3]
results = engine.calculate_portfolio_allocation(requests)

for bet_id, result in results.items():
    print(f"{bet_id}: {result.recommended_size}")
```

## Configuration

Configuration is done via environment variables or Settings:

```python
# Environment variables
KELLY_BASE_FRACTION=0.5  # Half Kelly
KELLY_MAX_BET_FRACTION=0.07  # 7% per bet
KELLY_MAX_TOTAL_EXPOSURE=0.20  # 20% total
KELLY_MIN_EDGE_THRESHOLD=0.01  # 1% minimum edge
KELLY_REBALANCE_INTERVAL_SECONDS=300  # 5 minutes
```

Or programmatically:

```python
from polytrader.risk.polymarket.kelly.config import KellyConfig

config = KellyConfig(
    base_fraction=0.5,
    max_bet_fraction=0.07,
    max_total_exposure=0.20,
    min_edge_threshold=0.01,
    rebalance_interval_seconds=300,
    correlation_decay_rate=0.95,
    calibration_alpha=0.7,
    drawdown_adjustment_enabled=True,
    max_drawdown_threshold=0.20,
)
```

## Algorithms

### Single Bet Kelly

For binary bets on Polymarket:
```
f* = p - entry_price
where:
  p = calibrated win probability
  entry_price = current market price
```

### Portfolio Kelly Optimization

Maximizes expected log utility:
```
Maximize: E[log(1 + Σ f_i * R_i)]
Subject to:
  f_i >= 0 for all i
  Σ f_i <= max_total_exposure
  f_i <= max_bet_fraction for all i
```

### Adaptive Fractional Scaling

```
f_adjusted = k_base * f_kelly * f_uncertainty * f_drawdown * f_confidence

where:
  k_base = base fractional Kelly (e.g., 0.5)
  f_uncertainty = 1 / (1 + σ_p / p)
  f_drawdown = max(0.5, 1 - drawdown / max_drawdown)
  f_confidence = strategy_confidence
```

## Performance Considerations

- **Caching**: Correlation matrices and calibration results are cached
- **Incremental Updates**: Correlation matrix updated incrementally
- **Batch Processing**: Portfolio optimization handles multiple bets efficiently
- **Approximation**: For large portfolios (>50 bets), uses top N by edge

## Integration

The engine integrates with:

- **SignalToOrderPipeline**: Automatically uses Kelly sizing when engine is provided
- **PolymarketRiskManager**: Validates constraints and exposure limits
- **StrategyPerformanceTracker**: Uses historical performance for calibration

## Best Practices

1. **Start Conservative**: Use lower base_fraction (0.25-0.5) initially
2. **Monitor Calibration**: Review calibration accuracy over time
3. **Adjust for Volatility**: Increase uncertainty_shrinkage_factor in volatile markets
4. **Rebalance Regularly**: Set appropriate rebalance_interval_seconds
5. **Track Performance**: Monitor actual vs expected returns

## Troubleshooting

### High Uncertainty Warnings

If you see "high_uncertainty" warnings:
- Strategy may need more historical data
- Consider reducing base_fraction
- Review probability calibration

### Heavily Constrained Warnings

If fractions are heavily constrained:
- Check if total exposure limit is too low
- Review per-bet maximums
- Consider correlation caps

### Optimization Failures

If portfolio optimization fails:
- Falls back to simplified greedy allocation
- Check if scipy is installed
- Review constraint feasibility

## References

- Kelly, J. L. (1956). "A New Interpretation of Information Rate"
- Thorp, E. O. (1962). "Beat the Dealer"
- MacLean, L. C., Thorp, E. O., & Ziemba, W. T. (2010). "The Kelly Capital Growth Investment Criterion"
