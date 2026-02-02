# All Agent Prompts - Quick Reference Table

**Complete overview of all 11 agent prompts for Polytrader**

Last updated: 2026-01-29

---

## Priority & Timeline Matrix

| # | Agent Name | Priority | Effort | Build When | Expected Impact |
|---|------------|----------|--------|------------|-----------------|
| 11 | Correlation-Aware Position Sizing | 🔴 CRITICAL | 1 week | Week 1-3 | 30% drawdown reduction |
| 12 | Signal Validation & Strategy Selection | 🔴 CRITICAL | 1-1.5 weeks | Week 1-3 | Better capital allocation |
| 10 | Edge Estimation | 🔴 CRITICAL | 2 weeks | Week 4-5 | More accurate Kelly sizing |
| 13 | Portfolio Construction & HRP | 🟡 MEDIUM | 1 week | Week 6-8 | 15% drawdown reduction |
| 15 | Stress Testing & Scenario Analysis | 🟡 MEDIUM | 4-5 days | Week 12-13 | Know tail risks |
| 06 | Order Book Intelligence | 🟡 MEDIUM | 1 week | Week 8-11 | 10-20% alpha improvement |
| 07 | Market Efficiency Scoring | 🟡 MEDIUM | 1 week | Week 8-11 | Avoid bot-dominated markets |
| 08 | Time Decay Strategy | 🟡 MEDIUM | 1 week | Week 8-11 | Better entry/exit timing |
| 08 (Universa) | Universa Tail Risk | — | — | — | Agent name in code: `universa_tail_risk` (distinct from `agent_08` = Time Decay) |
| 09 | Trader Intelligence | 🟢 LOW | 1 week | Week 11+ | Copy informed traders |
| 14 | Factor Analysis Framework | 🟢 LOW | 1-2 weeks | Optional | Risk attribution (exploratory) |
| 16 | Adaptive Regime Detection | 🟢 LOW | 1-2 weeks | Optional | Adaptive trading (exploratory) |

---

## By Category

### 🛡️ Risk Management & Position Sizing (Critical)
| Agent | File | What It Does | Build When |
|-------|------|--------------|------------|
| 11 | `AGENT_11_CORRELATION_POSITION_SIZING.md` | Adjust Kelly sizing based on portfolio correlations | Before $10k bankroll |
| 12 | `AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md` | IC analysis to validate strategies, auto-disable losers | After 3+ strategies |
| 10 | `AGENT_10_EDGE_ESTIMATION.md` | Robust edge estimation with cost modeling | Before live trading |
| 13 | `AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md` | Hierarchical Risk Parity for diversified portfolios | Before $50k bankroll |
| 15 | `AGENT_15_STRESS_TESTING.md` | Test portfolio resilience under extreme conditions | Before $100k bankroll |

### 📊 Alpha Generation (Market Intelligence)
| Agent | File | What It Does | Build When |
|-------|------|--------------|------------|
| 06 | `AGENT_06_ORDERBOOK_INTELLIGENCE.md` | Extract alpha from order book microstructure | After core risk management |
| 07 | `AGENT_07_MARKET_EFFICIENCY.md` | Detect and avoid bot-dominated markets | After core risk management |
| 08 | `AGENT_08_TIME_DECAY_STRATEGY.md` | Model price convergence patterns near expiry | After core risk management |
| 09 | `AGENT_09_TRADER_INTELLIGENCE.md` | Track informed traders, use as supplementary signal | Optional |

### 🔬 Analytics & Research (Exploratory)
| Agent | File | What It Does | Build When |
|-------|------|--------------|------------|
| 14 | `AGENT_14_FACTOR_ANALYSIS.md` | Discover common risk factors, measure portfolio exposures | Only if 50+ markets |
| 16 | `AGENT_16_REGIME_DETECTION.md` | Detect market regimes using HMM, adapt strategies | Only if clear regimes |

---

## Dependencies

```
Data Layer (Price History, Signals, Outcomes)
    ↓
Agent 11 (Correlation) ─────────┐
    ↓                           ↓
Agent 12 (IC Analysis)      Agent 13 (HRP) ─────┐
    ↓                           ↓                ↓
Agent 10 (Edge Estimation)  Rebalancing     Agent 15 (Stress Testing)
    ↓                           ↓
Kelly Engine ────────────→ Trade Execution
    ↑
    └── Agents 6-9 (Alpha Generation) ──→ Signal Engine

Optional Research Branch:
Agent 14 (Factors) ──→ Analytics Dashboard
Agent 16 (Regimes) ──→ Adaptive Strategy Selection
```

---

## Effort & Resource Requirements

### Quick Wins (< 1 week)
- Agent 15: Stress Testing (4-5 days)

### Standard (1-1.5 weeks)
- Agent 11: Correlation Position Sizing
- Agent 12: IC Analysis & Strategy Selection
- Agent 13: Portfolio Construction & HRP
- Agents 6-9: Alpha Generation (each)

### Research Projects (1-2 weeks)
- Agent 10: Edge Estimation (2 weeks - comprehensive)
- Agent 14: Factor Analysis (1-2 weeks - exploratory)
- Agent 16: Regime Detection (1-2 weeks - exploratory)

### Total Timeline
- **Core Risk Management (11-13)**: 6-8 weeks (if parallel)
- **Edge Estimation (10)**: 2 weeks
- **Stress Testing (15)**: 5 days
- **Alpha Generation (6-9)**: 4 weeks (if sequential)
- **Exploratory (14, 16)**: 2-4 weeks (optional)

**Total: 3-4 months for complete system**

---

## Build Order Recommendation

### Phase 1: Critical Risk Management (Weeks 1-5)
1. ✅ Agent 11: Correlation (Week 1-3)
2. ✅ Agent 12: IC Analysis (Week 1-3, parallel with 11)
3. ✅ Agent 10: Edge Estimation (Week 4-5)

**Gate**: Must pass before Phase 2
- Max drawdown reduced by 30%
- Only strategies with IC > 0.05 active
- Edge estimates conservative and accurate

### Phase 2: Portfolio Optimization (Weeks 6-8)
4. ✅ Agent 13: HRP (Week 6-8)

**Gate**: Must pass before Phase 3
- Portfolio Sharpe > 1.5
- Diversified across categories
- No category >40% exposure

### Phase 3: Tail Risk Assessment (Week 12-13)
5. ✅ Agent 15: Stress Testing (Week 12, 4-5 days)

**Gate**: Must pass before scaling beyond $100k
- Know worst-case loss (<60%)
- Contingency plans documented
- Weekly stress tests running

### Phase 4: Alpha Generation (Weeks 8-11, Optional)
6. Agent 06: Order Book Intelligence
7. Agent 07: Market Efficiency Scoring
8. ✅ Agent 08: Time Decay Strategy *(EntryTimingOptimizer + TradePlanner integration)*
9. Agent 09: Trader Intelligence

**Gate**: Only proceed if Phase 1-3 show strong results

### Phase 5: Exploratory (Week 14+, Optional)
10. Agent 14: Factor Analysis (only if 50+ markets)
11. Agent 16: Regime Detection (only if clear regimes)

**No gate**: Pure research, can be abandoned

---

## Success Metrics Summary

| Agent | Key Metric | Target |
|-------|------------|--------|
| 11 | Portfolio variance | < (0.25 Kelly)² |
| 11 | Max correlated positions | ≤ 3 with corr > 0.7 |
| 12 | Strategy IC | All active strategies IC > 0.05 |
| 12 | Portfolio Sharpe | > 1.5 |
| 10 | Edge estimate accuracy | Within 20% of realized edge |
| 10 | Kelly sizing | More conservative than naive |
| 13 | Category diversification | No category > 40% |
| 13 | Portfolio variance | 20% reduction vs baseline |
| 15 | Worst-case loss | Known & < 60% |
| 15 | Liquidity risk | Identified stuck positions |
| 06 | Win rate | +3-5% from order book signals |
| 07 | False positives | Avoid >70% of bot markets |
| 08 | Entry/exit timing | +5-10% from optimal timing |
| 09 | Trader tracking | Follow >10 informed traders |
| 14 | Factor R² | Factors explain >30% variance |
| 16 | Regime stability | <1 regime change per month |

---

## Key Differentiators

### What Makes This Different from Academic Research?

**✅ Practitioner-First Approach:**
- Simple, robust methods that work in practice
- Conservative defaults and safety-first philosophy
- Clear success metrics (quantifiable, measurable)
- Phased rollout (build → backtest → paper trade → live)

**❌ What We Avoid:**
- Overly complex models (DCC-GARCH, Black-Litterman, etc.)
- External data dependencies (use Polymarket data first)
- Optimization without constraints (leads to extreme weights)
- Black-box approaches (everything must be interpretable)

### Philosophy

> "We don't want to increase complexity if it doesn't lead to better results."  
> — User feedback that shaped all prompts

**Core Principles:**
1. **Validate before building**: Manual inspection first, automation second
2. **Conservative by default**: Better to miss opportunities than blow up
3. **Measure everything**: If it's not measurable, don't build it
4. **Iterate rapidly**: Build minimum viable version, deploy, improve
5. **Fail fast**: If something doesn't work, shelve it and move on

---

## Decision Trees

### Should I Build Agent 15 (Stress Testing)?
```
START
  ↓
Portfolio value?
  ├─ < $10k → SKIP (not worth effort yet)
  ├─ $10k-$50k → OPTIONAL (if time available)
  └─ > $50k → BUILD (critical for scaling)
```

### Should I Build Agent 16 (Regime Detection)?
```
START
  ↓
Do you have 2+ years of data?
  ├─ NO → SKIP
  └─ YES
      ↓
      Have you manually inspected charts?
        ├─ NO → Inspect first, then decide
        └─ YES
            ↓
            Do you see clear regime changes?
              ├─ NO → SKIP (may be noise)
              └─ YES
                  ↓
                  Does strategy performance vary by period?
                    ├─ NO → SKIP (regimes don't matter)
                    └─ YES → BUILD (might be useful)
```

---

## Files Overview

### Agent Prompts (11 files)
```
PROMPTS/AGENTS/
├── AGENT_06_ORDERBOOK_INTELLIGENCE.md
├── AGENT_07_MARKET_EFFICIENCY.md
├── AGENT_08_TIME_DECAY_STRATEGY.md
├── AGENT_09_TRADER_INTELLIGENCE.md
├── AGENT_10_EDGE_ESTIMATION.md
├── AGENT_11_CORRELATION_POSITION_SIZING.md
├── AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md
├── AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md
├── AGENT_14_FACTOR_ANALYSIS.md
├── AGENT_15_STRESS_TESTING.md
└── AGENT_16_REGIME_DETECTION.md
```

### Supporting Documentation (5 files)
```
PROMPTS/AGENTS/
├── INDEX.md                                    # Master index
├── README_COMPETITIVE_ENHANCEMENTS.md          # Competitive analysis quick ref
├── README_RISK_PORTFOLIO_AGENTS.md             # Agents 11-14 implementation guide
├── SESSION_SUMMARY_2026_01_17.md               # Original session summary
└── SESSION_SUMMARY_STRESS_REGIME_2026_01_17.md # Stress testing & regime session
```

### This File
```
PROMPTS/AGENTS/
└── QUICK_REFERENCE_TABLE.md                    # This file
```

---

## One-Line Summaries

1. **Agent 06**: Extract alpha from order book bid-ask imbalance
2. **Agent 07**: Detect and avoid bot-dominated efficient markets
3. **Agent 08**: Model price convergence patterns near market expiry
4. **Agent 09**: Track informed traders and copy their behavior
5. **Agent 10**: Robust edge estimation for Kelly bet sizing
6. **Agent 11**: Correlation-aware position sizing prevents blow-ups
7. **Agent 12**: IC analysis validates strategies, auto-disables losers
8. **Agent 13**: Hierarchical Risk Parity for diversified portfolios
9. **Agent 14**: Factor analysis discovers common risk drivers (exploratory)
10. **Agent 15**: Stress testing assesses tail risks and operational failures
11. **Agent 16**: Regime detection adapts strategies to market conditions (exploratory)

---

## Tags for Easy Searching

**By Risk Type:**
- Concentration risk: Agents 11, 13
- Strategy risk: Agent 12
- Execution risk: Agent 10
- Tail risk: Agent 15
- Regime risk: Agent 16

**By Data Required:**
- Price history: Agents 11, 13, 14, 16
- Order book data: Agent 06
- Trade data: Agent 09
- Signal history: Agent 12
- Market metadata: Agent 07, 08

**By Expertise Level:**
- Beginner: Agents 10, 15
- Intermediate: Agents 6-9, 11-13
- Advanced: Agents 14, 16

**By Time to Value:**
- Quick wins (<1 week): Agent 15
- Standard (1-2 weeks): Agents 6-13
- Research (2-4 weeks): Agents 14, 16

---

## Quick Start Guide

**If you're new, start here:**

1. Read `INDEX.md` for complete overview
2. Read `AGENT_11_CORRELATION_POSITION_SIZING.md` (most critical)
3. Read `AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md` (validates strategies)
4. Start implementing Agent 11

**If you're scaling to $100k+:**

1. Ensure Agents 11-13 are deployed
2. Read `AGENT_15_STRESS_TESTING.md`
3. Build stress testing framework (4-5 days)
4. Run weekly stress tests before scaling

**If you're doing research:**

1. Ensure all critical agents (11-13) are stable
2. Collect 100+ days of data
3. Read `AGENT_14_FACTOR_ANALYSIS.md` or `AGENT_16_REGIME_DETECTION.md`
4. Validate manually before building
5. Be prepared to shelve if not useful

---

## Contact & Questions

Before implementing any agent:

1. ✅ Read the full prompt (not just summary)
2. ✅ Check dependencies (data, other agents, external services)
3. ✅ Confirm data availability (do we have price history?)
4. ✅ Set success metrics upfront (how do we know it works?)
5. ✅ Plan phased rollout (build → backtest → paper → live)

**When stuck:**
- Re-read the "Practitioner Philosophy" section
- Check "What Doesn't Work" (avoid these pitfalls)
- Review "Success Metrics" (are we measuring the right things?)
- Consult "Risk Management" section (what could go wrong?)

---

**Last updated**: 2026-01-17  
**Total agents**: 11  
**Status**: All prompts complete, ready for implementation
