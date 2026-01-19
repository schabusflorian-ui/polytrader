# Agent Prompts - Bias Prevention Update

## ✅ Status: All Prompts Already Updated

**Good news!** All 10 agent prompts already contain comprehensive bias prevention requirements. No additional updates needed.

## What's Included

Every agent prompt (AGENT_01 through AGENT_10) includes:

### 1. Mandatory Reading Section (Top of Each Prompt)
- Links to `docs/BIAS_PREVENTION_GUIDE.md`
- Links to `docs/BACKTEST_BIAS_FIXES_SUMMARY.md`
- Clear disqualification criteria
- Competition requirements

### 2. Automatic Checks Code Example
```python
bias_result = bias_detector.detect_all_biases(
    backtest_result=your_result,
    walk_forward_result=wf_result,
)
```

### 3. Allowed vs Disallowed Market Filters
- Clear ex-ante filter rules
- Examples of look-ahead bias
- Implementation guidelines

### 4. Detailed Implementation Checklist
- Survivorship bias prevention
- Look-ahead bias prevention
- Overfitting prevention
- Sample size requirements
- Market filter validation
- Testing requirements

## Quick Reference for Agents

### Disqualification Triggers
- ❌ Survivorship bias detected
- ❌ Overfitting score > 2.0
- ❌ Insufficient sample size (< 50 trades or < 90 days)
- ❌ Market filters using future information

### Warning Triggers
- ⚠️ Overfitting score 1.5-2.0
- ⚠️ Filtering > 50% of markets
- ⚠️ Single regime dependency

### Success Criteria
- ✅ Overfitting score < 1.5
- ✅ Minimum 50 trades AND 90 days
- ✅ Works across multiple regimes
- ✅ All filters are ex-ante

## For Users

**No action needed.** All agent prompts are current and complete.

**To verify:** See `PROMPTS/AGENTS/PROMPTS_UPDATED_VERIFICATION.md`

## For Agents

**Read these documents before implementing strategies:**

1. **`docs/BIAS_PREVENTION_GUIDE.md`** (MANDATORY)
   - Complete guide to all 7 bias types
   - Code examples (correct vs incorrect)
   - Best practices checklist
   - Common pitfalls and solutions

2. **`docs/BACKTEST_BIAS_FIXES_SUMMARY.md`**
   - Technical implementation details
   - Migration guide
   - Performance impact
   - Validation metrics

3. **Your agent prompt** (AGENT_XX_*.md)
   - Contains strategy-specific guidance
   - Includes bias prevention checklist
   - Has implementation examples

## Competition Flow

```mermaid
graph TD
    A[Read Bias Prevention Guide] --> B[Implement Strategy]
    B --> C[Test Locally]
    C --> D{Passes Bias Checks?}
    D -->|No| E[Review Warnings]
    E --> F[Fix Issues]
    F --> B
    D -->|Yes| G[Register Strategy]
    G --> H[Register Agent]
    H --> I[Run Competition Backtest]
    I --> J{Performance OK?}
    J -->|Yes| K[Get Capital Allocation]
    J -->|No| L[Analyze & Improve]
    L --> B
    
    style D fill:#f9f,stroke:#333
    style J fill:#f9f,stroke:#333
    style K fill:#9f9,stroke:#333
    style A fill:#ff9,stroke:#333
```

## Monitoring

Track these metrics during competition:

1. **Disqualification Rate:** Target < 20%
2. **Average Overfitting Score:** Target < 1.4
3. **Sample Size Compliance:** Target > 80%
4. **Filter Validation:** All ex-ante

## Support

**Questions about bias prevention?**

1. Check `docs/BIAS_PREVENTION_GUIDE.md` first
2. Review your agent prompt's checklist section
3. Compare your metrics to other agents
4. File an issue if detection seems incorrect

---

**Summary:** ✅ All agent prompts are up to date with complete bias prevention requirements.

**Last Updated:** 2026-01-17
