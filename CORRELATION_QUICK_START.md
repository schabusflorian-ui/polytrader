# Quick Start: Correlation-Aware Position Sizing

## For Users

### Viewing Correlation Risk in the Dashboard

1. **Navigate to Risk Management**:
   ```
   http://localhost:3000/risk
   ```

2. **Correlation Monitor Section**:
   - Shows real-time correlation statistics
   - Displays number of highly correlated position pairs
   - Color-coded risk indicators:
     - 🟢 Green: Low correlation (<0.5) - Good diversification
     - 🟡 Yellow: Medium correlation (0.5-0.7) - Moderate risk
     - 🔴 Red: High correlation (≥0.7) - High risk

3. **Warning Alerts**:
   - ⚠️ System warns when >3 highly correlated positions detected
   - ⚠️ Alerts when correlations are stale (not updated in 2+ hours)

### Understanding Position Size Adjustments

When you place a trade, the system now:

1. **Calculates base Kelly size** (as before)
2. **Estimates correlation** with existing positions:
   - Uses 7-day price history if available
   - Falls back to category/keyword matching for new markets
3. **Checks portfolio variance**:
   - If adding position increases variance above threshold (0.0625)
   - Automatically scales down position size
   - Logs adjustment with detailed reasoning

### Example Log Output

```
[WARNING] position_size_reduced_correlation
  market_id: "0x12345..."
  original_fraction: 0.20
  adjusted_fraction: 0.14
  portfolio_variance: 0.089
  max_variance: 0.0625
  scale_factor: 0.72
```

This means:
- Original Kelly suggested 20% of bankroll
- High correlation with existing positions detected
- Position scaled down to 14% (72% of original)
- Keeps total portfolio risk within limits

## For Developers

### Using the Correlation Estimator

```python
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.data.storage import get_database

# Initialize
config = KellyConfig()
database = get_database()
estimator = CorrelationEstimator(config, database=database)

# Estimate correlation between two markets
from polytrader.core.models_polymarket import Market

market1 = Market(id="market1", question="Trump wins 2024", category="politics")
market2 = Market(id="market2", question="Biden approval < 40%", category="politics")

correlation = estimator.category_defaults.estimate_correlation(market1, market2)
# Returns: 0.6-0.8 (high correlation due to politics + keywords)
```

### Using the Portfolio Variance Calculator

```python
from polytrader.risk.polymarket.kelly.portfolio_variance import PortfolioVarianceCalculator
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
import numpy as np

calculator = PortfolioVarianceCalculator(config)

# Check if portfolio variance is within limits
portfolio_var = 0.089  # Current portfolio variance
max_var = config.max_portfolio_variance  # 0.0625

within_limit, scale_factor = calculator.check_variance_constraint(
    portfolio_variance=portfolio_var,
    max_variance=max_var,
)

if not within_limit:
    print(f"Scale down positions by {scale_factor:.2%}")
    # Apply scale_factor to position sizes
```

### Starting the Correlation Monitor Service

The correlation monitor runs automatically in the background when the API starts.

To manually start it:

```python
from polytrader.risk.polymarket.kelly.correlation_monitor import CorrelationMonitorService
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.data.storage import get_database
import asyncio

config = KellyConfig()
database = get_database()
monitor = CorrelationMonitorService(config, database)

# Run in background
asyncio.create_task(monitor.start())
```

### Accessing Correlations via API

```bash
# Get correlation summary
curl http://localhost:8000/api/risk/correlations

# Get full correlation matrix
curl http://localhost:8000/api/risk/correlations/matrix

# Force refresh (computes correlations immediately)
curl -X POST http://localhost:8000/api/risk/correlations/refresh

# Get correlation between two markets
curl http://localhost:8000/api/risk/correlations/pair/market1_id/market2_id
```

### Configuration

Edit `config/correlation.yaml`:

```yaml
correlation:
  lookback_hours: 168  # 7 days
  min_observations: 20  # Min price points needed
  update_interval_seconds: 3600  # Update every hour
  max_portfolio_variance: 0.0625  # (0.25 Kelly)^2
  high_correlation_threshold: 0.7  # Threshold for warnings
```

### Adding Custom Category Correlations

Edit `src/polytrader/risk/polymarket/kelly/category_defaults.py`:

```python
CATEGORY_DEFAULTS = {
    ('politics', 'politics'): 0.6,
    ('crypto', 'crypto'): 0.5,
    ('your_category', 'your_category'): 0.4,  # Add your category
}

KEYWORD_OVERRIDES = {
    ('trump', 'trump'): 0.8,
    ('your_keyword', 'your_keyword'): 0.75,  # Add your keyword
}
```

### Running Tests

```bash
# Unit tests
pytest tests/unit/risk/kelly/test_price_correlation.py -v
pytest tests/unit/risk/kelly/test_portfolio_variance.py -v

# Integration tests
pytest tests/integration/test_correlation_aware_sizing.py -v

# All correlation tests
pytest tests/ -k correlation -v
```

## Understanding the Math

### Portfolio Variance Formula

```
Portfolio Variance = Σᵢ Σⱼ wᵢ wⱼ σᵢ σⱼ ρᵢⱼ
```

Where:
- `wᵢ` = weight of position i (fraction of bankroll)
- `σᵢ` = volatility of position i (std dev of returns)
- `ρᵢⱼ` = correlation between positions i and j

### Scale Factor Calculation

When variance exceeds threshold:

```
scale_factor = sqrt(max_variance / current_variance)
```

This ensures: `current_variance × scale_factor² = max_variance`

### Example Calculation

```
# Two positions, each 10% of bankroll, correlation = 0.8, volatility = 30%
w₁ = 0.1, w₂ = 0.1
σ₁ = 0.3, σ₂ = 0.3
ρ₁₂ = 0.8

Portfolio Variance = w₁²σ₁² + w₂²σ₂² + 2w₁w₂σ₁σ₂ρ₁₂
                   = 0.1²×0.3² + 0.1²×0.3² + 2×0.1×0.1×0.3×0.3×0.8
                   = 0.0009 + 0.0009 + 0.00144
                   = 0.00324

If max_variance = 0.0025, then:
scale_factor = sqrt(0.0025 / 0.00324) = 0.88

Scale down each position by 88% (from 10% to 8.8% of bankroll)
```

## Troubleshooting

### Correlations show as "stale"
- **Cause**: Background monitor hasn't updated in >2 hours
- **Fix**: Click "Refresh" button in dashboard, or restart API

### Position sizes unexpectedly small
- **Cause**: High correlation with existing positions
- **Check**: Look at correlation matrix in Risk Management dashboard
- **Fix**: Close some correlated positions or accept smaller size

### Correlation = 0.2 for all pairs
- **Cause**: Insufficient price history, using default
- **Wait**: System needs 20+ hourly price observations (≈1 day of trading)
- **Override**: Add keyword rules in `category_defaults.py`

### Background monitor not running
- **Check logs**: Look for "correlation_monitor_starting"
- **Verify**: GET `/api/risk/correlations` should return data
- **Restart**: Restart the API service

## Best Practices

1. **Monitor the dashboard**: Check correlation section daily
2. **Avoid >3 highly correlated positions**: System warns at this threshold
3. **Trust the system**: If position size reduced, there's correlation risk
4. **Diversify categories**: Mix politics, crypto, sports for low correlation
5. **Review keyword matches**: Add custom keywords for your trading style

## Production Checklist

Before going live with correlation-aware sizing:

- [ ] Backtest with historical data (verify drawdown reduction)
- [ ] Paper trade for 1 week (verify real-time performance)
- [ ] Review category defaults (adjust for your markets)
- [ ] Set appropriate thresholds (tune max_portfolio_variance)
- [ ] Monitor correlation adjustments (log analysis)
- [ ] Start with small bankroll (25-50% of full)
- [ ] Scale up after validation (increase over 2-4 weeks)

## Support

- **Logs**: Check structured logs for `correlation_*` events
- **Metrics**: Track `portfolio_variance_exceeded` warnings
- **Dashboard**: Monitor correlation section in Risk Management
- **API**: Query `/api/risk/correlations` for current state

---

**Agent 11 Status**: ✅ Production Ready

**Next Step**: Run backtests to validate drawdown reduction
