# Risk Management & Portfolio Optimization Agents

This directory contains agent prompts for building professional-grade risk management and portfolio optimization infrastructure.

---

## Agent Overview

### 🔴 **Tier 1: Critical Risk Management** (Implement First)

#### Agent 11: Correlation-Aware Position Sizing
**Priority**: 🔴 CRITICAL  
**Effort**: 1 week  
**ROI**: 30% drawdown reduction

**What it does:**
- Tracks correlations between markets
- Adjusts Kelly sizing based on portfolio-level risk
- Prevents portfolio wipeout from correlated bets
- Reduces exposure when markets move together

**Key metrics:**
- Portfolio variance < (0.25 Kelly)²
- Max 3 highly correlated positions (>0.7) simultaneously
- Drawdown reduced by 20%+

**When to build:** Before scaling beyond $10k bankroll

---

#### Agent 12: Signal Validation & Strategy Selection
**Priority**: 🔴 CRITICAL  
**Effort**: 1-1.5 weeks  
**ROI**: Concentrate capital on strategies with real edge

**What it does:**
- Calculates Information Coefficient (IC) for each strategy
- Tracks IC over multiple time windows (30/90/180 days)
- Auto-disables strategies with IC < 0.05
- Allocates capital proportional to IC × Sharpe
- Integrates with backtest framework

**Key metrics:**
- IC > 0.05 for active strategies
- At least 1 strategy disabled due to poor IC
- Portfolio Sharpe improves vs equal-weight baseline

**When to build:** After you have 3+ strategies running

---

### 🟡 **Tier 2: Portfolio Optimization** (Implement Second)

#### Agent 13: Portfolio Construction & Hierarchical Risk Parity
**Priority**: 🟡 MEDIUM  
**Effort**: 1 week  
**ROI**: Better diversification, 15%+ drawdown reduction

**What it does:**
- Uses Hierarchical Risk Parity (HRP) for portfolio construction
- More stable than Markowitz optimization
- Automatically diversifies based on correlation structure
- Enforces category exposure limits (e.g., max 40% politics)
- Smart rebalancing (weekly or variance-triggered)

**Key metrics:**
- Portfolio variance reduced by 20% vs independent sizing
- No category exceeds 40% exposure
- Max drawdown reduced by 15%+

**When to build:** After scaling beyond $50k bankroll

---

### 🟢 **Tier 3: Exploratory** (Build Later or Skip)

#### Agent 14: Factor Analysis Framework
**Priority**: 🟢 LOW (Exploratory)  
**Effort**: 1-2 weeks  
**ROI**: Uncertain - research/exploration

**What it does:**
- Discovers common risk factors (politics, liquidity, momentum, etc.)
- Uses PCA for factor discovery
- Measures portfolio factor exposures
- Identifies strategies with unique alpha (factor-adjusted)
- Risk attribution: "Lost 5% due to politics factor crash"

**Key metrics:**
- Factors explain 30%+ of return variance
- Identify strategies with alpha > 2% (after factor adjustment)
- Factors are stable and interpretable

**When to build:** 
- ONLY if you have 50+ diverse markets
- Treat as exploratory research, not production-critical
- Be prepared to shelve if not useful

---

## Implementation Priority

### Phase 1 (Weeks 1-3): Critical Risk Management
1. **Agent 11**: Correlation-Aware Position Sizing
   - Week 1: Build correlation manager
   - Week 2: Backtest and tune
   - Week 3: Deploy live

2. **Agent 12**: Signal Validation & Strategy Selection
   - Week 1: Build IC analysis
   - Week 2: Integrate with backtest
   - Week 3: Deploy with daily IC updates

**Gate**: Must complete both before Phase 2

---

### Phase 2 (Weeks 4-5): Portfolio Optimization
3. **Agent 13**: Portfolio Construction & HRP
   - Week 4: Build HRP engine
   - Week 5: Backtest and deploy

**Gate**: Only proceed if managing >$50k bankroll

---

### Phase 3 (Optional): Exploratory
4. **Agent 14**: Factor Analysis
   - Only if you have 50+ diverse markets
   - Treat as research project
   - Can be skipped

---

## Dependencies

```
Agent 11 (Correlation)
  ↓
Agent 12 (Strategy Selection) ← Uses correlation data
  ↓
Agent 13 (HRP) ← Uses correlation & strategy weights
  ↓
Agent 14 (Factors) ← Uses correlation & returns (optional)
```

**Key dependency**: All agents require Agent 11 (Correlation Manager)

---

## What NOT to Build (Yet)

These were considered but deprioritized:

### Stress Testing
- **What**: Test portfolio under historical crisis scenarios
- **Why skip**: Polymarket hasn't existed long enough for meaningful scenarios
- **When to revisit**: After 2+ years of market history

### Regime Detection
- **What**: Detect market regime changes using HMM
- **Why skip**: Too academic, unclear ROI for Polymarket
- **When to revisit**: If you see clear regime changes in data

---

## Success Criteria

### After Phase 1 (Critical Risk Management)
✅ Max drawdown reduced by 30%  
✅ Portfolio variance under control  
✅ No more than 3 correlated positions  
✅ Only strategies with IC > 0.05 are active  
✅ Capital allocated to winners (IC-weighted)

### After Phase 2 (Portfolio Optimization)
✅ Portfolio Sharpe ratio > 1.5  
✅ Diversified across categories  
✅ HRP portfolios outperform equal-weight

### After Phase 3 (If Built)
✅ Factors explain 30%+ of variance  
✅ Portfolio factor exposures understood  
✅ Strategies with unique alpha identified

---

## Integration with Existing System

### Agent 11 → Replaces
- Independent Kelly sizing
- Adds portfolio-level variance constraint

### Agent 12 → Enhances
- `StrategyRegistry` (adds IC tracking)
- `TradePlanner` (filters to active strategies)
- Backtest framework (adds IC analysis)

### Agent 13 → Adds New Layer
- New portfolio construction step
- Sits between signal generation and execution
- Replaces ad-hoc position sizing

### Agent 14 → Adds Analytics
- New analytics layer
- Doesn't replace anything
- Provides insights for manual decisions

---

## File Structure

```
src/polytrader/
├── risk/polymarket/
│   ├── correlation/              # Agent 11
│   │   ├── calculator.py
│   │   ├── adjusted_kelly_engine.py
│   │   └── monitor_service.py
│   └── ...
├── analytics/                    # Agent 12
│   ├── ic_calculator.py
│   ├── strategy_selector.py
│   └── backtest_ic_analyzer.py
├── portfolio/                    # Agent 13
│   ├── hrp_engine.py
│   ├── optimizer_service.py
│   └── rebalancing_manager.py
└── analytics/factors/            # Agent 14 (optional)
    ├── factor_calculator.py
    ├── pca_discovery.py
    └── regression_engine.py
```

---

## Questions Before Starting

### For All Agents
1. Do we have 7+ days of hourly price history stored?
2. What's the current average number of active positions?
3. What's the target bankroll size (now and 6 months)?

### For Agent 11 (Correlation)
4. Should we use SQLite or in-memory cache for price history?
5. Should correlation adjustment be hard (reject) or soft (warn)?

### For Agent 12 (IC Analysis)
6. Do we store historical signals in the database?
7. How do we define "exit" for a trade?

### For Agent 13 (HRP)
8. Should we rebalance same-day or next-day?
9. What's the max number of simultaneous positions expected?

### For Agent 14 (Factors - Optional)
10. How many active markets do we typically have?
11. Is this exploratory or production-critical?

---

## Estimated Timeline

### Conservative (Sequential)
- Agent 11: 1 week build + 2 weeks test = 3 weeks
- Agent 12: 1 week build + 2 weeks test = 3 weeks
- Agent 13: 1 week build + 2 weeks test = 3 weeks
- **Total: 9 weeks**

### Aggressive (Parallel where possible)
- Agents 11 + 12 in parallel: 3 weeks
- Agent 13: 3 weeks
- **Total: 6 weeks**

### Recommendation
- Start with Agent 11 (correlation)
- While Agent 11 is in paper trading (week 2-3), start Agent 12
- Deploy both before starting Agent 13

---

## Related Documents

- `AGENT_10_EDGE_ESTIMATION.md` - Edge estimation (prerequisite)
- `AGENT_06_ORDERBOOK_INTELLIGENCE.md` - Order book analysis (complementary)
- `AGENT_07_MARKET_EFFICIENCY.md` - Market efficiency scoring (complementary)
- `AGENT_08_TIME_DECAY_STRATEGY.md` - Time decay modeling (complementary)
- `AGENT_09_TRADER_INTELLIGENCE.md` - Trader tracking (complementary)

---

## Summary

**Build in this order:**
1. ✅ Agent 11: Correlation-Aware Position Sizing (CRITICAL)
2. ✅ Agent 12: Signal Validation & Strategy Selection (CRITICAL)
3. ✅ Agent 13: Portfolio Construction & HRP (MEDIUM)
4. ⏸️ Agent 14: Factor Analysis (LOW - Optional)

**Don't build yet:**
- Stress Testing (insufficient data)
- Regime Detection (too academic)

**Expected impact:**
- 30% drawdown reduction (Agent 11)
- Better capital allocation to winning strategies (Agent 12)
- Improved diversification (Agent 13)
- Better understanding of risk drivers (Agent 14, optional)

**Next step:** Start with Agent 11 (Correlation Manager)
