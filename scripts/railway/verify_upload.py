#!/usr/bin/env python3
"""Quick verification of data counts on Railway."""

import os
import psycopg2

def main():
    url = os.environ.get('DATABASE_URL')
    if not url:
        print("ERROR: DATABASE_URL not set")
        return

    conn = psycopg2.connect(url)
    cur = conn.cursor()

    print("=" * 60)
    print("RAILWAY DATABASE VERIFICATION")
    print("=" * 60)

    # Table counts
    print("\nTable Counts:")
    for table in ['markets', 'outcomes', 'ohlcv_bars']:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        count = cur.fetchone()[0]
        print(f"  {table:15s}: {count:>12,}")

    # Date range for OHLCV
    print("\nOHLCV Date Range:")
    cur.execute("SELECT MIN(timestamp), MAX(timestamp) FROM ohlcv_bars")
    min_ts, max_ts = cur.fetchone()
    print(f"  From: {min_ts}")
    print(f"  To:   {max_ts}")

    # Q4 2024 data specifically
    print("\nQ4 2024 Data (for backtest):")
    cur.execute("""
        SELECT COUNT(*) as bars, COUNT(DISTINCT market_id) as markets
        FROM ohlcv_bars
        WHERE timestamp >= '2024-10-01'
        AND timestamp <= '2024-12-31'
        AND timeframe = '1h'
    """)
    bars, markets = cur.fetchone()
    print(f"  OHLCV bars: {bars:,}")
    print(f"  Markets:    {markets:,}")

    print("\n" + "=" * 60)

    conn.close()

if __name__ == "__main__":
    main()
