#!/usr/bin/env python3
"""
Data statistics script.

Reports on database contents: market counts, price data coverage, data freshness, etc.

Usage:
    python scripts/data_statistics.py [--detailed]
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
    get_database,
)

setup_logging()
logger = get_logger(__name__)


def print_statistics(detailed: bool = False) -> None:
    """Print database statistics.

    Args:
        detailed: Whether to print detailed statistics per category.
    """
    database = get_database()

    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        # Market counts
        all_markets = market_repo.list_open(limit=10000)

        # Group by status
        status_counts: dict[str, int] = defaultdict(int)
        category_counts: dict[str, int] = defaultdict(int)
        market_type_counts: dict[str, int] = defaultdict(int)

        total_outcomes = 0
        total_bars = 0

        for market in all_markets:
            status_counts[market.status or "unknown"] += 1
            category_counts[market.category or "uncategorized"] += 1
            market_type_counts[market.market_type or "unknown"] += 1

            # Count outcomes
            outcomes = outcome_repo.get_by_market(market.id)
            total_outcomes += len(outcomes)

            # Count bars (sample first outcome)
            if outcomes and outcomes[0].clob_token_id:
                bars = bar_repo.get_recent(
                    market_id=market.id,
                    outcome_id=outcomes[0].clob_token_id,
                    timeframe=Timeframe.HOUR_1,
                    limit=1000,
                )
                total_bars += len(bars)

    # Print summary
    print("\n" + "=" * 70)
    print("DATABASE STATISTICS")
    print("=" * 70)

    print(f"\n📊 MARKETS")
    print(f"   Total Markets: {len(all_markets)}")
    print(f"   Total Outcomes: {total_outcomes}")
    print(f"   Estimated Price Bars: {total_bars}+")

    if detailed:
        print(f"\n   By Status:")
        for status, count in sorted(status_counts.items(), key=lambda x: -x[1]):
            print(f"      {status}: {count}")

        print(f"\n   By Category:")
        for category, count in sorted(category_counts.items(), key=lambda x: -x[1])[:10]:
            print(f"      {category}: {count}")

        print(f"\n   By Market Type:")
        for market_type, count in sorted(market_type_counts.items(), key=lambda x: -x[1]):
            print(f"      {market_type}: {count}")

    # Price data coverage
    markets_with_data = 0
    markets_without_data = 0

    timeframe_counts: dict[str, int] = defaultdict(int)

    with database.session() as session:
        bar_repo = OHLCVBarRepository(session)
        outcome_repo = OutcomeRepository(session)

        for market in all_markets[:100]:  # Sample first 100 for performance
            outcomes = outcome_repo.get_by_market(market.id)
            has_data = False

            for outcome in outcomes:
                if outcome.clob_token_id:
                    for timeframe in [Timeframe.MINUTE_1, Timeframe.HOUR_1, Timeframe.DAY_1]:
                        bars = bar_repo.get_recent(
                            market_id=market.id,
                            outcome_id=outcome.clob_token_id,
                            timeframe=timeframe,
                            limit=1,
                        )
                        if bars:
                            has_data = True
                            timeframe_counts[timeframe.value] += len(bars)
                            break

            if has_data:
                markets_with_data += 1
            else:
                markets_without_data += 1

    print(f"\n📈 PRICE DATA COVERAGE")
    print(f"   Markets with price data: {markets_with_data}")
    print(f"   Markets without price data: {markets_without_data}")

    if timeframe_counts:
        print(f"\n   Bars by Timeframe (sample):")
        for timeframe, count in sorted(timeframe_counts.items()):
            print(f"      {timeframe}: {count}")

    # Data freshness
    print(f"\n🕒 DATA FRESHNESS")
    cutoff_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    cutoff_7d = datetime.now(timezone.utc) - timedelta(days=7)

    fresh_24h = 0
    fresh_7d = 0
    stale = 0

    with database.session() as session:
        bar_repo = OHLCVBarRepository(session)
        outcome_repo = OutcomeRepository(session)

        for market in all_markets[:100]:  # Sample for performance
            outcomes = outcome_repo.get_by_market(market.id)
            latest_timestamp = None

            for outcome in outcomes:
                if outcome.clob_token_id:
                    bars = bar_repo.get_recent(
                        market_id=market.id,
                        outcome_id=outcome.clob_token_id,
                        timeframe=Timeframe.HOUR_1,
                        limit=1,
                    )
                    if bars and (latest_timestamp is None or bars[0].timestamp > latest_timestamp):
                        latest_timestamp = bars[0].timestamp

            if latest_timestamp:
                if latest_timestamp >= cutoff_24h:
                    fresh_24h += 1
                elif latest_timestamp >= cutoff_7d:
                    fresh_7d += 1
                else:
                    stale += 1
            else:
                stale += 1

    print(f"   Updated in last 24h: {fresh_24h}")
    print(f"   Updated in last 7d: {fresh_7d}")
    print(f"   Stale (>7d): {stale}")

    # Summary
    print(f"\n✅ SUMMARY")
    if len(all_markets) >= 50:
        print(f"   ✓ Database has sufficient markets ({len(all_markets)})")
    else:
        print(f"   ⚠ Database has few markets ({len(all_markets)}, target: 50+)")

    if total_outcomes >= 100:
        print(f"   ✓ Database has sufficient outcomes ({total_outcomes})")
    else:
        print(f"   ⚠ Database has few outcomes ({total_outcomes}, target: 100+)")

    if total_bars >= 1000:
        print(f"   ✓ Database has sufficient price data ({total_bars}+ bars)")
    else:
        print(f"   ⚠ Database has limited price data ({total_bars} bars, target: 1000+)")

    print("\n" + "=" * 70 + "\n")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Print database statistics")
    parser.add_argument(
        "--detailed",
        action="store_true",
        help="Print detailed statistics per category",
    )

    args = parser.parse_args()

    print_statistics(detailed=args.detailed)


if __name__ == "__main__":
    main()
