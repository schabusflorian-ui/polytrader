# Agent Prompt Index

**Master index of all agent prompts for Polytrader system development.**

Last updated: 2026-01-19

---

## 🎯 Current Focus: Cross-Platform Arbitrage & Microstructure

### Recently Completed
- ✅ **Agent 15**: Microstructure & Strategy Enhancement (implemented & tested)
- ✅ **Agent 17**: Unified Signals Framework
- ✅ **Agent 18**: UMA Resolution Intelligence
- ✅ **Agent 19**: Cross-Platform Arbitrage (prompt ready)

### Previously Completed
- ✅ **Agent 10**: Edge Estimation (comprehensive, practitioner-focused)
- ✅ **Agent 11**: Correlation-Aware Position Sizing
- ✅ **Agent 12**: Signal Validation & Strategy Selection
- ✅ **Agent 13**: Portfolio Construction & HRP
- ✅ **Agent 14**: Factor Analysis Framework

---

## 📋 All Agent Prompts (19 Total)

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

### Cross-Platform Strategies & Arbitrage

#### Agent 16: Alternative Data Engineering
**File**: `AGENT_16_ALT_DATA_ENGINEERING.md`  
**Priority**: 🟡 MEDIUM  
**What**: Integrate Kalshi data and cross-platform intelligence  
**Status**: Prompt ready, partially implemented

#### Agent 17: Unified Signals Framework
**File**: `AGENT_17_UNIFIED_SIGNALS.md`  
**Priority**: 🔴 HIGH  
**What**: Composite signal generation fusing multiple sources with confidence scores  
**Status**: Prompt ready, not implemented

#### Agent 18: UMA Resolution Intelligence
**File**: `AGENT_18_UMA_RESOLUTION_INTELLIGENCE.md`  
**Priority**: 🟡 MEDIUM  
**What**: Extract intelligence from UMA resolution process and disputes  
**Status**: Prompt ready, not implemented

#### Agent 19: Cross-Platform Arbitrage
**File**: `AGENT_19_CROSS_PLATFORM_ARBITRAGE.md`  
**Priority**: 🔴 HIGH (Revenue Generating)  
**Effort**: 2-3 weeks  
**What**: Execute cross-platform arbitrage between Polymarket and Kalshi using intelligent routing  
**Strategy Types**:
- Signal-Only (>25% differential): Trade PM only, use Kalshi as signal
- Hybrid (15-25%): 80% PM, 20% Kalshi hedge
- True Arbitrage (12-15%): Full hedge both sides
**Expected Impact**: 15-20% monthly returns when optimized  
**Status**: ✅ Prompt ready (production-ready)  
**Key Innovation**: Avoids Kalshi's 7% fees by using it as "smart money" signal  
**Dependencies**: Verified market matches, real-time price feeds, signal detection already built

---

### Microstructure & Advanced Strategies

#### Agent 15: Microstructure & Strategy Enhancement
**File**: `AGENT_15_MICROSTRUCTURE_STRATEGY_ENHANCEMENT.md`  
**Priority**: 🟢 COMPLETE  
**Effort**: 2-3 weeks  
**What**: Enhanced orderbook analysis with microstructure strategies (imbalance reversion, informed flow)  
**Status**: ✅ IMPLEMENTED & TESTED (53/53 tests passing)  
**Delivered**:
- Enhanced OrderbookAnalyzer with liquidity events, market impact, flow toxicity
- Two new strategies: ImbalanceReversionStrategy, InformedFlowFollowingStrategy
- Strategy comparison framework with live backtesting
- 7 new microstructure factors
- Visualization utilities

---

### Implementation Guides
- `README_COMPETITIVE_ENHANCEMENTS.md` - Quick reference for competitive analysis fixes
- `README_RISK_PORTFOLIO_AGENTS.md` - Detailed guide for Agents 11-14 implementation

### Analysis Documents
- `docs/COMPETITIVE_ANALYSIS_IMPLEMENTATION.md` - Full competitive analysis and roadmap

---

## 📊 Implementation Roadmap (Updated for Revenue Focus)

### Phase 0: Revenue Generation (Weeks 1-3) 🚀 NEW PRIORITY
**Goal**: Generate revenue through cross-platform arbitrage

1. **Agent 19**: Cross-Platform Arbitrage
   - Week 1: Build opportunity scanner, strategy router, risk validators
   - Week 2: Build execution engine, position manager, performance tracker
   - Week 3: Paper trade → small live positions → scale up
   
**Success Criteria**:
- ✅ Detect 5+ arbitrage opportunities per day
- ✅ Execute trades with <2% slippage
- ✅ 70%+ win rate on signal-only trades
- ✅ 5-10% monthly returns in first month
- ✅ 15-20% monthly returns by month 3

---

### Phase 1: Critical Risk Management (Weeks 4-6)
**Goal**: Prevent portfolio blow-ups and improve capital allocation

1. **Agent 11**: Correlation-Aware Position Sizing
   - Week 4: Build correlation manager, adjust Kelly engine
   - Week 5: Backtest and tune variance thresholds
   - Week 6: Deploy with paper trading, then live

2. **Agent 12**: Signal Validation & Strategy Selection
   - (Parallel with Agent 11)
   - Build IC calculator, strategy selector
   - Integrate with backtest framework
   - Deploy daily IC monitoring

**Success Criteria**:
- ✅ Max drawdown reduced by 30%
- ✅ Portfolio variance < (0.25 Kelly)²
- ✅ Only strategies with IC > 0.05 are active

---

### Phase 2: Signal Quality Enhancement (Weeks 7-9)
**Goal**: Improve signal quality and unify signal sources

3. **Agent 17**: Unified Signals Framework
   - Week 7-8: Build signal registry, fusion engine
   - Week 9: Deploy composite signals

**Success Criteria**:
- ✅ Composite signals outperform individual signals
- ✅ False positive rate reduced by 30%
- ✅ Signal confidence scores are well-calibrated

---

### Phase 3: Edge Estimation & Portfolio (Weeks 10-12)
**Goal**: Robust edge estimation and portfolio optimization

4. **Agent 10**: Edge Estimation
   - Week 10: Build core components (probability calibration, cost modeling)
   - Week 11: Add monitoring, integrate with Kelly engine

5. **Agent 13**: Portfolio Construction & HRP
   - Week 12: Build HRP engine, deploy

**Success Criteria**:
- ✅ Edge estimates incorporate costs and uncertainty
- ✅ Portfolio Sharpe ratio > 1.5
- ✅ HRP outperforms equal-weight baseline

---

### Phase 4: Market Intelligence (Weeks 13-16) - Optional
**Goal**: Extract more alpha from market microstructure

6. **Agent 06**: Order Book Intelligence (Week 13)
7. **Agent 07**: Market Efficiency Scoring (Week 14)
8. **Agent 08**: Time Decay Strategy (Week 15)
9. **Agent 09**: Trader Intelligence (Week 16)

**Decision Point**: Only proceed if Phases 0-3 show strong results

---

### Phase 5: Alternative Data & Intelligence (Weeks 17-18) - Optional
**Goal**: Leverage UMA and cross-platform data

10. **Agent 18**: UMA Resolution Intelligence (Week 17)
11. **Agent 16**: Alternative Data Engineering (Week 18)

**Success Criteria**:
- ✅ Early detection of resolution risks
- ✅ Cross-platform data improves signals

---

### Phase 6: Risk Assessment (Week 19) - Before Scaling Beyond $100k
**Goal**: Understand tail risks and prepare for crises

12. **Agent 15**: Stress Testing & Scenario Analysis
   - Build stress test framework (3-5 days)
   - Run on portfolio, document worst-case scenarios

**Success Criteria**:
- ✅ Know worst-case portfolio loss (<60%)
- ✅ Identified positions that cannot be exited in crisis
- ✅ Contingency plans for operational failures

---

### Phase 7: Exploratory (Week 20+) - Optional
**Goal**: Advanced analytics and research

13. **Agent 14**: Factor Analysis (if 50+ markets)
14. **Agent 16**: Adaptive Regime Detection (if clear regimes observed)

---

## 🚀 Quick Start: What to Build First

### For Revenue Generation (Start Here!) 💰
**Agent 19: Cross-Platform Arbitrage** is the #1 priority:
- ✅ Infrastructure already built (market matching, signal detection)
- ✅ Clear revenue path (15-20% monthly returns)
- ✅ Production-ready prompt
- ✅ 2-3 week implementation
- ✅ Can start with small positions and scale

**Why start here?**
1. Generates revenue immediately
2. Validates the trading infrastructure
3. Builds confidence in the system
4. Funds further development
5. Lower risk than pure directional strategies

### For Risk Management (Build After Revenue)
Once Agent 19 is generating revenue (4-6 weeks):
- Agent 11: Correlation-Aware Position Sizing
- Agent 12: Signal Validation
- Agent 10: Edge Estimation

This sequence maximizes early returns while building proper risk controls as you scale.

---

## 🎯 Priority Matrix

### Must Build (Revenue Generating)
1. 🔴 **Agent 19**: Cross-Platform Arbitrage (15-20% monthly returns expected)
2. 🔴 **Agent 17**: Unified Signals Framework (improve signal quality)

### Must Build (Risk Management - Before Scaling Beyond $10k)
3. 🔴 **Agent 11**: Correlation-Aware Position Sizing
4. 🔴 **Agent 12**: Signal Validation & Strategy Selection
5. 🔴 **Agent 10**: Edge Estimation

### Should Build (Before Scaling Beyond $50k)
6. 🟡 **Agent 13**: Portfolio Construction & HRP
7. 🟡 **Agent 18**: UMA Resolution Intelligence
8. 🟡 **Agent 16**: Alternative Data Engineering

### Nice to Have (If Resources Available)
9. 🟡 **Agent 06**: Order Book Intelligence
10. 🟡 **Agent 07**: Market Efficiency Scoring
11. 🟡 **Agent 08**: Time Decay Strategy
12. 🟡 **Agent 15**: Stress Testing (before scaling beyond $100k)

### Exploratory (Low Priority)
13. 🟢 **Agent 09**: Trader Intelligence
14. 🟢 **Agent 14**: Factor Analysis (only if 50+ markets)
15. 🟢 **Agent 16**: Regime Detection (only if clear regimes observed)

---

## 📈 Expected Cumulative Impact

### After Agent 19 (Cross-Platform Arbitrage) 🚀 NEW
- Monthly returns: 0% → 15-20%
- Win rate: N/A → 70%+ (signal-only), 100% (true arbitrage)
- Revenue: Immediate and consistent
- Risk: Moderate (with proper controls)
- Capital efficiency: High (quick turnover)

### After Agent 17 (Unified Signals)
- Signal quality: 20-30% improvement
- False positives: -30% reduction
- Sharpe ratio: +0.3 to +0.5
- Strategy coordination: Improved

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

**Total Agents**: 19 prompts created  
**Implemented**: 1 (Agent 15 - Microstructure)  
**Critical (must build)**: 6 (Agents 10, 11, 12, 17, 19)  
**Medium priority**: 8 (Agents 6, 7, 8, 13, 15, 16, 18)  
**Low priority**: 3 (Agents 9, 14, 16-regime)  
**Status**: 1 complete, 18 ready for implementation

**Recommended next steps (Revised for Revenue Focus)**:
1. 🚀 **Start with Agent 19** (Cross-Platform Arbitrage) - Revenue generating, 15-20% monthly returns
2. 🚀 **Then Agent 17** (Unified Signals) - Improves all strategies
3. **Risk Management** (Before scaling):
   - Agent 11 (Correlation-Aware Position Sizing)
   - Agent 12 (Strategy Selection)
   - Agent 10 (Edge Estimation)
4. **Portfolio Optimization**:
   - Agent 13 (HRP)
5. **Alternative Data**:
   - Agent 18 (UMA Intelligence)
   - Agent 16 (Alt Data Engineering)
6. **Market Intelligence** (If needed):
   - Agents 6-9
7. **Stress Testing** before scaling beyond $100k (Agent 15)

**Estimated timeline**:
- Agent 19: 2-3 weeks (priority #1 - revenue)
- Agent 17: 2-3 weeks (priority #2 - signal quality)
- Risk Management (10-13): 6-11 weeks
- Total for revenue + risk: 10-17 weeks
