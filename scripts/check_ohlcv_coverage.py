#!/usr/bin/env python3
"""
Quick check of OHLCV data coverage.
Run this to see current state of data collection.
"""

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sqlalchemy import text
from polytrader.data.storage import get_database


def main():
    db = get_database()
    
    with db.session() as session:
        # Total counts
        result = session.execute(text("""
            SELECT 
                (SELECT COUNT(*) FROM markets) as total_markets,
                (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars) as markets_with_data,
                (SELECT COUNT(*) FROM ohlcv_bars) as total_bars
        """))
        row = result.fetchone()
        
        print("\n" + "="*50)
        print("OHLCV DATA COVERAGE SUMMARY")
        print("="*50)
        print(f"\nTotal markets in DB:     {row[0]:,}")
        print(f"Markets with OHLCV:      {row[1]:,} ({100*row[1]/row[0]:.1f}%)")
        print(f"Total OHLCV bars:        {row[2]:,}")
        
        # By timeframe
        result = session.execute(text("""
            SELECT 
                timeframe,
                COUNT(DISTINCT market_id) as markets,
                COUNT(*) as bars,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM ohlcv_bars
            GROUP BY timeframe
            ORDER BY timeframe
        """))
        
        print("\nBy Timeframe:")
        print("-" * 70)
        print(f"{'Timeframe':<12} {'Markets':>10} {'Bars':>12} {'Date Range'}")
        print("-" * 70)
        for row in result:
            date_range = f"{row[3].strftime('%Y-%m-%d')} to {row[4].strftime('%Y-%m-%d')}"
            print(f"{row[0]:<12} {row[1]:>10,} {row[2]:>12,} {date_range}")
        
        # Check unique constraint
        result = session.execute(text("""
            SELECT 1 FROM pg_constraint 
            WHERE conname = 'uq_ohlcv_bars_market_outcome_timestamp_timeframe'
        """))
        has_constraint = result.fetchone() is not None
        
        print("\n" + "-" * 50)
        print(f"UNIQUE constraint: {'✓ Active' if has_constraint else '✗ Missing'}")
        print("="*50 + "\n")


if __name__ == "__main__":
    main()
