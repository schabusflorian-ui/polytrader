#!/usr/bin/env python3
"""
Add risk controls section to all agent prompts.

This script adds the critical risk controls requirement section
to all strategy agent prompts that don't already have it.
"""

import os
import re
from pathlib import Path

# Risk controls section template
RISK_CONTROLS_TEMPLATE = """
## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For {strategy_type} strategies, recommended risk profile:**
- **Stop-loss**: {stop_loss} ({stop_rationale})
- **Take-profit**: {take_profit} ({profit_rationale})
- **Time exit**: {time_exit} ({time_rationale})
- **Trailing stop**: {trailing} ({trailing_rationale})

**Rationale**: {overall_rationale}

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.
"""

# Strategy-specific risk profiles
RISK_PROFILES = {
    "value_hunter": {
        "strategy_type": "VALUE",
        "stop_loss": "-15%",
        "stop_rationale": "only exit if thesis invalidated",
        "take_profit": "+50% to +100%",
        "profit_rationale": "wait for value realization",
        "time_exit": "None",
        "time_rationale": "hold to resolution - value takes time",
        "trailing": "Optional",
        "trailing_rationale": "can add after 25%+ profit",
        "overall_rationale": "Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks."
    },
    "sentiment_trader": {
        "strategy_type": "SENTIMENT",
        "stop_loss": "-10% to -15%",
        "stop_rationale": "sentiment corrections take time",
        "take_profit": "+25% to +40%",
        "profit_rationale": "sentiment swings can be large",
        "time_exit": "2-7 days",
        "time_rationale": "sentiment-driven moves resolve relatively quickly",
        "trailing": "Optional",
        "trailing_rationale": "use if capturing momentum",
        "overall_rationale": "Sentiment strategies need room for the crowd to realize their mistake, but shouldn't hold forever."
    },
    "arbitrage_specialist": {
        "strategy_type": "ARBITRAGE",
        "stop_loss": "-1% to -2%",
        "stop_rationale": "arb should be near risk-free",
        "take_profit": "+3% to +5%",
        "profit_rationale": "low margin, fast execution",
        "time_exit": "5-30 minutes",
        "time_rationale": "arb windows close quickly",
        "trailing": "No",
        "trailing_rationale": "not applicable for arb",
        "overall_rationale": "Arbitrage should be low-risk with quick execution. Tight stops ensure you exit if arb opportunity disappears."
    },
    "information_edge": {
        "strategy_type": "INFORMATION/NEWS",
        "stop_loss": "-8% to -12%",
        "stop_rationale": "information takes time to be priced in",
        "take_profit": "+20% to +35%",
        "profit_rationale": "information asymmetry can be significant",
        "time_exit": "1-3 days",
        "time_rationale": "information gets reflected relatively quickly",
        "trailing": "Optional",
        "trailing_rationale": "use if news catalyst creates momentum",
        "overall_rationale": "Information edge strategies need time for the market to price in the information, but not too long as edge decays."
    },
    "timing_master": {
        "strategy_type": "TIMING/TECHNICAL",
        "stop_loss": "-7% to -10%",
        "stop_rationale": "timing signals can be invalidated quickly",
        "take_profit": "+15% to +25%",
        "profit_rationale": "timing moves are medium-sized",
        "time_exit": "1-5 days",
        "time_rationale": "timing edges are temporary",
        "trailing": "Yes",
        "trailing_rationale": "timing can catch trends",
        "overall_rationale": "Timing strategies need to act quickly when signals reverse, but can let winners run with trailing stops."
    },
    "market_maker": {
        "strategy_type": "MARKET MAKING",
        "stop_loss": "-5%",
        "stop_rationale": "manage inventory risk",
        "take_profit": "+2% to +3%",
        "profit_rationale": "spread capture",
        "time_exit": "4 hours",
        "time_rationale": "manage inventory turnover",
        "trailing": "No",
        "trailing_rationale": "not applicable",
        "overall_rationale": "Market making needs tight inventory controls and regular turnover. Quick stops and targets maintain neutral exposure."
    },
    "ml_strategist": {
        "strategy_type": "ML/STATISTICAL",
        "stop_loss": "-10% to -12%",
        "stop_rationale": "model-dependent, give room for model confidence",
        "take_profit": "+20% to +30%",
        "profit_rationale": "model-dependent, based on prediction confidence",
        "time_exit": "Based on model prediction horizon",
        "time_rationale": "align with model's time scope",
        "trailing": "Model-dependent",
        "trailing_rationale": "use if model predicts trends",
        "overall_rationale": "ML strategies should set stops based on model confidence and prediction horizon. Higher confidence = wider stops."
    },
    "universa_tail_risk": {
        "strategy_type": "TAIL RISK/OPTIONS",
        "stop_loss": "-20% to -30%",
        "stop_rationale": "tail strategies need room for premium decay",
        "take_profit": "+100% to +300%",
        "profit_rationale": "tail events have huge payoffs",
        "time_exit": "Until resolution or premium decay",
        "time_rationale": "tail events are rare",
        "trailing": "No",
        "trailing_rationale": "wait for full tail event",
        "overall_rationale": "Tail risk strategies are designed for rare events. Need patience and willingness to take many small losses for huge wins."
    },
    "systematic_portfolio": {
        "strategy_type": "SYSTEMATIC/PORTFOLIO",
        "stop_loss": "-12% to -15%",
        "stop_rationale": "portfolio-level risk management",
        "take_profit": "+25% to +40%",
        "profit_rationale": "portfolio rebalancing targets",
        "time_exit": "Based on rebalancing schedule",
        "time_rationale": "align with portfolio management",
        "trailing": "Optional",
        "trailing_rationale": "can use for momentum allocations",
        "overall_rationale": "Portfolio strategies need consistent risk management across positions. Stops ensure no single position damages portfolio."
    },
}

def find_agent_prompts(prompts_dir: Path) -> list[Path]:
    """Find all agent prompt files."""
    agent_files = []
    for file in prompts_dir.glob("AGENT_*.md"):
        # Skip special files
        if any(x in file.name for x in ["ROADBLOCKS", "DATA_REQUIREMENTS", "INDEX", "COMPETITION"]):
            continue
        agent_files.append(file)
    return sorted(agent_files)

def has_risk_controls_section(content: str) -> bool:
    """Check if file already has risk controls section."""
    return "CRITICAL REQUIREMENT: Risk Controls" in content

def extract_agent_type(filename: str) -> str:
    """Extract agent type from filename."""
    name_lower = filename.lower()
    
    # Map filenames to risk profile keys
    mappings = {
        "value_hunter": "value_hunter",
        "value": "value_hunter",
        "sentiment": "sentiment_trader",
        "arbitrage": "arbitrage_specialist",
        "information": "information_edge",
        "timing": "timing_master",
        "market_maker": "market_maker",
        "ml_strategist": "ml_strategist",
        "ml": "ml_strategist",
        "universa": "universa_tail_risk",
        "tail_risk": "universa_tail_risk",
        "systematic": "systematic_portfolio",
        "portfolio": "systematic_portfolio",
    }
    
    for key, value in mappings.items():
        if key in name_lower:
            return value
    
    # Default to value hunter profile if unknown
    return "value_hunter"

def insert_risk_controls_section(content: str, risk_profile: dict) -> str:
    """Insert risk controls section after Mission."""
    
    # Create the section from template
    section = RISK_CONTROLS_TEMPLATE.format(**risk_profile)
    
    # Find where to insert (after ## Mission or # Mission)
    pattern = r"(##?\s+Mission\s*\n(?:.*?\n)*?)(\n##?\s+)"
    
    def replacement(match):
        return match.group(1) + section + "\n" + match.group(2)
    
    new_content = re.sub(pattern, replacement, content, count=1, flags=re.MULTILINE)
    
    # If pattern didn't match, try inserting after first heading
    if new_content == content:
        pattern2 = r"(#\s+Agent.*?\n\n)(##?\s+)"
        new_content = re.sub(pattern2, r"\1" + section + "\n" + r"\2", content, count=1)
    
    return new_content

def main():
    """Main script."""
    script_dir = Path(__file__).parent
    repo_root = script_dir.parent
    prompts_dir = repo_root / "PROMPTS" / "AGENTS"
    
    print("🎯 Adding risk controls sections to agent prompts...")
    print(f"📁 Prompts directory: {prompts_dir}")
    print()
    
    # Find all agent prompts
    agent_files = find_agent_prompts(prompts_dir)
    print(f"Found {len(agent_files)} agent prompts")
    print()
    
    updated_count = 0
    skipped_count = 0
    
    for file_path in agent_files:
        print(f"Processing: {file_path.name}")
        
        # Read file
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Check if already has section
        if has_risk_controls_section(content):
            print(f"  ⏭️  Already has risk controls section - skipping")
            skipped_count += 1
            continue
        
        # Determine agent type and get risk profile
        agent_type = extract_agent_type(file_path.stem)
        risk_profile = RISK_PROFILES.get(agent_type, RISK_PROFILES["value_hunter"])
        
        print(f"  📊 Agent type: {agent_type}")
        print(f"  🎯 Risk profile: {risk_profile['strategy_type']}")
        
        # Insert risk controls section
        new_content = insert_risk_controls_section(content, risk_profile)
        
        # Write back
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
        
        print(f"  ✅ Updated!")
        updated_count += 1
        print()
    
    print("=" * 60)
    print(f"✅ Complete!")
    print(f"   Updated: {updated_count} files")
    print(f"   Skipped: {skipped_count} files")
    print("=" * 60)
    print()
    print("📚 Agents can now:")
    print("   1. Read: docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md")
    print("   2. Copy: Template for their strategy type")
    print("   3. Paste: Into get_risk_controls_for_signal()")
    print()
    print("🎯 Each agent has customized risk profile recommendations")
    print("✨ Agents can choose their own values based on their analysis")

if __name__ == "__main__":
    main()
