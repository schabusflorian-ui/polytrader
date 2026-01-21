# Agent 01 (Value Hunter) - Roadblocks & Learnings Document

## ⚠️ UPDATE (2026-01-19): Data Now Available!

This document reflects the state BEFORE the large historical backfill.

**Current Status**:
- ✅ **190,154 OHLCV bars** now available
- ✅ **11,043 markets** with 47+ hours of data
- ✅ Sufficient for strategy development and backtesting

See `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for access instructions.

---

**Agent**: Value Hunter (Agent #1)  
**Date**: Initial Implementation  
**Purpose**: Document roadblocks, learnings, and best practices to help other agents run smoothly

---

## ✅ Infrastructure Status

### What's Ready and Working

1. **Agent Competition System** ✅
   - Location: `src/polytrader/agents/competition.py`
   - Features: Ranking, capital allocation, leaderboard generation
   - Status: Fully implemented and ready

2. **Agent Backtest Runner** ✅
   - Location: `src/polytrader/agents/backtest_runner.py`
   - Features: Runs backtests for all agents, generates comparisons
   - Status: Fully implemented and ready

3. **Agent Strategy Registry** ✅
   - Location: `src/polytrader/agents/registry.py`
   - Features: Agent-to-strategy mapping, metadata management
   - Status: Fully implemented and ready

4. **Base Strategy Framework** ✅
   - Location: `src/polytrader/signals/polymarket/strategies/base_strategy.py`
   - Features: BaseStrategy interface, StrategyResult, StrategyContext
   - Status: Fully implemented and ready

5. **Backtest Engine** ✅
   - Location: `src/polytrader/backtest/engine.py`
   - Features: Historical backtesting with realistic simulation
   - Status: Fully implemented and ready

6. **Data Provider** ✅
   - Location: `src/polytrader/backtest/data_provider.py`
   - Features: Historical OHLCV data loading with time boundaries
   - Status: Fully implemented and ready

7. **Strategy Registry** ✅
   - Location: `src/polytrader/signals/polymarket/strategies/strategy_registry.py`
   - Features: Strategy registration, discovery, instantiation
   - Status: Fully implemented and ready

---

## ⚠️ Critical Roadblocks & Solutions

### Roadblock 1: No Strategies Implemented Yet

**Issue**: The infrastructure is ready, but **no agent strategies have been implemented yet**. All agents currently have empty `strategy_names` lists.

**Impact**: 
- Agents cannot be backtested until strategies are implemented
- Agent registration will succeed but backtests will fail
- Competition cannot run without strategies

**Solution**:
1. **Implement your strategies first** - Create strategy classes that extend `BaseStrategy`
2. **Register strategies** - Register them in `StrategyRegistry` 
3. **Update agent registration** - Add strategy names to agent's `strategy_names` list
4. **Test individually** - Test each strategy before registering with agent

**Example Pattern**:
```python
# 1. Create strategy class
class ValueBasedMarketSelection(BaseStrategy):
    @property
    def name(self) -> str:
        return "value_based_market_selection"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(self, market, market_data, context) -> StrategyResult:
        # Your strategy logic here
        pass

# 2. Register strategy
registry = StrategyRegistry()
registry.register(ValueBasedMarketSelection, default_config={...})

# 3. Register agent with strategy
agent_registry = AgentStrategyRegistry()
agent_registry.register_agent(
    agent_name="value_hunter",
    strategy_names=["value_based_market_selection"],  # Add here!
    description="...",
    specialization="value-based",
)
```

**Reference**: See `src/polytrader/signals/polymarket/strategies/examples/mean_reversion_strategy.py` for a complete example.

---

### Roadblock 2: Historical Data Availability

**Issue**: Backtesting requires historical OHLCV data. You need to verify what data exists and backfill if needed.

**Impact**:
- Backtests will fail if no data exists
- Insufficient data leads to poor backtest results
- Need to know time periods available

**Solution**:
1. **Check existing data**:
   ```bash
   python scripts/check_historical_data.py
   ```

2. **Backfill if needed**:
   ```bash
   python scripts/backfill_historical.py --all --days 180
   ```

3. **Verify data quality**:
   - Check for gaps in time series
   - Verify market resolutions are recorded
   - Ensure sufficient volume for backtesting

**Recommendation**: 
- Minimum 3-6 months of historical data
- Multiple market types (politics, crypto, sports, etc.)
- Sufficient market volume

---

### Roadblock 3: Strategy Registration Order Matters

**Issue**: When registering an agent, the `AgentStrategyRegistry` validates that all strategies exist in `StrategyRegistry`. If strategies aren't registered first, agent registration will fail.

**Impact**:
- Agent registration fails with `ValueError: Strategy not found: <strategy_name>`
- Must register strategies before agents

**Solution**:
1. **Register strategies first**:
   ```python
   strategy_registry = StrategyRegistry()
   strategy_registry.register(MyStrategy, default_config={...})
   ```

2. **Then register agent**:
   ```python
   agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
   agent_registry.register_agent(
       agent_name="my_agent",
       strategy_names=["my_strategy"],  # Must exist in StrategyRegistry!
       ...
   )
   ```

**Best Practice**: Create a registration script that registers all strategies first, then all agents.

---

### Roadblock 4: MarketData Structure and OHLCV Access

**Issue**: Strategies receive `MarketData` which may or may not contain OHLCV data. Need to handle missing data gracefully.

**Impact**:
- Strategies crash if they assume OHLCV data exists
- Need defensive programming

**Solution**:
```python
def analyze(self, market, market_data: MarketData, context) -> StrategyResult:
    # Always check for data availability
    if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            market_conditions={"error": "no_ohlcv_data"},
            metadata={},
            timestamp=datetime.utcnow(),
        )
    
    # Check for required columns
    if "close" not in market_data.ohlcv.columns:
        return StrategyResult(...)  # Return empty result
    
    # Use the data
    prices = market_data.ohlcv["close"].dropna()
    # ... rest of strategy logic
```

**Reference**: See `mean_reversion_strategy.py` lines 94-118 for defensive data handling.

---

### Roadblock 5: StrategyResult Requirements

**Issue**: Strategies must return a `StrategyResult` with specific fields. Missing or incorrect fields cause errors.

**Impact**:
- Backtest engine fails if StrategyResult is malformed
- Signals not generated correctly

**Solution**:
```python
from datetime import datetime
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

# Always return a complete StrategyResult
return StrategyResult(
    strategy_name=self.name,  # Required
    signals=[...],  # List of Signal objects (can be empty)
    confidence=0.7,  # Float 0.0-1.0
    market_conditions={},  # Dict with market condition info
    metadata={},  # Dict with strategy-specific metadata
    timestamp=datetime.utcnow(),  # Required
)
```

**Key Points**:
- `signals` can be empty list if no opportunity found
- `confidence` should be 0.0 if no signal, > 0.0 if signal exists
- `timestamp` must be current time

---

### Roadblock 6: Signal Creation and Direction

**Issue**: Signals must be created correctly with proper direction and strength.

**Impact**:
- Wrong signal direction = wrong trades
- Incorrect strength = wrong position sizing

**Solution**:
```python
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

# Create signal for Polymarket (requires BOTH market_id AND outcome_id)
signal = Signal(
    market_id=market.id,
    outcome_id=outcome.id,  # Use actual outcome ID, not market ID!
    direction=SignalDirection.LONG,  # or SHORT or NEUTRAL
    strength=0.75,  # 0.0 to 1.0 (required, validated)
    source=self.name,  # Optional but recommended
    metadata={...},  # Optional strategy-specific metadata (dict[str, str])
    timestamp=datetime.utcnow(),  # Optional, defaults to now
)
```

**Critical Requirements**:
- For Polymarket: **BOTH** `market_id` AND `outcome_id` must be provided
- `direction` is required (LONG, SHORT, or NEUTRAL)
- `strength` is required and must be in range [0.0, 1.0]
- Signal validates that either `symbol` OR (`market_id` + `outcome_id`) is provided
- Cannot provide both `symbol` and `market_id`/`outcome_id`

**Common Mistakes**:
1. Using `market.id` for `outcome_id` - Use the actual outcome ID from the market
2. Forgetting to provide both `market_id` and `outcome_id` - Signal validation will fail
3. Strength outside [0.0, 1.0] - Pydantic validation will fail

---

### Roadblock 7: Strategy Context and Risk Limits

**Issue**: Strategies receive `StrategyContext` with account state, positions, and risk limits. Need to respect these.

**Impact**:
- Strategies may try to exceed risk limits
- May not consider existing positions
- May not respect available capital

**Solution**:
```python
def analyze(self, market, market_data, context: StrategyContext) -> StrategyResult:
    # Check existing positions
    if context.has_position(market.id):
        position = context.get_position(market.id)
        # Adjust strategy based on existing position
    
    # Check available capital
    if context.available_capital < Decimal("100"):
        # Not enough capital for new position
        return StrategyResult(..., confidence=0.0, ...)
    
    # Respect risk limits
    max_position = context.risk_limits.max_position_size
    # ... use max_position in position sizing
```

---

### Roadblock 8: Testing Strategy Before Agent Registration

**Issue**: It's hard to debug strategies once they're registered with agents. Need to test strategies individually first.

**Impact**:
- Difficult to isolate strategy bugs
- Agent backtests fail without clear error messages
- Time wasted debugging at agent level

**Solution**:
1. **Test strategy directly**:
   ```bash
   python scripts/backtest_cli.py backtest run \
     --strategy value_based_market_selection \
     --start 2024-01-01 \
     --end 2024-12-31 \
     --capital 10000
   ```

2. **Test with single agent**:
   ```bash
   python scripts/agent_competition.py run \
     --start 2024-01-01 \
     --end 2024-12-31 \
     --capital 10000 \
     --agents value_hunter
   ```

3. **Then test with multiple agents**

---

### Roadblock 9: Database Connection and Setup

**Issue**: Backtesting requires database connection. Database must be set up and running.

**Impact**:
- Backtests fail if database not accessible
- Data provider can't load historical data

**Solution**:
1. **Verify database is running**:
   ```bash
   # Check PostgreSQL is running
   # Or check SQLite database exists
   ```

2. **Verify database connection**:
   ```python
   from polytrader.data.storage import get_database
   db = get_database()
   # Should not raise exception
   ```

3. **Check data exists**:
   ```bash
   python scripts/check_historical_data.py
   ```

---

### Roadblock 10: Strategy Parameters and Configuration

**Issue**: Strategies may need configurable parameters. Need to handle default config and parameter passing.

**Impact**:
- Strategies may not be flexible
- Hard to optimize parameters

**Solution**:
```python
class MyStrategy(BaseStrategy):
    def __init__(
        self,
        param1: float = 0.5,
        param2: int = 20,
        param3: bool = True,
    ):
        self.param1 = param1
        self.param2 = param2
        self.param3 = param3
    
    # ... rest of strategy

# Register with default config
registry.register(
    MyStrategy,
    default_config={
        "param1": 0.5,
        "param2": 20,
        "param3": True,
    }
)

# Create instance with custom config
strategy = registry.create_instance("my_strategy", {"param1": 0.7})
```

---

## 📊 Data Requirements & Historical Data Analysis

### Critical Roadblock: Data Analysis Before Strategy Implementation

**Issue**: Strategies cannot be implemented effectively without understanding what data is available and what data is needed. Value-based strategies specifically require historical resolution data to calibrate probability estimates.

**Impact**:
- Strategies may be designed for data that doesn't exist
- Cannot estimate "true probability" without historical resolution patterns
- Backtests will fail or produce meaningless results
- Strategy parameters cannot be optimized without data

**Solution**: **ALWAYS analyze data requirements and available data BEFORE implementing strategies.**

---

### Step 1: Understand Your Strategy's Data Needs

For **Value Hunter Agent** specifically, you need:

#### Required Data for Value-Based Strategies:

1. **OHLCV Price Data**
   - Purpose: Current market prices, price history
   - Minimum: 3-6 months of hourly or daily bars
   - Use: Compare current price to estimated true probability
   - Check: `scripts/check_historical_data.py`

2. **Historical Market Resolutions**
   - Purpose: **CRITICAL** - Calibrate probability estimates
   - What: Which outcomes actually won in past markets
   - Use: Calculate historical win rates, calibrate probability models
   - Check: Database `markets` table with `resolved_outcome_id`

3. **Market Metadata**
   - Purpose: Filter markets by category, liquidity, volume
   - What: Category, volume, liquidity metrics, market status
   - Use: Quality market selection, liquidity filtering
   - Check: `MarketRepository` for market attributes

4. **Outcome Data**
   - Purpose: All outcomes for a market (for margin calculation)
   - What: Outcome IDs, CLOB token IDs, outcome names
   - Use: Cross-outcome analysis, margin calculation
   - Check: `OutcomeRepository` for market outcomes

#### Optional but Helpful Data:

5. **Orderbook Data**
   - Purpose: Spread analysis, liquidity depth
   - Use: Sharp betting, execution optimization
   - Check: `OrderbookSnapshotRepository`

6. **External Data** (if available)
   - News sentiment
   - Expert forecasts
   - Fundamental data sources
   - **Note**: May not be available - design strategy to work without it

---

### Step 2: Check What Data Exists

#### A. Check Overall Data Availability

```bash
# Run the data checker script
python scripts/check_historical_data.py
```

This will show:
- Total markets in database
- OHLCV data by timeframe (1m, 5m, 1h, 1d)
- Date ranges available
- Markets with/without data

#### B. Check Specific Market Data

```python
from polytrader.data.storage import get_database, MarketRepository, OHLCVBarRepository
from polytrader.core.types import Timeframe
from datetime import datetime, timedelta

database = get_database()
with database.session() as session:
    market_repo = MarketRepository(session)
    ohlcv_repo = OHLCVBarRepository(session)
    
    # Get markets
    markets = market_repo.get_all(limit=100)
    
    # Check each market
    for market in markets:
        # Check OHLCV data
        bars = ohlcv_repo.get_by_market(
            market_id=market.id,
            timeframe=Timeframe.HOUR_1,
            since=datetime.utcnow() - timedelta(days=180),
            limit=10000
        )
        
        # Check if market is resolved
        is_resolved = market.resolved_outcome_id is not None
        
        print(f"Market: {market.id}")
        print(f"  OHLCV bars: {len(bars)}")
        print(f"  Resolved: {is_resolved}")
        print(f"  Category: {market.category}")
```

#### C. Check Historical Resolutions (CRITICAL for Value Strategies)

```python
from polytrader.data.storage import get_database, MarketRepository

database = get_database()
with database.session() as session:
    market_repo = MarketRepository(session)
    
    # Get resolved markets
    all_markets = market_repo.get_all()
    resolved_markets = [m for m in all_markets if m.resolved_outcome_id is not None]
    
    print(f"Total markets: {len(all_markets)}")
    print(f"Resolved markets: {len(resolved_markets)}")
    print(f"Resolution rate: {len(resolved_markets) / len(all_markets) * 100:.1f}%")
    
    # Analyze by category
    categories = {}
    for market in resolved_markets:
        cat = market.category or "unknown"
        categories[cat] = categories.get(cat, 0) + 1
    
    print("\nResolved markets by category:")
    for cat, count in sorted(categories.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {count}")
```

---

### Step 3: Analyze Historical Data Patterns

#### A. Analyze Resolution Patterns

For value-based strategies, you need to understand:
- What percentage of markets resolve to each outcome
- How market prices correlate with actual outcomes
- Historical win rates by market category
- Price accuracy over time

```python
# Analyze historical price vs outcome
from polytrader.data.storage import get_database, MarketRepository, OHLCVBarRepository
from datetime import datetime, timedelta

database = get_database()
with database.session() as session:
    market_repo = MarketRepository(session)
    ohlcv_repo = OHLCVBarRepository(session)
    
    resolved_markets = [m for m in market_repo.get_all() if m.resolved_outcome_id]
    
    price_accuracy = []
    
    for market in resolved_markets[:100]:  # Sample
        # Get final price before resolution
        bars = ohlcv_repo.get_by_market(
            market_id=market.id,
            timeframe=Timeframe.HOUR_1,
            limit=100
        )
        
        if not bars:
            continue
        
        # Get final price (before resolution)
        final_bar = sorted(bars, key=lambda b: b.timestamp)[-1]
        final_price = float(final_bar.close)
        
        # Check if price was accurate
        # (This is simplified - you'd need to check which outcome won)
        price_accuracy.append({
            "market_id": market.id,
            "final_price": final_price,
            "category": market.category,
        })
    
    # Analyze patterns
    avg_price = sum(p["final_price"] for p in price_accuracy) / len(price_accuracy)
    print(f"Average final price: {avg_price:.2f}")
```

#### B. Identify Data Gaps

Check for:
- Missing OHLCV data for key time periods
- Markets without resolution data
- Categories with insufficient data
- Timeframes with gaps

```python
# Identify data gaps
gaps = []

# Check for time gaps in OHLCV data
for market in markets:
    bars = ohlcv_repo.get_by_market(market.id, timeframe=Timeframe.HOUR_1)
    if len(bars) < 10:
        gaps.append(f"Market {market.id}: Only {len(bars)} bars")
    
    # Check for large time gaps
    if len(bars) > 1:
        timestamps = sorted([b.timestamp for b in bars])
        for i in range(1, len(timestamps)):
            gap = (timestamps[i] - timestamps[i-1]).total_seconds() / 3600
            if gap > 24:  # More than 24 hours
                gaps.append(f"Market {market.id}: {gap:.1f} hour gap")

print(f"Found {len(gaps)} data gaps")
```

---

### Step 4: Determine Minimum Data Requirements

For **Value Hunter Agent**, minimum requirements:

1. **Historical Resolutions**: 
   - Minimum: 100+ resolved markets
   - Ideal: 500+ resolved markets
   - Purpose: Calibrate probability estimates

2. **OHLCV Data**:
   - Minimum: 90 days of hourly data
   - Ideal: 180+ days of hourly data
   - Purpose: Price analysis, trend detection

3. **Market Coverage**:
   - Minimum: 50+ markets with data
   - Ideal: 200+ markets with data
   - Purpose: Sufficient opportunities

4. **Category Distribution**:
   - Multiple categories (politics, crypto, sports, etc.)
   - Purpose: Diversification, category-specific patterns

---

### Step 5: Backfill Missing Data

If data is insufficient:

```bash
# Backfill historical data
python scripts/backfill_historical.py --all --days 180

# Or for specific markets
python scripts/backfill_historical.py --market-id <id> --days 180
```

**Note**: Backfilling can take time. Check data availability first.

---

### Step 6: Document Data Requirements

Before implementing strategies, document:

1. **What data you need**:
   - List all required data sources
   - Minimum data requirements
   - Ideal data requirements

2. **What data exists**:
   - Summary of available data
   - Data quality assessment
   - Gaps identified

3. **What data is missing**:
   - Missing data sources
   - Data gaps
   - Backfill requirements

4. **Data-driven design decisions**:
   - Strategy parameters based on available data
   - Market filters based on data quality
   - Fallback strategies if data is limited

---

### Example: Value Hunter Data Requirements Document

```markdown
## Value Hunter Agent - Data Requirements

### Required Data
1. **OHLCV Data**: ✅ Available (180 days, hourly)
2. **Historical Resolutions**: ⚠️ Limited (150 resolved markets)
3. **Market Metadata**: ✅ Available (category, volume, liquidity)
4. **Outcome Data**: ✅ Available (all outcomes per market)

### Data Quality Assessment
- **Resolution Rate**: 15% of markets resolved (150/1000)
- **OHLCV Coverage**: 80% of markets have >90 days of data
- **Category Distribution**: Politics (40%), Crypto (30%), Sports (20%), Other (10%)

### Strategy Design Implications
- Can use historical resolutions for probability calibration
- Sufficient OHLCV data for price analysis
- May need to focus on categories with more resolved markets
- Consider fallback if resolution data is insufficient

### Backfill Needs
- None required for initial implementation
- May backfill more resolved markets later for better calibration
```

---

### Key Takeaways

1. **ALWAYS check data availability first** - Don't assume data exists
2. **Historical resolutions are critical** - Value strategies need this for probability calibration
3. **Document data requirements** - Helps design strategy around available data
4. **Test with available data** - Don't design for data you don't have
5. **Plan for data gaps** - Design fallback strategies

---

## 📋 Implementation Checklist for Other Agents

Use this checklist when implementing your agent:

### Phase 0: Data Requirements Analysis (CRITICAL - DO THIS FIRST)
- [ ] Identify data requirements for your strategies
- [ ] Check what historical data exists (`python scripts/check_historical_data.py`)
- [ ] Analyze historical resolutions (for value-based strategies)
- [ ] Check OHLCV data availability by timeframe
- [ ] Identify data gaps and backfill needs
- [ ] Document data requirements and availability
- [ ] Design strategy around available data (not ideal data)

### Phase 1: Strategy Development
- [ ] Read your agent prompt (`AGENT_XX_*.md`)
- [ ] Understand your substrategies
- [ ] Review example strategies (`examples/mean_reversion_strategy.py`)
- [ ] Design strategy architecture based on available data
- [ ] Implement strategy classes (one per substrategy or combined)
- [ ] Test strategies individually with backtest CLI

### Phase 2: Strategy Registration
- [ ] Register all strategies in `StrategyRegistry`
- [ ] Verify strategies appear in registry
- [ ] Test strategy instantiation
- [ ] Verify strategy names match exactly

### Phase 3: Agent Registration
- [ ] Update `scripts/register_agents.py` with your strategy names
- [ ] Or register agent programmatically
- [ ] Verify agent appears in registry
- [ ] Verify agent has strategies attached

### Phase 4: Data Preparation
- [ ] Check historical data availability
- [ ] Backfill if needed
- [ ] Verify data quality
- [ ] Identify suitable backtest periods

### Phase 5: Testing
- [ ] Run single strategy backtest
- [ ] Run single agent backtest
- [ ] Verify results make sense
- [ ] Check for errors in logs
- [ ] Validate performance metrics

### Phase 6: Competition
- [ ] Run competition with your agent
- [ ] Compare with other agents
- [ ] Review leaderboard
- [ ] Optimize strategies based on results

---

## 🔍 Common Patterns & Best Practices

### Pattern 1: Defensive Data Handling
```python
# Always check for data before using
if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
    return empty_result()

if len(prices) < required_lookback:
    return empty_result()
```

### Pattern 2: Graceful Degradation
```python
# Return empty result instead of crashing
if condition_not_met:
    return StrategyResult(
        strategy_name=self.name,
        signals=[],
        confidence=0.0,
        market_conditions={"reason": "condition_not_met"},
        metadata={},
        timestamp=datetime.utcnow(),
    )
```

### Pattern 3: Confidence Calculation
```python
# Base confidence on signal strength
confidence = min(1.0, signal_strength * adjustment_factor)

# Or use probability-based confidence
confidence = estimated_probability * edge_factor
```

### Pattern 4: Signal Metadata
```python
# Include useful metadata for debugging
signal = Signal(
    ...,
    metadata={
        "calculated_value": str(value),
        "threshold": str(threshold),
        "reason": "value_detected",
    }
)
```

---

## 📚 Key Files Reference

### Core Infrastructure
- `src/polytrader/agents/competition.py` - Competition system
- `src/polytrader/agents/backtest_runner.py` - Agent backtest runner
- `src/polytrader/agents/registry.py` - Agent registry

### Strategy Framework
- `src/polytrader/signals/polymarket/strategies/base_strategy.py` - BaseStrategy interface
- `src/polytrader/signals/polymarket/strategies/strategy_registry.py` - Strategy registry
- `src/polytrader/signals/polymarket/strategies/strategy_result.py` - StrategyResult model
- `src/polytrader/signals/polymarket/strategies/strategy_context.py` - StrategyContext model
- `src/polytrader/signals/polymarket/strategies/market_data.py` - MarketData model

### Examples
- `src/polytrader/signals/polymarket/strategies/examples/mean_reversion_strategy.py` - Complete example

### Scripts
- `scripts/register_agents.py` - Agent registration helper
- `scripts/check_historical_data.py` - Data availability checker
- `scripts/backfill_historical.py` - Historical data backfill
- `scripts/agent_competition.py` - Competition CLI
- `scripts/backtest_cli.py` - Strategy backtest CLI

### Documentation
- `PROMPTS/AGENTS/COMPETITION_FRAMEWORK.md` - Competition rules
- `PROMPTS/AGENTS/INFRASTRUCTURE_BUILT.md` - What's built
- `PROMPTS/AGENTS/INFRASTRUCTURE_READINESS.md` - Readiness assessment
- `PROMPTS/AGENTS/QUICK_START.md` - Quick start guide
- `docs/STRATEGY_DEVELOPMENT.md` - Strategy development guide

---

## 🚨 Critical Warnings

1. **Strategies must be registered before agents** - Agent registration validates strategy existence
2. **Historical data must exist** - Backtests fail without data
3. **Always handle missing data** - Don't assume OHLCV data exists
4. **Test strategies individually first** - Easier to debug
5. **Use correct outcome IDs** - Don't use market.id for outcome_id
6. **Return complete StrategyResult** - All fields required
7. **Respect risk limits** - Check StrategyContext before trading

---

## 💡 Tips for Success

1. **Start simple** - Implement one substrategy first, then expand
2. **Test frequently** - Run backtests after each change
3. **Use examples** - Reference `mean_reversion_strategy.py` as template
4. **Log everything** - Use logger for debugging
5. **Validate assumptions** - Don't assume data exists or is correct
6. **Optimize parameters** - Use backtest results to tune parameters
7. **Document your strategies** - Help future debugging

---

## 📞 Getting Help

If you encounter issues:

1. **Check this document first** - Your issue may be documented
2. **Review example strategies** - See how others solved similar problems
3. **Check infrastructure docs** - Understand what's available
4. **Test with simple strategy** - Isolate the problem
5. **Check logs** - Error messages often point to the issue

---

## ✅ What Agent 01 Has Done

- [x] Reviewed infrastructure and documentation
- [x] Identified roadblocks and solutions
- [x] Documented patterns and best practices
- [x] Created this roadblocks document
- [ ] Implemented strategies (next step)
- [ ] Registered strategies
- [ ] Registered agent with strategies
- [ ] Tested backtests
- [ ] Participated in competition

---

**Status**: Infrastructure is ready. Strategies need to be implemented. This document should help other agents avoid common pitfalls.

**Last Updated**: Initial creation by Agent 01 (Value Hunter)
