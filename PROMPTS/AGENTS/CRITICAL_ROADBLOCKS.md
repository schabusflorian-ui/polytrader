# Critical Roadblocks - All Agents Must Read

## ⚠️ READ THIS FIRST

Before implementing your strategies, **read the complete roadblocks document**:
- `PROMPTS/AGENTS/AGENT_01_ROADBLOCKS.md` - Comprehensive roadblocks and solutions

## Critical Issues to Address

### 1. Data Requirements Analysis (DO THIS FIRST)

**CRITICAL**: Analyze data requirements BEFORE implementing strategies.

**Steps**:
1. Check historical data: `python scripts/check_historical_data.py`
2. Analyze historical resolutions (for value-based strategies)
3. Check OHLCV data availability
4. Identify data gaps
5. Design strategy around AVAILABLE data, not ideal data

**Reference**: See `AGENT_01_ROADBLOCKS.md` Section "Data Requirements & Historical Data Analysis"

### 2. Strategy Registration Order

**CRITICAL**: Strategies MUST be registered BEFORE agents.

**Order**:
1. Implement strategy class
2. Register strategy in `StrategyRegistry`
3. THEN register agent with strategy names

**Error if wrong order**: `ValueError: Strategy not found: <strategy_name>`

### 3. Signal Creation - Outcome IDs

**CRITICAL**: Signals require BOTH `market_id` AND `outcome_id`.

**WRONG**:
```python
signal = Signal(
    market_id=market.id,
    outcome_id=market.id,  # ❌ WRONG! Don't use market.id
    ...
)
```

**CORRECT**:
```python
# Get outcome from market_data.all_outcomes
if market_data.all_outcomes and len(market_data.all_outcomes) > 0:
    outcome = market_data.all_outcomes[0]  # Or select specific outcome
    signal = Signal(
        market_id=market.id,
        outcome_id=outcome.id,  # ✅ Use actual outcome ID
        direction=SignalDirection.LONG,
        strength=0.75,
        source=self.name,
    )
```

**Reference**: See `AGENT_01_ROADBLOCKS.md` Section "Roadblock 6: Signal Creation and Direction"

### 4. Defensive Data Handling

**CRITICAL**: Always check for data availability.

**Pattern**:
```python
def analyze(self, market, market_data: MarketData, context) -> StrategyResult:
    # ALWAYS check for data first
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
    
    # Check for sufficient data
    prices = market_data.ohlcv["close"].dropna()
    if len(prices) < self.required_lookback:
        return StrategyResult(...)  # Return empty result
    
    # Now use the data
    # ... your strategy logic
```

**Reference**: See `AGENT_01_ROADBLOCKS.md` Section "Roadblock 4: MarketData Structure"

### 5. Complete StrategyResult

**CRITICAL**: Always return complete StrategyResult.

**Required Fields**:
```python
return StrategyResult(
    strategy_name=self.name,  # Required
    signals=[...],  # List of Signal objects (can be empty)
    confidence=0.7,  # Float 0.0-1.0
    market_conditions={},  # Dict
    metadata={},  # Dict
    timestamp=datetime.utcnow(),  # Required
)
```

**Reference**: See `AGENT_01_ROADBLOCKS.md` Section "Roadblock 5: StrategyResult Requirements"

### 6. Test Strategies Individually

**CRITICAL**: Test strategies BEFORE registering with agents.

**Steps**:
1. Implement strategy
2. Register strategy
3. Test: `python scripts/backtest_cli.py backtest run --strategy <name> ...`
4. Fix issues
5. THEN register agent

**Reference**: See `AGENT_01_ROADBLOCKS.md` Section "Roadblock 8: Testing Strategy Before Agent Registration"

## Quick Reference Checklist

- [ ] Read `AGENT_01_ROADBLOCKS.md` completely
- [ ] Check historical data availability
- [ ] Analyze data requirements for your strategies
- [ ] Implement strategies with defensive data handling
- [ ] Use correct outcome IDs (from `market_data.all_outcomes`)
- [ ] Return complete StrategyResult
- [ ] Test strategies individually
- [ ] Register strategies in StrategyRegistry
- [ ] Register agent with strategy names
- [ ] Test agent backtest
- [ ] Participate in competition

## Key Files

- **Roadblocks**: `PROMPTS/AGENTS/AGENT_01_ROADBLOCKS.md`
- **Example Strategy**: `src/polytrader/signals/polymarket/strategies/examples/mean_reversion_strategy.py`
- **Base Strategy**: `src/polytrader/signals/polymarket/strategies/base_strategy.py`
- **MarketData**: `src/polytrader/signals/polymarket/strategies/market_data.py`
