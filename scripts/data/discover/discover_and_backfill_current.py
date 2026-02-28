#!/usr/bin/env python3
"""
Discover markets from various sources and backfill data for any that have historical data available.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone

# Add src to path
sys.path.insert(0, "src")

from polytrader.data.ingestion import MarketDiscoveryService, BackfillService
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.data.polymarket import CLOBClient

def main():
    parser = argparse.ArgumentParser(description="Discover markets and backfill data")
    parser.add_argument("--target-markets", type=int, default=50, help="Target number of markets to discover")
    parser.add_argument("--test-data", action="store_true", help="Test if markets have data before backfilling")
    parser.add_argument("--days", type=int, default=7, help="Days of historical data to fetch")
    parser.add_argument("--rate-limit-delay", type=float, default=0.3, help="Delay between API calls")
    args = parser.parse_args()

    db = get_database()
    discovery_service = MarketDiscoveryService()
    backfill_service = BackfillService()
    clob_client = CLOBClient()

    print("=" * 80)
    print("Market Discovery and Data Backfill")
    print("=" * 80)
    print()

    # Step 1: Discover markets from various sources
    print("Step 1: Discovering markets from various sources...")
    print("-" * 80)

    # Try different statuses and categories
    statuses = ['open', 'closed', 'resolved']
    categories = ['politics', 'sports', 'crypto', 'business', 'tech', 'elections', None]

    total_synced = 0
    for status in statuses:
        for category in categories:
            try:
                count = discovery_service.discover_markets(
                    status=status,
                    category=category,
                    limit=50,
                    incremental=True
                )
                if count > 0:
                    total_synced += count
                    print(f"  Synced {count} markets (status={status}, category={category or 'all'})")
            except Exception as e:
                print(f"  Error: {str(e)[:60]}")

    # Check current market count
    with db.session() as session:
        m_repo = MarketRepository(session)
        all_markets = m_repo.list_open(limit=10000)
        print(f"\n  Total markets in database: {len(all_markets)}")

    print()

    # Step 2: Test which markets have data (if requested)
    if args.test_data:
        print("Step 2: Testing which markets have historical data...")
        print("-" * 80)

        with db.session() as session:
            m_repo = MarketRepository(session)
            o_repo = OutcomeRepository(session)
            markets = m_repo.list_open(limit=100)

            markets_with_data = []
            markets_to_test = []

            # Get market data within session
            for market in markets:
                outcomes = o_repo.get_by_market(market.id)
                if outcomes and outcomes[0].clob_token_id:
                    markets_to_test.append({
                        'id': market.id,
                        'question': market.question,
                        'clob_token_id': outcomes[0].clob_token_id,
                        'start_date': market.start_date,
                        'end_date': market.end_date
                    })

            print(f"  Testing {len(markets_to_test)} markets for data availability...")

            for i, market_data in enumerate(markets_to_test[:30], 1):  # Test first 30
                clob_token_id = market_data['clob_token_id']
                market_id = market_data['id']

                # Try to get recent data
                end_date = datetime.now(timezone.utc)
                start_date = end_date - timedelta(days=args.days)

                try:
                    start_ts = int(start_date.timestamp())
                    end_ts = int(end_date.timestamp())

                    history = clob_client.get_price_history(
                        token_id=clob_token_id,
                        market_id=market_id,
                        start_ts=start_ts,
                        end_ts=end_ts,
                        interval='1h'
                    )

                    if history and len(history) > 0:
                        markets_with_data.append(market_data)
                        print(f"  [{i}/30] ✓ {market_id}: {len(history)} bars available")
                    else:
                        print(f"  [{i}/30] ✗ {market_id}: No data")
                except Exception as e:
                    error_msg = str(e)[:50]
                    if 'too long' not in error_msg.lower():
                        print(f"  [{i}/30] ✗ {market_id}: {error_msg}...")

            print(f"\n  Found {len(markets_with_data)} markets with data")

        print()

    # Step 3: Backfill data
    print("Step 3: Backfilling historical data...")
    print("-" * 80)

    try:
        results = backfill_service.backfill_all_markets(
            days=args.days,
            rate_limit_delay=args.rate_limit_delay,
            multi_timeframe=True
        )

        print(f"\n  Backfill completed:")
        print(f"    Markets processed: {results.get('total_markets', 0)}")
        print(f"    Outcomes processed: {results.get('total_outcomes', 0)}")
        print(f"    Price bars created: {results.get('total_bars', 0)}")
        print(f"    Errors: {results.get('errors', 0)}")

    except Exception as e:
        print(f"  Error during backfill: {e}")

    print()
    print("=" * 80)
    print("Done!")
    print("=" * 80)


if __name__ == "__main__":
    main()
