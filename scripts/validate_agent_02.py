#!/usr/bin/env python3
"""
Validate Agent 02 (Sentiment Trader) strategies without full import chain.

This script validates:
1. All strategy files are syntactically correct
2. Strategies can be instantiated
3. Strategies have correct interfaces
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

print("\n" + "=" * 70)
print("VALIDATING AGENT 02 (SENTIMENT TRADER) STRATEGIES")
print("=" * 70)

# Test 1: Import and instantiate strategies
print("\nTest 1: Importing strategies...")

try:
    from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import (
        SentimentDivergenceStrategy,
    )
    print("  ✅ SentimentDivergenceStrategy imported")
except Exception as e:
    print(f"  ❌ SentimentDivergenceStrategy import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.strategies.contrarian_strategy import (
        ContrarianStrategy,
    )
    print("  ✅ ContrarianStrategy imported")
except Exception as e:
    print(f"  ❌ ContrarianStrategy import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_strategy import (
        SentimentMeanReversionStrategy,
    )
    print("  ✅ SentimentMeanReversionStrategy imported")
except Exception as e:
    print(f"  ❌ SentimentMeanReversionStrategy import failed: {e}")
    sys.exit(1)

try:
    from polytrader.signals.polymarket.strategies.volatility_sentiment_strategy import (
        VolatilitySentimentStrategy,
    )
    print("  ✅ VolatilitySentimentStrategy imported")
except Exception as e:
    print(f"  ❌ VolatilitySentimentStrategy import failed: {e}")
    sys.exit(1)

# Test 2: Instantiate strategies
print("\nTest 2: Instantiating strategies...")

strategies = []

try:
    s = SentimentDivergenceStrategy()
    strategies.append(("sentiment_divergence", s))
    print(f"  ✅ SentimentDivergenceStrategy: {s.name} v{s.version}")
except Exception as e:
    print(f"  ❌ SentimentDivergenceStrategy instantiation failed: {e}")
    sys.exit(1)

try:
    s = ContrarianStrategy()
    strategies.append(("contrarian_reversal", s))
    print(f"  ✅ ContrarianStrategy: {s.name} v{s.version}")
except Exception as e:
    print(f"  ❌ ContrarianStrategy instantiation failed: {e}")
    sys.exit(1)

try:
    s = SentimentMeanReversionStrategy()
    strategies.append(("sentiment_mean_reversion", s))
    print(f"  ✅ SentimentMeanReversionStrategy: {s.name} v{s.version}")
except Exception as e:
    print(f"  ❌ SentimentMeanReversionStrategy instantiation failed: {e}")
    sys.exit(1)

try:
    s = VolatilitySentimentStrategy()
    strategies.append(("volatility_sentiment", s))
    print(f"  ✅ VolatilitySentimentStrategy: {s.name} v{s.version}")
except Exception as e:
    print(f"  ❌ VolatilitySentimentStrategy instantiation failed: {e}")
    sys.exit(1)

# Test 3: Check interface compliance
print("\nTest 3: Checking BaseStrategy interface compliance...")

for expected_name, strategy in strategies:
    # Check name property
    if strategy.name != expected_name:
        print(f"  ⚠️  {strategy.__class__.__name__}: name mismatch (expected '{expected_name}', got '{strategy.name}')")
    else:
        print(f"  ✅ {strategy.__class__.__name__}: name = {strategy.name}")
    
    # Check version property
    if not hasattr(strategy, 'version') or not strategy.version:
        print(f"  ❌ {strategy.__class__.__name__}: missing version")
        sys.exit(1)
    
    # Check analyze method
    if not hasattr(strategy, 'analyze'):
        print(f"  ❌ {strategy.__class__.__name__}: missing analyze() method")
        sys.exit(1)
    
    # Check get_risk_controls_for_signal method
    if not hasattr(strategy, 'get_risk_controls_for_signal'):
        print(f"  ❌ {strategy.__class__.__name__}: missing get_risk_controls_for_signal() method")
        sys.exit(1)
    
    # Check is_stateful property
    if not hasattr(strategy, 'is_stateful'):
        print(f"  ❌ {strategy.__class__.__name__}: missing is_stateful property")
        sys.exit(1)

# Test 4: Import registration module
print("\nTest 4: Importing registration module...")

try:
    from polytrader.signals.polymarket.strategies.register_sentiment_strategies import (
        register_sentiment_strategies,
    )
    print("  ✅ register_sentiment_strategies imported")
except Exception as e:
    print(f"  ❌ register_sentiment_strategies import failed: {e}")
    sys.exit(1)

# Summary
print("\n" + "=" * 70)
print("✅ ALL VALIDATION TESTS PASSED")
print("=" * 70)
print("\nAgent 02 Strategies:")
for expected_name, strategy in strategies:
    print(f"  • {strategy.__class__.__name__} ({strategy.name} v{strategy.version})")

print("\nNext steps:")
print("  1. Register strategies: python3 scripts/register_agent_02.py")
print("  2. Run backtests: python3 scripts/agent_competition.py run --agents sentiment_trader")
print()
