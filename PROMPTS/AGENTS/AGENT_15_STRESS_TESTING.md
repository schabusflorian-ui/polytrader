# Agent 15: Stress Testing & Scenario Analysis

**Mission**: Build a stress testing framework to assess portfolio resilience under extreme market conditions, identify tail risks, and ensure the system can survive black swan events.

**Type**: Risk Assessment & Tail Risk Management  
**Complexity**: Medium  
**Estimated Effort**: 4-5 days  
**Dependencies**: Portfolio positions, correlation data (Agent 11), historical price data

**Priority**: 🟡 MEDIUM (Build after core risk management is in place)

---

## Why This Matters

**The Problem:**
- Backtest shows great results in "normal" conditions
- But what happens when:
  - All politics markets crash simultaneously?
  - Liquidity dries up across all markets?
  - Multiple position limits hit at once?
  - Polymarket experiences technical issues for 24 hours?
  - A major election is cancelled/postponed?

**Real Scenario:**
```
Normal Day:
  - Portfolio: $100k
  - 10 positions, diversified
  - Max drawdown: -15%
  - Everything works

Black Swan Event (Election Cancelled):
  - All election markets → 0 instantly
  - 70% of portfolio value → 0
  - Unable to exit positions
  - Circuit breakers trigger
  - Actual loss: -$70k

Without stress testing: Surprise bankruptcy
With stress testing: Know max loss, have contingency plans
```

**What We Need:**
- **Historical scenarios**: Replay past crises (if we have data)
- **Hypothetical scenarios**: "What if all politics markets go to 0?"
- **Factor stress tests**: "What if liquidity drops 90%?"
- **System stress tests**: "What if CLOB API is down for 6 hours?"
- **Portfolio resilience metrics**: VaR, CVaR, max loss under stress

---

## Practitioner Philosophy

### What Works (Do This)
✅ **Simple scenarios**: "All politics → 0", "Liquidity drops 90%"  
✅ **Historical replays**: Use actual price shocks from past data  
✅ **Portfolio-level metrics**: VaR (95%), CVaR (expected shortfall)  
✅ **Liquidity stress tests**: Can we exit positions in crisis?  
✅ **Operational scenarios**: API down, position limits hit  
✅ **Monthly stress testing**: Run systematically, don't ignore

### What Doesn't Work (Avoid This)
❌ **Complex copula models**: Too academic, hard to interpret  
❌ **Monte Carlo with 10,000 simulations**: Overkill for Polymarket  
❌ **Option pricing models**: Not relevant to prediction markets  
❌ **Too many scenarios**: Focus on 5-10 key scenarios  
❌ **Ignoring operational risk**: System failures are real risks

---

## Core Components

### 1. Scenario Definition Framework (`ScenarioDefinition`)

**Purpose**: Define stress test scenarios in a structured way

**Implementation**:
```python
from dataclasses import dataclass
from enum import Enum

class ScenarioType(str, Enum):
    HISTORICAL = "historical"  # Replay historical event
    HYPOTHETICAL = "hypothetical"  # What-if scenario
    FACTOR_SHOCK = "factor_shock"  # Shock to specific factor
    OPERATIONAL = "operational"  # System failure scenario


@dataclass
class MarketShock:
    """Defines a shock to a specific market or category."""
    market_id: Optional[str] = None  # Specific market
    category: Optional[str] = None  # Or all markets in category
    tag: Optional[str] = None  # Or all markets with tag
    
    # Price shock
    price_change_pct: Optional[float] = None  # e.g., -50% (price drops to 0.5x)
    absolute_price: Optional[float] = None  # e.g., 0.0 (market goes to 0)
    
    # Liquidity shock
    liquidity_multiplier: Optional[float] = None  # e.g., 0.1 (liquidity drops 90%)
    
    # Time-based
    apply_over_hours: Optional[int] = None  # Gradual vs instant shock


@dataclass
class OperationalShock:
    """Defines operational/system failure scenario."""
    component: str  # "clob_api", "websocket", "database"
    failure_type: str  # "down", "slow", "partial"
    duration_hours: int
    
    # Impacts
    can_place_orders: bool = False
    can_cancel_orders: bool = False
    can_check_positions: bool = True  # Usually can still read


@dataclass
class ScenarioDefinition:
    """Complete definition of a stress test scenario."""
    name: str
    description: str
    scenario_type: ScenarioType
    
    # Market shocks
    market_shocks: list[MarketShock] = None
    
    # Operational shocks
    operational_shocks: list[OperationalShock] = None
    
    # Probability (for risk reporting)
    estimated_probability: Optional[float] = None  # Annual probability
    
    # Metadata
    based_on_historical_event: Optional[str] = None
    severity: str = "medium"  # "low" | "medium" | "high" | "extreme"


# Predefined scenarios
PREDEFINED_SCENARIOS = {
    "politics_crash": ScenarioDefinition(
        name="Politics Market Crash",
        description="All politics markets drop 50% simultaneously",
        scenario_type=ScenarioType.HYPOTHETICAL,
        market_shocks=[
            MarketShock(
                category="politics",
                price_change_pct=-0.50,
                apply_over_hours=1,
            )
        ],
        estimated_probability=0.01,  # 1% per year
        severity="high",
    ),
    
    "election_cancelled": ScenarioDefinition(
        name="Election Cancelled",
        description="Major election cancelled, all related markets → 0",
        scenario_type=ScenarioType.HYPOTHETICAL,
        market_shocks=[
            MarketShock(
                tag="election-2024",
                absolute_price=0.0,
                apply_over_hours=0,  # Instant
            )
        ],
        estimated_probability=0.001,  # 0.1% per year
        severity="extreme",
    ),
    
    "liquidity_crisis": ScenarioDefinition(
        name="Liquidity Crisis",
        description="Market-wide liquidity drops 90%",
        scenario_type=ScenarioType.FACTOR_SHOCK,
        market_shocks=[
            MarketShock(
                liquidity_multiplier=0.10,  # 90% drop
            )
        ],
        estimated_probability=0.05,  # 5% per year
        severity="high",
    ),
    
    "clob_api_down": ScenarioDefinition(
        name="CLOB API Outage",
        description="CLOB API down for 6 hours, cannot trade",
        scenario_type=ScenarioType.OPERATIONAL,
        operational_shocks=[
            OperationalShock(
                component="clob_api",
                failure_type="down",
                duration_hours=6,
                can_place_orders=False,
                can_cancel_orders=False,
            )
        ],
        estimated_probability=0.10,  # 10% per year (quarterly outage)
        severity="medium",
    ),
    
    "flash_crash": ScenarioDefinition(
        name="Flash Crash",
        description="Portfolio value drops 30% in 1 hour, recovers partially",
        scenario_type=ScenarioType.HYPOTHETICAL,
        market_shocks=[
            MarketShock(
                price_change_pct=-0.30,
                apply_over_hours=1,
            )
        ],
        estimated_probability=0.02,  # 2% per year
        severity="high",
    ),
}
```

---

### 2. Stress Test Engine (`StressTestEngine`)

**Purpose**: Execute stress tests and calculate portfolio impact

**Implementation**:
```python
from copy import deepcopy

@dataclass
class StressTestResult:
    """Results of a stress test scenario."""
    scenario_name: str
    scenario_description: str
    severity: str
    
    # Portfolio impact
    initial_portfolio_value: Decimal
    stressed_portfolio_value: Decimal
    absolute_loss: Decimal
    pct_loss: float
    
    # Position-level impacts
    position_impacts: list[PositionImpact]
    
    # Liquidity analysis
    can_exit_all_positions: bool
    total_exit_cost: Optional[Decimal]
    positions_stuck: list[str]  # Markets with no liquidity
    
    # Risk metrics
    var_95: Decimal  # Value at Risk (95%)
    cvar_95: Decimal  # Conditional VaR (expected shortfall)
    max_drawdown: float
    
    # Operational impact
    operational_impact: Optional[str]
    recovery_plan: Optional[str]


@dataclass
class PositionImpact:
    """Impact on a single position."""
    market_id: str
    market_name: str
    category: str
    
    initial_value: Decimal
    stressed_value: Decimal
    loss: Decimal
    pct_change: float
    
    can_exit: bool
    exit_cost: Optional[Decimal]


class StressTestEngine:
    """
    Executes stress test scenarios on the portfolio.
    """
    
    def __init__(
        self,
        position_manager: PositionManager,
        market_data_client: MarketDataClient,
    ):
        self.position_manager = position_manager
        self.market_data = market_data_client
    
    async def run_stress_test(
        self,
        scenario: ScenarioDefinition,
        current_positions: list[Position],
        current_markets: dict[str, Market],
    ) -> StressTestResult:
        """
        Run a stress test scenario.
        
        Process:
        1. Clone current portfolio state
        2. Apply market shocks
        3. Calculate new portfolio value
        4. Assess liquidity (can we exit?)
        5. Calculate risk metrics
        """
        logger.info(
            "stress_test_started",
            scenario=scenario.name,
            severity=scenario.severity,
        )
        
        # Step 1: Initial state
        initial_value = sum(p.current_value for p in current_positions)
        
        # Step 2: Apply shocks
        stressed_positions = await self._apply_market_shocks(
            positions=current_positions,
            markets=current_markets,
            shocks=scenario.market_shocks or [],
        )
        
        # Step 3: Calculate new values
        stressed_value = sum(p.current_value for p in stressed_positions)
        absolute_loss = initial_value - stressed_value
        pct_loss = float(absolute_loss / initial_value) if initial_value > 0 else 0.0
        
        # Step 4: Assess liquidity
        liquidity_analysis = await self._assess_exit_feasibility(
            positions=stressed_positions,
            markets=current_markets,
            scenario=scenario,
        )
        
        # Step 5: Calculate position-level impacts
        position_impacts = []
        for i, pos in enumerate(current_positions):
            stressed_pos = stressed_positions[i]
            
            impact = PositionImpact(
                market_id=pos.market_id,
                market_name=pos.market_name,
                category=pos.category,
                initial_value=pos.current_value,
                stressed_value=stressed_pos.current_value,
                loss=pos.current_value - stressed_pos.current_value,
                pct_change=float(
                    (stressed_pos.current_value - pos.current_value) / pos.current_value
                ),
                can_exit=liquidity_analysis["can_exit_by_position"][pos.market_id],
                exit_cost=liquidity_analysis["exit_costs"].get(pos.market_id),
            )
            position_impacts.append(impact)
        
        # Step 6: Calculate risk metrics
        var_95 = self._calculate_var(position_impacts, confidence=0.95)
        cvar_95 = self._calculate_cvar(position_impacts, confidence=0.95)
        max_drawdown = abs(pct_loss)  # Simplified
        
        # Step 7: Operational impact
        operational_impact = None
        recovery_plan = None
        if scenario.operational_shocks:
            operational_impact = self._describe_operational_impact(
                scenario.operational_shocks
            )
            recovery_plan = self._generate_recovery_plan(
                scenario.operational_shocks
            )
        
        result = StressTestResult(
            scenario_name=scenario.name,
            scenario_description=scenario.description,
            severity=scenario.severity,
            initial_portfolio_value=initial_value,
            stressed_portfolio_value=stressed_value,
            absolute_loss=absolute_loss,
            pct_loss=pct_loss,
            position_impacts=position_impacts,
            can_exit_all_positions=liquidity_analysis["can_exit_all"],
            total_exit_cost=liquidity_analysis["total_exit_cost"],
            positions_stuck=liquidity_analysis["positions_stuck"],
            var_95=var_95,
            cvar_95=cvar_95,
            max_drawdown=max_drawdown,
            operational_impact=operational_impact,
            recovery_plan=recovery_plan,
        )
        
        logger.warning(
            "stress_test_completed",
            scenario=scenario.name,
            loss_pct=pct_loss,
            absolute_loss=float(absolute_loss),
            can_exit_all=liquidity_analysis["can_exit_all"],
            var_95=float(var_95),
        )
        
        return result
    
    async def _apply_market_shocks(
        self,
        positions: list[Position],
        markets: dict[str, Market],
        shocks: list[MarketShock],
    ) -> list[Position]:
        """Apply market shocks to positions."""
        stressed_positions = []
        
        for pos in positions:
            market = markets[pos.market_id]
            stressed_pos = deepcopy(pos)
            
            # Find applicable shocks
            for shock in shocks:
                if self._shock_applies_to_market(shock, market):
                    # Apply shock
                    if shock.absolute_price is not None:
                        stressed_pos.current_price = shock.absolute_price
                    elif shock.price_change_pct is not None:
                        stressed_pos.current_price *= (1 + shock.price_change_pct)
                    
                    # Update value
                    stressed_pos.current_value = (
                        Decimal(str(stressed_pos.current_price)) * stressed_pos.size
                    )
                    
                    # Apply liquidity shock if any
                    if shock.liquidity_multiplier is not None:
                        market.liquidity *= Decimal(str(shock.liquidity_multiplier))
            
            stressed_positions.append(stressed_pos)
        
        return stressed_positions
    
    def _shock_applies_to_market(
        self,
        shock: MarketShock,
        market: Market,
    ) -> bool:
        """Check if a shock applies to a market."""
        # Specific market
        if shock.market_id and shock.market_id == market.id:
            return True
        
        # Category
        if shock.category and shock.category.lower() == market.category.lower():
            return True
        
        # Tag
        if shock.tag and shock.tag.lower() in [t.lower() for t in market.tags]:
            return True
        
        # Global shock (no filters)
        if not shock.market_id and not shock.category and not shock.tag:
            return True
        
        return False
    
    async def _assess_exit_feasibility(
        self,
        positions: list[Position],
        markets: dict[str, Market],
        scenario: ScenarioDefinition,
    ) -> dict:
        """
        Assess whether we can exit all positions under stress.
        """
        # Check for operational shocks that prevent trading
        can_trade = True
        if scenario.operational_shocks:
            for op_shock in scenario.operational_shocks:
                if op_shock.component == "clob_api" and not op_shock.can_place_orders:
                    can_trade = False
        
        if not can_trade:
            return {
                "can_exit_all": False,
                "can_exit_by_position": {p.market_id: False for p in positions},
                "exit_costs": {},
                "total_exit_cost": None,
                "positions_stuck": [p.market_id for p in positions],
            }
        
        # Check liquidity for each position
        can_exit_by_position = {}
        exit_costs = {}
        positions_stuck = []
        total_exit_cost = Decimal(0)
        
        for pos in positions:
            market = markets[pos.market_id]
            
            # Can we exit this position given liquidity?
            # Rule: Position size should be < 50% of market liquidity
            can_exit = (pos.current_value < market.liquidity * Decimal("0.50"))
            can_exit_by_position[pos.market_id] = can_exit
            
            if not can_exit:
                positions_stuck.append(pos.market_id)
            else:
                # Estimate exit cost (spread + slippage)
                exit_cost = pos.current_value * Decimal("0.02")  # 2% cost
                exit_costs[pos.market_id] = exit_cost
                total_exit_cost += exit_cost
        
        return {
            "can_exit_all": len(positions_stuck) == 0,
            "can_exit_by_position": can_exit_by_position,
            "exit_costs": exit_costs,
            "total_exit_cost": total_exit_cost,
            "positions_stuck": positions_stuck,
        }
    
    def _calculate_var(
        self,
        position_impacts: list[PositionImpact],
        confidence: float = 0.95,
    ) -> Decimal:
        """
        Calculate Value at Risk (VaR).
        
        Simplified: 95th percentile of losses.
        """
        losses = sorted([p.loss for p in position_impacts], reverse=True)
        
        if not losses:
            return Decimal(0)
        
        # 95th percentile
        idx = int(len(losses) * (1 - confidence))
        var = losses[idx] if idx < len(losses) else losses[-1]
        
        return var
    
    def _calculate_cvar(
        self,
        position_impacts: list[PositionImpact],
        confidence: float = 0.95,
    ) -> Decimal:
        """
        Calculate Conditional VaR (CVaR) / Expected Shortfall.
        
        Average loss beyond VaR threshold.
        """
        losses = sorted([p.loss for p in position_impacts], reverse=True)
        
        if not losses:
            return Decimal(0)
        
        # Take top 5% worst losses
        n_worst = max(1, int(len(losses) * (1 - confidence)))
        worst_losses = losses[:n_worst]
        
        cvar = sum(worst_losses) / len(worst_losses)
        
        return cvar
    
    def _describe_operational_impact(
        self,
        operational_shocks: list[OperationalShock],
    ) -> str:
        """Describe operational impact in plain English."""
        impacts = []
        for shock in operational_shocks:
            impacts.append(
                f"{shock.component} is {shock.failure_type} for {shock.duration_hours}h. "
                f"Cannot place orders: {not shock.can_place_orders}. "
                f"Cannot cancel: {not shock.can_cancel_orders}."
            )
        return " ".join(impacts)
    
    def _generate_recovery_plan(
        self,
        operational_shocks: list[OperationalShock],
    ) -> str:
        """Generate recovery plan for operational failures."""
        plans = []
        for shock in operational_shocks:
            if shock.component == "clob_api":
                plans.append(
                    "1. Monitor Polymarket status page. "
                    "2. Use backup WebSocket for position monitoring. "
                    "3. Queue orders for retry when API recovers. "
                    "4. Alert team if downtime exceeds 2 hours."
                )
            elif shock.component == "database":
                plans.append(
                    "1. Fail over to read replica. "
                    "2. Use in-memory cache for critical data. "
                    "3. Restore from backup if needed."
                )
        return " ".join(plans)
```

---

### 3. Stress Test Runner Service (`StressTestRunnerService`)

**Purpose**: Run all stress tests on a schedule (weekly/monthly)

**Implementation**:
```python
class StressTestRunnerService:
    """
    Background service that runs stress tests periodically.
    """
    
    def __init__(
        self,
        stress_test_engine: StressTestEngine,
        position_manager: PositionManager,
        market_data_client: MarketDataClient,
        scenarios: list[ScenarioDefinition],
    ):
        self.engine = stress_test_engine
        self.position_manager = position_manager
        self.market_data = market_data_client
        self.scenarios = scenarios
    
    async def run_all_stress_tests(self) -> list[StressTestResult]:
        """
        Run all predefined stress tests.
        """
        logger.info(
            "stress_test_suite_started",
            num_scenarios=len(self.scenarios),
        )
        
        # Get current state
        current_positions = await self.position_manager.get_active_positions()
        
        if not current_positions:
            logger.info("no_positions_skipping_stress_tests")
            return []
        
        market_ids = [p.market_id for p in current_positions]
        current_markets = await self.market_data.get_markets(market_ids)
        current_markets_dict = {m.id: m for m in current_markets}
        
        # Run each scenario
        results = []
        for scenario in self.scenarios:
            try:
                result = await self.engine.run_stress_test(
                    scenario=scenario,
                    current_positions=current_positions,
                    current_markets=current_markets_dict,
                )
                results.append(result)
            except Exception as e:
                logger.error(
                    "stress_test_failed",
                    scenario=scenario.name,
                    error=str(e),
                )
        
        # Generate summary report
        self._generate_summary_report(results)
        
        # Alert if any extreme scenarios fail
        self._check_for_critical_failures(results)
        
        return results
    
    def _generate_summary_report(self, results: list[StressTestResult]):
        """Generate summary report of stress test results."""
        logger.info("=" * 80)
        logger.info("STRESS TEST SUMMARY")
        logger.info("=" * 80)
        
        for result in results:
            logger.info(
                f"Scenario: {result.scenario_name} ({result.severity})",
            )
            logger.info(
                f"  Portfolio Loss: {result.pct_loss:.1%} (${result.absolute_loss:,.2f})"
            )
            logger.info(
                f"  Can Exit All: {result.can_exit_all}"
            )
            logger.info(
                f"  VaR (95%): ${result.var_95:,.2f}"
            )
            logger.info(
                f"  CVaR (95%): ${result.cvar_95:,.2f}"
            )
            logger.info("")
        
        # Worst case
        worst_case = max(results, key=lambda r: abs(r.pct_loss))
        logger.warning(
            "worst_case_scenario",
            scenario=worst_case.scenario_name,
            loss_pct=worst_case.pct_loss,
            absolute_loss=float(worst_case.absolute_loss),
        )
    
    def _check_for_critical_failures(self, results: list[StressTestResult]):
        """Alert if stress tests reveal critical vulnerabilities."""
        for result in results:
            # Alert if loss > 50% in any scenario
            if abs(result.pct_loss) > 0.50:
                logger.critical(
                    "stress_test_critical_loss",
                    scenario=result.scenario_name,
                    loss_pct=result.pct_loss,
                    message="Portfolio could lose >50% in this scenario!",
                )
            
            # Alert if cannot exit positions
            if not result.can_exit_all:
                logger.critical(
                    "stress_test_liquidity_crisis",
                    scenario=result.scenario_name,
                    positions_stuck=result.positions_stuck,
                    message="Cannot exit all positions in this scenario!",
                )
```

---

### 4. Historical Stress Test Replayer (`HistoricalStressTestReplayer`)

**Purpose**: Replay historical market events (if we have data)

**Implementation**:
```python
class HistoricalStressTestReplayer:
    """
    Replays historical market events to test portfolio resilience.
    
    Note: Only useful if we have 2+ years of Polymarket data.
    """
    
    def __init__(
        self,
        price_history_store: PriceHistoryStore,
        stress_test_engine: StressTestEngine,
    ):
        self.price_history = price_history_store
        self.engine = stress_test_engine
    
    async def create_scenario_from_historical_event(
        self,
        event_name: str,
        event_date: datetime,
        lookback_hours: int = 24,
    ) -> ScenarioDefinition:
        """
        Create a stress test scenario from a historical event.
        
        Example: "2024 Election Night Flash Crash"
        """
        # Get price changes during event
        market_shocks = []
        
        # Find all markets active during event
        active_markets = await self._get_markets_active_at(event_date)
        
        for market in active_markets:
            # Get price before and after event
            price_before = await self.price_history.get_price_at(
                market.id,
                event_date - timedelta(hours=lookback_hours),
            )
            price_after = await self.price_history.get_price_at(
                market.id,
                event_date,
            )
            
            if price_before and price_after:
                pct_change = (price_after - price_before) / price_before
                
                # Create shock if significant move (>10%)
                if abs(pct_change) > 0.10:
                    market_shocks.append(MarketShock(
                        market_id=market.id,
                        price_change_pct=pct_change,
                        apply_over_hours=lookback_hours,
                    ))
        
        return ScenarioDefinition(
            name=f"Historical: {event_name}",
            description=f"Replay of {event_name} on {event_date.date()}",
            scenario_type=ScenarioType.HISTORICAL,
            market_shocks=market_shocks,
            based_on_historical_event=event_name,
            severity="high",
        )
```

---

## Integration Points

### Weekly Stress Testing
```python
# In trading_loop or scheduled task
class TradingOrchestrator:
    async def run_weekly_stress_tests(self):
        """Run stress tests every Sunday."""
        stress_test_runner = StressTestRunnerService(
            stress_test_engine=self.stress_test_engine,
            position_manager=self.position_manager,
            market_data_client=self.market_data_client,
            scenarios=list(PREDEFINED_SCENARIOS.values()),
        )
        
        results = await stress_test_runner.run_all_stress_tests()
        
        # Store results
        await self.store_stress_test_results(results)
        
        # Send alert if critical issues found
        worst_loss = max(r.pct_loss for r in results)
        if worst_loss < -0.50:  # >50% loss
            await self.send_alert(
                f"⚠️ Stress test shows potential {worst_loss:.1%} loss"
            )
```

### Pre-Trade Risk Check
```python
# Before executing large trades
async def check_stress_test_before_trade(
    new_position: Position,
    current_portfolio: Portfolio,
):
    """
    Run quick stress test before adding a large position.
    """
    # Simulate adding position
    test_portfolio = current_portfolio.copy()
    test_portfolio.add_position(new_position)
    
    # Run stress tests
    results = await stress_test_engine.run_stress_test(
        scenario=PREDEFINED_SCENARIOS["politics_crash"],
        current_positions=test_portfolio.positions,
        current_markets=...,
    )
    
    # Block trade if stress test fails
    if results.pct_loss < -0.60:  # >60% loss
        logger.warning(
            "trade_blocked_stress_test",
            market_id=new_position.market_id,
            stress_loss=results.pct_loss,
        )
        return False  # Block trade
    
    return True  # Allow trade
```

---

## Success Metrics

### Tier 1: Core Functionality (Week 1)
✅ 5-10 predefined scenarios defined  
✅ Stress tests run successfully on current portfolio  
✅ VaR and CVaR calculated correctly  
✅ Liquidity analysis works (identifies stuck positions)

### Tier 2: Risk Awareness (Week 2)
✅ Worst-case scenario loss identified  
✅ Know max portfolio loss under stress (<60%)  
✅ Know which positions cannot be exited in crisis  
✅ Operational failure scenarios documented

### Tier 3: Continuous Monitoring (Week 3+)
✅ Weekly stress tests run automatically  
✅ Alert if worst-case loss exceeds threshold  
✅ Results tracked over time  
✅ Contingency plans documented for each scenario

---

## Testing Strategy

### Unit Tests
```python
def test_market_shock_application():
    """Test market shocks are applied correctly."""
    position = Position(market_id="m1", current_price=0.60, size=100)
    shock = MarketShock(market_id="m1", price_change_pct=-0.50)
    
    stressed_pos = apply_shock(position, shock)
    
    assert stressed_pos.current_price == 0.30  # 50% drop

def test_var_calculation():
    """Test VaR is calculated correctly."""
    losses = [Decimal(10), Decimal(20), Decimal(100), Decimal(5)]
    var_95 = calculate_var(losses, confidence=0.95)
    
    # 95th percentile should be close to largest loss
    assert var_95 >= Decimal(20)
```

---

## Configuration

```yaml
# config/stress_testing.yaml
stress_testing:
  # Schedule
  run_weekly: true
  run_day: "sunday"
  run_hour: 8  # 8 AM
  
  # Scenarios to run
  scenarios:
    - politics_crash
    - election_cancelled
    - liquidity_crisis
    - clob_api_down
    - flash_crash
  
  # Thresholds
  max_acceptable_loss_pct: 0.60  # 60%
  max_acceptable_stuck_positions: 2
  
  # Alerting
  alert_on_critical: true
  alert_if_loss_exceeds: 0.50  # 50%
  alert_if_cannot_exit: true
```

---

## Files to Create

```
src/polytrader/risk/stress_testing/
├── __init__.py
├── scenario_definition.py          # ScenarioDefinition, MarketShock
├── stress_test_engine.py           # StressTestEngine
├── runner_service.py               # StressTestRunnerService
└── historical_replayer.py          # HistoricalStressTestReplayer

src/polytrader/risk/stress_testing/scenarios/
├── __init__.py
├── predefined.py                   # PREDEFINED_SCENARIOS
└── custom.py                       # User-defined scenarios

tests/unit/risk/stress_testing/
├── test_scenario_definition.py
├── test_stress_test_engine.py
└── test_var_calculation.py

config/
└── stress_testing.yaml
```

---

## Phased Rollout

### Week 1: Build Core (3 days)
- Day 1: Scenario definition framework
- Day 2: Stress test engine (VaR, CVaR, liquidity analysis)
- Day 3: Runner service + unit tests

### Week 1: Deploy & Monitor (2 days)
- Day 4: Run initial stress tests on live portfolio
- Day 5: Document results, set up weekly schedule

---

## Risk Management

### What Could Go Wrong
1. **Overly pessimistic scenarios**: Scare ourselves unnecessarily
   - **Mitigation**: Use realistic probabilities, focus on plausible scenarios
2. **False sense of security**: Stress tests pass, then new black swan
   - **Mitigation**: Regularly update scenarios, add new ones
3. **Ignored results**: Run tests but don't act on them
   - **Mitigation**: Set hard thresholds, block trades if stress test fails

---

## Summary

**What You're Building:**
A stress testing framework that:
1. Defines market and operational stress scenarios
2. Simulates portfolio performance under stress
3. Calculates tail risk metrics (VaR, CVaR)
4. Identifies liquidity risks (stuck positions)
5. Runs automatically on a schedule

**Why This Matters:**
- Know your worst-case loss before it happens
- Identify positions that cannot be exited in crisis
- Have contingency plans for operational failures
- Sleep better at night

**When to Build:**
- After Agents 11-13 are in production
- Before scaling beyond $100k bankroll
- When you want to understand tail risks

**Next Steps:**
1. Define 5-10 stress scenarios relevant to your portfolio
2. Build stress test engine
3. Run on current portfolio
4. Document worst-case scenarios
5. Set up weekly monitoring

---

**Questions Before You Start:**
1. What are the 3 scariest scenarios for your portfolio? (define these first)
2. Do you have historical price data for replay scenarios?
3. What's the maximum acceptable portfolio loss? (set threshold)
4. Who gets alerted when stress tests show critical issues?
