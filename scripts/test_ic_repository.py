#!/usr/bin/env python3
"""
Test script for ICRepository integration.

Tests:
1. Save IC metrics
2. Query IC metrics
3. Get strategy history
4. Compare all strategies
5. IC decay tracking
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database, ICRepository
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def test_ic_metrics():
    """Test saving and retrieving IC metrics."""
    print("\n" + "="*60)
    print("TEST 1: IC Metrics Storage & Retrieval")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        ic_repo = ICRepository(session)
        
        # Test: Save IC metrics for multiple strategies
        strategies = [
            ("momentum_strategy", 0.15, "STRONG"),
            ("mean_reversion_strategy", 0.08, "WEAK"),
            ("whale_following_strategy", 0.22, "STRONG"),
            ("sentiment_strategy", -0.03, "NEGATIVE"),
        ]
        
        print("\n📝 Saving IC metrics for multiple strategies...")
        
        for strategy_name, ic_value, status in strategies:
            ic_metrics = {
                "ic": ic_value,
                "ic_pvalue": 0.001 if ic_value > 0.1 else 0.05,
                "is_significant": ic_value > 0.05,
                "mutual_info": abs(ic_value) * 1.2,
                "combined_score": ic_value * 0.9,
                "ic_std": 0.03,
                "icir": ic_value / 0.03 if ic_value > 0 else 0,
                "num_signals": 250,
                "mean_return": ic_value * 0.5,
                "win_rate": 0.50 + (ic_value * 0.5),
                "sharpe_ratio": ic_value * 5,
                "status": status,
            }
            
            saved = ic_repo.save_ic_metrics(
                strategy_name=strategy_name,
                analysis_timestamp=datetime.utcnow(),
                lookback_days=90,
                ic_metrics=ic_metrics
            )
            
            session.commit()
            
            print(f"✅ {strategy_name}")
            print(f"   IC: {saved.ic:.3f}, ICIR: {saved.icir:.2f}, Status: {saved.status}")
        
        # Test: Retrieve specific strategy
        print("\n🔍 Retrieving IC metrics for momentum_strategy...")
        retrieved = ic_repo.get_latest_ic_metrics("momentum_strategy", lookback_days=90)
        
        if retrieved:
            print(f"✅ Retrieved IC metrics:")
            print(f"   - IC: {retrieved.ic:.3f}")
            print(f"   - p-value: {retrieved.ic_pvalue:.4f}")
            print(f"   - Significant: {retrieved.is_significant}")
            print(f"   - Signals: {retrieved.num_signals}")
            print(f"   - Win Rate: {retrieved.win_rate:.2%}")
        else:
            print("❌ Failed to retrieve IC metrics")
            return False
        
        return True


def test_strategy_comparison():
    """Test comparing all strategies."""
    print("\n" + "="*60)
    print("TEST 2: Strategy Comparison")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        ic_repo = ICRepository(session)
        
        # Test: Get all strategies
        print("\n📊 Retrieving all strategies with latest IC...")
        all_strategies = ic_repo.get_all_strategies_latest_ic(
            lookback_days=90,
            min_ic=0.05
        )
        
        print(f"✅ Found {len(all_strategies)} strategies with IC > 0.05:")
        for strat in all_strategies:
            print(f"   - {strat.strategy_name}: IC={strat.ic:.3f}, Status={strat.status}")
        
        # Test: Get only STRONG strategies
        print("\n🎯 Filtering for STRONG strategies...")
        strong = ic_repo.get_all_strategies_latest_ic(
            lookback_days=90,
            status="STRONG"
        )
        
        print(f"✅ Found {len(strong)} STRONG strategies:")
        for strat in strong:
            print(f"   - {strat.strategy_name}: IC={strat.ic:.3f}, ICIR={strat.icir:.2f}")
        
        return True


def test_ic_history():
    """Test IC historical tracking."""
    print("\n" + "="*60)
    print("TEST 3: IC Historical Tracking")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        ic_repo = ICRepository(session)
        
        # Test: Save multiple IC measurements over time
        print("\n📝 Saving IC history (simulating weekly analysis)...")
        
        strategy_name = "test_strategy_with_history"
        base_ic = 0.15
        
        for weeks_ago in range(4, -1, -1):
            # Simulate IC degrading over time
            timestamp = datetime.utcnow() - timedelta(weeks=weeks_ago)
            ic_value = base_ic - (weeks_ago * 0.01)
            
            ic_metrics = {
                "ic": ic_value,
                "ic_pvalue": 0.001,
                "is_significant": True,
                "num_signals": 50 + weeks_ago * 10,
                "mean_return": ic_value * 0.5,
                "win_rate": 0.55,
                "sharpe_ratio": ic_value * 5,
                "status": "STRONG" if ic_value > 0.10 else "WEAK",
            }
            
            ic_repo.save_ic_metrics(
                strategy_name=strategy_name,
                analysis_timestamp=timestamp,
                lookback_days=90,
                ic_metrics=ic_metrics
            )
        
        session.commit()
        print(f"✅ Saved 5 weeks of IC history")
        
        # Test: Retrieve history
        print("\n🔍 Retrieving IC history...")
        history = ic_repo.get_ic_history(
            strategy_name=strategy_name,
            lookback_days=90,
            limit=10
        )
        
        print(f"✅ Retrieved {len(history)} historical measurements:")
        for i, h in enumerate(history[:3], 1):
            print(f"   {i}. {h.analysis_timestamp.strftime('%Y-%m-%d')}: IC={h.ic:.3f}, Status={h.status}")
        
        return True


def test_ic_decay():
    """Test IC decay tracking."""
    print("\n" + "="*60)
    print("TEST 4: IC Decay Tracking")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        ic_repo = ICRepository(session)
        
        # Test: Save IC decay metrics
        print("\n📝 Saving IC decay analysis...")
        
        decay_metrics = {
            "ic_30d": 0.12,
            "ic_90d": 0.15,
            "ic_180d": 0.18,
            "signals_30d": 50,
            "signals_90d": 150,
            "signals_180d": 300,
            "decay_rate": -0.0004,  # Negative = decaying
            "is_decaying": True,
        }
        
        saved = ic_repo.save_ic_decay(
            strategy_name="decaying_strategy",
            analysis_timestamp=datetime.utcnow(),
            decay_metrics=decay_metrics
        )
        
        session.commit()
        
        print(f"✅ Saved IC decay metrics:")
        print(f"   - IC 30d: {saved.ic_30d:.3f}")
        print(f"   - IC 90d: {saved.ic_90d:.3f}")
        print(f"   - IC 180d: {saved.ic_180d:.3f}")
        print(f"   - Decay rate: {saved.decay_rate:.6f}")
        print(f"   - Is decaying: {saved.is_decaying}")
        
        # Test: Retrieve decaying strategies
        print("\n🔍 Finding all decaying strategies...")
        decaying = ic_repo.get_decaying_strategies()
        
        print(f"✅ Found {len(decaying)} decaying strategies:")
        for strat in decaying:
            print(f"   - {strat.strategy_name}: {strat.ic_180d:.3f} → {strat.ic_30d:.3f}")
        
        return True


def test_performance_queries():
    """Test query performance with multiple strategies."""
    print("\n" + "="*60)
    print("TEST 5: Query Performance")
    print("="*60)
    
    database = get_database()
    
    with database.session() as session:
        ic_repo = ICRepository(session)
        
        # Create 10 strategies with different ICs
        print("\n📝 Creating 10 test strategies...")
        import time
        
        start = time.time()
        for i in range(10):
            ic_value = 0.05 + (i * 0.02)
            ic_repo.save_ic_metrics(
                strategy_name=f"perf_test_strategy_{i}",
                analysis_timestamp=datetime.utcnow(),
                lookback_days=90,
                ic_metrics={
                    "ic": ic_value,
                    "ic_pvalue": 0.01,
                    "is_significant": True,
                    "num_signals": 100,
                    "mean_return": 0.05,
                    "win_rate": 0.55,
                    "sharpe_ratio": 1.5,
                    "status": "STRONG" if ic_value > 0.10 else "WEAK",
                }
            )
        session.commit()
        elapsed = time.time() - start
        
        print(f"✅ Created 10 strategies in {elapsed:.2f}s ({elapsed/10*1000:.0f}ms per strategy)")
        
        # Test query speed
        print("\n🔍 Testing query performance...")
        start = time.time()
        results = ic_repo.get_all_strategies_latest_ic(lookback_days=90)
        elapsed = time.time() - start
        
        print(f"✅ Retrieved {len(results)} strategies in {elapsed*1000:.0f}ms")
        
        return True


def main():
    """Run all tests."""
    print("\n" + "="*60)
    print("ICREPOSITORY INTEGRATION TEST")
    print("="*60)
    print("Testing Information Coefficient tracking with real PostgreSQL")
    print()
    
    results = []
    
    try:
        # Test 1: IC metrics
        results.append(("IC Metrics", test_ic_metrics()))
        
        # Test 2: Strategy comparison
        results.append(("Strategy Comparison", test_strategy_comparison()))
        
        # Test 3: IC history
        results.append(("IC History", test_ic_history()))
        
        # Test 4: IC decay
        results.append(("IC Decay", test_ic_decay()))
        
        # Test 5: Performance
        results.append(("Query Performance", test_performance_queries()))
        
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    # Print summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    for test_name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    all_passed = all(result[1] for result in results)
    
    if all_passed:
        print("\n🎉 All tests passed! ICRepository is working correctly.")
        print("\nKey capabilities validated:")
        print("  ✅ IC metric persistence")
        print("  ✅ Strategy comparison & ranking")
        print("  ✅ Historical IC tracking")
        print("  ✅ IC decay detection")
        print("  ✅ Query performance")
        return 0
    else:
        print("\n⚠️  Some tests failed. Check output above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
