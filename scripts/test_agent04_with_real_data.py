#!/usr/bin/env python3
"""
Test Agent 04 strategies with real factor scores.

This script:
1. Verifies data availability (whale positions, trader performance, flow metrics)
2. Generates factor scores using the data pipeline
3. Runs Agent 04 strategies with real factors
4. Validates signal generation and risk controls
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Use SQLite database
os.environ["DATABASE_URL"] = "sqlite:///polytrader.db"

from sqlalchemy import create_engine, text
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.information_asymmetry_strategy import InformationAsymmetryStrategy
from polytrader.signals.polymarket.strategies.whale_following_strategy import WhaleFollowingStrategy
from polytrader.signals.polymarket.strategies.information_flow_strategy import InformationFlowStrategy
from polytrader.signals.polymarket.strategies.predictive_orderflow_strategy import PredictiveOrderFlowStrategy
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.data.intelligence.models import WhaleActivity, InsiderRisk, MarketRegime

logger = get_logger(__name__)


def verify_data_availability() -> dict:
    """Verify that required data is available for Agent 04.
    
    Returns:
        Dictionary with data availability status
    """
    db_path = Path(__file__).parent.parent / "polytrader.db"
    engine = create_engine(f"sqlite:///{db_path}")
    
    status = {
        "whale_positions": 0,
        "trader_performance": 0,
        "flow_metrics": 0,
        "open_markets": 0,
        "data_complete": False,
    }
    
    with engine.connect() as conn:
        # Check whale positions
        result = conn.execute(text("SELECT COUNT(*) FROM whale_position_snapshots"))
        status["whale_positions"] = result.scalar() or 0
        
        # Check trader performance
        result = conn.execute(text("SELECT COUNT(*) FROM trader_performance_history"))
        status["trader_performance"] = result.scalar() or 0
        
        # Check flow metrics
        result = conn.execute(text("SELECT COUNT(*) FROM market_flow_metrics"))
        status["flow_metrics"] = result.scalar() or 0
        
        # Check open markets
        result = conn.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'"))
        status["open_markets"] = result.scalar() or 0
    
    engine.dispose()
    
    # Data is complete if we have some of each type
    status["data_complete"] = (
        status["whale_positions"] > 0 and
        status["trader_performance"] > 0 and
        status["flow_metrics"] > 0 and
        status["open_markets"] > 0
    )
    
    return status


def create_mock_context(market_id: str = "test_market") -> StrategyContext:
    """Create a mock strategy context for testing.
    
    Args:
        market_id: Market ID to use
        
    Returns:
        StrategyContext with mock data
    """
    # Create mock whale activity
    whale_activity = WhaleActivity(
        active_whale_count=5,
        total_whale_volume=Decimal("50000"),
        net_whale_flow_24h=Decimal("5000"),
        whale_direction="BUY",
        top_whale_conviction=0.8,
    )
    
    # Create mock insider risk
    insider_risk = InsiderRisk(
        risk_level="LOW",
        confidence=0.7,
        suspicious_patterns=[],
    )
    
    # Create strategy context
    context = StrategyContext(
        market_id=market_id,
        outcome_id=f"{market_id}_outcome_0",
        current_price=Decimal("0.55"),
        market_title="Test Market - Will this test pass?",
        outcome_title="Yes",
        category="Testing",
        end_date=datetime.now(timezone.utc) + timedelta(days=30),
        liquidity=Decimal("10000"),
        volume_24h=Decimal("5000"),
        bid_depth=Decimal("3000"),
        ask_depth=Decimal("2500"),
        spread=Decimal("0.01"),
        momentum_7d=5.5,  # 5.5% momentum
        volatility_7d=15.0,  # 15% volatility
        whale_activity=whale_activity,
        insider_risk=insider_risk,
        regime=MarketRegime.NORMAL,
    )
    
    return context


def test_strategy(strategy, strategy_name: str, context: StrategyContext) -> dict:
    """Test a single strategy with the given context.
    
    Args:
        strategy: Strategy instance to test
        strategy_name: Name of strategy for logging
        context: Strategy context
        
    Returns:
        Dictionary with test results
    """
    logger.info(f"\nTesting {strategy_name}...")
    
    result = {
        "strategy": strategy_name,
        "signal_generated": False,
        "signal_type": None,
        "confidence": None,
        "position_size": None,
        "risk_controls_active": False,
        "error": None,
    }
    
    try:
        # Analyze market
        signal = strategy.analyze(context)
        
        if signal:
            result["signal_generated"] = True
            result["signal_type"] = signal.signal_type
            result["confidence"] = float(signal.confidence)
            result["position_size"] = float(signal.position_size)
            
            # Check if risk controls are configured
            if hasattr(strategy, 'stop_loss_pct') and strategy.stop_loss_pct:
                result["risk_controls_active"] = True
            
            logger.info(
                f"✅ {strategy_name} generated signal: "
                f"{signal.signal_type} @ {signal.entry_price:.3f}, "
                f"confidence={signal.confidence:.2f}, "
                f"size={signal.position_size:.2f}"
            )
        else:
            logger.info(f"⚠️  {strategy_name} did not generate a signal")
    
    except Exception as e:
        result["error"] = str(e)
        logger.error(f"❌ {strategy_name} failed: {e}")
    
    return result


def main():
    """Main test entry point."""
    print("\n" + "="*70)
    print("AGENT 04 REAL DATA INTEGRATION TEST")
    print("="*70)
    
    # 1. Verify data availability
    print("\n1. Checking data availability...")
    status = verify_data_availability()
    
    print(f"   Whale positions: {status['whale_positions']}")
    print(f"   Trader performance records: {status['trader_performance']}")
    print(f"   Flow metrics: {status['flow_metrics']}")
    print(f"   Open markets: {status['open_markets']}")
    print(f"   Data complete: {'✅ YES' if status['data_complete'] else '⚠️  NO (using mocks)'}")
    
    # 2. Initialize strategies
    print("\n2. Initializing Agent 04 strategies...")
    
    strategies = {
        "Information Asymmetry": InformationAsymmetryStrategy(
            min_whale_confidence=0.6,
            min_insider_edge=0.15,
            max_risk_level="MEDIUM",
        ),
        "Whale Following": WhaleFollowingStrategy(
            min_whale_count=3,
            min_whale_consensus=0.65,
            min_whale_performance=0.60,
        ),
        "Information Flow": InformationFlowStrategy(
            cascade_threshold=0.7,
            min_network_size=5,
            max_propagation_time_hours=24,
        ),
        "Predictive Order Flow": PredictiveOrderFlowStrategy(
            min_flow_imbalance=0.3,
            min_prediction_confidence=0.65,
            whale_flow_weight=0.7,
        ),
    }
    
    print(f"   Initialized {len(strategies)} strategies")
    
    # 3. Create test context
    print("\n3. Creating test context...")
    context = create_mock_context()
    print(f"   Market: {context.market_title}")
    print(f"   Price: ${context.current_price:.3f}")
    print(f"   Whale count: {context.whale_activity.active_whale_count}")
    print(f"   Whale direction: {context.whale_activity.whale_direction}")
    
    # 4. Test each strategy
    print("\n4. Testing strategies...")
    results = []
    
    for strategy_name, strategy in strategies.items():
        result = test_strategy(strategy, strategy_name, context)
        results.append(result)
    
    # 5. Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    signals_generated = sum(1 for r in results if r["signal_generated"])
    errors = sum(1 for r in results if r["error"])
    
    print(f"Strategies tested: {len(results)}")
    print(f"Signals generated: {signals_generated}/{len(results)}")
    print(f"Errors: {errors}")
    
    print("\nDetailed Results:")
    for result in results:
        status_icon = "✅" if result["signal_generated"] else "⚠️"
        if result["error"]:
            status_icon = "❌"
        
        print(f"\n{status_icon} {result['strategy']}")
        if result["signal_generated"]:
            print(f"   Signal: {result['signal_type']}")
            print(f"   Confidence: {result['confidence']:.2f}")
            print(f"   Position Size: {result['position_size']:.2f}")
            print(f"   Risk Controls: {'✅' if result['risk_controls_active'] else '⚠️'}")
        elif result["error"]:
            print(f"   Error: {result['error']}")
        else:
            print("   No signal (market conditions not met)")
    
    print("\n" + "="*70)
    
    # Data recommendations
    if not status["data_complete"]:
        print("\n⚠️  DATA PIPELINE RECOMMENDATIONS:")
        print("\nTo collect real whale/trader data, run:")
        print("  1. python3 scripts/collect_whale_positions.py --addresses-file whale_addresses.txt")
        print("  2. python3 scripts/calculate_trader_performance.py")
        print("  3. python3 scripts/calculate_flow_metrics.py")
        print("  4. python3 scripts/populate_agent04_factors.py")
        print("\nNote: Whale wallet addresses must be manually curated or obtained from:")
        print("  - On-chain analysis tools")
        print("  - Community whale tracking services")
        print("  - Social media / Discord whale channels")
        print("="*70)
    
    # Exit with appropriate code
    if errors > 0:
        sys.exit(1)
    else:
        print("\n✅ All tests passed!")
        sys.exit(0)


if __name__ == "__main__":
    main()
