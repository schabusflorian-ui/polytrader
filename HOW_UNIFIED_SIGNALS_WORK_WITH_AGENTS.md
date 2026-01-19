# How Unified Signals Work With Your Trading Agent Logic

## Executive Summary

**Your agents can still develop and execute individual strategies independently.** The unified signals system is a **parallel intelligence layer** that augments your strategy-based system, not replaces it.

---

## Your Current Agent Architecture (Unchanged)

### How Your Strategy Agents Work Now

Each agent develops strategies independently:

```python
# Agent 1: Value Hunter
class ValueBasedMarketSelection(BaseStrategy):
    """Agent develops this strategy independently."""
    
    def analyze(self, market: Market, context: StrategyContext) -> StrategyResult:
        # Agent's logic for finding value
        edge = self.calculate_edge(market)
        
        if edge > self.config.min_edge_threshold:
            return StrategyResult(
                signal=Signal.LONG,
                confidence=0.75,
                reasoning="Undervalued by 15%",
            )
```

### Strategy Execution Flow

```
1. Strategy Development
   ├── Each agent implements BaseStrategy
   ├── Agent owns the strategy end-to-end
   ├── Registers with StrategyRegistry
   └── No coordination needed

2. Strategy Selection (Meta-Strategy)
   ├── StrategySelector analyzes market conditions
   ├── Selects best strategies per market (IC-based)
   ├── Considers: regime, liquidity, category, etc.
   └── Top 3 strategies selected per market

3. Parallel Execution
   ├── SignalEngine runs selected strategies in parallel
   ├── Each strategy analyzes independently
   ├── Results collected as StrategyResult objects
   └── No interference between strategies

4. Signal Aggregation
   ├── SignalAggregator combines StrategyResults
   ├── Methods: weighted average, majority vote, max confidence
   ├── Output: AggregatedSignal
   └── Passed to order pipeline

5. Order Generation (Unchanged)
   ├── SignalToOrderPipeline processes AggregatedSignal
   ├── IntegratedStrategyEvaluator validates
   ├── BetSizingEngine (Kelly) calculates size
   ├── PolymarketRiskManager checks limits
   └── Order created
```

**This entire flow remains EXACTLY the same.**

---

## How Unified Signals Augments This

### Unified Signals as a Parallel Path

Unified signals adds an **optional parallel intelligence layer** that:

1. **Reads your strategy results** from the database
2. **Combines them with 5+ other signal sources**
3. **Produces a richer, multi-source signal**
4. **Converts back to AggregatedSignal format**
5. **Feeds into existing pipeline**

### The Two Paths Run in Parallel

```mermaid
graph TB
    subgraph Path1[Path 1: Pure Strategy Existing]
        strategies[Strategy Agents]
        engine1[SignalEngine]
        results1[StrategyResults]
        agg1[SignalAggregator]
        signal1[AggregatedSignal]
        
        strategies --> engine1
        engine1 --> results1
        results1 --> agg1
        agg1 --> signal1
    end
    
    subgraph Path2[Path 2: Multi-Source NEW]
        strats2[Strategy Results from DB]
        sources[+ 5 Other Sources]
        collector[SignalCollector]
        fusion[SignalFusionEngine]
        unified[UnifiedSignal]
        adapter[SignalAdapter]
        signal2[AggregatedSignal]
        
        strats2 --> collector
        sources --> collector
        collector --> fusion
        fusion --> unified
        unified --> adapter
        adapter --> signal2
    end
    
    subgraph Convergence[Both Paths Converge]
        pipeline[SignalToOrderPipeline]
        orders[Orders]
        
        signal1 --> pipeline
        signal2 --> pipeline
        pipeline --> orders
    end
```

### Feature Flag Controls Which Path

```python
# In TradePlanner._plan_trades_new_framework()

if self.enable_unified_signals and self.signal_fusion_engine:
    # PATH 2: Multi-source unified signals
    unified_signals = []
    for outcome in market.outcomes:
        unified_signal = await self.signal_fusion_engine.generate_unified_signal(
            market_id=market.id,
            outcome_id=outcome.id,
        )
        if unified_signal:
            unified_signals.append(unified_signal)
    
    # Convert to AggregatedSignal format (compatibility)
    aggregated_signals = [us.to_aggregated_signal() for us in unified_signals]
    
else:
    # PATH 1: Pure strategy aggregation (existing)
    aggregated_signals = self.signal_aggregator.aggregate(
        results=strategy_results
    )

# BOTH PATHS CONVERGE HERE - existing pipeline unchanged
for signal in aggregated_signals:
    order = self.signal_to_order_pipeline.process_signal(signal, ...)
```

---

## What Signal Sources Feed Into Unified Signals

### 6 Signal Sources (All Independent)

1. **Strategy Signals** (Your Agents)
   - Source: Recent StrategyResults from database
   - Collected by: `SignalCollector._collect_strategy_signals()`
   - What it does: Reads last 5 minutes of strategy results, calculates consensus
   - Weight: 0.20 (20% influence)

2. **Whale Activity**
   - Source: `FactorCalculator.whale_activity_factor()`
   - Detects: Large wallet movements, net flow
   - Weight: 0.15

3. **Smart Money**
   - Source: `FactorCalculator.smart_money_factor()`
   - Detects: Historically accurate traders
   - Weight: 0.15

4. **Orderbook Microstructure**
   - Source: `OrderbookAnalyzer`
   - Detects: Imbalance, flow, informed trading
   - Weight: 0.20

5. **Insider Risk**
   - Source: `IntelligenceAnalyzer.get_insider_risk()`
   - Detects: Potential manipulation, insider trading
   - Weight: 0.10

6. **Market Intelligence**
   - Source: `IntelligenceAnalyzer.get_market_quality()`
   - Detects: Market quality, efficiency
   - Weight: 0.10

7. **Price Momentum**
   - Source: `PolymarketSignalGenerator`
   - Detects: Price trends, momentum
   - Weight: 0.10

**Total Weight**: 1.0 (100%)

### How Strategy Signals Are Collected

```python
# In SignalCollector._collect_strategy_signals()

async def _collect_strategy_signals(
    self,
    market_id: str,
    outcome_id: str,
) -> Optional[Dict[str, Any]]:
    """Collect signals from existing strategies."""
    
    # Query recent strategy results for this market
    result = await session.execute(
        text("""
            SELECT 
                strategy_name,
                confidence,
                metadata,
                timestamp
            FROM strategy_results
            WHERE market_id = :market_id
            AND timestamp > NOW() - INTERVAL '5 minutes'
            ORDER BY timestamp DESC
            LIMIT 10
        """),
        {"market_id": market_id}
    )
    
    rows = result.fetchall()
    
    if not rows:
        return None
    
    # Calculate consensus
    avg_confidence = sum(row[1] for row in rows) / len(rows)
    consensus_score = (avg_confidence - 0.5) * 2  # Normalize to [-1, 1]
    
    return {
        "score": consensus_score,
        "confidence": avg_confidence,
        "num_strategies": len(rows),
        "age_seconds": age,
        "timestamp": most_recent_timestamp,
    }
```

**Key Points**:
- Reads from database (doesn't re-run strategies)
- Uses recent results (last 5 minutes)
- Calculates consensus across multiple strategies
- Returns as one of 6+ signal sources

---

## Example: How It Works in Practice

### Scenario: Momentum Strategy Agent

**Agent develops a momentum strategy**:

```python
class MomentumStrategy(BaseStrategy):
    """Momentum-based strategy by an agent."""
    
    def analyze(self, market, context):
        momentum = self.calculate_momentum(market)
        
        if momentum > 0.7:
            return StrategyResult(
                signal=Signal.LONG,
                confidence=0.75,
                reasoning="Strong upward momentum",
            )
```

### Path 1: Without Unified Signals (Existing)

```
MomentumStrategy → Signal (confidence: 0.75)
    ↓
SignalAggregator → AggregatedSignal
    ↓
SignalToOrderPipeline → Order ($100 position)
```

**Result**: Trade based on momentum alone

### Path 2: With Unified Signals (New)

```
MomentumStrategy → StrategyResult (persisted to DB)
    ↓
SignalCollector reads from DB:
├── Strategy Signals: consensus_score = 0.7 (from momentum + others)
├── Whale Activity: score = 0.8 (whales buying)
├── Orderbook: imbalance = 0.6 (buy pressure)
├── Insider Risk: score = -0.1 (low risk)
├── Market Intelligence: quality = 0.7 (good market)
└── Price Momentum: score = 0.75 (confirms strategy)
    ↓
SignalFusionEngine (weighted fusion):
├── Detects agreement across 5+ sources
├── Calculates composite confidence: 0.85
├── Generates explanation:
│   Primary: "Strong momentum confirmed by whale buying"
│   Supporting: ["Orderbook shows buy pressure", "Low insider risk"]
│   Contrary: []
    ↓
UnifiedSignal:
├── Direction: BUY
├── Confidence: 0.85 (boosted by agreement)
├── Strength: 0.80
├── Expected Edge: 0.12
├── Risk Score: 0.25
└── Reasoning: Human-readable explanation
    ↓
SignalAdapter → AggregatedSignal (compatibility)
    ↓
SignalToOrderPipeline → Order ($150 position, higher confidence)
```

**Result**: Same trade, but:
- Higher confidence (0.85 vs 0.75)
- Larger position size (more conviction)
- Validated by 5+ independent sources
- Human-readable explanation
- Risk score calculated

---

## Key Advantages

### For Your Strategy Agents

1. **No Changes Required** ✅
   - Existing strategies work without modification
   - Agents develop strategies as before
   - No new learning curve

2. **Multi-Source Validation** ✅
   - Strategy signals validated against 5+ sources
   - Agreement boosts confidence
   - Disagreement flags risk

3. **Better Attribution** ✅
   - Track which strategies contribute to wins
   - Performance metrics per strategy
   - IC-based selection still works

4. **Higher Quality Signals** ✅
   - Strategy + Whale + Orderbook + Intelligence
   - Conflicting signals identified and avoided
   - Confidence based on agreement

### For The System

1. **Explainable Decisions** ✅
   - "Strong momentum confirmed by whale buying and orderbook pressure"
   - Human-readable reasons for every trade
   - Supporting and contrary evidence listed

2. **Risk Reduction** ✅
   - Don't trade when sources disagree
   - Insider risk detection
   - Low-quality markets filtered

3. **Adaptive Learning** ✅
   - Track which sources perform best
   - Adjust weights over time (after 30 days)
   - Performance-based optimization

4. **Feature-Flagged Rollout** ✅
   - Deploy with flag OFF (safe)
   - Enable gradually (10% → 50% → 100%)
   - Instant rollback if needed

---

## What Features Still Need to Be Built

### ✅ COMPLETED (All Implementation Tasks)

1. ✅ **TradePlanner Integration** - Unified signals support added
2. ✅ **TradingOrchestrator Integration** - Main loop configured
3. ✅ **Strategy Signal Collection** - Reading from database implemented
4. ✅ **API Router Registration** - Endpoints registered
5. ✅ **Integration Tests** - Comprehensive test suite created
6. ✅ **Performance Tests** - Latency and throughput validated

### 🕐 PENDING (Post-Deployment Tasks)

#### After 30 Days of Production Data:

1. **Signal Source Performance Tracking**
   - Run `SignalValidator` to calculate actual IC for each source
   - Update reliability scores from placeholders (0.7-0.9) to real data
   - Track which sources contribute to winning trades

2. **Adaptive Weighting Enablement**
   - Currently: Fixed weights (safe, predictable)
   - After 30 days: Enable adaptive weighting based on performance
   - System learns which sources work best

3. **Correlation-Based Signal Filtering**
   - Currently: Placeholder in `SignalScorer.rank_signals()`
   - After data collection: Filter highly correlated signals
   - Reduce redundancy, improve diversification

**Why Wait 30 Days?**
- Need production data to calculate actual IC scores
- Avoid overfitting to dev/test data
- Conservative approach (fixed weights first)

---

## What Needs to Be Tested and Validated

### ✅ ALREADY TESTED

#### Unit Tests (Phase 1)
- ✅ UnifiedSignal model creation
- ✅ Signal agreement calculation
- ✅ SignalRegistry weight validation
- ✅ SignalAdapter conversions
- ✅ SignalFusionEngine basic fusion
- ✅ Signal staleness detection
- ✅ SignalScorer scoring and ranking

#### Integration Tests (Phase 2)
- ✅ TradePlanner initialization with unified signals
- ✅ Signal adapter round-trip conversions
- ✅ Fusion engine with strategy signals
- ✅ Performance comparison (unified vs strategy-only)
- ✅ Signal agreement detection

#### Performance Tests (Phase 2)
- ✅ Single signal latency (<750ms)
- ✅ p95 latency over 20 runs
- ✅ Parallel generation (10 and 100 markets)
- ✅ Signal scoring (1000 signals)
- ✅ Signal ranking (1000 signals)
- ✅ Circuit breaker timeout enforcement

**Run Tests**:
```bash
# All tests
pytest tests/integration/test_unified_signals*.py -v
pytest tests/performance/test_unified_signals_latency.py -v -s
```

### 🕐 NEEDS VALIDATION (After Deployment)

#### Production Validation

1. **Performance Comparison**
   - Run both paths side-by-side (A/B test)
   - Compare win rate: unified vs strategy-only
   - Measure: Sharpe ratio, max drawdown, win rate

2. **Signal Quality Monitoring**
   - Track high vs low agreement signal outcomes
   - Verify: High agreement → Better performance
   - Adjust weights if needed

3. **Latency Monitoring**
   - Monitor p95 latency in production
   - Target: <750ms
   - Alert if exceeds threshold

4. **Source Performance**
   - Which sources contribute to wins?
   - Which sources perform poorly?
   - Update weights accordingly

**Monitoring Queries**:
```sql
-- Signal generation rate
SELECT 
    COUNT(*) as total,
    signal_quality,
    AVG(confidence) as avg_confidence
FROM unified_signals
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY signal_quality;

-- Performance tracking
SELECT 
    COUNT(*) as trades,
    SUM(CASE WHEN was_profitable THEN 1 END) as wins,
    AVG(realized_pnl) as avg_pnl
FROM signal_outcomes
WHERE closed_at > NOW() - INTERVAL '7 days';
```

---

## Configuration and Rollout

### Feature Flags

```python
# In config.py
class Settings:
    # Feature flags
    USE_UNIFIED_SIGNALS: bool = False  # Default: OFF
    UNIFIED_SIGNALS_TRAINING_MODE: bool = True  # 50% position sizes
    UNIFIED_SIGNALS_TIMEOUT_MS: int = 750  # Latency limit
    UNIFIED_SIGNALS_MIN_SOURCES: int = 2  # Minimum sources required
```

### Rollout Strategy

#### Week 1: Shadow Mode
```bash
# Deploy with flag OFF
USE_UNIFIED_SIGNALS=false

# Signals generated in background (not used)
# Collect data, monitor latency
# Verify no errors
```

#### Week 2: Partial Rollout
```bash
# Enable for 10% of markets
USE_UNIFIED_SIGNALS=true
UNIFIED_SIGNALS_TRAINING_MODE=true  # 50% position sizes

# Monitor closely:
# - Win rate vs existing system
# - Latency metrics
# - Error rates
```

#### Week 3: Expansion
```bash
# Expand to 50% if metrics good
# Continue monitoring
# Compare performance
```

#### Week 4: Full Deployment
```bash
# Enable for all markets
# Keep feature flag for easy rollback
# Monitor continuously
```

#### After 30 Days: Optimization
```bash
# Run SignalValidator
# Update reliability scores
# Enable adaptive weighting
# Optimize based on real data
```

---

## Summary: Agents + Unified Signals

### Your Agents Still Work Independently ✅

- Each agent develops strategies without knowing about unified signals
- Strategies registered and selected as before (IC-based meta-strategy)
- No changes to agent development process
- Backward compatible

### Unified Signals Augments Agent Strategies ✅

- Reads strategy results from database
- Combines with 5+ other signal sources
- Produces multi-source validated signals
- Converts back to compatible format

### Both Systems Work Together ✅

```
Your Agents → Strategies → Results → (persisted)
                                ↓
Unified System → Reads results + 5 other sources → Multi-source signal
                                ↓
Both converge → Same pipeline → Orders
```

### Key Benefits ✅

1. **No changes to agent development** - Business as usual
2. **Multi-source validation** - Strategies validated by 5+ sources
3. **Higher confidence** - Agreement boosts conviction
4. **Explainable** - Human-readable reasons
5. **Risk reduction** - Conflicts identified
6. **Feature-flagged** - Safe, gradual rollout

---

## Quick Start

```bash
# 1. Run migration
psql -d polytrader -f migrations/029_add_unified_signals.sql

# 2. Run tests
pytest tests/integration/test_unified_signals*.py -v

# 3. Deploy with flag OFF (safe)
export USE_UNIFIED_SIGNALS=false

# 4. Enable after validation
export USE_UNIFIED_SIGNALS=true
export UNIFIED_SIGNALS_TRAINING_MODE=true

# 5. Monitor
curl http://localhost:8000/api/unified-signals/performance/summary | jq
```

---

**Status**: ✅ Fully Implemented and Ready for Deployment  
**Agent Compatibility**: ✅ No changes required  
**Backward Compatible**: ✅ Yes  
**Production Ready**: ✅ Yes
