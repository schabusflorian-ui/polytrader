# HRP Portfolio Integration Guide

This guide explains how to integrate the HRP portfolio optimizer with the existing Polytrader trade planner.

---

## Architecture Overview

The HRP system integrates at the portfolio construction layer, between signal generation and trade execution:

```
Signal Generation → Portfolio Optimizer Service → Trade Planner → Execution
                           ↓
                    [HRP Engine]
                    [Kelly Engine]
                    [Category Filter]
                    [Rebalancing Manager]
```

---

## Integration Steps

### Step 1: Initialize HRP Components

Add HRP initialization to your main orchestration service or trade planner initialization:

```python
from polytrader.portfolio.hrp_engine import HRPEngine
from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
from polytrader.portfolio.rebalancing_manager import RebalancingManager
from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
from polytrader.portfolio.models import PortfolioConstraints
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig


class EnhancedTradePlanner:
    """Trade planner with HRP portfolio optimization."""
    
    def __init__(self, config):
        # Existing Kelly components
        self.kelly_config = KellyConfig()
        self.kelly_engine = KellyBetSizingEngine(self.kelly_config)
        self.correlation_estimator = CorrelationEstimator(self.kelly_config)
        
        # New HRP components
        self.hrp_engine = HRPEngine()
        
        self.portfolio_optimizer = PortfolioOptimizerService(
            hrp_engine=self.hrp_engine,
            correlation_estimator=self.correlation_estimator,
            kelly_engine=self.kelly_engine,
            constraints=PortfolioConstraints(
                min_weight=config.get('hrp.min_weight', 0.02),
                max_weight=config.get('hrp.max_weight', 0.25),
            ),
        )
        
        self.category_filter = CategoryDiversificationFilter(
            max_category_exposure=config.get('category_limits', {}),
            default_max_exposure=config.get('category_limits.default', 0.40),
        )
        
        self.rebalancing_manager = RebalancingManager(
            rebalance_interval_days=config.get('rebalancing.interval_days', 7),
            variance_threshold=config.get('rebalancing.variance_threshold', 0.20),
            drift_threshold=config.get('rebalancing.drift_threshold', 0.10),
        )
```

---

### Step 2: Update Trade Planning Flow

Modify your `plan_trades()` method to use HRP:

```python
async def plan_trades(
    self,
    signals: list[Signal],
    markets: dict[str, Market],
    current_positions: list[Position],
    bankroll: Decimal,
) -> list[Trade]:
    """
    Plan trades using HRP portfolio optimization.
    
    Flow:
    1. Check if rebalancing is needed
    2. If yes: Optimize portfolio using HRP
    3. Apply category limits
    4. Generate trades to reach target allocation
    """
    
    # Step 1: Check if rebalancing needed
    should_rebalance, reason = self.rebalancing_manager.should_rebalance(
        current_positions=current_positions,
        target_allocation=self._last_target_allocation,
        current_portfolio_variance=self._calculate_portfolio_variance(current_positions),
    )
    
    if not should_rebalance:
        logger.info("no_rebalancing_needed", reason="within_thresholds")
        return []
    
    logger.info("rebalancing_triggered", reason=reason)
    
    # Step 2: Optimize portfolio using HRP
    target_allocation = await self.portfolio_optimizer.optimize_portfolio(
        signals=signals,
        markets=markets,
        current_positions=current_positions,
        bankroll=bankroll,
        price_history=await self._get_price_history(markets),
    )
    
    # Step 3: Apply category limits
    filtered_allocation = self.category_filter.apply_category_limits(
        allocation=target_allocation,
        markets=markets,
    )
    
    # Validate category exposures
    is_valid, violations = self.category_filter.validate_exposures(
        filtered_allocation,
        markets,
    )
    
    if not is_valid:
        logger.warning("category_limit_violations", violations=violations)
    
    # Step 4: Generate trades to reach target allocation
    trades = self._generate_rebalancing_trades(
        current_positions=current_positions,
        target_allocation=filtered_allocation,
        markets=markets,
    )
    
    # Step 5: Record rebalance
    portfolio_variance = self._calculate_portfolio_variance_from_allocation(
        filtered_allocation
    )
    
    self.rebalancing_manager.record_rebalance(
        allocation=filtered_allocation,
        portfolio_variance=portfolio_variance,
    )
    
    self._last_target_allocation = filtered_allocation
    
    logger.info(
        "rebalancing_complete",
        n_trades=len(trades),
        total_size=float(filtered_allocation.total_size),
        portfolio_variance=portfolio_variance,
    )
    
    return trades
```

---

### Step 3: Implement Trade Generation

Add helper method to generate trades from allocation:

```python
def _generate_rebalancing_trades(
    self,
    current_positions: list[Position],
    target_allocation: PortfolioAllocation,
    markets: dict[str, Market],
) -> list[Trade]:
    """
    Generate trades to move from current positions to target allocation.
    
    Args:
        current_positions: Current open positions.
        target_allocation: Target portfolio allocation.
        markets: Dictionary of markets.
    
    Returns:
        List of trades (buys and sells).
    """
    trades = []
    
    # Create lookup of current positions
    current_by_key = {
        f"{p.market_id}_{p.outcome_id}": p
        for p in current_positions
    }
    
    # Create lookup of target allocations
    target_by_key = {
        f"{a.market_id}_{a.outcome_id}": a
        for a in target_allocation.allocations
    }
    
    # Find positions to adjust
    all_keys = set(current_by_key.keys()) | set(target_by_key.keys())
    
    for key in all_keys:
        current_pos = current_by_key.get(key)
        target_alloc = target_by_key.get(key)
        
        current_size = current_pos.size if current_pos else Decimal(0)
        target_size = target_alloc.size if target_alloc else Decimal(0)
        
        size_diff = target_size - current_size
        
        # Only trade if difference is material (> $10 or > 5% of position)
        min_trade_size = Decimal("10")
        min_trade_pct = Decimal("0.05")
        
        if abs(size_diff) < min_trade_size:
            continue
        
        if current_size > 0 and abs(size_diff / current_size) < min_trade_pct:
            continue
        
        # Generate trade
        if size_diff > 0:
            # Buy (increase position)
            market_id, outcome_id = key.split('_', 1)
            market = markets[market_id]
            
            trade = Trade(
                market_id=market_id,
                outcome_id=outcome_id,
                side='buy',
                size=size_diff,
                price=target_alloc.entry_price if target_alloc else market.current_price,
                reason=f"rebalance_hrp_{target_allocation.rebalance_reason}",
            )
            trades.append(trade)
        
        elif size_diff < 0:
            # Sell (decrease position)
            market_id, outcome_id = key.split('_', 1)
            
            trade = Trade(
                market_id=market_id,
                outcome_id=outcome_id,
                side='sell',
                size=abs(size_diff),
                price=current_pos.entry_price if current_pos else None,
                reason=f"rebalance_hrp_{target_allocation.rebalance_reason}",
            )
            trades.append(trade)
    
    return trades
```

---

### Step 4: Add Portfolio Variance Calculation

Implement variance calculation for rebalancing triggers:

```python
def _calculate_portfolio_variance(
    self,
    positions: list[Position],
) -> float:
    """
    Calculate current portfolio variance.
    
    Uses correlation matrix and position sizes.
    
    Args:
        positions: Current positions.
    
    Returns:
        Portfolio variance.
    """
    if not positions:
        return 0.0
    
    # Get position weights
    total_value = sum(float(p.size) for p in positions)
    if total_value == 0:
        return 0.0
    
    weights = np.array([float(p.size) / total_value for p in positions])
    
    # Get correlation matrix
    # (This would use the correlation estimator)
    from polytrader.risk.polymarket.kelly.models import ActiveBet
    
    active_bets = [
        ActiveBet(
            bet_id=f"{p.market_id}_{p.outcome_id}",
            market_id=p.market_id,
            outcome_id=p.outcome_id,
            entry_price=p.entry_price,
            strategy_probability=0.5,  # Placeholder
            calibrated_probability=0.5,
        )
        for p in positions
    ]
    
    corr_matrix = self.correlation_estimator.estimate_correlation_matrix(
        active_bets=active_bets,
        markets={},  # Would pass actual markets
    )
    
    # Estimate variances
    variances = self.correlation_estimator.estimate_variance_vector(active_bets)
    
    # Calculate covariance matrix
    covariance = corr_matrix.to_covariance(variances)
    
    # Portfolio variance: w^T * Cov * w
    portfolio_variance = np.dot(weights, np.dot(covariance, weights))
    
    return float(portfolio_variance)


def _calculate_portfolio_variance_from_allocation(
    self,
    allocation: PortfolioAllocation,
) -> float:
    """Calculate portfolio variance from allocation."""
    weights = allocation.hrp_weights
    
    # This would use the covariance matrix from optimization
    # For now, return a placeholder
    return 0.05  # Placeholder
```

---

### Step 5: Load Configuration

Update your configuration loader:

```python
import yaml

def load_hrp_config(config_path: str = "config/portfolio_optimization.yaml"):
    """Load HRP configuration from YAML."""
    with open(config_path) as f:
        return yaml.safe_load(f)

# In initialization:
hrp_config = load_hrp_config()
planner = EnhancedTradePlanner(hrp_config['portfolio_optimization'])
```

---

## Configuration Example

**File**: `config/portfolio_optimization.yaml`

```yaml
portfolio_optimization:
  hrp:
    min_weight: 0.02
    max_weight: 0.25
    enabled: true
  
  category_limits:
    politics: 0.40
    crypto: 0.35
    sports: 0.30
    default: 0.40
  
  rebalancing:
    interval_days: 7
    variance_threshold: 0.20
    drift_threshold: 0.10
    enabled: true
  
  kelly_integration:
    sizing_method: "min"
    fractional_kelly: 0.5
    min_position_size: 0.01
```

---

## Observability & Monitoring

Add metrics to track HRP performance:

```python
from polytrader.observability.metrics import metrics

# In portfolio optimizer
metrics.gauge(
    "portfolio.hrp_weights.max",
    max(allocation.hrp_weights),
    tags={"timestamp": datetime.utcnow().isoformat()},
)

metrics.gauge(
    "portfolio.hrp_weights.min",
    min(allocation.hrp_weights),
    tags={"timestamp": datetime.utcnow().isoformat()},
)

# Category exposures
for category, exposure in exposures.items():
    metrics.gauge(
        "portfolio.category_exposure",
        exposure,
        tags={"category": category},
    )

# Rebalancing
metrics.counter(
    "portfolio.rebalancing.triggered",
    tags={"reason": reason},
)
```

---

## Testing Integration

### Unit Test Example

```python
# tests/integration/test_hrp_integration.py

import pytest
from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
# ... other imports

@pytest.mark.asyncio
async def test_full_portfolio_optimization():
    """Test full HRP optimization flow."""
    # Setup
    planner = EnhancedTradePlanner(test_config)
    
    # Mock signals
    signals = create_test_signals()
    markets = create_test_markets()
    
    # Run optimization
    trades = await planner.plan_trades(
        signals=signals,
        markets=markets,
        current_positions=[],
        bankroll=Decimal("10000"),
    )
    
    # Assertions
    assert len(trades) > 0
    assert sum(t.size for t in trades) <= Decimal("10000")
```

---

## Gradual Rollout Plan

### Phase 1: Shadow Mode (Week 1)
- Run HRP optimization in parallel
- Log results but don't execute trades
- Compare HRP vs current allocation
- Monitor: correlation with current strategy, category exposures

### Phase 2: Paper Trading (Week 2)
- Execute HRP trades in paper trading account
- Monitor: P&L, Sharpe ratio, max drawdown
- Compare with live baseline

### Phase 3: Limited Live (Week 3)
- Deploy with 25% of bankroll
- Monitor closely for 1 week
- Key metrics: rebalancing frequency, category violations, portfolio variance

### Phase 4: Full Rollout (Week 4)
- Scale to 100% if metrics pass
- Continue monitoring
- Tune parameters based on live data

---

## Troubleshooting

### HRP Optimization Fails
- **Symptom**: Falls back to equal-weight
- **Check**: scipy installation, covariance matrix validity
- **Fix**: Install scipy, validate correlation data

### Category Limits Violated
- **Symptom**: Category exposure > limit after optimization
- **Check**: Category filter application
- **Fix**: Ensure `apply_category_limits()` is called after HRP

### Excessive Rebalancing
- **Symptom**: Rebalancing every day
- **Check**: Rebalancing thresholds in config
- **Fix**: Increase `interval_days` or `drift_threshold`

### No Rebalancing
- **Symptom**: Never rebalances
- **Check**: Rebalancing enabled in config, thresholds too high
- **Fix**: Enable rebalancing, lower thresholds

---

## Summary

**Integration checklist**:
- ✅ Initialize HRP components
- ✅ Update trade planning flow
- ✅ Implement trade generation
- ✅ Add portfolio variance calculation
- ✅ Load configuration
- ✅ Add observability metrics
- ✅ Write integration tests
- ✅ Plan gradual rollout

**Next steps**:
1. Implement the integration in actual trade planner
2. Run shadow mode for 1 week
3. Validate metrics against expectations
4. Proceed with rollout plan

---

**Questions?** See:
- `examples/portfolio_hrp_example.py` for standalone usage
- `AGENT_13_IMPLEMENTATION_COMPLETE.md` for implementation details
- `PROMPTS/AGENTS/AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md` for full spec
