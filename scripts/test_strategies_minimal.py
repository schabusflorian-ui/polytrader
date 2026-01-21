"""
Minimal strategy test - direct class instantiation without complex imports.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

print("\n" + "="*60)
print("AGENT 02 - MINIMAL STRATEGY TEST")
print("="*60 + "\n")

# Test 1: Import and instantiate contrarian enhanced
print("Test 1: Contrarian Enhanced Strategy")
print("-" * 60)
try:
    from polytrader.signals.polymarket.strategies.contrarian_strategy_enhanced import ContrarianStrategyEnhanced
    
    strategy = ContrarianStrategyEnhanced()
    print(f"✅ Strategy instantiated: {strategy.__class__.__name__}")
    print(f"   Name: {strategy.name}")
    print(f"   Use dynamic thresholds: {strategy.use_dynamic_thresholds}")
    print(f"   Use adaptive parameters: {strategy.use_adaptive_parameters}")
    print()
except Exception as e:
    print(f"❌ Failed: {e}\n")
    import traceback
    traceback.print_exc()

# Test 2: Import and instantiate mean reversion enhanced
print("\nTest 2: Mean Reversion Enhanced Strategy")
print("-" * 60)
try:
    from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_enhanced import SentimentMeanReversionEnhanced
    
    strategy = SentimentMeanReversionEnhanced()
    print(f"✅ Strategy instantiated: {strategy.__class__.__name__}")
    print(f"   Name: {strategy.name}")
    print(f"   Use dynamic bands: {strategy.use_dynamic_bands}")
    print(f"   Require regime filter: {strategy.require_regime_filter}")
    print(f"   ADX threshold: {strategy.adx_threshold}")
    print()
except Exception as e:
    print(f"❌ Failed: {e}\n")
    import traceback
    traceback.print_exc()

print("="*60)
print("✅ MINIMAL TEST COMPLETE")
print("="*60)
