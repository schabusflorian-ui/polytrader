#!/usr/bin/env python3
"""
Sync Kalshi Data from DeltaBase.

This script fetches Kalshi market data from DeltaBase and updates
the local database for cross-platform arbitrage signals.

Since direct Kalshi API access is blocked, we use DeltaBase as data source.

Options:
1. CSV file import (download from deltabase.tech)
2. BigQuery integration (real-time queries)

Usage:
    # Import from CSV
    python scripts/sync_kalshi_from_deltabase.py --import-csv data/deltabase/kalshi_markets.csv
    
    # Fetch via BigQuery
    python scripts/sync_kalshi_from_deltabase.py --bigquery --days 7
    
    # Schedule for continuous updates
    python scripts/sync_kalshi_from_deltabase.py --daemon --interval 3600
"""

import sys
import os
from pathlib import Path
from datetime import datetime, timedelta
import argparse
import time
import json
from typing import Optional, List, Dict

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def import_csv_file(csv_path: str, db_connection):
    """
    Import Kalshi data from DeltaBase CSV file.
    
    Expected CSV format:
    market_id, ticker, title, open_time, close_time, yes_price, no_price, volume, ...
    """
    import csv
    
    csv_file = Path(csv_path)
    if not csv_file.exists():
        print(f"❌ CSV file not found: {csv_path}")
        print("\n📥 To get CSV files:")
        print("1. Visit: https://www.deltabase.tech")
        print("2. Download Kalshi market data")
        print("3. Place in: data/deltabase/")
        return False
    
    print(f"\n📂 Reading CSV: {csv_path}")
    
    markets = []
    with open(csv_file, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            markets.append(row)
    
    print(f"✅ Loaded {len(markets)} markets from CSV")
    
    # Update database
    if db_connection:
        update_database(markets, db_connection)
    
    return True


def fetch_from_bigquery(days: int = 7) -> List[Dict]:
    """
    Fetch Kalshi data from DeltaBase BigQuery public dataset.
    
    Requires:
    - pip install google-cloud-bigquery
    - gcloud auth application-default login
    """
    try:
        from google.cloud import bigquery
    except ImportError:
        print("❌ BigQuery client not installed")
        print("\n📦 To install:")
        print("pip install google-cloud-bigquery")
        print("\n🔐 To authenticate:")
        print("gcloud auth application-default login")
        return []
    
    print(f"\n🔍 Querying DeltaBase BigQuery (last {days} days)...")
    
    client = bigquery.Client()
    
    # Query for recent Kalshi market data
    query = f"""
    SELECT 
        market_id,
        ticker,
        title,
        category,
        open_time,
        close_time,
        yes_price,
        no_price,
        volume,
        last_trade_time
    FROM `deltabase-public.kalshi.markets`
    WHERE DATE(last_trade_time) >= DATE_SUB(CURRENT_DATE(), INTERVAL {days} DAY)
        AND status = 'open'
    ORDER BY volume DESC
    LIMIT 1000
    """
    
    try:
        query_job = client.query(query)
        results = query_job.result()
        
        markets = []
        for row in results:
            markets.append({
                'market_id': row.market_id,
                'ticker': row.ticker,
                'title': row.title,
                'category': row.category,
                'yes_price': float(row.yes_price) if row.yes_price else None,
                'no_price': float(row.no_price) if row.no_price else None,
                'volume': float(row.volume) if row.volume else 0,
                'close_time': row.close_time,
            })
        
        print(f"✅ Fetched {len(markets)} markets from BigQuery")
        return markets
        
    except Exception as e:
        logger.error("bigquery_error", error=str(e))
        print(f"❌ BigQuery error: {e}")
        print("\n💡 Make sure you're authenticated:")
        print("gcloud auth application-default login")
        return []


def update_database(markets: List[Dict], db_connection):
    """
    Update database with Kalshi market data from DeltaBase.
    
    This updates the 'latest_kalshi_data' field in cross_platform_markets
    so the price aggregator can use it for signal generation.
    """
    import psycopg2.extras
    
    print(f"\n💾 Updating database with {len(markets)} markets...")
    
    cursor = db_connection.cursor()
    
    updated_count = 0
    new_count = 0
    
    for market in markets:
        ticker = market.get('ticker')
        if not ticker:
            continue
        
        # Check if we have a match for this Kalshi ticker
        cursor.execute("""
            SELECT id FROM cross_platform_markets
            WHERE platform_market_id = %s AND platform = 'kalshi'
        """, (ticker,))
        
        result = cursor.fetchone()
        
        if result:
            # Update existing record with latest data
            cursor.execute("""
                UPDATE cross_platform_markets
                SET 
                    latest_kalshi_data = %s,
                    updated_at = NOW()
                WHERE id = %s
            """, (json.dumps(market), result[0]))
            updated_count += 1
        else:
            # Create new record
            try:
                cursor.execute("""
                    INSERT INTO cross_platform_markets (
                        id,
                        polymarket_market_id,
                        platform,
                        platform_market_id,
                        platform_ticker,
                        ensemble_score,
                        verification_status,
                        is_active,
                        latest_kalshi_data,
                        created_at,
                        updated_at
                    ) VALUES (
                        gen_random_uuid(),
                        %s,
                        'kalshi',
                        %s,
                        %s,
                        0.90,
                        'unverified',
                        true,
                        %s,
                        NOW(),
                        NOW()
                    )
                """, (
                    ticker,  # Use ticker as polymarket_market_id placeholder
                    ticker,
                    ticker,
                    json.dumps(market)
                ))
                new_count += 1
            except Exception as e:
                # Skip if already exists or other error
                pass
    
    db_connection.commit()
    
    print(f"✅ Database updated:")
    print(f"   • {updated_count} markets updated")
    print(f"   • {new_count} new markets added")


def daemon_mode(interval_seconds: int, method: str, csv_path: Optional[str] = None):
    """
    Run continuously, updating data at specified interval.
    """
    print(f"\n🔄 Starting daemon mode (update every {interval_seconds}s)")
    print("Press Ctrl+C to stop\n")
    
    # Get database connection
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        print("❌ DATABASE_URL not set")
        return
    
    import psycopg2
    
    try:
        while True:
            try:
                conn = psycopg2.connect(db_url)
                
                if method == 'csv' and csv_path:
                    import_csv_file(csv_path, conn)
                elif method == 'bigquery':
                    markets = fetch_from_bigquery()
                    if markets:
                        update_database(markets, conn)
                
                conn.close()
                
                print(f"\n⏰ Next update in {interval_seconds} seconds...")
                time.sleep(interval_seconds)
                
            except Exception as e:
                logger.error("daemon_error", error=str(e))
                print(f"❌ Error: {e}")
                print(f"Retrying in {interval_seconds} seconds...")
                time.sleep(interval_seconds)
                
    except KeyboardInterrupt:
        print("\n\n🛑 Daemon stopped")


def main():
    parser = argparse.ArgumentParser(
        description="Sync Kalshi data from DeltaBase",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Import from CSV file
  python scripts/sync_kalshi_from_deltabase.py --import-csv data/deltabase/kalshi.csv
  
  # Fetch from BigQuery
  python scripts/sync_kalshi_from_deltabase.py --bigquery --days 7
  
  # Run as daemon (update every hour)
  python scripts/sync_kalshi_from_deltabase.py --daemon --bigquery --interval 3600
  
Setup:
  1. For CSV: Download from https://www.deltabase.tech
  2. For BigQuery: 
     - pip install google-cloud-bigquery
     - gcloud auth application-default login
        """
    )
    
    parser.add_argument('--import-csv', type=str, help='Import from CSV file')
    parser.add_argument('--bigquery', action='store_true', help='Fetch from BigQuery')
    parser.add_argument('--days', type=int, default=7, help='Days of data (for BigQuery)')
    parser.add_argument('--daemon', action='store_true', help='Run continuously')
    parser.add_argument('--interval', type=int, default=3600, help='Update interval in seconds (default: 3600)')
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("📊 DeltaBase Kalshi Data Sync")
    print("=" * 80)
    
    # Get database connection
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        print("\n⚠️  DATABASE_URL not set")
        print("Set it with: export DATABASE_URL=postgresql://...")
        db_conn = None
    else:
        import psycopg2
        try:
            db_conn = psycopg2.connect(db_url)
            print("✅ Database connected")
        except Exception as e:
            print(f"❌ Database connection failed: {e}")
            db_conn = None
    
    try:
        if args.daemon:
            if args.import_csv:
                daemon_mode(args.interval, 'csv', args.import_csv)
            elif args.bigquery:
                daemon_mode(args.interval, 'bigquery')
            else:
                print("❌ Daemon mode requires --import-csv or --bigquery")
                
        elif args.import_csv:
            import_csv_file(args.import_csv, db_conn)
            
        elif args.bigquery:
            markets = fetch_from_bigquery(days=args.days)
            if markets and db_conn:
                update_database(markets, db_conn)
            elif markets:
                print("\n📋 Fetched markets (not saved - no database):")
                for m in markets[:5]:
                    print(f"   • {m['ticker']}: {m['title'][:50]}")
                if len(markets) > 5:
                    print(f"   ... and {len(markets) - 5} more")
                    
        else:
            parser.print_help()
    
    finally:
        if db_conn:
            db_conn.close()
    
    print("\n" + "=" * 80)
    print("✅ Done!")
    print("=" * 80)


if __name__ == '__main__':
    main()
