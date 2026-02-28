#!/usr/bin/env python3
"""Verify that data is actually being written to PostgreSQL database."""

import os
import sys
from datetime import datetime, timezone

# Set up environment
os.environ.setdefault("ENV", "production")

from sqlalchemy import create_engine, text

def main():
    """Check database for fresh data across all critical tables."""

    # Get database URL
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: DATABASE_URL not found in environment")
        sys.exit(1)

    print("=" * 80)
    print("DATABASE WRITE VERIFICATION")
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
                print(f"Minutes since created: {result[3]:.1f}")

                if result[3] and result[3] < 5:
                    print("✅ OHLCV data is FRESH (< 5 minutes old)")
                elif result[3] and result[3] < 60:
                    print("⚠️  OHLCV data is recent but not fresh (< 1 hour)")
                else:
                    print(f"❌ OHLCV data is STALE ({result[3]:.0f} minutes old)")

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

            # Check markets
            print("\n=== MARKETS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_markets,
                    MAX(updated_at) as latest_update,
                    EXTRACT(EPOCH FROM (NOW() - MAX(updated_at)))/60 as minutes_since_update,
                    COUNT(CASE WHEN status = 'open' THEN 1 END) as open_markets
                FROM markets
            """)).fetchone()

            print(f"Total markets: {result[0]:,}")
            print(f"Open markets: {result[3]:,}")
            print(f"Latest update: {result[1]}")
            print(f"Minutes since update: {result[2]:.1f}")

            if result[2] and result[2] < 20:
                print("✅ Markets data is FRESH (< 20 minutes)")
            elif result[2] and result[2] < 60:
                print("⚠️  Markets data is recent (< 1 hour)")
            else:
                print(f"❌ Markets data is STALE ({result[2]:.0f} minutes old)")

            # Check signals
            print("\n=== SIGNALS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_signals,
                    MAX(created_at) as latest_signal,
                    EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_signal
                FROM signals
            """)).fetchone()

            if result[0] == 0:
                print("No signals in database (this is expected if signal generation hasn't run)")
            else:
                print(f"Total signals: {result[0]:,}")
                print(f"Latest signal: {result[1]}")
                if result[2]:
                    print(f"Minutes since signal: {result[2]:.1f}")

            # Check factors
            print("\n=== FACTORS ===")
            result = conn.execute(text("""
                SELECT
                    COUNT(*) as total_factors,
                    MAX(created_at) as latest_factor,
                    EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/60 as minutes_since_factor
                FROM factors
            """)).fetchone()

            if result[0] == 0:
                print("No factors in database (this is expected if factor computation hasn't run)")
            else:
                print(f"Total factors: {result[0]:,}")
                print(f"Latest factor: {result[1]}")
                if result[2]:
                    print(f"Minutes since factor: {result[2]:.1f}")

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
                print("❌ NO ORDERBOOK SNAPSHOTS (collection not working)")
            else:
                print(f"Total snapshots: {result[0]:,}")
                print(f"Latest snapshot: {result[1]}")
                if result[2]:
                    print(f"Minutes since snapshot: {result[2]:.1f}")
                    if result[2] < 5:
                        print("✅ Orderbook data is FRESH")

            print("\n" + "=" * 80)
            print("VERIFICATION COMPLETE")
            print("=" * 80)

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
