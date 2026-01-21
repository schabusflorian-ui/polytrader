#!/usr/bin/env python3
"""
Quick validation script for Phase 1 components.
Tests that all imports work and basic functionality.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

print("=" * 80)
print("AGENT 5 PHASE 1 - VALIDATION SCRIPT")
print("=" * 80)
print()

# Test 1: Import all components
print("Test 1: Importing Phase 1 components...")
try:
    from polytrader.signals.polymarket.validators.smart_money_validator import (
        SmartMoneyValidator,
        ValidationAction,
        ValidationResult,
    )
    print("  ✅ SmartMoneyValidator imported")
except Exception as e:
    print(f"  ❌ SmartMoneyValidator import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.filters.market_quality_filter import (
        MarketQualityFilter,
        QualityScore,
        QualityRating,
    )
    print("  ✅ MarketQualityFilter imported")
except Exception as e:
    print(f"  ❌ MarketQualityFilter import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.ensembles.agent_05_ensemble import (
        Agent05Ensemble,
        EnsembleResult,
        StrategyWeight,
    )
    print("  ✅ Agent05Ensemble imported")
except Exception as e:
    print(f"  ❌ Agent05Ensemble import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.calibration.confidence_calibrator import (
        ConfidenceCalibrator,
        CalibrationResult,
        CalibrationStats,
    )
    print("  ✅ ConfidenceCalibrator imported")
except Exception as e:
    print(f"  ❌ ConfidenceCalibrator import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.strategies.agent_05_enhanced import (
        Agent05Enhanced,
    )
    print("  ✅ Agent05Enhanced imported")
except Exception as e:
    print(f"  ❌ Agent05Enhanced import failed: {e}")
    sys.exit(1)

print()

# Test 2: Check component instantiation (without DB)
print("Test 2: Checking component structure...")

try:
    # Check Ensemble (doesn't need DB)
    ensemble = Agent05Ensemble(
        min_agreement_threshold=0.5,
        strong_agreement_threshold=0.8,
    )
    print("  ✅ Agent05Ensemble instantiated")
    
    # Check it has expected methods
    assert hasattr(ensemble, 'combine_results'), "Missing combine_results method"
    assert hasattr(ensemble, 'update_strategy_weights'), "Missing update_strategy_weights method"
    print("  ✅ Agent05Ensemble has required methods")
    
except Exception as e:
    print(f"  ❌ Ensemble check failed: {e}")
    sys.exit(1)

print()

# Test 3: Check ValidationAction enum
print("Test 3: Checking enums and data structures...")
try:
    actions = [ValidationAction.BOOST, ValidationAction.REDUCE, ValidationAction.REJECT, ValidationAction.NEUTRAL]
    print(f"  ✅ ValidationAction enum has {len(actions)} values")
    
    ratings = [QualityRating.EXCELLENT, QualityRating.GOOD, QualityRating.FAIR, QualityRating.POOR, QualityRating.UNACCEPTABLE]
    print(f"  ✅ QualityRating enum has {len(ratings)} values")
except Exception as e:
    print(f"  ❌ Enum check failed: {e}")
    sys.exit(1)

print()

# Test 4: Check file structure
print("Test 4: Checking file structure...")
files_to_check = [
    "src/polytrader/signals/polymarket/validators/smart_money_validator.py",
    "src/polytrader/signals/polymarket/filters/market_quality_filter.py",
    "src/polytrader/signals/polymarket/ensembles/agent_05_ensemble.py",
    "src/polytrader/signals/polymarket/calibration/confidence_calibrator.py",
    "src/polytrader/signals/polymarket/strategies/agent_05_enhanced.py",
    "tests/strategies/test_agent_05_phase1_enhancements.py",
    "scripts/agent_05_deploy_phase1.py",
]

project_root = Path(__file__).parent.parent
all_exist = True
for file_path in files_to_check:
    full_path = project_root / file_path
    if full_path.exists():
        print(f"  ✅ {file_path}")
    else:
        print(f"  ❌ {file_path} NOT FOUND")
        all_exist = False

if not all_exist:
    print("\n❌ Some files are missing!")
    sys.exit(1)

print()

# Test 5: Check documentation
print("Test 5: Checking documentation...")
docs_to_check = [
    "AGENT_05_PHASE1_COMPLETE.md",
    "AGENT_05_PHASE1_QUICK_REFERENCE.md",
    "AGENT_05_JOURNEY_COMPLETE.md",
    "AGENT_05_ALPHA_ENHANCEMENT_STRATEGY.md",
]

for doc in docs_to_check:
    doc_path = project_root / doc
    if doc_path.exists():
        print(f"  ✅ {doc}")
    else:
        print(f"  ⚠️  {doc} NOT FOUND")

print()
print("=" * 80)
print("✅ VALIDATION COMPLETE - ALL CHECKS PASSED!")
print("=" * 80)
print()
print("Next steps:")
print("  1. Deploy to paper trading:")
print("     python scripts/agent_05_deploy_phase1.py --mode paper --duration 24")
print()
print("  2. Or run backtest demo:")
print("     python scripts/agent_05_deploy_phase1.py --mode backtest")
print()
print("=" * 80)
