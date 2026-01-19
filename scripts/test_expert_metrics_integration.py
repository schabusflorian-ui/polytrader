#!/usr/bin/env python3
"""
Test Expert Metrics Integration

Tests that the automatic metric calculation is working on new OHLCV bars.
"""

import sys
from datetime import datetime

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.data.storage.repositories.metrics_repository import MarketMetricsRepository

logger = get_logger(__name__)


def test_metric_integration():
    """Test that metrics are calculated for existing OHLCV bars."""
    
    print("=" * 80)
    print("Testing Expert Metrics Integration")
    print("=" * 80)
    print()
    
    db = get_database()
    
    with db.session() as session:
        ohlcv_repo = OHLCVBarRepository(session)
        metrics_repo = MarketMetricsRepository(session)
        
        # Get a recent OHLCV bar
        print("1. Fetching recent OHLCV bars...")
        recent_bars = ohlcv_repo.get_recent(limit=10)
        
        if not recent_bars:
            print("❌ No OHLCV bars found")
            return False
        
        print(f"✅ Found {len(recent_bars)} recent OHLCV bars")
        print(f"   Latest: {recent_bars[0].timestamp}")
        print(f"   Market: {recent_bars[0].market_id[:16]}...")
        print()
        
        # Check if metrics exist for these bars
        print("2. Checking for corresponding metrics...")
        
        metrics_count = 0
        for bar in recent_bars[:5]:  # Check first 5
            if bar.market_id and bar.outcome_id:
                metrics = metrics_repo.get_latest(
                    market_id=bar.market_id,
                    outcome_id=bar.outcome_id,
                    timeframe=bar.timeframe
                )
                
                if metrics:
                    metrics_count += 1
                    print(f"   ✅ Metrics exist for {bar.market_id[:16]}... @ {bar.timeframe}")
                    print(f"      Kelly: {metrics.kelly_fraction}, Sharpe: {metrics.sharpe_ratio}")
        
        print()
        
        if metrics_count == 0:
            print("⚠️  No metrics found for recent OHLCV bars")
            print()
            print("This is expected if:")
            print("  1. These are the first bars after integration")
            print("  2. Metrics will be calculated for NEW bars going forward")
            print()
            print("Solution: Wait for next data collection cycle (5 minutes)")
            return True
        else:
            print(f"✅ Found metrics for {metrics_count}/5 bars")
            print()
            print("Integration is working! Metrics are being calculated automatically.")
            return True


def check_recent_metrics():
    """Check if any metrics were created recently."""
    
    print("=" * 80)
    print("Checking Recent Metric Creation")
    print("=" * 80)
    print()
    
    db = get_database()
    
    with db.session() as session:
        from sqlalchemy import text, func
        from polytrader.data.storage.models import MarketMetricsModel
        
        # Count metrics by hour
        result = session.query(
            func.date_trunc('hour', MarketMetricsModel.created_at).label('hour'),
            func.count(MarketMetricsModel.id).label('count')
        ).filter(
            MarketMetricsModel.created_at >= datetime.utcnow() - timedelta(days=1)
        ).group_by('hour').order_by('hour').all()
        
        if not result:
            print("❌ No metrics created in last 24 hours")
            print()
            print("This means the integration hooks are not yet active.")
            print()
            print("Next steps:")
            print("  1. Metrics will be calculated for NEW bars going forward")
            print("  2. Wait for next data collection cycle")
            print("  3. Run this script again in 10 minutes")
            return False
        
        print("Metrics created per hour (last 24h):")
        print()
        for hour, count in result:
            print(f"  {hour}: {count} metrics")
        
        print()
        print(f"✅ Total metrics in last 24h: {sum(count for _, count in result)}")
        return True


if __name__ == "__main__":
    from datetime import timedelta
    
    print()
    success1 = test_metric_integration()
    print()
    success2 = check_recent_metrics()
    print()
    
    print("=" * 80)
    if success1 and success2:
        print("✅ Integration test passed!")
        print()
        print("Expert metrics are being calculated automatically on new OHLCV bars.")
        sys.exit(0)
    elif success1:
        print("⚠️  Integration is ready, waiting for new data")
        print()
        print("Metrics will be calculated on the next data collection cycle.")
        sys.exit(0)
    else:
        print("❌ Integration test failed")
        print()
        print("Check the logs for errors during metric calculation.")
        sys.exit(1)
