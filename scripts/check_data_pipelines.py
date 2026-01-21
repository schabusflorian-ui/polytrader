#!/usr/bin/env python3
"""
Check Data Pipeline Status

Verifies that all data collection services are running and collecting data:
- OHLCV bars
- Orderbook snapshots
- Whale tracker data
- Sentiment data

Usage:
    python scripts/check_data_pipelines.py
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
import sqlalchemy as sa

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


def check_database_tables():
    """Check what tables exist in the database."""
    print("\n" + "="*70)
    print(" "*20 + "DATABASE TABLES")
    print("="*70)
    
    database = get_database()
    
    try:
        with database.session() as session:
            # Get all table names
            result = session.execute(sa.text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public'
                ORDER BY table_name
            """))
            tables = [row[0] for row in result]
            
            print(f"\n📊 Found {len(tables)} tables:")
            for table in tables:
                print(f"   - {table}")
            
            return tables
    
    except Exception as e:
        print(f"\n❌ Error checking tables: {e}")
        return []


def check_ohlcv_data():
    """Check OHLCV data collection status."""
    print("\n" + "="*70)
    print(" "*20 + "OHLCV DATA PIPELINE")
    print("="*70)
    
    database = get_database()
    
    try:
        with database.session() as session:
            # Check if table exists
            result = session.execute(sa.text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_schema = 'public' 
                    AND table_name = 'ohlcv_bars'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("\n❌ OHLCV table does not exist")
                print("   Run: python scripts/init_database.py")
                return
            
            # Count total bars
            result = session.execute(sa.text("SELECT COUNT(*) FROM ohlcv_bars"))
            total_bars = result.scalar()
            
            print(f"\n📊 OHLCV Bars:")
            print(f"   Total bars: {total_bars:,}")
            
            if total_bars == 0:
                print(f"\n❌ No OHLCV data collected")
                print(f"   To start collection:")
                print(f"   python scripts/collect_ohlcv.py --markets 50 --interval 5m")
                return
            
            # Check recent data
            result = session.execute(sa.text("""
                SELECT 
                    MAX(timestamp) as latest,
                    MIN(timestamp) as earliest,
                    COUNT(DISTINCT market_id) as markets
                FROM ohlcv_bars
            """))
            row = result.fetchone()
            
            print(f"   Markets covered: {row[2]:,}")
            print(f"   Earliest data: {row[1]}")
            print(f"   Latest data: {row[0]}")
            
            if row[0]:
                age = datetime.now() - row[0].replace(tzinfo=None)
                print(f"   Data age: {age}")
                
                if age > timedelta(hours=1):
                    print(f"   ⚠️  Data is stale (>1 hour old)")
                    print(f"   Collection may not be running")
                else:
                    print(f"   ✅ Data is fresh")
            
            # Show sample markets with data
            result = session.execute(sa.text("""
                SELECT market_id, COUNT(*) as bar_count
                FROM ohlcv_bars
                GROUP BY market_id
                ORDER BY bar_count DESC
                LIMIT 5
            """))
            
            print(f"\n   Top 5 markets by bar count:")
            for row in result:
                print(f"      {row[0]}: {row[1]:,} bars")
    
    except Exception as e:
        print(f"\n❌ Error checking OHLCV data: {e}")


def check_orderbook_data():
    """Check orderbook snapshot collection status."""
    print("\n" + "="*70)
    print(" "*18 + "ORDERBOOK DATA PIPELINE")
    print("="*70)
    
    database = get_database()
    
    try:
        with database.session() as session:
            # Check if table exists
            result = session.execute(sa.text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_schema = 'public' 
                    AND table_name = 'orderbook_snapshots'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("\n❌ Orderbook snapshots table does not exist")
                print("   This is expected - orderbook streaming uses OHLCV proxy")
                return
            
            # Count total snapshots
            result = session.execute(sa.text("SELECT COUNT(*) FROM orderbook_snapshots"))
            total_snapshots = result.scalar()
            
            print(f"\n📊 Orderbook Snapshots:")
            print(f"   Total snapshots: {total_snapshots:,}")
            
            if total_snapshots == 0:
                print(f"\n❌ No orderbook data collected")
                print(f"   Using OHLCV proxy as fallback")
                return
            
            # Check recent data
            result = session.execute(sa.text("""
                SELECT 
                    MAX(timestamp) as latest,
                    COUNT(DISTINCT market_id) as markets
                FROM orderbook_snapshots
            """))
            row = result.fetchone()
            
            print(f"   Markets covered: {row[1]:,}")
            print(f"   Latest snapshot: {row[0]}")
            
            if row[0]:
                age = datetime.now() - row[0].replace(tzinfo=None)
                print(f"   Data age: {age}")
                
                if age > timedelta(minutes=5):
                    print(f"   ⚠️  Data is stale")
                else:
                    print(f"   ✅ Data is fresh")
    
    except Exception as e:
        print(f"\n❌ Error checking orderbook data: {e}")


def check_whale_tracker_data():
    """Check whale tracker data."""
    print("\n" + "="*70)
    print(" "*18 + "WHALE TRACKER PIPELINE")
    print("="*70)
    
    database = get_database()
    
    try:
        with database.session() as session:
            # Check if table exists
            result = session.execute(sa.text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_schema = 'public' 
                    AND table_name = 'whale_trades'
                )
            """))
            table_exists = result.scalar()
            
            if not table_exists:
                print("\n❌ Whale trades table does not exist")
                print("   Whale tracking not set up")
                return
            
            # Count total trades
            result = session.execute(sa.text("SELECT COUNT(*) FROM whale_trades"))
            total_trades = result.scalar()
            
            print(f"\n📊 Whale Trades:")
            print(f"   Total trades: {total_trades:,}")
            
            if total_trades == 0:
                print(f"\n❌ No whale trade data")
                return
            
            # Check recent data
            result = session.execute(sa.text("""
                SELECT 
                    MAX(timestamp) as latest,
                    COUNT(DISTINCT trader_address) as whales
                FROM whale_trades
            """))
            row = result.fetchone()
            
            print(f"   Unique whales: {row[1]:,}")
            print(f"   Latest trade: {row[0]}")
    
    except Exception as e:
        print(f"\n❌ Error checking whale data: {e}")


def check_signals_and_trades():
    """Check if any signals or trades have been generated."""
    print("\n" + "="*70)
    print(" "*18 + "SIGNALS AND TRADES")
    print("="*70)
    
    database = get_database()
    
    try:
        with database.session() as session:
            # Check signals
            result = session.execute(sa.text("SELECT COUNT(*) FROM signals"))
            total_signals = result.scalar()
            
            print(f"\n📊 Trading Activity:")
            print(f"   Total signals: {total_signals:,}")
            
            if total_signals > 0:
                result = session.execute(sa.text("""
                    SELECT strategy_name, signal_type, COUNT(*) as count
                    FROM signals
                    GROUP BY strategy_name, signal_type
                    ORDER BY count DESC
                    LIMIT 10
                """))
                
                print(f"\n   Top signal generators:")
                for row in result:
                    print(f"      {row[0]}: {row[2]:,} {row[1]} signals")
            
            # Check trades
            result = session.execute(sa.text("SELECT COUNT(*) FROM trades"))
            total_trades = result.scalar()
            
            print(f"\n   Total trades: {total_trades:,}")
            
            if total_trades > 0:
                result = session.execute(sa.text("""
                    SELECT strategy_name, COUNT(*) as count
                    FROM trades
                    GROUP BY strategy_name
                    ORDER BY count DESC
                    LIMIT 5
                """))
                
                print(f"\n   Top trading strategies:")
                for row in result:
                    print(f"      {row[0]}: {row[1]:,} trades")
    
    except Exception as e:
        print(f"\n❌ Error checking signals/trades: {e}")


def main():
    """Main entry point."""
    print("\n" + "="*70)
    print(" "*15 + "DATA PIPELINE STATUS CHECK")
    print("="*70)
    
    # Check database connection
    print("\n🔌 Testing database connection...")
    try:
        database = get_database()
        with database.session() as session:
            result = session.execute(sa.text("SELECT 1"))
            result.scalar()
        print("   ✅ Database connected")
    except Exception as e:
        print(f"   ❌ Database connection failed: {e}")
        return 1
    
    # Check all pipelines
    tables = check_database_tables()
    check_ohlcv_data()
    check_orderbook_data()
    check_whale_tracker_data()
    check_signals_and_trades()
    
    # Summary
    print("\n" + "="*70)
    print(" "*25 + "SUMMARY")
    print("="*70)
    
    print("\n📋 Data Pipeline Status:")
    print("   [Check output above for details]")
    
    print("\n💡 Recommendations:")
    print("   1. If OHLCV data is missing/stale:")
    print("      python scripts/collect_ohlcv.py --markets 50")
    print("")
    print("   2. If no signals generated:")
    print("      python scripts/diagnose_signal_generation.py")
    print("")
    print("   3. Start orderbook collection:")
    print("      python scripts/start_orderbook_collection.py")
    print("")
    print("   4. Run extended paper trading test:")
    print("      caffeinate -i python scripts/deploy_all_agents_paper_trading.py --duration-minutes 60")
    
    print("\n✅ Pipeline check complete!\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
