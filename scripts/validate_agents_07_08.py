"""
Validation script to test Agent 07 and 08 implementations.

Tests imports, logic, and basic functionality without running full backtests.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

def test_agent_07_imports():
    """Test Agent 07 component imports."""
    print("Testing Agent 07 imports...")
    
    try:
        from polytrader.signals.polymarket.market_efficiency_scorer import (
            MarketEfficiencyScorer,
            EfficiencyScore,
            BotActivityScore,
            MarketRegime,
        )
        print("✅ MarketEfficiencyScorer imports successful")
        
        from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter
        print("✅ AntiArbitrageFilter imports successful")
        
        from polytrader.signals.polymarket.strategies.market_efficiency_strategy import (
            MarketEfficiencyStrategy,
        )
        print("✅ MarketEfficiencyStrategy imports successful")
        
        from polytrader.signals.polymarket.strategies.market_efficiency_mixin import (
            MarketEfficiencyMixin,
        )
        print("✅ MarketEfficiencyMixin imports successful")
        
        return True
    except Exception as e:
        print(f"❌ Agent 07 import failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_agent_08_imports():
    """Test Agent 08 component imports."""
    print("\nTesting Agent 08 imports...")
    
    try:
        from polytrader.signals.polymarket.time_decay_analyzer import (
            TimeDecayAnalyzer,
            ConvergenceModel,
            OptimalTiming,
            TimingDecision,
            PricePath,
        )
        print("✅ TimeDecayAnalyzer imports successful")
        
        from polytrader.signals.polymarket.strategies.time_decay_strategy import (
            TimeDecayStrategy,
        )
        print("✅ TimeDecayStrategy imports successful")
        
        return True
    except Exception as e:
        print(f"❌ Agent 08 import failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_enhanced_strategies():
    """Test enhanced example strategies."""
    print("\nTesting enhanced strategies...")
    
    try:
        from polytrader.signals.polymarket.strategies.examples.mean_reversion_strategy import (
            MeanReversionStrategy,
        )
        
        # Check if it has efficiency mixin
        strategy = MeanReversionStrategy(use_efficiency_filter=True)
        
        # Check if mixin methods exist
        assert hasattr(strategy, 'should_trade_market'), "Missing should_trade_market method"
        assert hasattr(strategy, 'adjust_signal_confidence_by_efficiency'), "Missing adjust method"
        assert hasattr(strategy, 'efficiency_scorer'), "Missing efficiency_scorer"
        
        print("✅ MeanReversionStrategy enhanced successfully")
        
        from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
            TrendFollowingStrategy,
        )
        
        strategy = TrendFollowingStrategy(use_efficiency_filter=True)
        assert hasattr(strategy, 'should_trade_market'), "Missing should_trade_market method"
        
        print("✅ TrendFollowingStrategy enhanced successfully")
        
        return True
    except Exception as e:
        print(f"❌ Enhanced strategies test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_efficiency_scorer_logic():
    """Test efficiency scorer basic logic."""
    print("\nTesting efficiency scorer logic...")
    
    try:
        from polytrader.signals.polymarket.market_efficiency_scorer import (
            MarketEfficiencyScorer,
            MarketRegime,
        )
        from polytrader.core.models_polymarket import Market
        from decimal import Decimal
        
        scorer = MarketEfficiencyScorer()
        
        # Test with a mock market
        market = Market(
            id="test_market",
            slug="test",
            question="Test question?",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            volume_total=Decimal("10000"),
            liquidity=Decimal("5000"),
        )
        
        score = scorer.calculate_efficiency_score(market)
        
        assert 0.0 <= score.efficiency_score <= 1.0, "Efficiency score out of range"
        assert 0.0 <= score.bot_activity_score <= 1.0, "Bot score out of range"
        assert 0.0 <= score.priority <= 1.0, "Priority out of range"
        assert isinstance(score.regime, MarketRegime), "Invalid regime type"
        
        print(f"✅ Efficiency scorer working (score: {score.efficiency_score:.2f}, priority: {score.priority:.2f})")
        
        return True
    except Exception as e:
        print(f"❌ Efficiency scorer logic test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_time_decay_logic():
    """Test time decay analyzer basic logic."""
    print("\nTesting time decay logic...")
    
    try:
        from polytrader.signals.polymarket.time_decay_analyzer import TimeDecayAnalyzer
        from polytrader.core.models_polymarket import Market
        from datetime import datetime, timedelta
        from decimal import Decimal
        
        analyzer = TimeDecayAnalyzer()
        
        # Test with a mock market
        market = Market(
            id="test_market",
            slug="test",
            question="Test sports event?",
            description="Test",
            category="sports",
            status="open",
            market_type="binary",
            end_date=datetime.utcnow() + timedelta(hours=3),
            liquidity=Decimal("10000"),
        )
        
        model = analyzer.calculate_convergence_rate(market)
        
        assert model.convergence_rate > 0, "Invalid convergence rate"
        assert model.half_life.total_seconds() > 0, "Invalid half_life"
        assert 0.0 <= model.volatility <= 1.0, "Invalid volatility"
        
        print(f"✅ Time decay analyzer working (rate: {model.convergence_rate:.4f}, half_life: {model.half_life})")
        
        return True
    except Exception as e:
        print(f"❌ Time decay logic test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all validation tests."""
    print("=" * 60)
    print("AGENT 07 & 08 VALIDATION TESTS")
    print("=" * 60)
    
    results = []
    
    # Test Agent 07
    results.append(("Agent 07 Imports", test_agent_07_imports()))
    results.append(("Agent 08 Imports", test_agent_08_imports()))
    results.append(("Enhanced Strategies", test_enhanced_strategies()))
    results.append(("Efficiency Scorer Logic", test_efficiency_scorer_logic()))
    results.append(("Time Decay Logic", test_time_decay_logic()))
    
    # Summary
    print("\n" + "=" * 60)
    print("VALIDATION SUMMARY")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{test_name:.<50} {status}")
    
    print("=" * 60)
    print(f"Results: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All validation tests PASSED!")
        print("\nNext steps:")
        print("1. Register agents: python3 scripts/register_agent_07.py")
        print("2. Check data: python3 scripts/check_historical_data.py")
        print("3. Run backtest: python3 scripts/agent_competition.py run --agents market_efficiency")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) FAILED - review errors above")
        return 1


if __name__ == "__main__":
    sys.exit(main())
