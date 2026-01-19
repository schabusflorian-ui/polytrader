# Factor-Based Strategy Development Guide

## Overview

This guide shows you how to build strategies that use factor analysis to make trading decisions. Factor-based strategies leverage 17+ market characteristics including smart money presence, whale activity, market quality, flow imbalance, and more.

## What Are Factors?

Factors are quantifiable market characteristics that predict returns or risk. In Polymarket prediction markets, we track:

### Trading Behavior Factors
- **Smart Money Factor** (0-1): Presence of profitable/whale traders
- **Whale Activity Factor** (0-1): Large trader interest and conviction
- **Market Profitability Factor** (0-1): Historical edge/Sharpe ratio

### Market Quality Factors
- **Quality Factor** (0-1): Resolution quality and trustworthiness
- **Manipulation Risk Factor** (0-1): Suspicious price/volume patterns

### Flow Factors
- **Flow Imbalance Factor** (-1 to 1): Buy vs sell pressure
- **Orderbook Pressure Factor** (-1 to 1): Bid vs ask depth imbalance

### Basic Factors
- **Liquidity Factor**: log(liquidity + 1)
- **Volume Factor**: log(volume_24h + 1)
- **Momentum Factor**: 7-day price change %
- **Volatility Factor**: 7-day annualized volatility %
- **Time-to-Close Factor**: log(days_until_close)

### Cross-Market Factors
- **Correlation Factor**: Average correlation to related markets
- **Category Momentum Factor**: Category trend strength

## Accessing Factors in Strategies

Factors are automatically provided in the `StrategyContext`:

```python
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

class MyFactorStrategy(BaseStrategy):
    def analyze(self, market, market_data, context: StrategyContext):
        # Check if factors are available
        if not context.factor_scores:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="Factors not available"
            )
        
        factors = context.factor_scores
        
        # Access any factor
        smart_money = factors.smart_money_factor  # 0.0 to 1.0
        whale_activity = factors.whale_activity_factor
        quality = factors.quality_factor
        flow = factors.flow_imbalance_factor  # -1.0 to 1.0
        momentum = factors.momentum_factor  # Percentage
        
        # Use factors in your logic...
```

## Example Strategies

### 1. Smart Money Following Strategy

**Concept**: Follow whales and profitable traders into markets.

**File**: `src/polytrader/signals/polymarket/strategies/examples/smart_money_strategy.py`

**Key Logic**:
```python
# Filter for high smart money presence
if factors.smart_money_factor < 0.6:
    return no_signal()

# Filter for active whales
if factors.whale_activity_factor < 0.5:
    return no_signal()

# Check market quality (avoid manipulation)
if factors.quality_factor < 0.5:
    return no_signal()

# Trade in direction of flow
direction = LONG if factors.flow_imbalance_factor > 0 else SHORT
```

**When to Use**:
- Markets with known whale participation
- When you want to follow informed traders
- Low-information-edge situations (piggyback on others' research)

### 2. Quality Market Selector Strategy

**Concept**: Filter for high-quality, low-manipulation markets with momentum.

**File**: `src/polytrader/signals/polymarket/strategies/examples/quality_selector_strategy.py`

**Key Logic**:
```python
# Filter for high quality
if factors.quality_factor < 0.7:
    return no_signal()

# Filter out manipulated markets
if factors.manipulation_risk_factor > 0.3:
    return no_signal()

# Require momentum
if factors.momentum_factor < 2.0:  # 2% minimum
    return no_signal()

# Trade with momentum
direction = LONG
```

**When to Use**:
- Conservative, risk-averse strategies
- When avoiding noisy/manipulated markets is priority
- Momentum-based approaches in clean markets

## Building Your Own Factor Strategy

### Step 1: Identify Your Edge

Ask yourself: "What factor combination predicts outcomes?"

Examples:
- **Counter-trend in liquid markets**: High liquidity + negative momentum
- **Whale accumulation**: Rising whale activity + positive flow
- **Quality mean-reversion**: High quality + extreme prices
- **Smart money breakout**: Smart money + momentum + low correlation

### Step 2: Create Strategy Class

```python
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

class MyFactorStrategy(BaseStrategy):
    def __init__(self, factor_threshold: float = 0.6):
        super().__init__()
        self.name = "my_factor_strategy"
        self.version = "1.0.0"
        self.factor_threshold = factor_threshold
    
    def analyze(self, market, market_data, context: StrategyContext):
        # 1. Check factors available
        if not context.factor_scores:
            return StrategyResult.no_signal(...)
        
        factors = context.factor_scores
        
        # 2. Apply your filters
        if factors.smart_money_factor < self.factor_threshold:
            return StrategyResult.no_signal(...)
        
        # 3. Generate signal
        signal = Signal(
            market_id=market.id,
            outcome_id=market.outcomes[0].id,
            direction=SignalDirection.LONG,
            strength=factors.smart_money_factor,
            confidence=factors.smart_money_factor,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            market_id=market.id,
            signals=[signal],
            confidence=factors.smart_money_factor,
        )
```

### Step 3: Register Strategy

```python
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

registry = StrategyRegistry()
registry.register(
    strategy_class=MyFactorStrategy,
    default_config={"factor_threshold": 0.6},
    description="My custom factor strategy",
)
```

### Step 4: Backtest

```python
from polytrader.backtest import BacktestEngine
from datetime import datetime
from decimal import Decimal

engine = BacktestEngine(database=database)
result = engine.run_backtest(
    strategies=[MyFactorStrategy()],
    start_date=datetime(2025, 1, 1),
    end_date=datetime(2026, 1, 1),
    initial_capital=Decimal("10000"),
)

print(f"Sharpe Ratio: {result.sharpe_ratio}")
print(f"Total Return: {result.total_return_pct}%")
```

## Best Practices

### 1. Combine Multiple Factors

Don't rely on a single factor. Combine complementary factors:

```python
# Example: Quality + Smart Money + Flow
if (factors.quality_factor > 0.7 and 
    factors.smart_money_factor > 0.6 and
    abs(factors.flow_imbalance_factor) > 0.3):
    # High confidence signal
    confidence = 0.9
```

### 2. Use Factor Percentile Ranks

Raw factor values can be noisy. Use percentile ranks for robustness:

```python
# Available in MarketFactors
liquidity_percentile = factors.liquidity_percentile  # 0-100
volume_percentile = factors.volume_percentile

# Trade only top quintile
if liquidity_percentile > 80:
    # High liquidity market
```

### 3. Handle Missing Data Gracefully

Not all factors are always available:

```python
# Always check for None
if factors.smart_money_factor is not None:
    # Use factor
    pass
else:
    # Fallback logic or skip
    pass

# Or use defaults
smart_money = factors.smart_money_factor or 0.5
```

### 4. Validate in Multiple Regimes

Test your strategy in different market conditions:
- High volatility periods
- Low volume periods
- Different categories (politics, crypto, sports)

### 5. Monitor Factor Decay

Factors can lose predictive power over time. Use IC tracking to monitor:

```python
# IC tracking is automatic in Phase 1+ monitoring
# Check IC metrics periodically
if ic_analysis.ic < 0.05 or ic_analysis.status == "NOT_SIGNIFICANT":
    # Strategy losing edge, consider disabling
```

## Configuration

Enable factor analysis in `TradePlanner`:

```python
from polytrader.signals.polymarket.trade_planner import TradePlanner

planner = TradePlanner(
    database=database,
    enable_factor_analysis=True,  # Enable factor enrichment
    enable_hrp=False,  # Optional HRP portfolio optimization
)

orders = planner.plan_trades(
    account_equity=Decimal("10000"),
    max_trades=10,
)
```

## Database Schema

Factor scores are persisted to:

**Table**: `market_factor_scores`
```sql
SELECT market_id, score_date,
       smart_money_factor, whale_activity_factor,
       quality_factor, manipulation_risk_factor,
       flow_imbalance_factor, momentum_factor
FROM market_factor_scores
WHERE market_id = 'some_market_id'
ORDER BY score_date DESC
LIMIT 1;
```

## Performance Considerations

### Caching

Factor service uses automatic caching (60-minute TTL by default):

```python
# Cache stats
from polytrader.analytics.factor_service import FactorService

factor_service = FactorService(database=database)
stats = factor_service.get_cache_stats()
print(f"Cache hit rate: {stats['valid_entries'] / stats['total_entries']}")
```

### Async Batch Calculation

For multiple markets, use batch calculation:

```python
# Batch factors for 100 markets
markets_with_outcomes = [(market, market.outcomes[0].id) for market in markets]
factors_dict = await factor_service.get_factors_batch(markets_with_outcomes)

for market_id, factors in factors_dict.items():
    # Process factors
    pass
```

## Troubleshooting

### "Factor scores not available"

**Cause**: Factor service not initialized or database missing data.

**Solution**:
1. Ensure `enable_factor_analysis=True` in TradePlanner
2. Run factor calculation:
```python
from polytrader.analytics.factors.factor_calculator import FactorCalculator

async with database.session() as session:
    calculator = FactorCalculator(session)
    factors = await calculator.calculate_factors(market, outcome_id)
```

### "Phase 2 factors returning None"

**Cause**: Missing whale tracking data in database.

**Solution**:
1. Check `trader_profiles` table exists
2. Verify whale tracking is running
3. Set `include_phase2_factors=False` to use basic factors only

### Low confidence scores

**Cause**: Factor values below thresholds.

**Solution**:
1. Lower thresholds for more signals
2. Check if factors are being calculated correctly
3. Verify markets have sufficient history

## Advanced Topics

### Factor Regression

Attribute strategy returns to factor exposures:

```python
from polytrader.analytics.factors.regression_engine import FactorRegressionEngine

engine = FactorRegressionEngine(database)
exposures = await engine.calculate_exposures(
    strategy_returns=returns,
    lookback_days=90,
)

print(f"Smart Money Beta: {exposures.beta_smart_money}")
print(f"Alpha: {exposures.alpha}")
```

### Factor PCA

Discover new composite factors:

```python
from polytrader.analytics.factors.pca_discovery import PCAFactorDiscovery

pca = PCAFactorDiscovery(database)
principal_factors = await pca.discover_factors(
    markets=markets,
    n_components=5,
)

# Use discovered factors
for factor in principal_factors:
    print(f"Factor {factor.name}: {factor.explained_variance:.2%}")
```

## Resources

- **Example Strategies**: `src/polytrader/signals/polymarket/strategies/examples/`
- **Factor Calculator**: `src/polytrader/analytics/factors/factor_calculator.py`
- **Database Schema**: `migrations/016_add_factor_analysis_tables.sql`
- **IC Calculator**: `src/polytrader/analytics/ic_calculator.py`
