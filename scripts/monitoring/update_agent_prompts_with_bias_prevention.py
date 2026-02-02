"""
Script to update all agent prompts with bias prevention requirements.
"""

import re
from pathlib import Path

# Bias prevention section to add
BIAS_PREVENTION_SECTION = """
## ⚠️ CRITICAL: Bias Prevention Requirements (NEW)

**MANDATORY READING:**
1. **`docs/BIAS_PREVENTION_GUIDE.md`** - Complete guide to avoiding backtesting biases
2. **`docs/BACKTEST_BIAS_FIXES_SUMMARY.md`** - Technical implementation details

**Your strategy WILL BE DISQUALIFIED if it has:**
- ❌ Survivorship bias (testing only on successful markets)
- ❌ Look-ahead bias (using future information)
- ❌ Overfitting (overfitting_score > 2.0)
- ❌ Insufficient sample size (<50 trades, <90 days)
- ❌ Market filters using future information

**Competition Requirements:**
- ✅ **Walk-forward validation**: Mandatory, overfitting_score must be < 1.5
- ✅ **Sample size**: Minimum 50 trades AND 90 days of data
- ✅ **Regime robustness**: Must work in multiple market conditions
- ✅ **Ex-ante filters**: Market filters must use only information available at decision time

**Automatic Checks:**
```python
# Your strategy will be automatically tested for:
bias_result = bias_detector.detect_all_biases(
    backtest_result=your_result,
    walk_forward_result=wf_result,
)

# Disqualification triggers:
# - has_survivorship_bias = True
# - has_overfitting = True (score > 2.0)
# - has_insufficient_sample = True
# - overfitting_score > 1.5 (warning + penalty)
```

**Allowed Market Filters (Ex-Ante):**
- ✅ Liquidity (current, not future)
- ✅ Volume (current, not future)
- ✅ Category preference (if consistent)
- ✅ Time to close
- ✅ Market type

**Disallowed Filters (Look-Ahead Bias):**
- ❌ Historical performance
- ❌ Win rate on similar markets
- ❌ "Markets that worked well"
- ❌ Resolution outcomes
- ❌ Future volatility

**See "Bias Prevention Checklist" section below for implementation details.**
"""

BIAS_CHECKLIST_SECTION = """
## Bias Prevention Checklist (MANDATORY)

**Before Submitting Your Strategy:**

- [ ] **Read bias prevention guide**: `docs/BIAS_PREVENTION_GUIDE.md`
- [ ] **No survivorship bias**: Test on ALL markets (open, closed, resolved)
- [ ] **No look-ahead bias**: Only use data available at decision time
- [ ] **Walk-forward validation**: Run and verify overfitting_score < 1.5
- [ ] **Sample size**: Ensure ≥50 trades and ≥90 days
- [ ] **Regime testing**: Verify strategy works in different market conditions
- [ ] **Ex-ante filters**: Document all market filters are known in advance
- [ ] **No cherry-picking**: Don't filter based on historical performance
- [ ] **Holdout period**: Reserve final 20% of data for validation only
- [ ] **Parameter optimization**: If optimizing, use train/test/holdout split

**Walk-Forward Validation Example:**
```python
from polytrader.backtest.walk_forward import WalkForwardAnalyzer
from datetime import datetime, timedelta
from decimal import Decimal

wf_analyzer = WalkForwardAnalyzer()
wf_result = wf_analyzer.run_walk_forward(
    strategies=[my_strategy],
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    train_period=timedelta(days=90),
    test_period=timedelta(days=30),
    initial_capital=Decimal("10000"),
)

print(f"Overfitting score: {wf_result.overfitting_score}")
# Must be < 1.5 for competition
if wf_result.overfitting_score > 1.5:
    print("WARNING: Strategy may be overfitting!")
```

**Bias Detection Example:**
```python
from polytrader.backtest.bias_detection import BiasDetector

bias_detector = BiasDetector(min_trades=50, min_days=90)
bias_result = bias_detector.detect_all_biases(
    backtest_result=result,
    walk_forward_result=wf_result,
)

if not bias_result.is_valid():
    print("CRITICAL BIASES DETECTED - WILL BE DISQUALIFIED:")
    for warning in bias_result.warnings:
        print(f"  - {warning}")
else:
    print("✅ All bias checks passed!")
```

## Getting Help

If you encounter issues:
1. Check your agent's ROADBLOCKS document for implementation solutions
2. Check `PROMPTS/AGENTS/CRITICAL_ROADBLOCKS.md` for quick reference
3. **NEW: Check `docs/BIAS_PREVENTION_GUIDE.md` for bias-related issues**
4. Review example strategies in `src/polytrader/signals/polymarket/strategies/examples/`
5. Check data availability with `python scripts/check_historical_data.py`
6. Test your strategy individually before registering the agent
7. **NEW: Run bias detection before submitting to competition**
"""

def update_agent_prompt(file_path: Path):
    """Update a single agent prompt with bias prevention sections."""
    
    content = file_path.read_text()
    
    # Check if already updated
    if "Bias Prevention Requirements (NEW)" in content:
        print(f"✓ {file_path.name} already updated")
        return False
    
    # Add bias prevention section after roadblocks section
    # Look for "## Your Role" or similar section marker
    if "## Your Role" in content:
        content = content.replace(
            "## Your Role",
            BIAS_PREVENTION_SECTION + "\n## Your Role"
        )
    elif "## Competition Context" in content:
        content = content.replace(
            "## Competition Context",
            BIAS_PREVENTION_SECTION + "\n## Competition Context"
        )
    else:
        print(f"⚠ {file_path.name}: Could not find insertion point for bias prevention section")
        return False
    
    # Add bias checklist before the end or before "Your mission" section
    if "**Your mission**:" in content:
        # Insert before mission statement
        content = content.replace(
            "**Your mission**:",
            BIAS_CHECKLIST_SECTION + "\n**Your mission**:"
        )
    else:
        # Append at the end
        content += "\n" + BIAS_CHECKLIST_SECTION
    
    # Update success criteria to include bias metrics
    if "## Success Criteria" in content and "Overfitting Score" not in content:
        # Find the success criteria section and add bias metrics
        success_pattern = r"(## Success Criteria\n\n(?:- \*\*[^*]+\*\*:[^\n]+\n)+)"
        match = re.search(success_pattern, content)
        if match:
            success_section = match.group(1)
            new_success = success_section.rstrip() + "\n- **NEW: Overfitting Score**: < 1.5 (mandatory for competition)\n- **NEW: Sample Size**: ≥ 50 trades AND ≥ 90 days (mandatory)\n- **NEW: Bias Checks**: Pass all bias detection tests\n\n"
            content = content.replace(success_section, new_success)
    
    # Write updated content
    file_path.write_text(content)
    print(f"✓ {file_path.name} updated successfully")
    return True

def main():
    """Update all agent prompts."""
    
    prompts_dir = Path("PROMPTS/AGENTS")
    
    if not prompts_dir.exists():
        print(f"Error: {prompts_dir} not found")
        return
    
    # Find all agent prompt files
    agent_files = sorted(prompts_dir.glob("AGENT_[0-9][0-9]_*.md"))
    
    print(f"Found {len(agent_files)} agent prompt files\n")
    
    updated_count = 0
    for file_path in agent_files:
        if update_agent_prompt(file_path):
            updated_count += 1
    
    print(f"\n✅ Updated {updated_count}/{len(agent_files)} agent prompts")
    print("\nAll agents now have bias prevention requirements!")
    print("Agents should read docs/BIAS_PREVENTION_GUIDE.md before developing strategies.")

if __name__ == "__main__":
    main()
