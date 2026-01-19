# Agent Prompt Index

**Master index of all agent prompts for Polytrader system development.**

Last updated: 2026-01-17

---

## 🎯 Current Focus: Edge Estimation & Risk Management

### Recently Completed
- ✅ **Agent 10**: Edge Estimation (comprehensive, practitioner-focused)
- ✅ **Agent 11**: Correlation-Aware Position Sizing
- ✅ **Agent 12**: Signal Validation & Strategy Selection
- ✅ **Agent 13**: Portfolio Construction & HRP
- ✅ **Agent 14**: Factor Analysis Framework

---

## 📋 All Agent Prompts (11 Total)

### Alpha Generation (Market Intelligence)

#### Agent 06: Order Book Intelligence
**File**: `AGENT_06_ORDERBOOK_INTELLIGENCE.md`  
**Priority**: 🟡 MEDIUM  
**What**: Extract alpha from order book microstructure (bid-ask imbalance, depth analysis)  
**Status**: Prompt ready, not implemented  

#### Agent 07: Market Efficiency Scoring
**File**: `AGENT_07_MARKET_EFFICIENCY.md`  
**Priority**: 🟡 MEDIUM  
**What**: Detect bot-dominated and inefficient markets to avoid or exploit  
**Status**: Prompt ready, not implemented

#### Agent 08: Time Decay Strategy
**File**: `AGENT_08_TIME_DECAY_STRATEGY.md`  
**Priority**: 🟡 MEDIUM  
**What**: Model price convergence patterns near expiry, optimize entry/exit timing  
**Status**: Prompt ready, not implemented

#### Agent 09: Trader Intelligence
**File**: `AGENT_09_TRADER_INTELLIGENCE.md`  
**Priority**: 🟢 LOW  
**What**: Track informed traders and use their behavior as supplementary signal  
**Status**: Prompt ready, not implemented

---

### Edge Estimation & Bet Sizing

#### Agent 10: Edge Estimation
**File**: `AGENT_10_EDGE_ESTIMATION.md`  
**Priority**: 🔴 CRITICAL  
**What**: Robust edge estimation for Kelly bet sizing using practitioner-first approach  
**Status**: Prompt ready, not implemented  
**Key features**:
- Tiered data approach (internal first, external only if needed)
- Conservative probability calibration
- Transaction cost modeling
- Uncertainty quantification
- Real-time edge monitoring

---

### Risk Management & Portfolio Optimization

#### Agent 11: Correlation-Aware Position Sizing
**File**: `AGENT_11_CORRELATION_POSITION_SIZING.md`  
**Priority**: 🔴 CRITICAL  
**Effort**: 1 week  
**What**: Adjust Kelly sizing based on portfolio correlations to prevent blow-ups  
**Expected Impact**: 30% drawdown reduction  
**Status**: Prompt ready, not implemented

#### Agent 12: Signal Validation & Strategy Selection
**File**: `AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md`  
**Priority**: 🔴 CRITICAL  
**Effort**: 1-1.5 weeks  
**What**: IC analysis to measure strategy predictive power and auto-disable losers  
**Expected Impact**: Better capital allocation to winning strategies  
**Status**: Prompt ready, not implemented

#### Agent 13: Portfolio Construction & HRP
**File**: `AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md`  
**Priority**: 🟡 MEDIUM  
**Effort**: 1 week  
**What**: Hierarchical Risk Parity for diversified portfolio construction  
**Expected Impact**: 15%+ drawdown reduction, better diversification  
**Status**: Prompt ready, not implemented

#### Agent 14: Factor Analysis Framework
**File**: `AGENT_14_FACTOR_ANALYSIS.md`  
**Priority**: 🟢 LOW (Exploratory)  
**Effort**: 1-2 weeks  
**What**: Discover common risk factors and measure portfolio exposures  
**Expected Impact**: Uncertain - research project  
**Status**: Prompt ready, not implemented  
**Note**: Only build if you have 50+ diverse markets

---

### Risk Assessment & Adaptive Trading

#### Agent 15: Stress Testing & Scenario Analysis
**File**: `AGENT_15_STRESS_TESTING.md`  
**Priority**: 🟡 MEDIUM  
**Effort**: 4-5 days  
**What**: Test portfolio resilience under extreme conditions (market crashes, liquidity crises, operational failures)  
**Expected Impact**: Know worst-case losses, have contingency plans  
**Status**: Prompt ready, not implemented  
**When to build**: After core risk management (Agents 11-13), before scaling beyond $100k

#### Agent 16: Adaptive Regime Detection
**File**: `AGENT_16_REGIME_DETECTION.md`  
**Priority**: 🟢 LOW (Exploratory)  
**Effort**: 1-2 weeks  
**What**: Detect market regime changes using HMM, adapt strategies to current regime  
**Expected Impact**: Uncertain - exploratory research  
**Status**: Prompt ready, not implemented  
**When to build**: ONLY if you observe clear regime changes in 2+ years of data

---

### Implementation Guides
- `README_COMPETITIVE_ENHANCEMENTS.md` - Quick reference for competitive analysis fixes
- `README_RISK_PORTFOLIO_AGENTS.md` - Detailed guide for Agents 11-14 implementation

### Analysis Documents
- `docs/COMPETITIVE_ANALYSIS_IMPLEMENTATION.md` - Full competitive analysis and roadmap

---

## 📊 Implementation Roadmap

### Phase 1: Critical Risk Management (Weeks 1-3)
**Goal**: Prevent portfolio blow-ups and improve capital allocation

1. **Agent 11**: Correlation-Aware Position Sizing
   - Week 1: Build correlation manager, adjust Kelly engine
   - Week 2: Backtest and tune variance thresholds
   - Week 3: Deploy with paper trading, then live

2. **Agent 12**: Signal Validation & Strategy Selection
   - Week 1: Build IC calculator, strategy selector
   - Week 2: Integrate with backtest framework
   - Week 3: Deploy daily IC monitoring

**Success Criteria**:
- ✅ Max drawdown reduced by 30%
- ✅ Portfolio variance < (0.25 Kelly)²
- ✅ Only strategies with IC > 0.05 are active

---

### Phase 2: Edge Estimation (Weeks 4-5)
**Goal**: Robust edge estimation for Kelly bet sizing

3. **Agent 10**: Edge Estimation
   - Week 4: Build core components (probability calibration, cost modeling)
   - Week 5: Add monitoring, integrate with Kelly engine

**Success Criteria**:
- ✅ Edge estimates incorporate costs and uncertainty
- ✅ Probability calibration reduces overconfidence
- ✅ Kelly sizes are more conservative and accurate

---

### Phase 3: Portfolio Optimization (Weeks 6-7)
**Goal**: Better diversification and portfolio construction

4. **Agent 13**: Portfolio Construction & HRP
   - Week 6: Build HRP engine, optimizer service
   - Week 7: Backtest, deploy with rebalancing

**Success Criteria**:
- ✅ Portfolio Sharpe ratio > 1.5
- ✅ No category exceeds 40% exposure
- ✅ HRP outperforms equal-weight baseline

---

### Phase 4: Market Intelligence (Weeks 8-11) - Optional
**Goal**: Extract more alpha from market microstructure

5. **Agent 06**: Order Book Intelligence (Week 8)
6. **Agent 07**: Market Efficiency Scoring (Week 9)
7. **Agent 08**: Time Decay Strategy (Week 10)
8. **Agent 09**: Trader Intelligence (Week 11)

**Decision Point**: Only proceed if Phases 1-3 show strong results

---

### Phase 5: Risk Assessment (Weeks 12-13) - Optional
**Goal**: Understand tail risks and prepare for crises

9. **Agent 15**: Stress Testing & Scenario Analysis
   - Week 12: Build stress test framework (3-5 days)
   - Run on portfolio, document worst-case scenarios

**Success Criteria**:
- ✅ Know worst-case portfolio loss (<60%)
- ✅ Identified positions that cannot be exited in crisis
- ✅ Contingency plans for operational failures

---

### Phase 6: Exploratory (Week 14+) - Optional
**Goal**: Advanced analytics and research

10. **Agent 14**: Factor Analysis (if 50+ markets)
11. **Agent 16**: Adaptive Regime Detection (if clear regimes observed)

---

## 🎯 Priority Matrix

### Must Build (Before Scaling Beyond $10k)
1. 🔴 **Agent 11**: Correlation-Aware Position Sizing
2. 🔴 **Agent 12**: Signal Validation & Strategy Selection
3. 🔴 **Agent 10**: Edge Estimation

### Should Build (Before Scaling Beyond $50k)
4. 🟡 **Agent 13**: Portfolio Construction & HRP

### Nice to Have (If Resources Available)
5. 🟡 **Agent 06**: Order Book Intelligence
6. 🟡 **Agent 07**: Market Efficiency Scoring
7. 🟡 **Agent 08**: Time Decay Strategy
8. 🟡 **Agent 15**: Stress Testing (before scaling beyond $100k)

### Exploratory (Low Priority)
9. 🟢 **Agent 09**: Trader Intelligence
10. 🟢 **Agent 14**: Factor Analysis (only if 50+ markets)
11. 🟢 **Agent 16**: Regime Detection (only if clear regimes observed)
10. 🟡 **Agent 15**: Stress Testing & Scenario Analysis
11. 🟢 **Agent 16**: Adaptive Regime Detection

---

## 📈 Expected Cumulative Impact

### After Agent 11 (Correlation)
- Max drawdown: -50% → -35% (30% reduction)
- Portfolio variance: Controlled
- Risk: Concentration risk mitigated

### After Agent 12 (Strategy Selection)
- Sharpe ratio: 1.2 → 1.5 (25% improvement)
- Portfolio efficiency: Only profitable strategies active
- Risk: Strategy overfitting mitigated

### After Agent 10 (Edge Estimation)
- Kelly sizes: More conservative and accurate
- Risk: Overconfidence mitigated
- Edge: Better cost-adjusted estimates

### After Agent 13 (HRP)
- Max drawdown: -35% → -30% (additional 15% reduction)
- Diversification: Improved across categories
- Risk: Category concentration mitigated

### After Agents 6-8 (Market Intelligence)
- Alpha generation: 10-20% improvement
- Win rate: 52% → 55%
- Risk: Market microstructure risk mitigated

---

## 🔧 Technical Dependencies

```
Price History Store
  ↓
Agent 11 (Correlation) → Agent 13 (HRP)
  ↓                         ↓
Agent 12 (IC Analysis) → Portfolio Optimizer
  ↓
Agent 10 (Edge Estimation) → Kelly Engine
  ↓
Trade Execution

Optional branches:
Agent 06 (Order Book) → Signal Engine
Agent 07 (Market Efficiency) → Market Filter
Agent 08 (Time Decay) → Signal Engine
Agent 09 (Trader Intelligence) → Signal Engine
Agent 14 (Factors) → Analytics Dashboard
```

---

## 📝 Implementation Checklist

### Before Starting Any Agent
- [ ] Read the agent prompt thoroughly
- [ ] Review dependencies (other agents, data requirements)
- [ ] Confirm data availability (price history, signals, etc.)
- [ ] Set success metrics upfront
- [ ] Plan phased rollout (build → backtest → paper trade → live)

### During Implementation
- [ ] Build core components with unit tests
- [ ] Integrate with existing system
- [ ] Run backtest validation
- [ ] Deploy to paper trading
- [ ] Monitor for 1-2 weeks
- [ ] Tune parameters based on live data

### After Deployment
- [ ] Monitor success metrics
- [ ] Document lessons learned
- [ ] Update prompts with real-world insights
- [ ] Share results with team

---

## 🚫 What NOT to Build (Yet)

These were considered and now have prompts created:

### Stress Testing ✅ PROMPT CREATED
- **Status**: Agent 15 prompt ready (`AGENT_15_STRESS_TESTING.md`)
- **When to build**: After Agents 11-13, before scaling beyond $100k
- **Priority**: 🟡 MEDIUM (tail risk assessment)
- **Effort**: 4-5 days

### Regime Detection ✅ PROMPT CREATED
- **Status**: Agent 16 prompt ready (`AGENT_16_REGIME_DETECTION.md`)  
- **When to build**: Only if clear regime changes observed in 2+ years of data
- **Priority**: 🟢 LOW (exploratory)
- **Effort**: 1-2 weeks
- **Note**: May not be useful for Polymarket - validate first

### External Data Integration
- **Reason**: Edge estimation should prioritize Polymarket data first
- **When to revisit**: After Agent 10 is deployed and validated

---

## 📚 Related Documentation

### Architecture & Design
- `ARCHITECTURE.md` - Overall system architecture
- `docs/CODE_ORGANIZATION.md` - Code organization principles
- `docs/DESIGN_PATTERNS.md` - Design patterns used

### Strategy Development
- `docs/STRATEGY_DEVELOPMENT.md` - Strategy framework guide
- `docs/STRATEGY_FRAMEWORK_API.md` - API documentation
- `docs/STRATEGY_QUICKSTART.md` - Quick start guide

### Risk Management
- `docs/KELLY_BET_SIZING.md` - Kelly criterion implementation
- `PROMPTS/AGENT_RISK_MANAGEMENT.md` - Risk management agent (CRO role)

---

## 🤝 Contributing

When adding new agent prompts:

1. **Follow the template** from Agent 10 (practitioner-first approach)
2. **Include clear success metrics** (quantifiable, measurable)
3. **Provide implementation estimates** (realistic, not optimistic)
4. **Specify dependencies** (data, other agents, external services)
5. **Add to this index** with priority and status
6. **Update the roadmap** if changing priorities

---

## 📞 Questions?

Before implementing any agent, confirm:

1. **Data availability**: Do we have the required data?
2. **Bankroll size**: Is this appropriate for current scale?
3. **Team capacity**: Do we have bandwidth for this?
4. **ROI expectation**: What's the expected impact?
5. **Maintenance cost**: Who will monitor and maintain this?

---

## Summary

**Total Agents**: 11 prompts created  
**Critical (must build)**: 3 (Agents 10, 11, 12)  
**Medium priority**: 5 (Agents 6, 7, 8, 13, 15)  
**Low priority**: 3 (Agents 9, 14, 16)

**Recommended next steps**:
1. Start with Agent 11 (Correlation-Aware Position Sizing)
2. Parallel implementation of Agent 12 (Strategy Selection)
3. Deploy Agent 10 (Edge Estimation)
4. Then Agent 13 (HRP)
5. Evaluate results before proceeding to Agents 6-9
6. Build Agent 15 (Stress Testing) before scaling beyond $100k
7. Agents 14 & 16 are exploratory - only if validated as useful

**Estimated timeline**: 6-11 weeks for core implementation (Agents 10-13)
