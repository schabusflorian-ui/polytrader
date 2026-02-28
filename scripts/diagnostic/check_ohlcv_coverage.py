#!/usr/bin/env python3
"""Check OHLCV coverage for filtered markets."""

import os
import sys
from datetime import datetime, timezone

# Ensure we can import from src
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from sqlalchemy import create_engine, text

def main():
    """Check if the 50 filtered markets have OHLCV data."""

    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: DATABASE_URL environment variable is required")
        print("Usage: DATABASE_URL=postgresql://... python check_ohlcv_coverage.py")
        sys.exit(1)

    print("=" * 80)
    print("OHLCV COVERAGE CHECK FOR FILTERED MARKETS")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}Z")
    print("=" * 80)

    engine = create_engine(db_url)

    try:
        with engine.connect() as conn:
            # Get the top 50 markets by liquidity that are open
            print("\n=== TOP 50 MARKETS BY LIQUIDITY (status=open) ===")
            markets = conn.execute(text("""
                SELECT
                    id,
                    question,
                    liquidity,
                    status
                FROM markets
                WHERE status = 'open'
                    AND end_date > NOW()
                ORDER BY liquidity DESC NULLS LAST
                LIMIT 50
            """)).fetchall()

            print(f"Found {len(markets)} markets")

            # For each market, check if outcomes have OHLCV data
            market_ids = [m[0] for m in markets]

            print("\n=== CHECKING OHLCV COVERAGE ===")

            # Get outcomes for these markets
            outcomes_result = conn.execute(text("""
                SELECT
                    o.id,
                    o.market_id,
                    o.name,
                    COUNT(ob.id) as ohlcv_count,
                    MAX(ob.created_at) as latest_ohlcv
                FROM outcomes o
                LEFT JOIN ohlcv_bars ob ON ob.outcome_id = o.id
                    AND ob.created_at > NOW() - INTERVAL '1 hour'
                WHERE o.market_id = ANY(:market_ids)
                GROUP BY o.id, o.market_id, o.name
                ORDER BY o.market_id, o.id
            """), {"market_ids": market_ids}).fetchall()

            print(f"\nFound {len(outcomes_result)} outcomes across {len(markets)} markets")

            # Group by market
            markets_with_data = set()
            markets_without_data = set()
            outcomes_with_data = 0
            outcomes_without_data = 0

            for outcome in outcomes_result:
                outcome_id, market_id, name, ohlcv_count, latest = outcome
                if ohlcv_count > 0:
                    markets_with_data.add(market_id)
                    outcomes_with_data += 1
                else:
                    markets_without_data.add(market_id)
                    outcomes_without_data += 1

            print(f"\nMarkets WITH OHLCV data (last hour): {len(markets_with_data)}/50")
            print(f"Markets WITHOUT OHLCV data (last hour): {len(markets_without_data - markets_with_data)}/50")
            print(f"Outcomes WITH OHLCV data: {outcomes_with_data}")
            print(f"Outcomes WITHOUT OHLCV data: {outcomes_without_data}")

            # Show sample markets with and without data
            print("\n=== SAMPLE MARKETS WITH OHLCV DATA (first 10) ===")
            for market_id in list(markets_with_data)[:10]:
                market = next((m for m in markets if m[0] == market_id), None)
                if market:
                    print(f"  {market_id[:16]:16} | Liq: ${float(market[2]):>8,.0f} | {market[1][:60]}")

            markets_without = markets_without_data - markets_with_data
            if markets_without:
                print("\n=== SAMPLE MARKETS WITHOUT OHLCV DATA (first 10) ===")
                for market_id in list(markets_without)[:10]:
                    market = next((m for m in markets if m[0] == market_id), None)
                    if market:
                        print(f"  {market_id[:16]:16} | Liq: ${float(market[2]):>8,.0f} | {market[1][:60]}")

            # Check what markets DO have OHLCV data
            print("\n=== MARKETS WITH MOST RECENT OHLCV DATA ===")
            markets_with_ohlcv = conn.execute(text("""
                SELECT
                    m.id,
                    m.question,
                    m.liquidity,
                    COUNT(DISTINCT ob.id) as bar_count,
                    MAX(ob.created_at) as latest_bar
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                JOIN ohlcv_bars ob ON ob.outcome_id = o.id
                    AND ob.created_at > NOW() - INTERVAL '1 hour'
                GROUP BY m.id, m.question, m.liquidity
                ORDER BY latest_bar DESC
                LIMIT 20
            """)).fetchall()

            for m in markets_with_ohlcv:
                print(f"  {m[0][:16]:16} | Liq: ${float(m[2]) if m[2] else 0:>8,.0f} | Bars: {m[3]:>3} | Latest: {m[4]} | {m[1][:40]}")

            # Critical: Check if the batch loader's query would find data
            print("\n=== BATCH LOADER QUERY TEST ===")
            # Simulate what the batch loader does
            test_market_ids = list(markets_with_data)[:5]  # Test first 5 markets with data

            for market_id in test_market_ids:
                # Get outcomes for this market
                outcomes = conn.execute(text("""
                    SELECT id FROM outcomes WHERE market_id = :market_id
                """), {"market_id": market_id}).fetchall()

                outcome_ids = [o[0] for o in outcomes]

                # Try to load OHLCV data the way batch loader does
                ohlcv_data = conn.execute(text("""
                    SELECT
                        outcome_id,
                        COUNT(*) as bar_count
                    FROM ohlcv_bars
                    WHERE outcome_id = ANY(:outcome_ids)
                        AND timeframe = '5m'
                    GROUP BY outcome_id
                """), {"outcome_ids": outcome_ids}).fetchall()

                print(f"\n  Market {market_id[:16]}:")
                print(f"    Outcomes: {len(outcome_ids)}")
                print(f"    Outcomes with OHLCV: {len(ohlcv_data)}")
                if ohlcv_data:
                    for row in ohlcv_data:
                        print(f"      {row[0]}: {row[1]} bars")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
