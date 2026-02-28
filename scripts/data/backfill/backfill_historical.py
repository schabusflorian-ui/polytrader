#!/usr/bin/env python3
"""
Comprehensive historical data backfill script.

Backfills historical price data for markets using the CLOB API.
Supports multiple timeframes, batch processing, and progress tracking.

**IMPORTANT - Data Availability**:
- Historical data is typically only available for active/open markets with trading activity
- Newly created markets often return empty responses until trading begins
- Older resolved markets may have archived or unavailable data
- Empty responses (0 bars backfilled) are normal for many markets - not necessarily an error
- The API rejects date ranges > ~30 days - the script automatically handles this

**Best Practices**:
- Start with coarse timeframes (1d) as they're more likely to return data
- Check market status before backfilling - inactive markets won't have data
- For markets without historical data, consider setting up real-time collection via WebSocket

For detailed information on data sources, limitations, and troubleshooting, see:
- docs/API_HISTORICAL_DATA.md - Comprehensive API documentation
- src/polytrader/data/ingestion/backfill.py - Backfill service implementation

Usage:
    python scripts/backfill_historical.py [--market-id <id>] [--all] [--timeframe <1h|1d>] [--days <n>]

Examples:
    # Backfill single market for last 7 days
    python scripts/backfill_historical.py --market-id 506865 --days 7

    # Backfill all markets with multiple timeframes
    python scripts/backfill_historical.py --all --multi-timeframe --days 7

    # Backfill with 1 day intervals (more likely to return data)
    python scripts/backfill_historical.py --all --timeframe 1d --days 30
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import BackfillService
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

setup_logging()
logger = get_logger(__name__)


def backfill_market(
    market_id: str,
    timeframe: Timeframe,
    start_date: datetime,
    end_date: datetime,
    rate_limit_delay: float = 0.5,
) -> dict[str, int]:
    """Backfill historical data for a specific market.

    Args:
        market_id: Market ID to backfill.
        timeframe: Bar timeframe.
        start_date: Start date for backfill.
        end_date: End date for backfill.
        rate_limit_delay: Delay between API calls (seconds).

    Returns:
        Dictionary mapping outcome_id to number of bars backfilled.
    """
    backfill_service = BackfillService()

    try:
        logger.info(
            "backfilling_market",
            market_id=market_id,
            timeframe=timeframe.value,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        results = backfill_service.backfill_market_all_outcomes(
            market_id=market_id,
            timeframe=timeframe,
            start_date=start_date,
            end_date=end_date,
            rate_limit_delay=rate_limit_delay,
        )

        total_bars = sum(results.values())
        logger.info(
            "market_backfill_completed",
            market_id=market_id,
            total_bars=total_bars,
            outcome_counts=results,
        )

        return results

    finally:
        backfill_service.close()


def backfill_market_multi_timeframe(
    market_id: str,
    timeframes: list[Timeframe],
    start_date: datetime,
    end_date: datetime,
    rate_limit_delay: float = 0.5,
) -> dict[str, dict[str, int]]:
    """Backfill multiple timeframes for a specific market.

    Args:
        market_id: Market ID to backfill.
        timeframes: List of timeframes to backfill.
        start_date: Start date for backfill.
        end_date: End date for backfill.
        rate_limit_delay: Delay between API calls (seconds).

    Returns:
        Dictionary mapping timeframe value to outcome results.
    """
    backfill_service = BackfillService()

    try:
        logger.info(
            "backfilling_market_multi_timeframe",
            market_id=market_id,
            timeframes=[tf.value for tf in timeframes],
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        results = backfill_service.backfill_multi_timeframe(
            market_id=market_id,
            start_date=start_date,
            end_date=end_date,
            timeframes=timeframes,
            rate_limit_delay=rate_limit_delay,
        )

        total_bars_by_timeframe = {
            tf: sum(res.values()) for tf, res in results.items()
        }
        total_bars = sum(total_bars_by_timeframe.values())

        logger.info(
            "market_multi_timeframe_backfill_completed",
            market_id=market_id,
            total_bars=total_bars,
            by_timeframe=total_bars_by_timeframe,
        )

        return results

    finally:
        backfill_service.close()


def backfill_from_discovery_cache(
    cache_path: str,
    start_date: datetime,
    end_date: datetime,
    rate_limit_delay: float = 0.5,
    limit: int | None = None,
) -> dict:
    """Backfill markets discovered to have data from cache.

    Args:
        cache_path: Path to discovery cache file.
        start_date: Start date for backfill.
        end_date: End date for backfill.
        rate_limit_delay: Delay between API calls (seconds).
        limit: Maximum number of markets to backfill (None = all).

    Returns:
        Dictionary with backfill statistics.
    """
    cache_file = Path(cache_path)
    if not cache_file.exists():
        logger.error("cache_not_found", path=cache_path)
        raise FileNotFoundError(f"Discovery cache not found: {cache_path}")

    # Load discovery cache
    with open(cache_file, "r") as f:
        cache_data = json.load(f)

    markets_with_data = [m for m in cache_data["markets"] if m["has_data"]]

    if not markets_with_data:
        logger.warning("no_markets_with_data", cache_path=cache_path)
        print(f"⚠️  No markets with data found in cache: {cache_path}")
        return {"markets_processed": 0, "markets_with_data": 0, "total_bars": 0}

    if limit:
        markets_with_data = markets_with_data[:limit]

    logger.info(
        "backfill_from_cache",
        cache_path=cache_path,
        total_markets=len(markets_with_data),
        cache_discovery_date=cache_data["discovery_date"],
    )

    print(f"\n{'='*70}")
    print(f"BACKFILL FROM DISCOVERY CACHE")
    print(f"{'='*70}")
    print(f"Cache file: {cache_path}")
    print(f"Discovery date: {cache_data['discovery_date']}")
    print(f"Markets to backfill: {len(markets_with_data)}")
    print(f"{'='*70}\n")

    # Map interval strings to Timeframe enums
    interval_map = {
        "max": Timeframe.DAY_1,  # Use 1d for max
        "1d": Timeframe.DAY_1,
        "1h": Timeframe.HOUR_1,
        "5m": Timeframe.MINUTE_5,
        "1m": Timeframe.MINUTE_1,
    }

    stats = {
        "markets_processed": 0,
        "markets_with_data": 0,
        "markets_without_data": 0,
        "total_bars": 0,
        "bars_by_market": {},
    }

    for i, market in enumerate(markets_with_data, 1):
        market_id = market["market_id"]
        best_interval = market["best_interval"]
        timeframe = interval_map.get(best_interval, Timeframe.DAY_1)

        print(f"[{i}/{len(markets_with_data)}] Backfilling {market_id}")
        print(f"  Question: {market['question'][:60]}...")
        print(f"  Best interval: {best_interval} ({market['bar_count']} bars discovered)")
        print(f"  Using timeframe: {timeframe.value}")

        try:
            results = backfill_market(
                market_id=market_id,
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
                rate_limit_delay=rate_limit_delay,
            )

            total_bars = sum(results.values())
            stats["markets_processed"] += 1

            if total_bars > 0:
                stats["markets_with_data"] += 1
                stats["total_bars"] += total_bars
                stats["bars_by_market"][market_id] = total_bars
                print(f"  ✓ Backfilled {total_bars} bars")
            else:
                stats["markets_without_data"] += 1
                print(f"  ✗ No bars backfilled (0 bars)")

        except Exception as e:
            logger.error(
                "backfill_market_error",
                market_id=market_id,
                error=str(e),
            )
            print(f"  ✗ Error: {str(e)}")
            stats["markets_processed"] += 1
            stats["markets_without_data"] += 1

    return stats


def backfill_all_markets(
    timeframe: Timeframe,
    start_date: datetime,
    end_date: datetime,
    rate_limit_delay: float = 0.5,
    limit: int | None = None,
) -> dict[str, dict[str, int]]:
    """Backfill historical data for all markets.

    Args:
        timeframe: Bar timeframe.
        start_date: Start date for backfill.
        end_date: End date for backfill.
        rate_limit_delay: Delay between API calls (seconds).
        limit: Maximum number of markets to backfill (None = all).

    Returns:
        Dictionary mapping market_id to outcome results.
    """
    database = get_database()

    # Extract market data within session context to avoid detached instance errors
    market_data: list[tuple[str, str]] = []  # (market_id, question)
    with database.session() as session:
        market_repo = MarketRepository(session)
        markets = market_repo.list_open(limit=limit or 10000)
        
        # Extract all data while session is active
        for market in markets:
            market_id = market.id
            question = market.question[:50] if market.question else "N/A"
            market_data.append((market_id, question))
    
    total_markets = len(market_data)
    logger.info(
        "backfilling_all_markets",
        total_markets=total_markets,
        timeframe=timeframe.value,
    )

    results: dict[str, dict[str, int]] = {}
    successful = 0
    failed = 0

    for i, (market_id, question) in enumerate(market_data, 1):
        print(f"\n[{i}/{total_markets}] Backfilling market: {market_id} - {question}...")

        try:
            outcome_results = backfill_market(
                market_id=market_id,
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
                rate_limit_delay=rate_limit_delay,
            )

            results[market_id] = outcome_results
            total_bars = sum(outcome_results.values())
            successful += 1

            print(f"   ✓ Backfilled {total_bars} bars across {len(outcome_results)} outcomes")

        except Exception as e:
            logger.error(
                "market_backfill_failed",
                market_id=market_id,
                error=str(e),
                exc_info=True,
            )
            failed += 1
            results[market.id] = {}
            print(f"   ✗ Failed: {e}")

        # Progress update every 10 markets
        if i % 10 == 0:
            print(f"\n   Progress: {i}/{total_markets} markets ({successful} successful, {failed} failed)")

        # Rate limiting between markets
        if i < total_markets:
            time.sleep(rate_limit_delay)

    logger.info(
        "all_markets_backfill_completed",
        total_markets=total_markets,
        successful=successful,
        failed=failed,
    )

    return results

    return results


def main() -> None:
    """Main entry point.
    
    Note: Empty responses (0 bars backfilled) are normal for many markets.
    Historical data is typically only available for active markets with trading activity.
    See docs/API_HISTORICAL_DATA.md for detailed information on data availability.
    """
    parser = argparse.ArgumentParser(
        description="Backfill historical price data for Polymarket markets",
        epilog=(
            "Note: Empty responses (0 bars) are normal for many markets. "
            "Historical data is typically only available for active markets with trading activity. "
            "See docs/API_HISTORICAL_DATA.md for details."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--market-id",
        type=str,
        help="Backfill specific market (otherwise backfills all)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Backfill all markets (default if no market-id)",
    )
    parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        choices=["1m", "5m", "1h", "1d"],
        help="Bar timeframe (use --multi-timeframe for multiple)",
    )
    parser.add_argument(
        "--multi-timeframe",
        action="store_true",
        help="Backfill multiple timeframes (1d, 1h, 5m, 1m) in order",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Number of days of history to backfill",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        help="Start date (YYYY-MM-DD, defaults to --days ago)",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        help="End date (YYYY-MM-DD, defaults to now)",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.5,
        help="Delay between API calls (seconds)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of markets to backfill (when using --all)",
    )
    parser.add_argument(
        "--use-discovery-cache",
        type=str,
        help="Path to discovery cache file (use markets discovered to have data)",
    )

    args = parser.parse_args()

    # If using discovery cache, use its logic
    if args.use_discovery_cache:
        # Parse dates
        end_date = datetime.now(timezone.utc)
        if args.end_date:
            end_date = datetime.strptime(args.end_date, "%Y-%m-%d")

        if args.start_date:
            start_date = datetime.strptime(args.start_date, "%Y-%m-%d")
        else:
            start_date = end_date - timedelta(days=args.days)

        stats = backfill_from_discovery_cache(
            cache_path=args.use_discovery_cache,
            start_date=start_date,
            end_date=end_date,
            rate_limit_delay=args.rate_limit_delay,
            limit=args.limit,
        )

        print(f"\n{'='*70}")
        print("BACKFILL SUMMARY (FROM CACHE)")
        print(f"{'='*70}")
        print(f"Markets processed: {stats['markets_processed']}")
        print(f"Markets with data: {stats['markets_with_data']}")
        print(f"Markets without data: {stats['markets_without_data']}")
        print(f"Total bars backfilled: {stats['total_bars']}")
        print(f"{'='*70}")

        return

    # Continue with original logic

    # Parse timeframe
    timeframe_map = {
        "1m": Timeframe.MINUTE_1,
        "5m": Timeframe.MINUTE_5,
        "1h": Timeframe.HOUR_1,
        "1d": Timeframe.DAY_1,
    }
    timeframe = timeframe_map.get(args.timeframe, Timeframe.HOUR_1)

    # Parse dates
    end_date = datetime.now(timezone.utc)
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d")

    if args.start_date:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d")
    else:
        start_date = end_date - timedelta(days=args.days)

    print("\n" + "=" * 70)
    print("HISTORICAL DATA BACKFILL")
    print("=" * 70)
    print(f"Timeframe: {timeframe.value}")
    print(f"Start Date: {start_date.date()}")
    print(f"End Date: {end_date.date()}")
    print(f"Rate Limit Delay: {args.rate_limit_delay}s")
    print("=" * 70 + "\n")

    try:
        if args.market_id:
            # Backfill single market
            if args.multi_timeframe:
                # Multi-timeframe backfill
                timeframes = [Timeframe.DAY_1, Timeframe.HOUR_1, Timeframe.MINUTE_5, Timeframe.MINUTE_1]
                results = backfill_market_multi_timeframe(
                    market_id=args.market_id,
                    timeframes=timeframes,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=args.rate_limit_delay,
                )

                total_bars_by_timeframe = {
                    tf: sum(res.values()) for tf, res in results.items()
                }
                total_bars = sum(total_bars_by_timeframe.values())

                print(f"\n✅ Multi-timeframe backfill completed:")
                print(f"   Total bars: {total_bars}")
                for tf, count in total_bars_by_timeframe.items():
                    print(f"   {tf}: {count} bars")
                print()
            else:
                # Single timeframe backfill
                results = backfill_market(
                    market_id=args.market_id,
                    timeframe=timeframe,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=args.rate_limit_delay,
                )

                total_bars = sum(results.values())
                print(f"\n✅ Backfill completed: {total_bars} bars across {len(results)} outcomes\n")

        else:
            # Backfill all markets
            results = backfill_all_markets(
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
                rate_limit_delay=args.rate_limit_delay,
                limit=args.limit,
            )

            # Summary
            total_bars = sum(sum(r.values()) for r in results.values())
            markets_with_data = sum(1 for r in results.values() if any(count > 0 for count in r.values()))
            markets_without_data = len(results) - markets_with_data
            failed_markets = sum(1 for r in results.values() if not r)  # Markets that errored

            print("\n" + "=" * 70)
            print("BACKFILL SUMMARY")
            print("=" * 70)
            print(f"Total Markets Processed: {len(results)}")
            print(f"Markets with Data: {markets_with_data}")
            print(f"Markets without Data: {markets_without_data} (normal - see docs/API_HISTORICAL_DATA.md)")
            print(f"Failed Markets: {failed_markets}")
            print(f"Total Bars Backfilled: {total_bars}")
            print("=" * 70 + "\n")

    except KeyboardInterrupt:
        print("\n\n⚠️  Backfill interrupted by user\n")
        sys.exit(1)
    except Exception as e:
        logger.error("backfill_failed", error=str(e), exc_info=True)
        print(f"\n❌ Backfill failed: {e}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
