# Week 3-4 Trading Loop Integration - Design Document

## Executive Summary

**Goal**: Modify the trading system to be agent-aware so autonomous bundles can trade independently with proper tracking, governance, and circuit breakers.

**Approach**: Extend (not replace) existing TradingOrchestrator and TradePlanner to support agent-based signal generation while maintaining backward compatibility.

## Current Architecture

### TradingOrchestrator Flow

```
TradingOrchestrator.run()
    ↓
_generate_signals_and_execute() [scheduled task]
    ↓
TradePlanner.plan_trades(account_equity, max_trades, min_signal_strength)
    ↓
_plan_trades_new_framework()
    ↓
1. Filter markets (MarketFilter)
2. Analyze conditions (MarketConditionAnalyzer)
3. Select strategies (StrategySelector)
4. Generate signals (SignalEngine)
5. Aggregate signals (SignalAggregator)
6. Convert to orders (SignalToOrderPipeline)
7. Validate risk (PolymarketRiskManager)
    ↓
Return orders → Execute
```

**Key Components**:
- `TradingOrchestrator`: Main loop coordinator
- `TradePlanner`: Orchestrates trade planning workflow
- `SignalEngine`: Generates signals using strategies
- `StrategyRegistry`: Manages strategy instances
- `PolymarketRiskManager`: Validates orders

## Proposed Architecture (Agent-Aware)

### New Flow with Agent Routing

```
TradingOrchestrator.run()
    ↓
_generate_signals_and_execute()
    ↓
Query AutonomousAgentRegistry.get_active_agents()
    ↓
For each active agent:
    ↓
Filter markets by agent specialization
    ↓
TradePlanner.plan_trades_for_agent(agent, markets, equity)
    ↓
Use agent.strategies (not global registry)
    ↓
Generate signals with agent context
    ↓
Track signals by agent_name
    ↓
Execute orders (with agent attribution)
    ↓
Update agent performance metrics
```

### Agent Specialization Routing

**Logic**: Route markets to agents based on market characteristics matching agent specialization.

| Agent | Specialization | Market Criteria |
|-------|---------------|-----------------|
| agent_01 | value-based | Markets with clear value signals (mispricing detected) |
| agent_02 | sentiment | Markets with high social media activity |
| agent_06 | market-making | Markets with tight spreads + high volume |
| agent_08 | tail-risk | Markets with low probability + high payoff |
| agent_15 | microstructure | Markets with orderbook imbalance signals |

**Implementation**:
- Each agent has `specialization` property
- `AgentMarketRouter` class determines best agent for each market
- Multiple agents can compete for same market (highest confidence wins)

## Design Decisions

### 1. Extend vs Replace TradePlanner

**Decision**: Extend TradePlanner with new methods

**Rationale**:
- Maintain backward compatibility for existing deployments
- Gradually migrate to agent-aware system
- Allow A/B testing (agent vs non-agent modes)

**Implementation**:
```python
class TradePlanner:
    # Existing methods unchanged
    async def plan_trades(...) -> list[Order]:
        ...

    # New agent-aware methods
    async def plan_trades_for_agent(
        self, agent: AutonomousAgent, markets: list[Market], ...
    ) -> list[Order]:
        """Generate trades using agent's strategies only."""
        ...

    async def plan_trades_multi_agent(
        self, account_equity: Decimal, ...
    ) -> dict[str, list[Order]]:
        """Generate trades for all active agents, return by agent_name."""
        ...
```

### 2. Agent-to-Market Routing Strategy

**Decision**: Use `AgentMarketRouter` class with configurable rules

**Options Considered**:
1. **Round-robin**: Simple but ignores specialization
2. **Hard assignment**: Each agent gets fixed markets (inflexible)
3. **Confidence-based competition**: Agents compete, highest wins (chosen)

**Chosen Approach**: Confidence-Based Competition
- Each agent evaluates market fit (0-1 confidence)
- Market assigned to agent with highest confidence
- Agent can decline if confidence < threshold

**Example**:
```python
router = AgentMarketRouter()
market = get_market("election_2024")

# Ask each agent for confidence
agent_01.evaluate_market_fit(market) → 0.3  # Some value signal
agent_02.evaluate_market_fit(market) → 0.8  # Strong sentiment signal
agent_06.evaluate_market_fit(market) → 0.4  # Decent spread

# Winner: agent_02 (sentiment) with 0.8 confidence
```

### 3. Performance Tracking Granularity

**Decision**: Track at three levels

1. **Agent-level**: Overall agent performance
2. **Strategy-level**: Which strategies within agent perform well
3. **Market-level**: Which market types work for which agents

**Storage**: Extend existing tables

```sql
-- Add agent_name to signals table
ALTER TABLE signals ADD COLUMN agent_name TEXT;

-- Add agent_name to orders table
ALTER TABLE orders ADD COLUMN agent_name TEXT;

-- Add agent_name to positions table
ALTER TABLE positions ADD COLUMN agent_name TEXT;
```

### 4. Capital Allocation Per Agent

**Decision**: Human-configured with safety limits

**Flow**:
1. Tournament runs → Rankings produced
2. Human reviews rankings
3. Human allocates capital via dashboard/CLI
4. System enforces:
   - Agent cannot exceed allocated capital
   - Agent cannot exceed max position size
   - Portfolio limits still apply globally

**Storage**:
```python
# In agent_deployment_state table (already exists from Week 1-2)
allocated_capital: Decimal  # Max capital agent can use
current_capital: Decimal  # Current capital (changes with P&L)
```

### 5. Governance Execution

**Decision**: Automated hourly checks with human override

**Automated Actions**:
- ✅ Performance monitoring (Sharpe, drawdown)
- ✅ Circuit breaker triggers (consecutive losses)
- ✅ Auto-retirement on max drawdown
- ❌ Promotions (human approval required)
- ❌ Capital increases (human approval required)

**Implementation**: Scheduled task in TradingOrchestrator

```python
async def _check_agent_governance_task(self) -> None:
    """Hourly governance checks for all agents."""
    registry = get_autonomous_agent_registry()
    results = registry.check_all_agents()

    # Handle circuit breakers automatically
    for breaker in results["circuit_breakers"]:
        await self._pause_agent(breaker["agent"])

    # Handle auto-retirements
    for retirement in results["retirements"]:
        await self._retire_agent(retirement["agent"])

    # Log promotions (human must approve)
    for promotion in results["promotions"]:
        logger.info("promotion_recommended", **promotion)
```

## Implementation Plan

### Phase 1: Agent Market Router (3-4 hours)

**Files**:
- `src/polytrader/agents/market_router.py` (NEW)
- `tests/agents/test_market_router.py` (NEW)

**Functionality**:
```python
class AgentMarketRouter:
    def route_markets(
        self, agents: list[AutonomousAgent], markets: list[Market]
    ) -> dict[str, list[Market]]:
        """Route markets to agents based on specialization."""

    def evaluate_agent_fit(
        self, agent: AutonomousAgent, market: Market
    ) -> float:
        """Return 0-1 confidence score for agent-market fit."""
```

**Logic**:
- Check agent specialization
- Evaluate market characteristics
- Return confidence score
- Handle conflicts (multiple agents want same market)

### Phase 2: Extend TradePlanner (4-5 hours)

**Files**:
- `src/polytrader/signals/polymarket/trade_planner.py` (MODIFY)
- `tests/signals/test_trade_planner_agent_aware.py` (NEW)

**New Methods**:
```python
async def plan_trades_for_agent(
    self,
    agent: AutonomousAgent,
    markets: list[Market],
    account_equity: Decimal,
    max_trades: int = 10,
    min_signal_strength: float = 0.6,
) -> list[Order]:
    """Generate trades for a specific agent using its strategies."""

async def plan_trades_multi_agent(
    self,
    account_equity: Decimal,
    max_trades_per_agent: int = 5,
    min_signal_strength: float = 0.6,
) -> dict[str, list[Order]]:
    """Generate trades for all active agents."""
```

**Changes**:
- Add `agent_name` parameter to signal generation
- Track which agent generated each signal
- Respect agent capital limits
- Filter strategies to agent's portfolio only

### Phase 3: Modify TradingOrchestrator (3-4 hours)

**Files**:
- `src/polytrader/orchestration/trading_loop.py` (MODIFY)

**Changes**:

1. **Initialize Agent Registry**:
```python
def __init__(self, ...):
    # Add agent registry
    from polytrader.agents.autonomous_registry import get_autonomous_agent_registry
    self.agent_registry = get_autonomous_agent_registry()
```

2. **Modify Signal Generation**:
```python
async def _generate_signals_and_execute(self) -> None:
    # Query active agents
    active_agents = self.agent_registry.get_active_agents()

    if active_agents:
        # Agent-aware mode
        orders_by_agent = await self.trade_planner.plan_trades_multi_agent(...)

        for agent_name, orders in orders_by_agent.items():
            # Execute with agent attribution
            executed = await self._execute_orders_for_agent(agent_name, orders)
            # Update agent metrics
            await self._update_agent_performance(agent_name, executed)
    else:
        # Fallback: non-agent mode (backward compatibility)
        orders = await self.trade_planner.plan_trades(...)
        executed = await self._execute_orders(orders)
```

3. **Add Agent Performance Tracking**:
```python
async def _update_agent_performance(
    self, agent_name: str, executed_orders: list[Order]
) -> None:
    """Update agent performance metrics after execution."""
    agent = self.agent_registry.get_agent(agent_name)
    if agent:
        # Update trades count
        agent.metrics.total_trades += len(executed_orders)
        # Save state
        agent.save_state()
```

### Phase 4: Governance Automation (2-3 hours)

**Files**:
- `scripts/governance/run_governance_checks.py` (NEW)

**Functionality**:
- Run hourly (cron job)
- Check all active agents
- Execute circuit breakers
- Execute retirements
- Log recommendations

**Cron**:
```bash
0 * * * * cd /app && python scripts/governance/run_governance_checks.py
```

### Phase 5: Database Migration (1 hour)

**Files**:
- `migrations/052_add_agent_attribution.sql` (NEW)

**Changes**:
```sql
-- Add agent_name to signals
ALTER TABLE signals ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_signals_agent ON signals(agent_name);

-- Add agent_name to orders
ALTER TABLE orders ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_orders_agent ON orders(agent_name);

-- Add agent_name to positions
ALTER TABLE positions ADD COLUMN IF NOT EXISTS agent_name TEXT;
CREATE INDEX IF NOT EXISTS idx_positions_agent ON positions(agent_name);
```

### Phase 6: Testing (3-4 hours)

**Tests**:
1. Unit tests for AgentMarketRouter
2. Integration tests for agent-aware TradePlanner
3. End-to-end test with 2 agents in paper trading
4. Governance automation test

## Backward Compatibility

**Guarantee**: Existing deployments continue working unchanged

**Strategy**:
1. If `AutonomousAgentRegistry` is empty → use existing flow
2. If agents exist → use agent-aware flow
3. Environment variable to force non-agent mode: `DISABLE_AGENT_MODE=1`

**Testing**:
- Run current tests with `DISABLE_AGENT_MODE=1` → all pass
- Run new tests with agents → agent-aware features work

## Safety Mechanisms

### 1. Circuit Breakers (Automated)

**Triggers**:
- 5 consecutive losses → Pause trading for 1 hour
- 10 consecutive losses → Pause for 24 hours
- Drawdown > 15% → Pause immediately

**Action**: Set agent to "PAUSED" state, prevent new trades

### 2. Capital Limits (Enforced)

**Checks Before Every Trade**:
```python
if agent.current_position_value + order.value > agent.allocated_capital:
    raise CapitalExceededError()
```

### 3. Performance Monitoring (Automated)

**Metrics Tracked**:
- Sharpe ratio (1d, 7d, 30d rolling)
- Win rate
- Drawdown
- Divergence from backtest

**Alerts**:
- Sharpe < 0.3 for 7 days → Warning
- Sharpe < 0.0 for 7 days → Auto-retire
- Divergence > 50% → Warning

### 4. Human Override (Always Available)

**Commands**:
```bash
# Pause agent immediately
python scripts/agents/pause_agent.py agent_01

# Retire agent
python scripts/agents/retire_agent.py agent_01 --reason "poor_performance"

# Force capital reallocation
python scripts/agents/reallocate_capital.py agent_01 --new_capital 5000
```

## Rollout Strategy

### Stage 1: Development (Week 3-4)
- Implement all Phase 1-6 features
- Unit + integration tests
- Documentation

### Stage 2: Paper Trading (Week 5)
- Deploy to paper trading environment
- Run 2 agents (agent_01, agent_06)
- Monitor for 7 days
- Validate performance tracking

### Stage 3: Canary (Week 6)
- Deploy to live with 1 agent
- Allocate 10% of capital
- Monitor for 48 hours
- Compare to non-agent baseline

### Stage 4: Full Deployment (Week 7+)
- Scale to all 15 agents
- Allocate capital based on tournament results
- Monitor governance automation
- Iterate based on learnings

## Success Metrics

### Technical Metrics
- ✅ All tests passing
- ✅ Backward compatibility maintained
- ✅ Performance overhead < 10%
- ✅ Agent routing latency < 100ms

### Business Metrics
- ✅ Agents generate signals successfully
- ✅ Performance tracking accurate
- ✅ Circuit breakers trigger correctly
- ✅ Governance automation works

### Operational Metrics
- ✅ Zero manual interventions in 24 hours
- ✅ Agents promote/retire automatically
- ✅ Capital utilization > 80%

## Open Questions

1. **Agent Conflicts**: What if two agents both want same market with high confidence?
   - **Answer**: Use highest confidence, log conflict for analysis

2. **Capital Rebalancing**: How often should capital be reallocated?
   - **Answer**: Weekly after tournament results

3. **Agent Priorities**: Should some agents have priority?
   - **Answer**: No priorities initially, pure confidence-based

4. **Failed Agents**: What if all agents fail?
   - **Answer**: Fallback to non-agent mode automatically

## Timeline

| Phase | Duration | Deliverables |
|-------|----------|--------------|
| Phase 1 | 3-4 hours | AgentMarketRouter |
| Phase 2 | 4-5 hours | Extended TradePlanner |
| Phase 3 | 3-4 hours | Modified TradingOrchestrator |
| Phase 4 | 2-3 hours | Governance automation |
| Phase 5 | 1 hour | Database migration |
| Phase 6 | 3-4 hours | Testing + validation |
| **Total** | **16-21 hours** | **Full agent-aware trading system** |

## Next Steps

1. Review and approve this design document
2. Implement Phase 1 (AgentMarketRouter)
3. Implement Phase 2 (TradePlanner extension)
4. Continue through phases sequentially
5. Test in paper trading environment

---

*Design document ready for implementation. Proceed with Phase 1?*
