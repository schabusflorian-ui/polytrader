# Agent Prompts Created - Summary

**Date**: 2026-01-17  
**Session**: Risk Management & Portfolio Optimization Agents

---

## 📦 What Was Created

### 4 New Agent Prompts

1. **Agent 11: Correlation-Aware Position Sizing** (🔴 CRITICAL)
   - File: `PROMPTS/AGENTS/AGENT_11_CORRELATION_POSITION_SIZING.md`
   - Prevents portfolio blow-ups from correlated bets
   - Expected impact: 30% drawdown reduction
   - Effort: 1 week

2. **Agent 12: Signal Validation & Strategy Selection** (🔴 CRITICAL)
   - File: `PROMPTS/AGENTS/AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md`
   - IC analysis to measure strategy predictive power
   - Auto-disables strategies with no edge
   - Effort: 1-1.5 weeks

3. **Agent 13: Portfolio Construction & HRP** (🟡 MEDIUM)
   - File: `PROMPTS/AGENTS/AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md`
   - Hierarchical Risk Parity for diversified portfolios
   - Expected impact: 15%+ drawdown reduction
   - Effort: 1 week

4. **Agent 14: Factor Analysis Framework** (🟢 LOW - Exploratory)
   - File: `PROMPTS/AGENTS/AGENT_14_FACTOR_ANALYSIS.md`
   - Discover common risk factors (politics, liquidity, momentum)
   - Research/exploration - uncertain ROI
   - Effort: 1-2 weeks
   - Only build if 50+ diverse markets

### 2 Supporting Documents

5. **Risk & Portfolio Agents Guide**
   - File: `PROMPTS/AGENTS/README_RISK_PORTFOLIO_AGENTS.md`
   - Comprehensive guide for implementing Agents 11-14
   - Includes dependencies, timelines, success criteria

6. **Agent Prompt Index**
   - File: `PROMPTS/AGENTS/INDEX.md`
   - Master index of all 9 agent prompts
   - Includes roadmap, priority matrix, implementation checklist

---

## 🎯 Recommended Implementation Order

### Must Build First (Before Scaling Beyond $10k)
1. ✅ **Agent 11**: Correlation-Aware Position Sizing
2. ✅ **Agent 12**: Signal Validation & Strategy Selection
3. ✅ **Agent 10**: Edge Estimation (already created)

### Build Second (Before Scaling Beyond $50k)
4. **Agent 13**: Portfolio Construction & HRP

### Optional (If Resources Available)
5. **Agent 06**: Order Book Intelligence (already created)
6. **Agent 07**: Market Efficiency Scoring (already created)
7. **Agent 08**: Time Decay Strategy (already created)

### Exploratory (Low Priority)
8. **Agent 09**: Trader Intelligence (already created)
9. **Agent 14**: Factor Analysis (just created)

---

## 📊 Expected Cumulative Impact

| After Building | Max Drawdown | Sharpe Ratio | Portfolio Variance | Category Diversification |
|----------------|--------------|--------------|--------------------|-----------------------|
| Baseline | -50% | 1.2 | High | Poor (80% in politics) |
| + Agent 11 | -35% | 1.3 | Controlled | Improved |
| + Agent 12 | -35% | 1.5 | Controlled | Improved |
| + Agent 10 | -35% | 1.5 | Controlled | Improved |
| + Agent 13 | -30% | 1.6 | Optimized | Excellent |

**Key Improvements:**
- **40% reduction in max drawdown** (from -50% to -30%)
- **33% improvement in Sharpe ratio** (from 1.2 to 1.6)
- **Portfolio variance under control** (< 0.0625 threshold)
- **Better diversification** (no category >40% exposure)

---

## 📅 Estimated Timeline

### Conservative (Sequential)
- Agent 11: 3 weeks (build + test + deploy)
- Agent 12: 3 weeks
- Agent 10: 2 weeks
- Agent 13: 3 weeks
- **Total: 11 weeks**

### Aggressive (Parallel)
- Agents 11 + 12: 3 weeks (parallel)
- Agent 10: 2 weeks (during Agent 11/12 paper trading)
- Agent 13: 3 weeks
- **Total: 6 weeks**

### Recommended
- Week 1: Start Agent 11
- Week 2-3: Agent 11 in paper trading, start Agent 12
- Week 4-5: Agent 12 in paper trading, start Agent 10
- Week 6-8: All 3 in production, start Agent 13
- **Total: 8 weeks for core risk management**

---

## 🔑 Key Design Principles Used

All prompts follow the practitioner-first approach from Agent 10:

### What Works (Emphasized)
✅ Simple, robust methods that work in practice  
✅ Conservative defaults and safety-first philosophy  
✅ Clear success metrics (quantifiable, measurable)  
✅ Phased rollout (build → backtest → paper trade → live)  
✅ Monitoring and alerting built-in

### What Doesn't Work (Avoided)
❌ Overly academic or complex models  
❌ Methods that overfit or are unstable  
❌ External data dependencies (use Polymarket data first)  
❌ Optimization without constraints  
❌ Black-box approaches without interpretability

---

## 📁 File Structure Created

```
PROMPTS/AGENTS/
├── INDEX.md                                          # Master index (NEW)
├── README_RISK_PORTFOLIO_AGENTS.md                   # Implementation guide (NEW)
├── AGENT_06_ORDERBOOK_INTELLIGENCE.md                # (Existing)
├── AGENT_07_MARKET_EFFICIENCY.md                     # (Existing)
├── AGENT_08_TIME_DECAY_STRATEGY.md                   # (Existing)
├── AGENT_09_TRADER_INTELLIGENCE.md                   # (Existing)
├── AGENT_10_EDGE_ESTIMATION.md                       # (Existing)
├── AGENT_11_CORRELATION_POSITION_SIZING.md           # (NEW)
├── AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md  # (NEW)
├── AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md            # (NEW)
├── AGENT_14_FACTOR_ANALYSIS.md                       # (NEW)
└── README_COMPETITIVE_ENHANCEMENTS.md                # (Existing)
```

---

## ✅ What Each Prompt Includes

All prompts follow a consistent structure:

1. **Mission**: One-sentence goal
2. **Why This Matters**: Real-world examples and problems it solves
3. **Practitioner Philosophy**: What works vs. what doesn't
4. **Core Components**: Detailed implementation with code examples
5. **Integration Points**: How it fits into existing system
6. **Success Metrics**: Quantifiable goals (backtest + live)
7. **Testing Strategy**: Unit tests and integration tests
8. **Configuration**: YAML config examples
9. **Files to Create**: Complete file structure
10. **Phased Rollout**: Week-by-week implementation plan
11. **Risk Management**: What could go wrong and mitigations
12. **Summary**: Quick recap and next steps

---

## 🎓 Key Technical Concepts Covered

### Agent 11 (Correlation)
- Pearson correlation on price returns
- Portfolio variance calculation
- Correlation-adjusted Kelly sizing
- Category-based correlation defaults
- Rolling correlation updates

### Agent 12 (IC Analysis)
- Information Coefficient (Spearman rank correlation)
- Rolling IC tracking (30/90/180 days)
- Strategy performance attribution
- Dynamic strategy enabling/disabling
- Strategy weight allocation (IC × Sharpe)

### Agent 13 (HRP)
- Hierarchical Risk Parity algorithm
- Dendrogram-based clustering
- Recursive bisection for allocation
- Category exposure limits
- Rebalancing triggers (time/variance/drift)

### Agent 14 (Factors)
- PCA for factor discovery
- Factor regression (decompose returns)
- Portfolio factor exposure analysis
- Factor-adjusted alpha calculation
- Risk attribution by factor

---

## 🚀 Next Steps

1. **Review**: Read through Agent 11 prompt in detail
2. **Plan**: Decide on implementation timeline (conservative vs. aggressive)
3. **Prepare**: Confirm data availability (price history, signals, outcomes)
4. **Build**: Start with Agent 11 (correlation manager)
5. **Test**: Backtest with historical data
6. **Deploy**: Paper trade for 1-2 weeks, then live

---

## 🔍 What Was NOT Included

These were explicitly decided against:

### Stress Testing
- **Why**: Insufficient historical data (<3 years)
- **When**: Revisit after 2+ years of market history

### Regime Detection
- **Why**: Too academic, unclear ROI
- **When**: Revisit if clear regime changes observed

### Black-Litterman Optimization
- **Why**: Requires subjective "views", unstable
- **Alternative**: Use HRP instead (Agent 13)

### DCC-GARCH Correlation Models
- **Why**: Overly complex for Polymarket
- **Alternative**: Simple rolling Pearson correlation (Agent 11)

---

## 📞 Questions Before Implementation

### Data Requirements
1. Do we have 7+ days of hourly price snapshots stored?
2. Do we store historical signals in the database?
3. How do we define "exit" for a trade (resolution, manual close, stop loss)?

### System Capacity
4. What's the current average number of active positions?
5. What's the target bankroll size (now and in 6 months)?
6. Do we have bandwidth to implement 3 agents over 6-8 weeks?

### Decision Criteria
7. Should correlation adjustment be hard constraint (reject trades) or soft (log warnings)?
8. Should we use SQLite or in-memory cache for price history?
9. What's the minimum IC to keep a strategy active? (suggest 0.05)

---

## 📚 Documentation Cross-References

### Related to Risk Management
- `docs/KELLY_BET_SIZING.md` - Current Kelly implementation
- `PROMPTS/AGENT_RISK_MANAGEMENT.md` - CRO agent prompt

### Related to Strategy Framework
- `docs/STRATEGY_FRAMEWORK_API.md` - Strategy API
- `docs/STRATEGY_QUICKSTART.md` - Strategy quick start
- `src/polytrader/signals/polymarket/strategies/strategy_registry.py` - Registry implementation

### Related to Competitive Analysis
- `docs/COMPETITIVE_ANALYSIS_IMPLEMENTATION.md` - Full competitive analysis
- `PROMPTS/AGENTS/README_COMPETITIVE_ENHANCEMENTS.md` - Quick reference

---

## 🎉 Summary

**Created**: 6 new files (4 agent prompts + 2 guides)  
**Total Agent Prompts**: 9 (covering alpha generation, risk management, portfolio optimization)  
**Priority**: Build Agents 11 & 12 first (critical risk management)  
**Expected Impact**: 40% drawdown reduction, 33% Sharpe improvement  
**Timeline**: 6-11 weeks for core implementation  

**Ready to implement!** Start with Agent 11 (Correlation-Aware Position Sizing).
