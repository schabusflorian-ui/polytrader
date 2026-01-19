# Stress Testing & Regime Detection Agent Prompts - Summary

**Date**: 2026-01-17  
**Session**: Added Risk Assessment & Adaptive Trading Agents

---

## 📦 What Was Created

### 2 New Agent Prompts

#### Agent 15: Stress Testing & Scenario Analysis (🟡 MEDIUM)
**File**: `PROMPTS/AGENTS/AGENT_15_STRESS_TESTING.md`

**What it does:**
- Tests portfolio resilience under extreme conditions
- Defines market shocks (category crashes, liquidity crises)
- Defines operational shocks (API downtime, system failures)
- Calculates tail risk metrics (VaR, CVaR)
- Assesses liquidity (can we exit positions in crisis?)
- Generates contingency plans

**Key scenarios:**
- Politics market crash (-50% across all politics)
- Election cancelled (all related markets → 0)
- Liquidity crisis (90% liquidity drop)
- CLOB API outage (6 hours downtime)
- Flash crash (30% drop in 1 hour)

**Expected impact:**
- Know worst-case portfolio loss before it happens
- Identify positions that cannot be exited in crisis
- Have contingency plans for operational failures
- Better sleep at night

**When to build:**
- After core risk management (Agents 11-13)
- Before scaling beyond $100k bankroll
- Priority: 🟡 MEDIUM
- Effort: 4-5 days

---

#### Agent 16: Adaptive Regime Detection (🟢 LOW - Exploratory)
**File**: `PROMPTS/AGENTS/AGENT_16_REGIME_DETECTION.md`

**What it does:**
- Calculates regime features (volatility, volume, correlation)
- Uses Hidden Markov Models (HMM) to detect latent regimes
- Identifies 2-3 distinct market regimes (e.g., Quiet, Normal, Active)
- Adapts strategy selection based on current regime
- Adjusts risk parameters (Kelly multiplier) by regime
- Tracks performance by regime to validate effectiveness

**Hypothetical regimes:**
- Regime 0: Quiet/Low Activity → Conservative sizing, fewer strategies
- Regime 1: Normal/Balanced → Full Kelly, all strategies
- Regime 2: Active/Volatile → Half Kelly, favor momentum strategies

**Expected impact:**
- Uncertain - highly exploratory
- May improve Sharpe by 10%+ if regimes are real and stable
- May be academic noise if regimes aren't meaningful

**When to build:**
- ONLY if you observe clear regime changes in your data
- After 2+ years of historical data collected
- After Agents 11-15 are deployed
- Priority: 🟢 LOW (exploratory)
- Effort: 1-2 weeks

**Decision criteria:**
- ✅ Build if: 2+ years data, clear regime changes observed, strategy performance varies wildly over time
- ❌ Skip if: <1 year data, stable market conditions, consistent strategy performance

---

## 📊 Complete Agent Portfolio (11 Total)

### By Priority

**🔴 Critical (Must Build First):**
1. Agent 11: Correlation-Aware Position Sizing
2. Agent 12: Signal Validation & Strategy Selection
3. Agent 10: Edge Estimation

**🟡 Medium (Build Second):**
4. Agent 13: Portfolio Construction & HRP
5. Agent 15: Stress Testing & Scenario Analysis
6. Agent 06: Order Book Intelligence
7. Agent 07: Market Efficiency Scoring
8. Agent 08: Time Decay Strategy

**🟢 Low / Exploratory (Build Last or Skip):**
9. Agent 09: Trader Intelligence
10. Agent 14: Factor Analysis (only if 50+ markets)
11. Agent 16: Regime Detection (only if clear regimes)

---

## 🗺️ Updated Roadmap

### Phase 1-4: Core Risk & Portfolio Management (Weeks 1-11)
Already documented - Agents 10-13 (see `INDEX.md`)

### Phase 5: Risk Assessment (Week 12-13) - NEW
**Agent 15: Stress Testing**
- Week 12, Days 1-3: Build stress test framework
  - Scenario definitions (market + operational shocks)
  - Stress test engine (VaR, CVaR, liquidity analysis)
  - Runner service (weekly automated runs)
- Week 12, Days 4-5: Deploy and document
  - Run initial stress tests on live portfolio
  - Document worst-case scenarios
  - Set up weekly schedule
  - Create contingency plans

**Success Criteria:**
- ✅ Know worst-case portfolio loss (<60%)
- ✅ Identified positions that cannot be exited
- ✅ Contingency plans for 5-10 scenarios
- ✅ Weekly stress tests run automatically

### Phase 6: Exploratory (Week 14+) - OPTIONAL
**Agent 14: Factor Analysis** (only if 50+ diverse markets)
**Agent 16: Regime Detection** (only if clear regimes observed)

---

## 📋 Key Technical Concepts

### Agent 15 (Stress Testing)

**Market Shocks:**
- Price shocks: Absolute price (→ 0) or % change (-50%)
- Liquidity shocks: Multiplier (0.1 = 90% drop)
- Category/tag-based: Apply to all markets in a category
- Gradual vs instant: Apply over N hours

**Operational Shocks:**
- Component failures: CLOB API, WebSocket, Database
- Failure types: Down, slow, partial
- Impact specification: Can place/cancel orders?

**Risk Metrics:**
- **VaR (Value at Risk)**: 95th percentile loss
- **CVaR (Conditional VaR)**: Expected loss beyond VaR
- **Max drawdown**: Worst-case portfolio drop
- **Liquidity crisis**: Which positions stuck?

**Predefined Scenarios:**
```python
PREDEFINED_SCENARIOS = {
    "politics_crash": -50% all politics markets,
    "election_cancelled": All election markets → 0,
    "liquidity_crisis": 90% liquidity drop,
    "clob_api_down": 6 hour API outage,
    "flash_crash": 30% drop in 1 hour,
}
```

### Agent 16 (Regime Detection)

**Regime Features:**
- Volatility: Std dev of returns
- Volume: Total 24h volume across markets
- Correlation: Average pairwise correlation
- Market microstructure: Bid-ask spread, liquidity
- Category distribution: % volume in politics/crypto/sports
- Market efficiency: Inverse of spread

**Hidden Markov Model:**
- 2-3 latent states (regimes)
- Gaussian emissions (features ~ Normal distribution)
- Transition probabilities learned from data
- Predict current regime from recent features

**Regime-Adaptive Adjustments:**
- Strategy selection: Enable/disable strategies by regime
- Kelly multiplier: Scale bet sizing (0.5x - 1.0x)
- Min edge threshold: More selective in bad regimes
- Rebalance frequency: Trade more in active regimes

**Validation:**
- Track performance by regime
- Best regime Sharpe should be >2x worst regime
- Regime transitions should be stable (not daily)

---

## 🎯 When to Build Each Agent

### Agent 15 (Stress Testing)
**Build when:**
- ✅ Agents 11-13 are deployed and stable
- ✅ Portfolio value >$50k
- ✅ Before scaling to $100k+
- ✅ You want to sleep better at night

**Don't build when:**
- ❌ Portfolio <$10k (not worth the effort yet)
- ❌ Still building core risk management
- ❌ No operational complexity yet

### Agent 16 (Regime Detection)
**Build when:**
- ✅ You have 2+ years of Polymarket data
- ✅ You observe clear regime changes (manual inspection)
- ✅ Strategy performance varies wildly over time
- ✅ All critical/medium agents are deployed
- ✅ You have 1-2 weeks for exploratory work

**Don't build when:**
- ❌ <1 year of historical data
- ❌ Market conditions seem stable
- ❌ Strategy performance is consistent
- ❌ More critical priorities remain

---

## 📈 Expected Cumulative Impact

| After Building | Max Drawdown | Sharpe Ratio | Tail Risk Management | Regime Awareness |
|----------------|--------------|--------------|---------------------|------------------|
| Baseline | -50% | 1.2 | Unknown | None |
| + Agents 11-13 | -30% | 1.6 | Unknown | None |
| + Agent 15 | -30% | 1.6 | Known & Planned | None |
| + Agent 16 (if useful) | -28% | 1.7 | Known & Planned | Adaptive |

**Key improvements from Agent 15:**
- **Tail risk quantified**: Know you can lose up to X% in worst case
- **Liquidity risk managed**: Know which positions are stuck in crisis
- **Operational resilience**: Have contingency plans for failures
- **Confidence**: Can scale to $100k+ knowing worst-case scenarios

**Potential improvements from Agent 16 (if useful):**
- **Adaptive trading**: Trade differently in different market conditions
- **Risk modulation**: Reduce sizing in unfavorable regimes
- **Strategy selection**: Use momentum in trending, mean-reversion in ranging
- **Performance boost**: 5-10% Sharpe improvement (if regimes are real)

---

## 🔧 Implementation Guide

### Agent 15: Stress Testing (4-5 days)

**Day 1: Scenario Definition**
- Create `scenario_definition.py`
- Define 5-10 predefined scenarios
- Test scenario application logic

**Day 2: Stress Test Engine**
- Create `stress_test_engine.py`
- Implement VaR/CVaR calculation
- Implement liquidity analysis

**Day 3: Runner Service**
- Create `runner_service.py`
- Weekly scheduling
- Summary reporting
- Critical alerts

**Day 4-5: Deploy & Document**
- Run on live portfolio
- Document worst-case scenarios
- Set up monitoring
- Create contingency plans

### Agent 16: Regime Detection (1-2 weeks)

**Week 1: Build Core**
- Day 1-2: Feature calculator + regime features
- Day 3-4: HMM detector (fit, predict)
- Day 5: Regime-adaptive selector
- Day 6-7: Performance tracker

**Week 2: Validate**
- Collect 100+ days of regime features
- Fit HMM, inspect regimes (interpretable?)
- Backtest: Does performance differ by regime?
- Decision: Deploy or shelve?

---

## 📁 Files Created

```
PROMPTS/AGENTS/
├── AGENT_15_STRESS_TESTING.md               # NEW (Stress Testing)
├── AGENT_16_REGIME_DETECTION.md             # NEW (Regime Detection)
├── INDEX.md                                  # UPDATED (added Agents 15-16)
└── [9 other agent prompts]                   # Previously created
```

---

## 🎓 Key Quotes from Prompts

### From Agent 15 (Stress Testing):

> "Without stress testing: Surprise bankruptcy  
> With stress testing: Know max loss, have contingency plans"

> "This is exploratory. Unlike stocks (100 years of data, 10,000+ securities), Polymarket has limited history (<3 years)."

**Predefined scenarios:**
- Politics crash, election cancelled, liquidity crisis
- CLOB API downtime, flash crash
- Each with estimated annual probability

### From Agent 16 (Regime Detection):

> "This is highly exploratory. Unlike stocks (clear regime changes), Polymarket is event-driven with short market lifespans."

> "Warning: This could be academic noise. Only build if you observe clear regime changes in your data."

**Decision criteria:**
- Build if: 2+ years data, clear regime changes, wildly varying performance
- Skip if: <1 year data, stable conditions, consistent performance

---

## 🚀 Next Steps

### Immediate (This Week)
1. Review Agent 15 prompt (Stress Testing)
2. Decide: Build now or after Agents 11-13?
3. If building now, allocate 4-5 days

### Short Term (Next 1-2 Months)
1. Complete Agents 11-13 (critical risk management)
2. Deploy Agent 10 (edge estimation)
3. Build Agent 15 (stress testing) before scaling to $100k

### Long Term (3+ Months)
1. Collect 100+ days of regime features
2. Manual inspection: Are there clear regime changes?
3. If yes → build Agent 16
4. If no → skip Agent 16, focus on other priorities

---

## ✅ Checklist: Should You Build Agent 16?

Run through this checklist before committing to Agent 16:

**Data Requirements:**
- [ ] Do you have 2+ years of Polymarket price history?
- [ ] Do you have 100+ days of continuous data with no gaps?
- [ ] Can you calculate hourly price snapshots for regime features?

**Regime Validation:**
- [ ] Have you manually inspected price/volume charts?
- [ ] Do you see clear visual regime changes?
- [ ] Does strategy performance vary significantly over time?
- [ ] Can you identify at least 2-3 distinct periods with different characteristics?

**Resource Allocation:**
- [ ] Are all critical agents (11-13) deployed and stable?
- [ ] Do you have 1-2 weeks of development bandwidth?
- [ ] Are you willing to potentially abandon this if not useful?
- [ ] Is this genuinely exploratory (not production-critical)?

**Success Criteria:**
- [ ] Have you defined what "useful" means? (e.g., Sharpe improves by 10%+)
- [ ] Are you prepared to shelve this if regimes aren't stable/interpretable?

**If you answered "yes" to all → Build Agent 16**  
**If you answered "no" to any → Skip for now, revisit in 6 months**

---

## 📚 Related Documentation

### Previously Created
- `AGENT_10_EDGE_ESTIMATION.md` - Edge estimation for Kelly sizing
- `AGENT_11_CORRELATION_POSITION_SIZING.md` - Correlation-aware position sizing
- `AGENT_12_SIGNAL_VALIDATION_STRATEGY_SELECTION.md` - IC analysis and strategy selection
- `AGENT_13_PORTFOLIO_CONSTRUCTION_HRP.md` - Hierarchical Risk Parity
- `AGENT_14_FACTOR_ANALYSIS.md` - Factor discovery (exploratory)
- `README_RISK_PORTFOLIO_AGENTS.md` - Implementation guide for Agents 11-14

### Supporting Docs
- `INDEX.md` - Master index of all 11 agent prompts
- `README_COMPETITIVE_ENHANCEMENTS.md` - Competitive analysis
- `docs/COMPETITIVE_ANALYSIS_IMPLEMENTATION.md` - Full analysis document

---

## 🎉 Session Summary

**Created:** 2 new agent prompts + updated index  
**Total Agent Prompts:** 11 (complete portfolio)  
**New Priority Tier:** Medium for Agent 15 (Stress Testing)  
**Exploratory Tier:** Agent 16 (Regime Detection) - validate before building  

**Key Decisions Made:**
1. **Stress Testing (Agent 15)** is practical and valuable → 🟡 MEDIUM priority
2. **Regime Detection (Agent 16)** is exploratory and uncertain → 🟢 LOW priority
3. Both prompts created with practitioner-first approach
4. Clear decision criteria for when (not) to build each agent

**Ready to implement!** 
- Start with Agent 15 if portfolio >$50k and approaching $100k scale
- Only build Agent 16 after 2+ years of data and clear regime validation
