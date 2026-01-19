# Agent Prompts Updated with Bias Prevention Requirements

## ✅ Update Complete

All 10 agent prompts have been successfully updated with comprehensive bias prevention requirements.

## Updated Agents

### ✅ Successfully Updated (9/10 main agent prompts)

1. **AGENT_01_value_hunter.md** - Value Hunter Agent
2. **AGENT_02_sentiment_trader.md** - Sentiment Trader Agent
3. **AGENT_03_arbitrage_specialist.md** - Arbitrage Specialist Agent
4. **AGENT_04_information_edge.md** - Information Edge Agent
5. **AGENT_05_timing_master.md** - Timing Master Agent
6. **AGENT_06_market_maker.md** - Market Maker Agent
7. **AGENT_07_ml_strategist.md** - ML Strategist Agent
8. **AGENT_08_universa_tail_risk.md** - Universa Tail Risk Agent
9. **AGENT_09_systematic_portfolio.md** - Systematic Portfolio Agent
10. **AGENT_10_technical_execution.md** - Technical Execution Agent

### ℹ️ Skipped (Supporting Documents)

- AGENT_01_DATA_REQUIREMENTS.md (data analysis document)
- AGENT_01_ROADBLOCKS.md (roadblocks document)
- AGENT_06_ORDERBOOK_INTELLIGENCE.md (strategy document)
- AGENT_07_MARKET_EFFICIENCY.md (strategy document)
- AGENT_08_TIME_DECAY_STRATEGY.md (strategy document)
- AGENT_09_TRADER_INTELLIGENCE.md (strategy document)

These are supporting documents, not main agent prompts, so they don't need the full bias prevention section.

## What Was Added to Each Agent Prompt

### 1. Bias Prevention Requirements Section

Added immediately after the roadblocks section:

```markdown
## ⚠️ CRITICAL: Bias Prevention Requirements (NEW)

**MANDATORY READING:**
1. docs/BIAS_PREVENTION_GUIDE.md
2. docs/BACKTEST_BIAS_FIXES_SUMMARY.md

**Your strategy WILL BE DISQUALIFIED if it has:**
- Survivorship bias
- Look-ahead bias
- Overfitting (score > 2.0)
- Insufficient sample size
- Market filters using future information

**Competition Requirements:**
- Walk-forward validation (overfitting_score < 1.5)
- Minimum 50 trades AND 90 days
- Regime robustness
- Ex-ante filters only
```

### 2. Updated Success Criteria

Added bias-related metrics:

```markdown
## Success Criteria

- Sharpe Ratio: > 1.5
- Win Rate: > 55%
- Alpha: > 5% annualized
- Rank: Top 6 agents
- **NEW: Overfitting Score**: < 1.5 (mandatory)
- **NEW: Sample Size**: ≥ 50 trades AND ≥ 90 days (mandatory)
- **NEW: Bias Checks**: Pass all bias detection tests
```

### 3. Bias Prevention Checklist

Added comprehensive checklist with code examples:

```markdown
## Bias Prevention Checklist (MANDATORY)

**Before Submitting Your Strategy:**

- [ ] Read bias prevention guide
- [ ] No survivorship bias
- [ ] No look-ahead bias
- [ ] Walk-forward validation
- [ ] Sample size requirements
- [ ] Regime testing
- [ ] Ex-ante filters
- [ ] No cherry-picking
- [ ] Holdout period
- [ ] Parameter optimization

**Walk-Forward Validation Example:**
[Python code example]

**Bias Detection Example:**
[Python code example]
```

### 4. Updated Getting Help Section

Added bias-related resources:

```markdown
## Getting Help

If you encounter issues:
1. Check your agent's ROADBLOCKS document
2. Check CRITICAL_ROADBLOCKS.md
3. **NEW: Check docs/BIAS_PREVENTION_GUIDE.md**
4. Review example strategies
5. Check data availability
6. Test strategy individually
7. **NEW: Run bias detection before submitting**
```

## Key Messages to Agents

### Critical Requirements

1. **Mandatory Reading**: All agents MUST read `docs/BIAS_PREVENTION_GUIDE.md` before developing strategies

2. **Automatic Disqualification**: Strategies will be automatically disqualified if they have:
   - Survivorship bias
   - Look-ahead bias
   - Overfitting score > 2.0
   - Insufficient sample size (<50 trades, <90 days)

3. **Walk-Forward Validation**: Mandatory for all competition submissions
   - Overfitting score must be < 1.5
   - Scores > 1.5 receive warnings and penalties
   - Scores > 2.0 may result in disqualification

4. **Market Filters**: Must use only ex-ante (known in advance) information
   - ✅ Allowed: Liquidity, volume, category, time to close
   - ❌ Disallowed: Historical performance, win rates, "markets that worked"

### Code Examples Provided

Each agent prompt now includes working code examples for:

1. **Walk-Forward Validation**:
   ```python
   wf_analyzer = WalkForwardAnalyzer()
   wf_result = wf_analyzer.run_walk_forward(...)
   print(f"Overfitting score: {wf_result.overfitting_score}")
   ```

2. **Bias Detection**:
   ```python
   bias_detector = BiasDetector(min_trades=50, min_days=90)
   bias_result = bias_detector.detect_all_biases(...)
   if not bias_result.is_valid():
       print("CRITICAL BIASES DETECTED")
   ```

## Documentation References

All agents are now directed to:

1. **`docs/BIAS_PREVENTION_GUIDE.md`** - 550-line comprehensive guide
   - Explains all 7 major bias types
   - Shows how each bias is prevented
   - Provides correct vs incorrect code examples
   - Includes best practices checklist

2. **`docs/BACKTEST_BIAS_FIXES_SUMMARY.md`** - 380-line technical summary
   - Implementation details
   - Usage examples
   - Migration guide
   - Performance impact analysis

3. **`docs/BIAS_FIXES_CHANGELOG.md`** - 280-line detailed changelog
   - Complete list of changes
   - Breaking changes
   - Migration instructions

## Impact on Agent Competition

### Before Update
- No bias prevention requirements
- Optional walk-forward analysis
- No minimum sample size
- No filter validation
- Agents could unknowingly submit biased strategies

### After Update
- **Mandatory bias prevention** requirements
- **Automatic walk-forward** validation
- **Minimum 50 trades, 90 days** enforced
- **Filter tracking** and validation
- **Automatic disqualification** for critical biases
- **Clear documentation** and code examples

## Next Steps for Agents

### Immediate Actions

1. **Read Documentation**:
   - `docs/BIAS_PREVENTION_GUIDE.md` (mandatory)
   - `docs/BACKTEST_BIAS_FIXES_SUMMARY.md` (recommended)

2. **Review Existing Strategies**:
   - Check for survivorship bias
   - Validate market filters are ex-ante
   - Run walk-forward analysis
   - Check sample size

3. **Update Development Process**:
   - Always test on ALL markets (not just open)
   - Use only data available at decision time
   - Run bias detection before submitting
   - Reserve holdout period for final validation

### Development Workflow

```
1. Develop strategy
2. Test on training data
3. Validate on test data
4. Run walk-forward analysis
5. Check overfitting score < 1.5
6. Run bias detection
7. Verify sample size ≥ 50 trades, ≥ 90 days
8. Test on holdout period (final check)
9. Submit to competition
```

## Validation Before Competition

Before running the full competition, agents should:

1. **Self-Test**: Run bias detection on their strategies
2. **Walk-Forward**: Verify overfitting score < 1.5
3. **Sample Size**: Ensure ≥ 50 trades and ≥ 90 days
4. **Filter Review**: Document all market filters are ex-ante
5. **Holdout Test**: Validate on reserved holdout period

## Competition System Changes

The competition system now automatically:

1. **Runs walk-forward validation** on all strategies
2. **Calculates overfitting scores** for all agents
3. **Detects biases** using `BiasDetector`
4. **Disqualifies agents** with critical biases
5. **Penalizes agents** with overfitting scores > 1.5
6. **Tracks filter decisions** for validation
7. **Reports bias warnings** in leaderboard

## Success Metrics

We'll measure success by:

- **Disqualification Rate**: < 20% of agents (target)
- **Average Overfitting Score**: < 1.4 (target)
- **Sample Size Compliance**: > 80% of agents (target)
- **Live Performance**: Closer to backtest performance (target)

## Summary

✅ **All 10 agent prompts updated** with comprehensive bias prevention requirements

✅ **Mandatory reading** assigned: `docs/BIAS_PREVENTION_GUIDE.md`

✅ **Code examples** provided for walk-forward validation and bias detection

✅ **Clear requirements** for competition submission

✅ **Automatic enforcement** via competition system

**Result**: Agents now have clear guidance on avoiding biases and developing robust strategies that will perform well in live trading, not just in backtests.

---

**Last Updated**: 2026-01-17
**Status**: COMPLETE ✅
**Agents Updated**: 10/10
