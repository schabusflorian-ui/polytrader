#!/usr/bin/env python3
"""Check data availability on Railway deployment."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from polytrader.data.storage import get_database
from sqlalchemy import text
from datetime import datetime


def main():
    """Check Railway database for factor scores and OHLCV data."""
    print("=" * 80)
    print("RAILWAY DATA AVAILABILITY CHECK")
    print("=" * 80)

    db = get_database()

    with db.session() as session:
        # Check factor scores
        print("\n[1] Market Factor Scores (Pre-computed Factors)")
        print("-" * 80)

        result = session.execute(text("""
            SELECT
                COUNT(*) as total,
                COUNT(CASE WHEN score_date > NOW() - INTERVAL '2 hours' THEN 1 END) as recent,
                MAX(score_date) as latest_date,
                EXTRACT(EPOCH FROM (NOW() - MAX(score_date)))/60 as age_minutes
            FROM market_factor_scores
        """)).fetchone()

        print(f"  Total factor scores: {result[0]}")
        print(f"  Recent (< 2h): {result[1]}")
        if result[2]:
            print(f"  Latest date: {result[2]}")
            print(f"  Age: {result[3]:.1f} minutes")
        else:
            print(f"  Latest date: None")
            print(f"  Age: N/A")

        # Check sample factor scores
        if result[0] > 0:
            print("\n  Sample Factor Scores:")
            sample = session.execute(text("""
                SELECT market_id, composite_score, score_date,
                       EXTRACT(EPOCH FROM (NOW() - score_date))/60 as age_minutes
                FROM market_factor_scores
                ORDER BY score_date DESC
                LIMIT 5
            """)).fetchall()

            for row in sample:
                print(f"    Market {row[0][:16]}: score={row[1]:.2f}, age={row[3]:.1f}min")

        # Check OHLCV data
        print("\n[2] OHLCV Data")
        print("-" * 80)

        ohlcv_result = session.execute(text("""
            SELECT
                COUNT(DISTINCT market_id) as markets_with_ohlcv,
                COUNT(*) as total_bars,
                MAX(timestamp) as latest_timestamp
            FROM ohlcv_bars
            WHERE timestamp > NOW() - INTERVAL '24 hours'
        """)).fetchone()

        print(f"  Markets with recent OHLCV: {ohlcv_result[0]}")
        print(f"  Total bars (24h): {ohlcv_result[1]}")
        if ohlcv_result[2]:
            print(f"  Latest timestamp: {ohlcv_result[2]}")
        else:
            print(f"  Latest timestamp: None")

        # Check open markets for coverage calculation
        open_markets = session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status = 'open'
        """)).fetchone()[0]

        if open_markets > 0 and ohlcv_result[0] > 0:
            ohlcv_coverage = (ohlcv_result[0] / open_markets) * 100
            print(f"  OHLCV Coverage: {ohlcv_coverage:.1f}% (target: ≥ 90%)")

        # Check orderbook data
        print("\n[3] Orderbook Data")
        print("-" * 80)

        ob_result = session.execute(text("""
            SELECT
                COUNT(DISTINCT market_id) as markets_with_ob,
                MAX(timestamp) as latest_timestamp
            FROM orderbook_snapshots
            WHERE timestamp > NOW() - INTERVAL '1 hour'
        """)).fetchone()

        print(f"  Markets with recent orderbook: {ob_result[0]}")
        if ob_result[1]:
            print(f"  Latest timestamp: {ob_result[1]}")
        else:
            print(f"  Latest timestamp: None")

    print("\n" + "=" * 80)
    print("CHECK COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    main()
