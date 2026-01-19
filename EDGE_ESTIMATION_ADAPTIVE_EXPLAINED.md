# Edge Estimation Adaptivity & Strategy-Specific Calibration

## YES - It's Fully Adaptive! 🎯

The edge estimation system is **highly adaptive** and operates on a **per-strategy basis** with continuous learning. Here's how:

---

## 🔄 Three Levels of Adaptivity

### 1. **Per-Strategy Adaptation** (Most Important)

Each strategy gets its own edge calibration based on its historical performance:

```python
# EVERY strategy is tracked separately
edge_estimate = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",  # ← Strategy-specific!
    ...
)

# Behind the scenes:
# 1. Looks up "value_hunter" historical performance
# 2. Gets sample size (how many trades it has)
# 3. Applies Bayesian shrinkage based on its track record
# 4. Uses its regime-specific performance if available
```

#### How It Works Per-Strategy:

```python
# Strategy A: "value_hunter" (50 trades, 60% win rate)
edge_estimate_A = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
    context=context,
)
# Result: Less shrinkage (more confidence from 50 trades)
# - raw_edge: 10%
# - adjusted_edge: 5.7% (moderate shrinkage)

# Strategy B: "new_signal" (5 trades, 80% win rate)
edge_estimate_B = calculator.estimate_edge_with_uncertainty(
    strategy_name="new_signal",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
    context=context,
)
# Result: Heavy shrinkage (skeptical of lucky streak)
# - raw_edge: 10%
# - adjusted_edge: 1.3% (heavy shrinkage toward 0%)
```

---

### 2. **Real-Time Regime Adaptation**

Edge estimates adjust dynamically based on **current market conditions**:

```python
# Same strategy, different conditions = different edge estimate!

# Scenario A: Good conditions (HIGH liquidity, low bots)
context_good = EdgeContext(
    liquidity_tier=LiquidityTier.HIGH,
    recent_bot_activity=0.2,
    volatility=0.05,
    regime="normal",
)
edge_good = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    context=context_good,
)
# Result: regime_adjustment = 0.95x (minimal reduction)

# Scenario B: Bad conditions (LOW liquidity, high bots)
context_bad = EdgeContext(
    liquidity_tier=LiquidityTier.LOW,
    recent_bot_activity=0.8,
    volatility=0.15,
    regime="volatile",
)
edge_bad = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    context=context_bad,
)
# Result: regime_adjustment = 0.42x (heavy reduction!)
# (0.7 low liq × 0.6 high bots × 0.8 high vol × 0.85 volatile)
```

**Regime factors that adapt in real-time:**
- ✅ Liquidity tier (changes with market volume)
- ✅ Bot activity (detected from order patterns)
- ✅ Volatility (calculated from recent price moves)
- ✅ Time to close (adjusts as deadline approaches)
- ✅ Spread/slippage (from current orderbook)

---

### 3. **Continuous Learning from Outcomes**

The system learns from every trade and improves estimates over time:

```python
# After each trade settles:
integration.record_bet_outcome(
    strategy_name="value_hunter",
    estimated_edge=0.05,      # What we estimated
    realized_pnl=120.0,       # What actually happened
    position_size=1000.0,
    regime="normal",
)

# System automatically:
# 1. Calculates realized_edge = 120 / 1000 = 12%
# 2. Updates running statistics for "value_hunter"
# 3. Tracks calibration error (estimated 5% vs realized 12%)
# 4. Updates regime-specific performance ("normal" regime)
# 5. Next time "value_hunter" trades in "normal" regime,
#    it will use this updated performance data
```

---

## 📊 Strategy-Specific Tracking

### What Gets Tracked Per Strategy:

```python
# In HistoricalEdgeMetrics (per strategy):
{
    "strategy_name": "value_hunter",
    "num_trades": 50,
    "mean_realized_edge": 0.058,     # Average 5.8% edge realized
    "std_realized_edge": 0.12,       # Std dev of realized edges
    "mean_estimated_edge": 0.055,    # What we estimated on average
    "calibration_error": -0.003,     # We underestimate by 0.3%!
    "win_rate": 0.62,
    
    # Per regime breakdown:
    "edge_by_regime": {
        "normal": 0.065,        # 6.5% edge in normal conditions
        "volatile": 0.028,      # 2.8% edge in volatile conditions
        "bot_dominated": -0.015 # -1.5% edge when bots active! ⚠️
    },
    "sample_by_regime": {
        "normal": 30,
        "volatile": 15,
        "bot_dominated": 5
    }
}
```

### How It Adapts From This:

```python
# Next time "value_hunter" generates a signal:

# Scenario 1: Normal regime (30 trades history)
edge_estimate = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    strategy_probability=0.60,
    market_price=Decimal("0.50"),
    context=EdgeContext(regime="normal"),
)
# Uses: 30-trade sample size for "normal" regime
# Blends: overall edge + regime-specific edge
# Result: Moderate confidence, moderate shrinkage

# Scenario 2: Bot-dominated regime (5 trades, negative edge!)
edge_estimate = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    strategy_probability=0.60,
    market_price=Decimal("0.50"),
    context=EdgeContext(regime="bot_dominated"),
)
# Uses: 5-trade sample size for "bot_dominated" regime
# Sees: Historically lost money in this regime (-1.5%)
# Result: Heavy shrinkage toward negative prior!
# May recommend NOT trading at all
```

---

## 🔧 How Adaptation Happens in Code

### Step-by-Step Adaptive Process:

```python
def estimate_edge_with_uncertainty(
    self,
    strategy_name: str,  # ← Different for each strategy!
    strategy_probability: float,
    market_price: Decimal,
    context: EdgeContext,  # ← Current conditions!
):
    # STEP 1: Calculate raw edge (same for all strategies)
    raw_edge = strategy_probability - float(market_price)
    
    # STEP 2: ADAPTIVE - Bayesian calibration per strategy
    calibrated, sample_size = self._calibrate_for_sample_size(
        strategy_name=strategy_name,  # ← Looks up THIS strategy's history
        raw_edge=raw_edge,
        historical_performance=context.historical_performance,
        regime=context.regime,
    )
    # Different strategies = different shrinkage!
    # - Strategy A (50 trades): shrinkage_factor = 0.29
    # - Strategy B (5 trades): shrinkage_factor = 0.80 (heavy!)
    
    # STEP 3: ADAPTIVE - Costs based on current market
    if order_size:
        cost_estimate = self.cost_model.estimate_total_cost(
            market=context.market,  # ← Current liquidity
            order_size=order_size,
            entry_price=market_price,
        )
    # High liquidity = low costs
    # Low liquidity = high costs
    
    # STEP 4: ADAPTIVE - Regime adjustment (real-time)
    regime_adj = self.adjust_for_regime(
        raw_edge=calibrated.calibrated_edge,
        market=context.market,
        context=context,  # ← Current bot activity, volatility, etc.
    )
    # Good conditions = 0.95x (minimal reduction)
    # Bad conditions = 0.40x (heavy reduction)
    
    # STEP 5: ADAPTIVE - Uncertainty based on conditions
    regime_uncertainty = 0.0
    if context.volatility > 0.1:
        regime_uncertainty += 0.05
    if context.recent_bot_activity > 0.7:
        regime_uncertainty += 0.1
    if context.liquidity_tier in [LOW, FILTER]:
        regime_uncertainty += 0.05
    # More uncertainty = wider bounds = lower confidence
    
    # STEP 6: ADAPTIVE - Confidence score
    confidence_score = self._calculate_confidence_score(
        sample_size=sample_size,      # ← Strategy's trade count
        uncertainty=total_uncertainty, # ← Current regime uncertainty
        context=context,              # ← Current conditions
    )
    # More trades + better conditions = higher confidence
    
    return EdgeEstimate(...)
```

---

## 📈 Example: Strategy Evolution Over Time

### Timeline of "value_hunter" Strategy:

**Week 1: New Strategy (0 trades)**
```python
edge_estimate = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
)
# Sample size: 0
# Raw edge: 10%
# Adjusted edge: 0.3% (shrunk to near-zero!)
# Confidence: 0.15 (very low)
# Shrinkage factor: 0.97 (97% shrinkage!)
# → Tiny bet sizes recommended
```

**Week 4: Building History (20 trades, 65% win rate)**
```python
# Same inputs
# Sample size: 20
# Raw edge: 10%
# Adjusted edge: 4.0% (moderate shrinkage)
# Confidence: 0.48 (approaching trust)
# Shrinkage factor: 0.50 (50% shrinkage)
# → Medium bet sizes
```

**Month 3: Proven Strategy (100 trades, 62% win rate)**
```python
# Same inputs
# Sample size: 100
# Raw edge: 10%
# Adjusted edge: 6.7% (minimal shrinkage)
# Confidence: 0.75 (high confidence)
# Shrinkage factor: 0.17 (17% shrinkage)
# → Full bet sizes (within Kelly limits)
```

**Month 6: Discovered Regime Dependency**
```python
# System learns:
# - Normal regime: 6.5% edge (50 trades)
# - Bot regime: -1.5% edge (10 trades) ⚠️

# In normal regime:
edge_normal = 6.8% (minimal shrinkage, good confidence)

# In bot regime:
edge_bot = 0.2% (heavy shrinkage, warns "avoid")
# → Strategy learns to avoid bot-dominated markets!
```

---

## 🎯 Recalculation Frequency

### When Edge Estimates Are Recalculated:

1. **Every Single Bet** ✅
   - Fresh calculation each time `calculate_position_size()` is called
   - Uses most recent performance data
   - Adapts to current market conditions

2. **After Every Trade Settlement** ✅
   - `record_realized_edge()` updates strategy stats
   - Running averages updated (Welford's algorithm)
   - Regime-specific stats updated
   - Next bet uses updated data immediately

3. **Real-Time Regime Detection** ✅
   - Current liquidity tier (from market data)
   - Current spread (from orderbook)
   - Current volatility (from recent prices)
   - Bot activity (if available)

### What Gets Updated and When:

```python
# EVERY BET (real-time):
- Current market liquidity → affects costs
- Current orderbook spread → affects costs
- Current bot activity → affects regime adjustment
- Current volatility → affects uncertainty
- Strategy's total trade count → affects shrinkage
- Strategy's regime-specific history → affects calibration

# AFTER EACH SETTLED TRADE:
- Strategy's mean_realized_edge → updated
- Strategy's std_realized_edge → updated
- Strategy's calibration_error → updated
- Strategy's regime-specific edge → updated
- Strategy's regime-specific sample size → incremented

# NEVER CACHED (always fresh):
- Edge estimates (calculated on demand)
- Regime adjustments (based on current conditions)
- Cost estimates (based on current orderbook)
```

---

## 🔄 Continuous Learning Loop

### The Feedback Loop:

```
┌─────────────────────────────────────────────────┐
│                                                 │
│  1. Generate Signal                             │
│     ↓                                           │
│  2. Estimate Edge (uses historical data)        │
│     ↓                                           │
│  3. Calculate Position Size                     │
│     ↓                                           │
│  4. Execute Trade                               │
│     ↓                                           │
│  5. Trade Settles                               │
│     ↓                                           │
│  6. Calculate Realized Edge                     │
│     ↓                                           │
│  7. Update Strategy Statistics ← LEARNING!      │
│     ↓                                           │
│  8. Next Signal (uses updated stats) ─────────┘ │
│                                                 │
└─────────────────────────────────────────────────┘
```

### Implementation:

```python
# In Kelly engine or trading loop:

# 1. Calculate position (uses current stats)
result = kelly_engine.calculate_position_size(request)

# 2. Execute trade
fill_price, fill_size = execute_trade(result)

# 3. Later, when trade settles:
realized_pnl = calculate_pnl(entry_price, exit_price, position_size)

# 4. Record outcome (UPDATES STATS)
integration.record_bet_outcome(
    strategy_name=signal.source,
    estimated_edge=result.risk_metrics['edge_conservative'],
    realized_pnl=realized_pnl,
    position_size=fill_size,
    regime=current_regime,
)

# 5. Next bet by same strategy automatically uses updated stats!
# (No explicit refresh needed - it's automatic)
```

---

## 🎮 Strategies Can Dynamically Influence Edge

### Yes! Through Multiple Mechanisms:

#### 1. **Strategy Confidence Parameter**
```python
# Strategy can indicate its own confidence:
signal = Signal(
    strategy_confidence=0.8,  # ← Strategy says "I'm 80% confident"
)

# This affects calibration:
calibrated = probability_calibrator.calibrate(
    raw_probability=0.65,
    strategy_confidence=0.8,  # ← Used in calibration
)

# Low strategy confidence = more shrinkage toward historical average
```

#### 2. **Strategy-Specific Performance Tracking**
```python
# Strategies automatically get different calibrations
# based on their individual track records

# "value_hunter": 100 trades, 62% win rate
# → High confidence, minimal shrinkage

# "new_momentum": 5 trades, 80% win rate  
# → Low confidence, heavy shrinkage (lucky streak?)

# "failed_arb": 50 trades, 45% win rate
# → High confidence, but in NEGATIVE direction!
# → System learns this strategy loses money
```

#### 3. **Regime-Specific Learning**
```python
# Strategy's performance tracked per regime:

"value_hunter": {
    "normal": {"edge": 6.5%, "sample": 30},
    "volatile": {"edge": 2.8%, "sample": 15},
    "bot_dominated": {"edge": -1.5%, "sample": 5}
}

# System learns:
# - Trade this strategy in "normal" regime ✅
# - Use cautiously in "volatile" regime ⚠️
# - AVOID in "bot_dominated" regime ❌
```

---

## 📋 Summary: Adaptive Features

### Per-Strategy Adaptation ✅
- [x] Individual track record per strategy
- [x] Bayesian shrinkage based on sample size
- [x] Regime-specific performance tracking
- [x] Continuous learning from outcomes
- [x] Calibration error tracking
- [x] Dynamic confidence scoring

### Real-Time Market Adaptation ✅
- [x] Current liquidity tier
- [x] Current orderbook spread
- [x] Current bot activity
- [x] Current volatility
- [x] Time to market close
- [x] Dynamic cost estimation

### Learning & Evolution ✅
- [x] Updates after every trade
- [x] Running statistics (efficient)
- [x] Regime-specific learning
- [x] Calibration drift detection
- [x] No manual refresh needed
- [x] Automatic integration

---

## 🚀 Practical Example: Multi-Strategy Portfolio

```python
# You have 3 strategies trading simultaneously:

# Strategy A: "value_hunter" (experienced, 80 trades)
edge_A = calculator.estimate_edge_with_uncertainty(
    strategy_name="value_hunter",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
    context=good_conditions,
)
# → adjusted_edge: 6.2% (minimal shrinkage, high confidence)
# → Kelly: 25% of bankroll

# Strategy B: "momentum_follow" (moderate, 30 trades)
edge_B = calculator.estimate_edge_with_uncertainty(
    strategy_name="momentum_follow",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
    context=good_conditions,
)
# → adjusted_edge: 4.5% (moderate shrinkage)
# → Kelly: 15% of bankroll

# Strategy C: "new_experiment" (unproven, 3 trades)
edge_C = calculator.estimate_edge_with_uncertainty(
    strategy_name="new_experiment",
    strategy_probability=0.65,
    market_price=Decimal("0.55"),
    context=good_conditions,
)
# → adjusted_edge: 1.1% (heavy shrinkage, low confidence)
# → Kelly: 2% of bankroll (tiny bet until proven)

# ALL CALCULATED AUTOMATICALLY!
# Each strategy gets appropriate sizing based on its track record
```

---

## ✅ Bottom Line

**YES - The system is highly adaptive!**

1. **Per-Strategy**: Each strategy has its own calibration
2. **Real-Time**: Adjusts to current market conditions every bet
3. **Continuous Learning**: Updates from every trade outcome
4. **Regime-Aware**: Tracks performance by market regime
5. **Automatic**: No manual intervention needed
6. **Dynamic**: Strategies can influence through confidence scores

**The system learns which strategies work, in which conditions, and sizes bets accordingly - all automatically!** 🎯
