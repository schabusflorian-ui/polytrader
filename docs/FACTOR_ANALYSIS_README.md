# Factor Analysis Framework - Documentation

**Agent 14: Factor Analysis Framework**

## Overview

The Factor Analysis Framework provides a comprehensive system for discovering and analyzing common risk factors across Polymarket markets. It enables portfolio risk attribution, diversification analysis, and identification of strategies with genuine alpha (returns not explained by common factors).

## Key Concepts

### What is Factor Analysis?

Factor analysis decomposes market returns into:
1. **Systematic risk**: Returns explained by common factors (market, liquidity, momentum, etc.)
2. **Idiosyncratic risk**: Market-specific returns not explained by factors
3. **Alpha**: Excess return after accounting for factor exposures

### Polymarket-Specific Factors

Unlike traditional stock markets, Polymarket requires custom factors:

| Factor | Description | Calculation |
|--------|-------------|-------------|
| **Liquidity** | Market depth | `log(liquidity + 1)` |
| **Volume** | Trading activity | `log(volume_24h + 1)` |
| **Time-to-Close** | Time decay | `log(days_until_close)` |
| **Momentum** | Price trend | 7-day price change (%) |
| **Volatility** | Price uncertainty | 7-day volatility (annualized) |
| **Categories** | Market type | One-hot: politics, crypto, sports |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Factor Analysis System                   │
├─────────────────┬───────────────┬──────────────┬───────────┤
│ FactorCalculator│ PCADiscovery  │ Regression   │ Strategy  │
│                 │               │ Engine       │ Selector  │
│ - Calculate     │ - Discover    │ - Multi-     │ - Alpha   │
│   factors       │   latent      │   factor     │   based   │
│ - Percentile    │   factors     │   OLS        │   selection│
│   ranking       │ - Interpret   │ - Portfolio  │ - Factor  │
│ - Store         │   PCA         │   exposure   │   conc.   │
└─────────────────┴───────────────┴──────────────┴───────────┘
```

## Components

### 1. FactorCalculator

Calculates factor scores for individual markets.

**Usage:**

```python
from polytrader.analytics.factors import FactorCalculator
from polytrader.data.storage.database import get_session

async with get_session() as session:
    calculator = FactorCalculator(session)
    
    # Calculate factors for all markets
    factors_dict = await calculator.calculate_all_factors(
        reference_date=datetime.utcnow(),
        min_liquidity=100.0,
    )
    
    # Store in database
    await calculator.store_factors(factors_dict, datetime.utcnow())
```

**Output:**

```python
MarketFactors(
    market_id='market_123',
    liquidity_factor=9.21,           # log(liquidity)
    volume_factor=8.52,              # log(volume_24h)
    time_to_close_factor=3.40,       # log(days_until_close)
    is_politics=1.0,                 # Category
    momentum_factor=12.5,            # 7-day price change (%)
    volatility_factor=35.2,          # 7-day volatility (%)
    liquidity_percentile=75.3,       # Cross-sectional rank
    composite_score=68.9,            # Average percentile
)
```

### 2. PCAFactorDiscovery

Discovers latent factors using Principal Component Analysis.

**Usage:**

```python
from polytrader.analytics.factors.pca_discovery import PCAFactorDiscovery

# Prepare return data
market_returns = {
    "market_1": np.array([...]),  # Daily returns
    "market_2": np.array([...]),
    # ...
}

# Fit PCA
pca = PCAFactorDiscovery(n_components=5)
pca.fit(market_returns, market_factors)

# Interpret factors
interpretations = pca.interpret_factors(market_factors)
# {
#   'Factor_1': {
#     'explained_variance': 0.35,
#     'strongest_correlation': {'characteristic': 'liquidity', 'correlation': 0.82}
#   }
# }
```

### 3. FactorRegressionEngine

Performs multi-factor regression to estimate exposures.

**Model:**
```
R_i = α + β_mkt·MKT + β_liq·LIQ + β_vol·VOL + β_mom·MOM + ε
```

**Usage:**

```python
from polytrader.analytics.factors.regression_engine import FactorRegressionEngine

engine = FactorRegressionEngine(session)

# Estimate factor exposures
exposure = await engine.estimate_factor_exposures(
    market_id="market_123",
    market_returns=returns_array,
    factor_returns={
        "mkt_rf": market_returns,
        "liq": liquidity_returns,
        "vol_factor": volume_returns,
    },
)

# Output:
# FactorExposure(
#     market_id='market_123',
#     factor_betas={'mkt_rf': 1.2, 'liq': 0.4, ...},
#     r_squared=0.68,  # 68% of returns explained
#     alpha=0.035,     # 3.5% annualized alpha
#     residual_vol=0.18,
#     information_ratio=0.19,
# )
```

### 4. FactorBasedStrategySelector

Selects strategies based on factor-adjusted alpha.

**Usage:**

```python
from polytrader.analytics.factors.strategy_selector import FactorBasedStrategySelector

selector = FactorBasedStrategySelector(
    regression_engine=engine,
    min_alpha=0.02,  # 2% minimum alpha
    max_factor_exposure=1.5,
)

# Evaluate strategies
strategy_exposures = {}
for strategy_name, returns in strategies.items():
    exposure = await selector.evaluate_strategy_alpha(
        strategy_name,
        returns,
        factor_returns,
    )
    strategy_exposures[strategy_name] = exposure

# Select strategies with genuine alpha
selected = selector.select_strategies_by_alpha(strategy_exposures)
# ['momentum_strategy', 'value_hunter', ...]
```

## API Endpoints

All endpoints are prefixed with `/api/analytics/factors`.

### GET /market/{market_id}

Get factor scores for a specific market.

**Query Parameters:**
- `date` (optional): Date in YYYY-MM-DD format

**Response:**
```json
{
  "market_id": "market_123",
  "score_date": "2026-01-17T12:00:00",
  "factors": {
    "liquidity": 9.21,
    "volume": 8.52,
    "momentum": 12.5,
    "volatility": 35.2
  },
  "percentiles": {
    "liquidity": 75.3,
    "volume": 68.2,
    "momentum": 82.1,
    "volatility": 45.6
  },
  "composite_score": 68.9
}
```

### GET /markets/top

Get top markets by factor ranking.

**Query Parameters:**
- `factor` (required): One of liquidity, volume, momentum, volatility, composite
- `limit` (optional): Number of results (default: 20, max: 100)
- `date` (optional): Date in YYYY-MM-DD format

**Response:**
```json
{
  "factor": "momentum",
  "markets": [
    {"market_id": "market_123", "score": 95.2},
    {"market_id": "market_456", "score": 92.1}
  ]
}
```

### GET /daily-returns

Get daily factor returns for a date range.

**Query Parameters:**
- `start_date` (required): Start date in YYYY-MM-DD
- `end_date` (required): End date in YYYY-MM-DD

**Response:**
```json
{
  "start_date": "2026-01-01",
  "end_date": "2026-01-17",
  "count": 17,
  "returns": [
    {
      "date": "2026-01-01",
      "mkt_rf": 0.012,
      "liquidity": 0.005,
      "momentum": 0.008
    }
  ]
}
```

### POST /calculate

Calculate factors for all active markets.

**Query Parameters:**
- `min_liquidity` (optional): Minimum liquidity threshold (default: 100.0)

**Response:**
```json
{
  "status": "success",
  "markets_processed": 145,
  "records_stored": 145,
  "reference_date": "2026-01-17T12:00:00"
}
```

## Database Schema

### market_factor_scores

Stores factor scores for individual markets.

```sql
CREATE TABLE market_factor_scores (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    score_date TIMESTAMP NOT NULL,
    liquidity_factor FLOAT,
    volume_factor FLOAT,
    momentum_factor FLOAT,
    volatility_factor FLOAT,
    liquidity_percentile FLOAT,
    composite_score FLOAT,
    universe_size INTEGER,
    UNIQUE(market_id, score_date)
);
```

### daily_factor_returns

Stores daily returns for each factor portfolio.

```sql
CREATE TABLE daily_factor_returns (
    id SERIAL PRIMARY KEY,
    return_date DATE NOT NULL,
    mkt_rf FLOAT,
    liq FLOAT,
    mom FLOAT,
    UNIQUE(return_date)
);
```

### market_factor_exposures

Stores factor regression results.

```sql
CREATE TABLE market_factor_exposures (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    analysis_date TIMESTAMP NOT NULL,
    lookback_days INTEGER,
    beta_mkt FLOAT,
    beta_liq FLOAT,
    alpha FLOAT,
    r_squared FLOAT,
    UNIQUE(market_id, analysis_date, lookback_days)
);
```

## Configuration

Edit `config/factor_analysis.yaml`:

```yaml
pca:
  n_components: 5
  min_explained_variance: 0.50

regression:
  lookback_days: 90
  min_observations: 30

strategy_selection:
  min_alpha: 0.02
  max_factor_exposure: 1.5
```

## Best Practices

### 1. Data Requirements

- **Minimum markets**: 50+ for meaningful PCA
- **Minimum history**: 30+ days for regression
- **Update frequency**: Weekly (factors change slowly)

### 2. Interpretation

- **R² > 0.3**: Factors explain 30%+ of returns (good)
- **R² < 0.2**: Mostly idiosyncratic risk (unique alpha or noise)
- **Alpha > 2%**: Genuine alpha after factor adjustment
- **|Beta| > 1.5**: High factor exposure (concentration risk)

### 3. Common Pitfalls

❌ **Don't**: Run factor analysis on <30 markets
✅ **Do**: Wait until you have 50+ diverse markets

❌ **Don't**: Update factors daily (overfitting)
✅ **Do**: Update weekly or monthly

❌ **Don't**: Expect factors to explain 90%+ of returns (this isn't stocks)
✅ **Do**: Expect 30-60% explanation (markets are more idiosyncratic)

## Examples

### Example 1: Portfolio Risk Attribution

```python
# Calculate portfolio factor exposures
portfolio_positions = [
    {"market_id": "market_1", "notional": 1000},
    {"market_id": "market_2", "notional": 1500},
]

portfolio_exposure = await engine.analyze_portfolio_exposure(
    portfolio_positions,
    market_exposures,
)

print(f"Portfolio Beta: {portfolio_exposure.factor_betas['mkt_rf']:.2f}")
print(f"Portfolio Alpha: {portfolio_exposure.alpha * 100:.2f}%")
```

### Example 2: Find Low-Correlation Markets

```python
# Get all market factors
factors_dict = await calculator.calculate_all_factors()

# Find markets with low composite scores (unique)
unique_markets = [
    (mid, factors.composite_score)
    for mid, factors in factors_dict.items()
    if factors.composite_score and factors.composite_score < 40
]

print(f"Found {len(unique_markets)} markets with unique characteristics")
```

### Example 3: Strategy Alpha Analysis

```python
# Evaluate if strategy has genuine alpha
strategy_returns = get_strategy_returns("momentum_strat")
factor_returns = await engine.get_factor_returns(start_date, end_date)

exposure = await engine.estimate_factor_exposures(
    "momentum_strat",
    strategy_returns,
    factor_returns,
)

if exposure.alpha > 0.02 and exposure.r_squared < 0.8:
    print("✅ Strategy has genuine alpha (not just factor exposure)")
else:
    print("❌ Strategy returns mostly explained by factors")
```

## Troubleshooting

### Issue: PCA fails with "insufficient markets"

**Cause**: Not enough markets in database
**Solution**: Wait until 50+ markets are active, or reduce `n_components`

### Issue: Regression returns None

**Cause**: Insufficient price history
**Solution**: Ensure markets have 30+ days of OHLCV data

### Issue: All alphas are near zero

**Cause**: Factors explain most returns (expected for Polymarket)
**Solution**: This is normal. Look for alpha > 1-2% as genuinely interesting

### Issue: R² is very low (<0.1)

**Cause**: Market is highly idiosyncratic or data quality issues
**Solution**: Check price data quality, ensure market has sufficient trading

## References

- **Agent 14 Prompt**: `PROMPTS/AGENTS/AGENT_14_FACTOR_ANALYSIS.md`
- **Database Migration**: `migrations/016_add_factor_analysis_tables.sql`
- **API Routes**: `src/polytrader/api/routes/analytics.py`
- **Tests**: `tests/unit/analytics/factors/`

## Support

For issues or questions:
1. Check test suite for usage examples
2. Review API endpoint documentation
3. Consult Investment Project implementation for best practices
