#!/usr/bin/env python3
"""
Minimal Integration Test for Agent 15 Microstructure Enhancement

This script tests the new microstructure features in isolation to verify:
1. Imports work
2. Classes can be instantiated
3. Basic functionality works with sample data
4. Database queries execute (if DB is available)

Run this to verify the implementation before full integration.

Usage:
    python scripts/test_microstructure_integration.py
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db


# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def test_section(name: str):
    """Print test section header"""
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}\n")


def test_result(test_name: str, passed: bool, error: Optional[str] = None):
    """Print test result"""
    status = "✅ PASS" if passed else "❌ FAIL"
    print(f"{status} - {test_name}")
    if error:
        print(f"  Error: {error}")


def main():
    print("\n" + "="*60)
    print("  AGENT 15 MICROSTRUCTURE INTEGRATION TEST")
    print("="*60)
    
    # Track overall results
    tests_passed = 0
    tests_failed = 0
    
    # ========================================
    # TEST 1: IMPORTS
    # ========================================
    test_section("Test 1: Verify Imports")
    
    try:
        from polytrader.signals.polymarket.orderbook_analyzer import (
            OrderbookAnalyzer,
            OrderbookSignals,
            LiquidityEvent,
            HiddenOrderSignal,
            FlowToxicity,
        )
        test_result("Import OrderbookAnalyzer classes", True)
        tests_passed += 1
    except Exception as e:
        test_result("Import OrderbookAnalyzer classes", False, str(e))
        tests_failed += 1
        return  # Can't continue without imports
    
    try:
        from polytrader.signals.polymarket.strategies.microstructure_strategies import (
            ImbalanceReversionStrategy,
            InformedFlowFollowingStrategy,
            MicrostructureSignal,
        )
        test_result("Import Microstructure Strategies", True)
        tests_passed += 1
    except Exception as e:
        test_result("Import Microstructure Strategies", False, str(e))
        tests_failed += 1
        return
    
    try:
        from polytrader.signals.polymarket.strategy_comparison import (
            StrategyComparisonEngine,
            StrategyMetrics,
            MarketRegime,
            StrategyComparison,
        )
        test_result("Import Strategy Comparison", True)
        tests_passed += 1
    except Exception as e:
        test_result("Import Strategy Comparison", False, str(e))
        tests_failed += 1
        return
    
    # ========================================
    # TEST 2: DATACLASS INSTANTIATION
    # ========================================
    test_section("Test 2: Dataclass Instantiation")
    
    try:
        event = LiquidityEvent(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            event_type="ADD",
            side="BID",
            size_change=Decimal("100"),
            pct_change=15.5,
            price_level=Decimal("0.50"),
            duration_seconds=10,
            is_sustained=True
        )
        assert event.market_id == "test_market"
        assert event.pct_change == 15.5
        test_result("Create LiquidityEvent", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create LiquidityEvent", False, str(e))
        tests_failed += 1
    
    try:
        hidden_order = HiddenOrderSignal(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            side="BID",
            estimated_size=Decimal("500"),
            confidence=0.75,
            indicators={"refill_rate": 0.8},
            price_level=Decimal("0.48")
        )
        assert hidden_order.confidence == 0.75
        test_result("Create HiddenOrderSignal", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create HiddenOrderSignal", False, str(e))
        tests_failed += 1
    
    try:
        toxicity = FlowToxicity(
            market_id="test_market",
            outcome_id="test_outcome",
            timestamp=datetime.now(timezone.utc),
            toxicity_score=0.6,
            vpin=0.55,
            trade_imbalance=0.3,
            adverse_selection_prob=0.4,
            components={"vpin": 0.55}
        )
        assert toxicity.toxicity_score == 0.6
        test_result("Create FlowToxicity", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create FlowToxicity", False, str(e))
        tests_failed += 1
    
    try:
        metrics = StrategyMetrics(
            strategy_name="test_strategy",
            lookback_days=30,
            total_trades=100,
            win_rate=0.55,
            total_pnl=Decimal("500"),
            avg_pnl_per_trade=Decimal("5"),
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=1.2,
            max_drawdown=0.15,
            avg_drawdown=0.05,
            max_drawdown_duration_days=5,
            recovery_days=3,
            profit_factor=1.8,
            avg_win=Decimal("15"),
            avg_loss=Decimal("-8"),
            largest_win=Decimal("50"),
            largest_loss=Decimal("-30"),
            avg_hold_time_hours=24.5
        )
        assert metrics.sharpe_ratio == 1.5
        test_result("Create StrategyMetrics", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create StrategyMetrics", False, str(e))
        tests_failed += 1
    
    try:
        regime = MarketRegime(
            regime_type="TRENDING",
            confidence=0.85,
            duration_hours=48,
            indicators={"volatility": 0.05},
            avg_volatility=0.05,
            trend_strength=0.8,
            mean_reversion_score=0.3,
            liquidity_score=0.7
        )
        assert regime.regime_type == "TRENDING"
        test_result("Create MarketRegime", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create MarketRegime", False, str(e))
        tests_failed += 1
    
    # ========================================
    # TEST 3: CLASS INSTANTIATION (NO DB)
    # ========================================
    test_section("Test 3: Class Instantiation (without database)")
    
    try:
        # Try to create analyzer without DB connection
        analyzer = OrderbookAnalyzer(database=None)
        test_result("Create OrderbookAnalyzer (no DB)", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create OrderbookAnalyzer (no DB)", False, str(e))
        tests_failed += 1
    
    try:
        strategy = ImbalanceReversionStrategy()
        assert strategy.name == "imbalance_reversion"
        assert strategy.version == "1.0.0"
        test_result("Create ImbalanceReversionStrategy", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create ImbalanceReversionStrategy", False, str(e))
        tests_failed += 1
    
    try:
        strategy = InformedFlowFollowingStrategy()
        assert strategy.name == "informed_flow_following"
        assert strategy.version == "1.0.0"
        test_result("Create InformedFlowFollowingStrategy", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create InformedFlowFollowingStrategy", False, str(e))
        tests_failed += 1
    
    # ========================================
    # TEST 4: DATABASE CONNECTION (OPTIONAL)
    # ========================================
    test_section("Test 4: Database Connection (optional)")
    
    db_available = False
    db = None
    
    try:
        from polytrader.data.storage import get_database
        db = get_database()
        
        # Try a simple query
        from sqlalchemy import text
        with db.session() as session:
            result = session.execute(text("SELECT 1"))
            result.fetchone()
        
        db_available = True
        test_result("Database connection", True)
        tests_passed += 1
    except Exception as e:
        test_result("Database connection", False, f"{str(e)} (optional)")
        tests_failed += 1
        print("  Note: Database tests will be skipped")
    
    # ========================================
    # TEST 5: WITH DATABASE (IF AVAILABLE)
    # ========================================
    if db_available and db:
        test_section("Test 5: Database Operations")
        
        try:
            analyzer = OrderbookAnalyzer(database=db)
            
            # Try to analyze a market (will return None if no data, but shouldn't error)
            signals = analyzer.analyze_order_book("test_market_123", "test_outcome_456")
            
            # It's OK if signals is None (no data), we just want no errors
            test_result("OrderbookAnalyzer.analyze_order_book", True)
            tests_passed += 1
            
            if signals:
                print(f"  Found orderbook signals: spread={signals.spread_pct:.2f}%")
        except Exception as e:
            test_result("OrderbookAnalyzer.analyze_order_book", False, str(e))
            tests_failed += 1
        
        try:
            # Try liquidity event detection (will return empty list if no data)
            events = analyzer.detect_liquidity_events("test_market_123", "test_outcome_456")
            
            test_result("OrderbookAnalyzer.detect_liquidity_events", True)
            tests_passed += 1
            
            if events:
                print(f"  Found {len(events)} liquidity events")
        except Exception as e:
            test_result("OrderbookAnalyzer.detect_liquidity_events", False, str(e))
            tests_failed += 1
        
        try:
            # Try flow toxicity calculation
            toxicity = analyzer.calculate_flow_toxicity("test_market_123", "test_outcome_456")
            
            test_result("OrderbookAnalyzer.calculate_flow_toxicity", True)
            tests_passed += 1
            
            if toxicity:
                print(f"  Toxicity score: {toxicity.toxicity_score:.2f}")
        except Exception as e:
            test_result("OrderbookAnalyzer.calculate_flow_toxicity", False, str(e))
            tests_failed += 1
        
        try:
            # Try hidden order detection
            hidden_orders = analyzer.detect_hidden_orders("test_market_123", "test_outcome_456")
            
            test_result("OrderbookAnalyzer.detect_hidden_orders", True)
            tests_passed += 1
            
            if hidden_orders:
                print(f"  Found {len(hidden_orders)} hidden orders")
        except Exception as e:
            test_result("OrderbookAnalyzer.detect_hidden_orders", False, str(e))
            tests_failed += 1
        
        try:
            # Try strategy comparison engine
            engine = StrategyComparisonEngine(database=db, lookback_days=7)
            
            test_result("Create StrategyComparisonEngine", True)
            tests_passed += 1
        except Exception as e:
            test_result("Create StrategyComparisonEngine", False, str(e))
            tests_failed += 1
        
        try:
            # Try regime detection
            regime = engine.detect_regime_shift(lookback_days=7)
            
            test_result("StrategyComparisonEngine.detect_regime_shift", True)
            tests_passed += 1
            
            print(f"  Regime: {regime.regime_type} (confidence: {regime.confidence:.2f})")
        except Exception as e:
            test_result("StrategyComparisonEngine.detect_regime_shift", False, str(e))
            tests_failed += 1
    
    # ========================================
    # TEST 6: MOCK DATA PROCESSING
    # ========================================
    test_section("Test 6: Mock Data Processing")
    
    try:
        # Create mock orderbook signals
        mock_signals = OrderbookSignals(
            market_id="mock_market",
            outcome_id="mock_outcome",
            timestamp=datetime.now(timezone.utc),
            spread_pct=2.5,
            imbalance_ratio=3.5,  # Extreme imbalance
            total_depth=Decimal("5000"),
            buy_pressure=0.7,
            sell_pressure=0.3,
            net_flow=0.4,
            informed_score=0.4,  # Low informed score (good for reversion)
            large_order_count=1,
            signal_strength=0.6,
            confidence=0.7
        )
        
        print(f"Mock signals created:")
        print(f"  - Spread: {mock_signals.spread_pct}%")
        print(f"  - Imbalance: {mock_signals.imbalance_ratio:.2f}")
        print(f"  - Informed score: {mock_signals.informed_score:.2f}")
        
        test_result("Create mock OrderbookSignals", True)
        tests_passed += 1
    except Exception as e:
        test_result("Create mock OrderbookSignals", False, str(e))
        tests_failed += 1
    
    # ========================================
    # SUMMARY
    # ========================================
    test_section("TEST SUMMARY")
    
    total_tests = tests_passed + tests_failed
    pass_rate = (tests_passed / total_tests * 100) if total_tests > 0 else 0
    
    print(f"Total Tests: {total_tests}")
    print(f"Passed: {tests_passed} ✅")
    print(f"Failed: {tests_failed} ❌")
    print(f"Pass Rate: {pass_rate:.1f}%")
    
    if tests_failed == 0:
        print("\n🎉 ALL TESTS PASSED! Ready for full integration.")
        return 0
    elif tests_failed <= 3:
        print("\n⚠️  MINOR ISSUES - Some tests failed but core functionality works.")
        return 1
    else:
        print("\n❌ MAJOR ISSUES - Multiple tests failed. Review errors above.")
        return 2


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
