# Professional Risk Management Features

## Overview

Enhanced risk management features for professional quant polymarket traders with multiple agents/strategies. These features provide institutional-grade risk oversight, attribution, and control.

## Implemented Features

### 1. Risk Attribution & P&L Decomposition ✅

**Location**: `src/polytrader/risk/polymarket/risk_attribution.py`

Tracks P&L and risk by strategy, market, and category.

**Usage**:
```python
from polytrader.risk.polymarket.risk_attribution import RiskAttribution

attribution = RiskAttribution()

# Calculate attribution
report = attribution.calculate_attribution()

# View by strategy
for strategy_name, attr in report.strategy_attributions.items():
    print(f"{strategy_name}: P&L={attr.total_pnl}, Exposure={attr.exposure}, Risk={attr.risk_contribution:.1%}")

# View by category
for category, attr in report.category_attributions.items():
    print(f"{category}: P&L={attr.total_pnl}, Exposure={attr.exposure}")

# Concentration metrics
print(f"HHI: {report.concentration_metrics['hhi']:.2f}")
print(f"Top 3 Exposure: {report.concentration_metrics['top_3_exposure']:.1%}")
```

**API Endpoint**: 
- `/api/risk/attribution` (via RiskAttribution integration in dashboard)

**Features**:
- P&L attribution by strategy
- P&L attribution by category
- Risk contribution calculation
- Concentration metrics (HHI, top N exposure)

---

### 2. Multi-Strategy Risk Budgeting ✅

**Location**: `src/polytrader/risk/polymarket/risk_budgeting.py`

Allocates and manages risk budgets across multiple strategies/agents.

**Usage**:
```python
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager

budget_manager = RiskBudgetManager()

# Allocate budgets equally
budgets = budget_manager.allocate_budgets(
    strategies=["momentum", "mean_reversion", "arbitrage"],
    total_risk_budget=1.0,  # 100% of portfolio risk
    equal_allocation=True,
)

# Allocate based on performance
performance_weights = {
    "momentum": 0.5,      # Best performer gets 50%
    "mean_reversion": 0.3,  # 30%
    "arbitrage": 0.2,     # 20%
}
budgets = budget_manager.allocate_budgets(
    strategies=["momentum", "mean_reversion", "arbitrage"],
    performance_weights=performance_weights,
    equal_allocation=False,
)

# Check budget before placing order
budget_result = budget_manager.check_budget_available(
    strategy_name="momentum",
    proposed_order=order,
    market=market,
)

if budget_result.approved:
    print(f"Budget available: {budget_result.available_budget}")
    print(f"Utilization after: {budget_result.utilization_after:.1%}")
else:
    print(f"Budget exceeded: {budget_result.message}")

# Rebalance budgets based on performance
new_budgets = budget_manager.rebalance_budgets(
    performance_scores={
        "momentum": 1.2,  # 20% better than expected
        "mean_reversion": 0.9,  # 10% worse
        "arbitrage": 1.1,  # 10% better
    },
    total_risk_budget=1.0,
)

# Get all budgets
all_budgets = budget_manager.get_all_budgets()
for strategy_name, budget in all_budgets.items():
    print(f"{strategy_name}: {budget.current_utilization:.1%} utilized")
```

**Integration**: 
- Integrated with `ExecutionService` (checks budgets if `risk_budget_manager` is set)

**Features**:
- Equal allocation
- Performance-based allocation
- Dynamic rebalancing
- Real-time utilization tracking

---

### 3. Real-time Risk Dashboard WebSocket ✅

**Location**: `src/polytrader/api/routes/risk_dashboard.py`

Real-time risk metrics via WebSocket.

**WebSocket Endpoint**: `ws://localhost:8000/api/risk/ws/risk`

**Usage (JavaScript)**:
```javascript
const ws = new WebSocket('ws://localhost:8000/api/risk/ws/risk');

ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    console.log('Risk Metrics:', data.metrics);
    console.log('Attribution:', data.attribution);
    console.log('Budgets:', data.budgets);
    console.log('Alerts:', data.alerts);
};
```

**HTTP Endpoint**: `/api/risk/heatmap?dimension=strategy`

Returns heatmap data for visualization:
```json
{
  "dimension": "strategy",
  "data": [
    {
      "strategy": "momentum",
      "exposure": "10000",
      "pnl": "500",
      "risk_contribution": 0.4
    }
  ]
}
```

**Features**:
- Real-time updates (1 second intervals)
- Risk metrics
- Attribution breakdown
- Budget utilization
- Alerts

---

### 4. Regime-Aware Dynamic Limits ✅

**Location**: `src/polytrader/risk/polymarket/dynamic_limits.py`

Adjusts risk limits based on market volatility.

**Usage**:
```python
from polytrader.risk.polymarket.dynamic_limits import (
    RegimeDetector,
    DynamicLimitAdjuster,
    MarketRegime,
)

# Detect regime
regime_detector = RegimeDetector()
regime_metrics = regime_detector.detect_regime(
    current_volatility=0.5,  # 50% volatility
)

print(f"Regime: {regime_metrics.regime}")  # STRESS or CRISIS
print(f"Confidence: {regime_metrics.confidence:.1%}")

# Adjust limits
limit_adjuster = DynamicLimitAdjuster()
adjusted_policy = limit_adjuster.get_adjusted_limits(
    volatility=0.5,
)

# Limits are automatically scaled:
# NORMAL: 100% of base limits
# VOLATILE: 75% of base limits
# STRESS: 50% of base limits
# CRISIS: 25% of base limits

print(f"Max Exposure: {adjusted_policy.max_portfolio_exposure}")  # Reduced
print(f"Max Position: {adjusted_policy.max_position_size}")  # Reduced
```

**Features**:
- Automatic regime detection
- Dynamic limit scaling
- Volatility-based adjustment
- Stress score calculation

---

### 5. Advanced Liquidity Modeling ✅

**Location**: `src/polytrader/risk/polymarket/liquidity_modeling.py`

Estimates market impact and adjusts position sizes for liquidity.

**Usage**:
```python
from polytrader.risk.polymarket.liquidity_modeling import LiquidityModel
from polytrader.core.types import OrderType

liquidity_model = LiquidityModel(max_impact_bps=10.0)  # Max 10 bps impact

# Estimate market impact
impact = liquidity_model.estimate_market_impact(
    position_size=Decimal("10000"),
    market=market,
    order_type=OrderType.LIMIT,
)

print(f"Expected Impact: {impact.expected_price_impact_bps:.2f} bps")
print(f"Expected Slippage: {impact.expected_slippage_bps:.2f} bps")
print(f"Optimal Size: {impact.optimal_execution_size}")
print(f"Fill Time: {impact.estimated_fill_time_seconds:.0f} seconds")

# Adjust position size for liquidity
optimal_size = liquidity_model.calculate_liquidity_adjusted_size(
    desired_size=Decimal("10000"),
    market=market,
    max_impact_bps=10.0,
)

print(f"Optimal Size: {optimal_size}")  # May be smaller than desired

# Calculate maximum position size
max_size = liquidity_model.calculate_max_position_size(
    market=market,
    max_impact_bps=10.0,
)
```

**Features**:
- Market impact estimation (square-root model)
- Slippage estimation
- Optimal execution size calculation
- Fill time estimation

---

### 6. Performance Attribution ✅

**Location**: `src/polytrader/risk/polymarket/performance_attribution.py`

Risk-adjusted performance metrics per strategy.

**Usage**:
```python
import pandas as pd
from polytrader.risk.polymarket.performance_attribution import PerformanceAttributor

# Prepare returns data
strategy_returns = {
    "momentum": pd.Series([0.01, -0.005, 0.02, ...]),  # Daily returns
    "mean_reversion": pd.Series([0.005, 0.01, -0.01, ...]),
    "arbitrage": pd.Series([0.002, 0.001, 0.003, ...]),
}

# Calculate risk-adjusted metrics
attributor = PerformanceAttributor(benchmark_return=0.05)  # 5% benchmark
metrics = attributor.calculate_risk_adjusted_metrics(
    strategy_returns=strategy_returns,
    strategy_drawdowns={
        "momentum": 0.15,
        "mean_reversion": 0.10,
        "arbitrage": 0.05,
    },
)

# View metrics
for strategy_name, metric in metrics.items():
    print(f"{strategy_name}:")
    print(f"  Sharpe: {metric.sharpe_ratio:.2f}")
    print(f"  Sortino: {metric.sortino_ratio:.2f}")
    print(f"  Calmar: {metric.calmar_ratio:.2f}")
    print(f"  Alpha: {metric.alpha:.2%}")
    print(f"  Beta: {metric.beta:.2f}")
```

**Features**:
- Sharpe ratio
- Sortino ratio
- Calmar ratio
- Information ratio
- Alpha & Beta

---

## Integration Guide

### 1. Setup Risk Budgets

```python
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager
from polytrader.execution.polymarket import PolymarketExecutionService

# Initialize budget manager
budget_manager = RiskBudgetManager()

# Allocate budgets
budgets = budget_manager.allocate_budgets(
    strategies=["agent1", "agent2", "agent3"],
    total_risk_budget=1.0,
    equal_allocation=True,
)

# Integrate with execution service
execution_service = PolymarketExecutionService()
execution_service.risk_budget_manager = budget_manager
```

### 2. Track Strategy in Orders

When creating orders, include strategy name in metadata:

```python
order = Order(
    market_id="...",
    outcome_id="...",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    metadata={"strategy_name": "momentum"},  # Track strategy
)
```

### 3. Monitor Real-time

Connect to WebSocket for real-time updates:

```python
import websockets
import asyncio
import json

async def monitor_risk():
    async with websockets.connect('ws://localhost:8000/api/risk/ws/risk') as ws:
        while True:
            data = json.loads(await ws.recv())
            print(f"Drawdown: {data['metrics']['current_drawdown']:.2%}")
            print(f"Exposure: {data['metrics']['portfolio_exposure_pct']:.1%}")
            
            # Check budgets
            for strategy, budget in data['budgets'].items():
                if budget['current_utilization'] > 0.8:
                    print(f"WARNING: {strategy} at {budget['current_utilization']:.1%}")

asyncio.run(monitor_risk())
```

### 4. Use Dynamic Limits

Integrate regime detection into trading loop:

```python
from polytrader.risk.polymarket.dynamic_limits import DynamicLimitAdjuster

limit_adjuster = DynamicLimitAdjuster()

# In trading loop
regime_metrics = limit_adjuster.regime_detector.detect_regime(volatility=current_volatility)
adjusted_policy = limit_adjuster.get_adjusted_limits(volatility=current_volatility)

# Use adjusted policy
risk_enforcer.policy_manager.set_policy(adjusted_policy)
```

---

## API Endpoints

### Existing Risk Endpoints
- `GET /api/risk/status` - Current risk status
- `GET /api/risk/limits` - Risk limits
- `GET /api/risk/exposure` - Exposure breakdown
- `GET /api/risk/drawdown` - Drawdown metrics
- `GET /api/risk/violations` - Recent violations
- `GET /api/risk/compliance` - Compliance status
- `GET /api/risk/audit` - Audit report

### New Professional Endpoints
- `WS /api/risk/ws/risk` - Real-time WebSocket updates
- `GET /api/risk/heatmap?dimension=strategy` - Risk heatmap data

---

## Example: Complete Professional Workflow

```python
# 1. Setup risk budgets
budget_manager = RiskBudgetManager()
budgets = budget_manager.allocate_budgets(
    strategies=["momentum", "mean_reversion", "arbitrage"],
    total_risk_budget=1.0,
)

# 2. Setup dynamic limits
limit_adjuster = DynamicLimitAdjuster()
regime_metrics = limit_adjuster.regime_detector.detect_regime(volatility=0.3)
adjusted_policy = limit_adjuster.get_adjusted_limits(volatility=0.3)

# 3. Setup liquidity model
liquidity_model = LiquidityModel(max_impact_bps=10.0)

# 4. Create order with strategy tracking
order = Order(
    market_id="...",
    outcome_id="...",
    side=OrderSide.BUY,
    quantity=Decimal("100"),
    metadata={"strategy_name": "momentum"},
)

# 5. Adjust size for liquidity
optimal_size = liquidity_model.calculate_liquidity_adjusted_size(
    desired_size=order.quantity,
    market=market,
)
order.quantity = optimal_size

# 6. Check budget
budget_result = budget_manager.check_budget_available(
    strategy_name="momentum",
    proposed_order=order,
    market=market,
)

# 7. Execute if approved
if budget_result.approved:
    execution_service.execute_order(order, market)

# 8. Monitor attribution
attribution = RiskAttribution()
report = attribution.calculate_attribution()

# 9. Calculate performance
returns = get_strategy_returns()  # From your data
attributor = PerformanceAttributor()
metrics = attributor.calculate_risk_adjusted_metrics(returns)

# 10. Rebalance budgets based on performance
performance_scores = {
    strategy: metrics[strategy].sharpe_ratio / 2.0  # Normalize
    for strategy in metrics.keys()
}
budget_manager.rebalance_budgets(performance_scores, total_risk_budget=1.0)
```

---

## Next Steps

1. **Add strategy tracking to orders**: Modify order creation to include `strategy_name` in metadata
2. **Setup budgets**: Allocate risk budgets to your strategies/agents
3. **Connect WebSocket**: Set up real-time monitoring dashboard
4. **Integrate dynamic limits**: Add regime detection to trading loop
5. **Use liquidity model**: Adjust position sizes based on liquidity
6. **Track performance**: Calculate risk-adjusted metrics regularly

All features are implemented and ready to use! 🚀
