#!/usr/bin/env python3
"""Quick database check to verify OHLCV data existence."""

import os
import sys
from datetime import datetime, timezone

# Ensure we can import from src
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from sqlalchemy import create_engine, text

def main():
    """Check database for OHLCV and other critical data."""

    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: DATABASE_URL environment variable is required")
        print("Usage: DATABASE_URL=postgresql://... python check_db_data.py")
        sys.exit(1)

    print("=" * 80)
    print("DATABASE DATA CHECK")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}Z")
    print("=" * 80)

    engine = create_engine(db_url)

    try:
        with engine.connect() as conn:
            # Check OHLCV bars
            print("\n=== OHLCV BARS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_records,
                    MAX(created_at) as latest_created,
                    MAX(timestamp) as latest_bar_time,
                    EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_created
                FROM ohlcv_bars
            """)).fetchone()

            if result[0] == 0:
                print("❌ NO OHLCV BARS FOUND IN DATABASE")
            else:
                print(f"Total records: {result[0]:,}")
                print(f"Latest created_at: {result[1]}")
                print(f"Latest bar timestamp: {result[2]}")
                print(f"Minutes since created: {result[3]:.1f}" if result[3] else "N/A")

                if result[3] and result[3] < 10:
                    print("✅ OHLCV data is FRESH (< 10 minutes old)")
                elif result[3] and result[3] < 60:
                    print("⚠️  OHLCV data is recent but not super fresh")
                else:
                    print(f"❌ OHLCV data is STALE ({result[3]:.0f} minutes old)" if result[3] else "❌ OHLCV data has no created_at")

            # Check recent bars by timeframe
            print("\n=== OHLCV BARS (last hour) ===")
            timeframes = conn.execute(text("""
                SELECT
                    timeframe,
                    COUNT(*) as count,
                    MAX(created_at) as latest
                FROM ohlcv_bars
                WHERE created_at > NOW() - INTERVAL '1 hour'
                GROUP BY timeframe
                ORDER BY timeframe
            """)).fetchall()

            if not timeframes:
                print("❌ NO BARS WRITTEN IN LAST HOUR")
            else:
                for row in timeframes:
                    print(f"  {row[0]:>3}: {row[1]:>6,} bars (latest: {row[2]})")

            # Sample some recent OHLCV data
            print("\n=== SAMPLE RECENT OHLCV BARS (last 10) ===")
            samples = conn.execute(text("""
                SELECT
                    outcome_id,
                    timeframe,
                    timestamp,
                    open,
                    high,
                    low,
                    close,
                    created_at
                FROM ohlcv_bars
                ORDER BY created_at DESC
                LIMIT 10
            """)).fetchall()

            for row in samples:
                print(f"  {row[0][:20]:20} | {row[1]:>3} | {row[2]} | O:{row[3]:.4f} H:{row[4]:.4f} L:{row[5]:.4f} C:{row[6]:.4f} | Created: {row[7]}")

            # Check orderbook snapshots
            print("\n=== ORDERBOOK SNAPSHOTS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_snapshots,
                    MAX(created_at) as latest_snapshot,
                    EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_snapshot
                FROM orderbook_snapshots
            """)).fetchone()

            if result[0] == 0:
                print("❌ NO ORDERBOOK SNAPSHOTS")
            else:
                print(f"Total snapshots: {result[0]:,}")
                print(f"Latest snapshot: {result[1]}")
                if result[2]:
                    print(f"Minutes since snapshot: {result[2]:.1f}")
                    if result[2] < 10:
                        print("✅ Orderbook data is FRESH")
                    else:
                        print(f"⚠️  Orderbook data is {result[2]:.0f} minutes old")

            # Check markets
            print("\n=== MARKETS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_markets,
                    COUNT(CASE WHEN status = 'open' THEN 1 END) as open_markets,
                    MAX(updated_at) as latest_update,
                    EXTRACT(EPOCH FROM (NOW() - MAX(updated_at)))/60 as minutes_since_update
                FROM markets
            """)).fetchone()

            print(f"Total markets: {result[0]:,}")
            print(f"Open markets: {result[1]:,}")
            print(f"Latest update: {result[2]}")
            if result[3]:
                print(f"Minutes since update: {result[3]:.1f}")

            # Check outcomes
            print("\n=== OUTCOMES ===")
            result = conn.execute(text("""
                SELECT COUNT(*) as total_outcomes
                FROM outcomes
            """)).fetchone()
            print(f"Total outcomes: {result[0]:,}")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
