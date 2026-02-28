#!/usr/bin/env python3
"""Check historical data collection status."""

from datetime import datetime, timedelta, timezone
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OHLCVBarModel


def check_data_collection():
    """Check status of historical data collection."""
    
    print("=" * 70)
    print("📊 HISTORICAL DATA COLLECTION STATUS")
    print("=" * 70)
    print()
    
    try:
        db = get_database()
        with db.session() as session:
            # Check markets
            market_count = session.query(MarketModel).count()
            print(f"📈 Markets in Database: {market_count:,}")
            
            if market_count > 0:
                # Get some market details
                recent_markets = session.query(MarketModel).order_by(
                    MarketModel.created_at.desc()
                ).limit(5).all()
                
                print()
                print("Recent Markets:")
                for i, market in enumerate(recent_markets, 1):
                    print(f"  {i}. {market.question[:50]}")
                    print(f"     ID: {market.id}")
                    print(f"     Created: {market.created_at}")
                print()
            
            # Check OHLCV bars
            bar_count = session.query(OHLCVBarModel).count()
            print(f"📊 OHLCV Bars Collected: {bar_count:,}")
            
            if bar_count > 0:
                # Get date range
                earliest_bar = session.query(OHLCVBarModel).order_by(
                    OHLCVBarModel.timestamp.asc()
                ).first()
                latest_bar = session.query(OHLCVBarModel).order_by(
                    OHLCVBarModel.timestamp.desc()
                ).first()
                
                if earliest_bar and latest_bar:
                    duration = latest_bar.timestamp - earliest_bar.timestamp
                    print(f"   Earliest: {earliest_bar.timestamp}")
                    print(f"   Latest:   {latest_bar.timestamp}")
                    print(f"   Duration: {duration.days} days, {duration.seconds // 3600} hours")
                    print()
                
                # Check recent collection activity
                one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
                recent_bars = session.query(OHLCVBarModel).filter(
                    OHLCVBarModel.timestamp >= one_hour_ago
                ).count()
                
                print(f"📈 Bars Collected (Last Hour): {recent_bars:,}")
                
                if recent_bars > 0:
                    print("   ✅ Data collection is ACTIVE")
                else:
                    print("   ⚠️  No recent data (collection may be stopped)")
                print()
            
            # Try to check orderbook snapshots (if table exists)
            try:
                # Note: This assumes OrderbookSnapshotModel is mapped in models
                # If not, this will just be skipped
                from polytrader.data.storage.models import OrderbookSnapshotModel
                
                snapshot_count = session.query(OrderbookSnapshotModel).count()
                print(f"📖 Orderbook Snapshots: {snapshot_count:,}")
                
                if snapshot_count > 0:
                    recent_snapshot = session.query(OrderbookSnapshotModel).order_by(
                        OrderbookSnapshotModel.timestamp.desc()
                    ).first()
                    print(f"   Latest: {recent_snapshot.timestamp}")
                    
                    # Check if recent
                    if datetime.now(timezone.utc) - recent_snapshot.timestamp < timedelta(minutes=5):
                        print("   ✅ Orderbook collection is ACTIVE")
                    else:
                        print("   ⚠️  No recent snapshots")
                print()
            except Exception:
                print("📖 Orderbook Snapshots: Not available yet")
                print("   (Table may not exist or no data collected)")
                print()
            
    except Exception as e:
        print(f"⚠️  Error accessing database: {e}")
        print()
        print("💡 This is normal if:")
        print("   - Database not initialized yet")
        print("   - Running in sandbox without DB access")
        print("   - First time setup")
        print()
        print("To initialize, run:")
        print("   python3 -m polytrader.data.storage.init_db")
        print()
    
    print("=" * 70)
    print("💡 COLLECTION RECOMMENDATIONS")
    print("=" * 70)
    print()
    print("For effective market making, you need:")
    print("  ✅ 1-2 weeks of tick data (for microstructure patterns)")
    print("  ✅ 1-3 months of OHLCV (for volatility/trend estimation)")
    print("  ✅ Real-time orderbook (for live trading)")
    print()
    print("🎯 PARALLEL APPROACH:")
    print("  1. Start live trading NOW with basic strategies")
    print("  2. Collect data while trading")
    print("  3. Backtest and optimize as data accumulates")
    print("  4. Deploy improved strategies iteratively")
    print()
    print("This maximizes learning and profit from day 1!")
    print()


if __name__ == "__main__":
    check_data_collection()
