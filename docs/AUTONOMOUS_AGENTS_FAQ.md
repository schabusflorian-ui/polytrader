# Autonomous Agents FAQ

## Quick Answers

**Q1: Are my existing strategies all registered?**
✅ **YES** - All strategies are auto-registered via `get_default_registry()` when you create agents.

**Q2: What prompts should I give agents to run autonomously?**
💡 No "prompts" needed - agents are **configured** via `AgentConfig` parameters, not LLM prompts.

**Q3: Will agents learn automatically from backtesting? How will they learn?**
📊 **Backtesting finds optimal parameters** via Nested CV → **Live trading learns from outcomes** via two-track system.

**Q4: How is it related to paper trading mechanisms?**
🔄 **Paper trading is a lifecycle stage** where agents trade with simulated capital and learn before going live.

**Q5: Can agents also learn once in real paper trading environment?**
✅ **YES** - Learning works identically in PAPER, CANARY, and LIVE stages.

---

## 1. Strategy Registration Status

### Your Strategies Are Already Registered

The system uses **automatic strategy discovery** via `get_default_registry()`. All your strategies are registered when you import from:

```python
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
```

### Currently Auto-Registered Strategy Groups

Based on [auto_register.py:170-452](src/polytrader/signals/polymarket/strategies/auto_register.py#L170-L452), these strategy bundles are loaded automatically:

| Agent | Strategies Registered | Registration Function |
|-------|----------------------|----------------------|
| **Agent 4** | Microstructure strategies (imbalance reversion, informed flow) | `register_agent04_strategies()` |
| **Agent 5** | Time decay, temporal patterns, optimal timing | `register_agent05_strategies()` |
| **Agent 6** | Correlation arbitrage | `register_agent06_strategies()` |
| **Agent 7** | Market efficiency | `register_agent07_strategies()` |
| **Agent 8** | Tail risk (Universa-style, Taleb-style) | Auto-registered |
| **Agent 9** | Information flow | `register_agent09_strategies()` |
| **Agent 10** | Technical execution | `register_technical_execution_strategies()` |
| **Orderflow** | OrderflowStrategy | `register_orderflow_strategy()` |
| **Value Hunter** | Value-based strategies | `register_value_hunter_strategies()` |
| **Sentiment** | Sentiment strategies | `register_sentiment_strategies()` |
| **Arbitrage** | Statistical arbitrage, cross-platform | `register_arbitrage_strategies()` |

### How to Verify Strategies Are Registered

```python
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

# Get registry with all strategies
registry = get_default_registry()

# List all registered strategies
all_strategies = registry.list_all()
print(f"Total strategies registered: {len(all_strategies)}")

# Check specific strategy
if registry.get("orderflow_strategy"):
    print("✅ OrderflowStrategy is registered")

# List by tag
timing_strategies = registry.list_by_tag("timing")
print(f"Timing strategies: {timing_strategies}")
```

### Available Strategy Names (Examples)

Based on the codebase, these strategy names are available for agents:

- `orderflow_strategy` - Orderflow imbalance trading
- `statistical_arbitrage_strategy` - Statistical arbitrage
- `whale_following_strategy` - Whale position tracking
- `information_flow_strategy` - Information asymmetry detection
- `time_decay_strategy` - Event resolution timing
- `temporal_pattern_strategy` - Time-of-day patterns
- `optimal_timing_strategy` - Entry/exit optimization
- `tail_risk_optionality_strategy` - Universa-style tail risk
- `taleb_style_tail_risk_strategy` - Taleb convexity-based
- `imbalance_reversion_strategy` - Microstructure imbalance
- `informed_flow_following_strategy` - Smart money following
- `technical_pattern_strategy` - Technical indicators
- `sum_of_prob_arbitrage_strategy` - Probability sum arbitrage
- `correlation_arbitrage_strategy` - Cross-market correlation

**Note**: Strategy names are derived from class names (e.g., `OrderflowStrategy` → `orderflow_strategy`).

---

## 2. Agent Configuration (Not "Prompts")

### Agents Are Configured, Not Prompted

**Important**: Autonomous agents are **quantitative trading systems**, not LLM-based agents. They don't use "prompts" - they use **configuration parameters**.

### Creating an Autonomous Agent

```python
from decimal import Decimal
from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentConfig,
    AgentLifecycleStage,
)
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderflowStrategy
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import (
    StatisticalArbitrageStrategy,
)

# Create agent configuration
config = AgentConfig(
    # Signal filtering
    min_signal_strength=0.6,           # Only act on signals ≥ 0.6 strength
    max_positions=5,                   # Max 5 concurrent positions
    max_position_size_pct=0.20,        # Max 20% of capital per position

    # Regime switching
    enable_regime_switching=True,      # Auto-select strategies by regime
    regime_detection_window_hours=24,  # Look back 24h for regime classification

    # Risk management
    max_portfolio_drawdown=0.15,       # Stop at 15% portfolio drawdown
    position_size_method="kelly",      # Use Kelly criterion for sizing

    # Learning
    enable_online_learning=True,       # Update state after trades
    min_trades_for_learning=30,        # Need 30 trades before learning kicks in
)

# Create agent with strategies
agent = AutonomousAgent(
    name="agent_orderflow_arb",
    version="1.0.0",
    strategies=[
        OrderflowStrategy(),
        StatisticalArbitrageStrategy(),
    ],
    initial_capital=Decimal("10000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,  # Start in paper trading
    config=config,
)

# Register with system
registry = get_autonomous_agent_registry()
registry.register_agent(agent)

print(f"✅ Agent created: {agent.name}")
print(f"   Stage: {agent.lifecycle_stage.value}")
print(f"   Capital: ${agent.allocated_capital}")
print(f"   Strategies: {[s.name for s in agent.strategies]}")
```

### AgentConfig Parameters Reference

From [autonomous_agent.py:50-96](src/polytrader/agents/autonomous_agent.py#L50-L96):

```python
@dataclass
class AgentConfig:
    """Agent configuration."""

    # Signal filtering
    min_signal_strength: float = 0.5
    max_positions: int = 10
    max_position_size_pct: float = 0.10  # 10% of capital

    # Regime switching
    enable_regime_switching: bool = False
    regime_detection_window_hours: int = 24

    # Risk management
    max_portfolio_drawdown: float = 0.20  # 20%
    position_size_method: str = "fixed"  # "fixed" | "kelly" | "volatility_scaled"

    # Learning
    enable_online_learning: bool = True
    min_trades_for_learning: int = 10

    # Performance thresholds
    min_sharpe_for_promotion: float = 0.8
    max_drawdown_for_retirement: float = 0.20
    max_consecutive_losses: int = 10
```

### Alternative: Register Agent via Registry Method

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
from decimal import Decimal

registry = get_autonomous_agent_registry()

# Register agent by strategy names (registry creates instances)
agent = registry.register_agent(
    name="agent_timing_specialist",
    version="1.0.0",
    strategy_names=[
        "time_decay_strategy",
        "temporal_pattern_strategy",
        "optimal_timing_strategy",
    ],
    initial_capital=Decimal("15000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,
    config=AgentConfig(
        min_signal_strength=0.65,
        max_positions=3,
        enable_regime_switching=False,  # Use all 3 strategies always
    ),
)
```

---

## 3. Learning System Architecture

### Two-Track Learning System

The autonomous agent system uses **two complementary learning tracks**:

#### Track 1: Backtesting (Offline Parameter Optimization)

**Purpose**: Find optimal strategy parameters using historical data.

**Method**: Nested Cross-Validation (Nested CV)

**When**:
- Before deployment (initial optimization)
- Every 30-90 days (re-optimization with expanded dataset)
- After 100-500 new trades
- When performance degrades >30%

**Output**: Optimal parameters stored in `agent_strategy_parameters` table

**Process**:
```
Historical Data (T0 → T1)
    ↓
Nested Cross-Validation
    ├─ Outer Loop: Walk-forward validation
    └─ Inner Loop: Grid search over parameter space
    ↓
Overfitting Detection (in-sample vs out-sample)
    ↓
Parameter Stability Check (consistency across folds)
    ↓
Store Optimal Parameters in DB
```

**Example Parameters Found**:
```json
{
  "strategy_name": "orderflow_strategy",
  "regime": "HIGH_VOLATILITY",
  "parameters": {
    "lookback_window": 100,
    "threshold_percentile": 0.90,
    "min_order_size": 1000
  },
  "validation_sharpe": 1.4,
  "parameter_stability_score": 0.75
}
```

#### Track 2: Live Trading (Online + Offline Learning)

**Online Learning (Incremental Updates)**

**Purpose**: Update internal strategy state based on trade outcomes.

**When**: After each trade closure

**What Updates**:
- Win rate estimates (Bayesian updates)
- Kelly fractions
- Calibration factors
- Regime-specific performance

**What Does NOT Update**:
- ❌ Strategy parameters (e.g., lookback windows, thresholds)
- ❌ Model architectures
- ❌ Feature engineering

**Why No Parameter Re-optimization Online**: Prevents overfitting to recent noise.

**Implementation**:
```python
# From BaseStrategy.update_state()
def update_state(self, outcome: TradeOutcome) -> None:
    """Called after each trade closure.

    Updates internal state using Bayesian incremental updates.
    Does NOT re-optimize parameters.
    """
    if outcome.was_profitable:
        self.state.winning_trades += 1
        # Update win rate using Bayesian conjugate prior
        self.state.win_rate = self._bayesian_update_win_rate(outcome)
    else:
        self.state.losing_trades += 1
        self.state.consecutive_losses += 1

    # Update Kelly fraction
    self.state.kelly_fraction = self._compute_kelly(
        win_rate=self.state.win_rate,
        avg_win=self.state.avg_win_size,
        avg_loss=self.state.avg_loss_size,
    )

    # Persist state to database
    self._save_state()
```

**Offline Learning (Batch Re-Optimization)**

**Purpose**: Re-optimize parameters when conditions trigger.

**When** (from [learning_manager.py:26-46](src/polytrader/agents/learning_manager.py#L26-L46)):
- ✅ 30 days elapsed since last optimization
- ✅ 100+ new trades accumulated
- ✅ Performance degraded >30% from backtest
- ✅ 10+ consecutive losses

**How**:
1. Fetch **historical data + recent live trades**
2. Run full Nested CV with expanded dataset
3. Walk-forward validation on new data
4. Check overfitting score (must be ≤ 1.5)
5. If passed: Store new parameters, hot-reload strategy

**Safety**: Full validation ensures new parameters aren't overfit to recent noise.

### Learning Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    BACKTESTING PHASE                         │
│                                                              │
│  Historical Data → Nested CV → Parameters → Database        │
│                         ↓                                    │
│                 Overfitting Check                            │
│                 Parameter Stability                          │
└──────────────────────────┬──────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│                    DEPLOYMENT PHASE                          │
│                                                              │
│  Agent loads optimal parameters from database                │
│  Agent enters PAPER trading stage                            │
└──────────────────────────┬──────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│                   LIVE TRADING PHASE                         │
│                                                              │
│  Trade Executed → Outcome Captured → Learning Triggered     │
│                                                              │
│  ┌─────────────────┐         ┌─────────────────┐           │
│  │ ONLINE LEARNING │         │OFFLINE LEARNING │           │
│  │ (Every Trade)   │         │ (Every 30-90d)  │           │
│  ├─────────────────┤         ├─────────────────┤           │
│  │ • Update state  │         │ • Check triggers│           │
│  │ • Win rate      │         │ • Run Nested CV │           │
│  │ • Kelly sizing  │         │ • Validate      │           │
│  │ • Calibration   │         │ • Hot-reload    │           │
│  └─────────────────┘         └─────────────────┘           │
│         ↓                            ↓                      │
│  State persisted              Parameters updated            │
│  to database                  if validation passes          │
└─────────────────────────────────────────────────────────────┘
```

### Does Backtesting Learn?

**Short Answer**: Backtesting **finds** optimal parameters, it doesn't "learn" incrementally.

**What Backtesting Does**:
- ✅ Discovers optimal parameter values via grid search
- ✅ Validates parameters on out-of-sample data
- ✅ Detects overfitting and bias
- ✅ Stores optimal parameters in database

**What Backtesting Does NOT Do**:
- ❌ Update strategy state incrementally
- ❌ Learn from individual trade outcomes
- ❌ Adapt to regime changes in real-time

**After Backtesting**:
- Agent loads optimal parameters from database
- Agent starts trading in PAPER stage
- **Now learning begins** (online + offline tracks)

---

## 4. Paper Trading Integration

### Paper Trading as a Lifecycle Stage

Paper trading is **one of five lifecycle stages** in the autonomous agent system:

```
TRAINING → PAPER → CANARY → LIVE → RETIRED
```

From [autonomous_agent.py:32-42](src/polytrader/agents/autonomous_agent.py#L32-L42):

```python
class AgentLifecycleStage(Enum):
    """Agent lifecycle stages."""

    TRAINING = "training"      # Backtesting, parameter optimization
    PAPER = "paper"            # Simulated trading with $0 risk
    CANARY = "canary"          # Live trading with 10% capital (24hr test)
    LIVE = "live"              # Full live trading
    RETIRED = "retired"        # Permanently stopped
```

### What Happens in PAPER Stage

| Aspect | Behavior |
|--------|----------|
| **Capital** | Simulated (e.g., $10,000 virtual) |
| **Orders** | Not sent to real exchange |
| **Fills** | Simulated using market data |
| **Slippage** | Modeled (configurable) |
| **Trade Outcomes** | Captured in database |
| **Learning** | ✅ **FULLY ACTIVE** (same as live) |
| **State Updates** | ✅ Persisted to database |
| **Metrics** | Sharpe, win rate, drawdown tracked |

### Promotion from PAPER → CANARY

**Governance Rules** (from [governance.py:168-196](src/polytrader/agents/governance.py#L168-L196)):

```python
# Agent must meet ALL these criteria:
if agent.lifecycle_stage == AgentLifecycleStage.PAPER:
    # Time requirement
    if days_in_stage < 7:
        return GovernanceDecision(approved=False, reason="Need 7 days in paper trading")

    # Trade volume requirement
    if agent.metrics.total_trades < 30:
        return GovernanceDecision(approved=False, reason="Need 30+ trades executed")

    # Performance requirement
    if agent.metrics.sharpe_ratio_7d < 0.8:
        return GovernanceDecision(approved=False, reason="Sharpe < 0.8")

    # Live vs backtest divergence check
    if live_vs_backtest_divergence > 0.30:  # >30% worse than backtest
        return GovernanceDecision(approved=False, reason="Performance diverged from backtest")

    # If all passed → APPROVE promotion to CANARY
    return GovernanceDecision(
        approved=True,
        to_stage=AgentLifecycleStage.CANARY,
        capital_allocation=total_capital * 0.10,  # 10% capital
    )
```

### CANARY Stage (Gradual Rollout)

After passing paper trading:

- **Duration**: 24-48 hours
- **Capital**: 10% of total capital
- **Monitoring**: Continuous performance tracking
- **Auto-rollback**: If divergence >50% from backtest
- **Next**: CANARY → LIVE (if performance holds)

---

## 5. Learning in Paper Trading vs Live Trading

### Learning Works Identically Across All Stages

**Key Point**: The learning system **does not distinguish** between PAPER, CANARY, and LIVE stages.

From [trade_lifecycle.py:128-167](src/polytrader/execution/trade_lifecycle.py#L128-L167), after each trade closure:

```python
def on_trade_closed(self, closure: PositionClosure) -> Optional[TradeOutcome]:
    """Called when position closes (PAPER, CANARY, or LIVE).

    Captures outcome and triggers learning - same logic for all stages.
    """
    # 1. Calculate trade outcome
    outcome = TradeOutcome(
        trade_id=closure.trade_id,
        strategy_name=closure.metadata.strategy_name,
        agent_name=closure.metadata.agent_name,
        entry_price=closure.metadata.entry_price,
        exit_price=closure.exit_price,
        realized_pnl=closure.realized_pnl,
        was_profitable=closure.was_profitable,
        # ... other fields
    )

    # 2. Persist outcome to database
    self._persist_outcome(outcome)

    # 3. Trigger learning update (SAME FOR ALL STAGES)
    self._trigger_learning_update(outcome)

    return outcome
```

### Learning Comparison: PAPER vs LIVE

| Learning Aspect | PAPER Stage | LIVE Stage |
|----------------|-------------|------------|
| **Online learning enabled** | ✅ Yes | ✅ Yes |
| **State updates after trades** | ✅ Yes | ✅ Yes |
| **Offline re-optimization** | ✅ Yes | ✅ Yes |
| **Trade outcomes persisted** | ✅ Yes | ✅ Yes |
| **Win rate updates** | ✅ Yes | ✅ Yes |
| **Kelly fraction updates** | ✅ Yes | ✅ Yes |
| **Regime performance tracking** | ✅ Yes | ✅ Yes |
| **Hot-reload on re-optimization** | ✅ Yes | ✅ Yes |

**The ONLY difference**:
- PAPER uses simulated fills
- LIVE uses real exchange fills

**Learning is identical**.

### Why Learning in Paper Trading Matters

1. **Agent learns market dynamics** before risking real capital
2. **Parameter tuning** happens on live data (not just historical)
3. **Regime detection** learns current market conditions
4. **Calibration** improves before going live
5. **Overfitting detection** - if agent learns poorly in paper, it won't be promoted

### Example: Agent Learning Journey

```
Day 0: TRAINING
  └─ Backtest on historical data
  └─ Nested CV finds optimal parameters
  └─ Parameters stored: {"lookback": 100, "threshold": 0.90}

Day 1-7: PAPER TRADING
  ├─ Trade 1: WIN (+2.5%) → Online update: win_rate = 1.0
  ├─ Trade 2: LOSS (-1.2%) → Online update: win_rate = 0.5
  ├─ Trade 3: WIN (+3.1%) → Online update: win_rate = 0.67
  ├─ ...
  └─ Trade 35: WIN (+1.8%) → 35 trades, Sharpe = 1.2
      └─ Governance check: ✅ PROMOTED to CANARY

Day 8-9: CANARY (10% capital = $10,000)
  ├─ Trade 36: WIN (+$180) → Learning continues
  ├─ Trade 37: WIN (+$220)
  └─ Performance check: ✅ Divergence <30% → PROMOTED to LIVE

Day 10+: LIVE (100% capital = $100,000)
  ├─ Trades 38-137: Continuous learning
  │   └─ Every trade updates state
  │
  └─ Day 40: 100 trades accumulated → OFFLINE RE-OPTIMIZATION
      ├─ Dataset: Historical + 100 live trades
      ├─ Nested CV finds new params: {"lookback": 120, "threshold": 0.88}
      ├─ Walk-forward validation: Sharpe = 1.5 (✅ improved)
      ├─ Overfitting check: ratio = 1.2 (✅ < 1.5)
      └─ Hot-reload: Agent now uses new parameters
```

---

## Getting Started: Complete Example

### Step 1: Create Agent with Existing Strategies

```python
from decimal import Decimal
from polytrader.agents.autonomous_agent import (
    AutonomousAgent,
    AgentConfig,
    AgentLifecycleStage,
)
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

# Get registry (auto-registers all strategies)
registry = get_autonomous_agent_registry(total_capital=Decimal("100000"))

# Create agent using strategy names (no need to import strategy classes)
agent = registry.register_agent(
    name="agent_001_orderflow",
    version="1.0.0",
    strategy_names=[
        "orderflow_strategy",
        "statistical_arbitrage_strategy",
    ],
    initial_capital=Decimal("10000"),
    lifecycle_stage=AgentLifecycleStage.PAPER,
    config=AgentConfig(
        min_signal_strength=0.6,
        max_positions=5,
        enable_regime_switching=False,
        enable_online_learning=True,
    ),
)

print(f"✅ Agent created: {agent.name}")
print(f"   Strategies: {[s.name for s in agent.strategies]}")
```

### Step 2: Run Paper Trading

```bash
# Option A: Use existing example script
python3 examples/create_and_monitor_agent.py --create agent_001_orderflow

# Option B: Use monitoring daemon (hourly checks)
python3 scripts/monitoring/agent_performance_monitor.py
```

### Step 3: Monitor Performance

```python
from polytrader.agents.autonomous_registry import get_autonomous_agent_registry

registry = get_autonomous_agent_registry()

# Get agent
agent = registry.get_agent("agent_001_orderflow")

# Check metrics
print(f"Total Trades: {agent.metrics.total_trades}")
print(f"Win Rate: {agent.metrics.win_rate:.2%}")
print(f"Sharpe (7d): {agent.metrics.sharpe_ratio_7d}")
print(f"Current Drawdown: {agent.metrics.current_drawdown_pct}%")

# Check promotion eligibility
is_eligible, reason = agent.check_promotion_eligibility()
if is_eligible:
    print("✅ Agent is eligible for promotion to CANARY")
else:
    print(f"⏳ Not eligible: {reason}")

# Check circuit breaker
from polytrader.agents.circuit_breaker import AgentCircuitBreaker
breaker = AgentCircuitBreaker()
if breaker.is_breaker_open(agent.name):
    print("⚠️ Circuit breaker is OPEN (agent paused)")
else:
    print("✅ Circuit breaker is closed (agent active)")
```

### Step 4: View Learning Events

```python
from polytrader.agents.state_manager import get_state_manager

state_manager = get_state_manager()

# Get current state
state = state_manager.load_agent_state("agent_001_orderflow")
print(f"Current regime: {state.current_regime}")
print(f"Learned parameters: {state.learned_parameters}")

# Get strategy parameters
params = state_manager.load_strategy_parameters(
    agent_name="agent_001_orderflow",
    strategy_name="orderflow_strategy",
    regime="HIGH_VOLATILITY",
)
print(f"Optimal parameters: {params.parameters}")
print(f"Validation Sharpe: {params.validation_sharpe}")
print(f"Parameter stability: {params.parameter_stability_score}")
```

---

## Summary

### ✅ What You Have Now

1. **40+ strategies auto-registered** via `get_default_registry()`
2. **Agent configuration system** using `AgentConfig` (not prompts)
3. **Two-track learning**:
   - Backtesting finds optimal parameters
   - Live trading learns from outcomes (online + offline)
4. **Paper trading as lifecycle stage** with full learning enabled
5. **Identical learning** in PAPER, CANARY, and LIVE stages

### 🚀 Next Steps

1. **Create your first agent** using the example above
2. **Run paper trading** for 7+ days with 30+ trades
3. **Monitor performance** using the registry
4. **Agent auto-promotes** to CANARY when governance rules are met
5. **Learning continues** throughout the entire lifecycle

### 📚 Additional Resources

- [USAGE_GUIDE.md](USAGE_GUIDE.md) - Complete operational guide
- [examples/create_and_monitor_agent.py](../examples/create_and_monitor_agent.py) - Interactive demo
- [tests/agents/](../tests/agents/) - Integration tests showing usage patterns

### 🔧 Configuration Reference

See [autonomous_agent.py](../src/polytrader/agents/autonomous_agent.py) for full `AgentConfig` parameters and [governance.py](../src/polytrader/agents/governance.py) for promotion/retirement rules.

---

**Key Insight**: The autonomous agent system is **fully integrated** with your existing strategies, requires **configuration not prompts**, and **learns continuously** from backtesting through live trading using a robust two-track system.
