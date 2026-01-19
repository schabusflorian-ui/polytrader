#!/usr/bin/env python3
"""
Comprehensive data population script.

Orchestrates market discovery and historical backfill to populate database
with diverse, comprehensive test data for platform testing.

Usage:
    python scripts/populate_comprehensive_test_data.py [--target-markets <n>] [--target-bars <n>] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import BackfillService, DataValidator, MarketDiscoveryService
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
    get_database,
)

setup_logging()
logger = get_logger(__name__)

# Configuration for comprehensive data population
POPULATION_CONFIG = {
    "target_markets": 150,
    "target_outcomes": 300,
    "target_bars": 50000,
    "categories": [
        "politics",
        "sports",
        "crypto",
        "business",
        "tech",
        "entertainment",
        "economics",
        "elections",
        "trump",
        "biden",
        "nfl",
        "nba",
        "cryptocurrency",
    ],
    "timeframes": ["1m", "5m", "1h", "1d"],
    "time_periods": {
        "recent": {"days": 30, "timeframes": ["1m", "5m", "1h", "1d"]},
        "historical": {"days": 180, "timeframes": ["1h", "1d"]},
        "extended": {"days": 365, "timeframes": ["1d"]},
    },
    "batch_size": 20,
    "rate_limit_delay": 0.5,
}


def get_current_stats(database: Database) -> dict:
    """Get current database statistics.

    Args:
        database: Database instance.

    Returns:
        Dictionary with current statistics.
    """
    stats = {
        "markets": 0,
        "outcomes": 0,
        "bars": 0,
        "by_category": defaultdict(int),
        "by_type": defaultdict(int),
        "by_status": defaultdict(int),
        "by_timeframe": defaultdict(int),
    }

    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        bar_repo = OHLCVBarRepository(session)

        markets = market_repo.list_open(limit=10000)
        stats["markets"] = len(markets)

        for market in markets:
            category = market.category or "uncategorized"
            stats["by_category"][category] += 1

            market_type = market.market_type or "unknown"
            stats["by_type"][market_type] += 1

            status = market.status or "unknown"
            stats["by_status"][status] += 1

            outcomes = outcome_repo.get_by_market(market.id)
            stats["outcomes"] += len(outcomes)

        # Count bars by timeframe
        bars = bar_repo.get_recent(limit=100000)
        stats["bars"] = len(bars)
        for bar in bars:
            timeframe = bar.timeframe or "unknown"
            stats["by_timeframe"][timeframe] += 1

    return stats


def discover_markets(
    target_markets: int,
    categories: list[str],
    batch_size: int,
    rate_limit_delay: float,
    progress_file: Optional[Path],
    dry_run: bool = False,
) -> dict:
    """Discover markets with diversity filtering.

    Args:
        target_markets: Target number of markets.
        categories: List of categories to discover.
        batch_size: Batch size for processing.
        rate_limit_delay: Delay between API calls.
        progress_file: Path to progress file.
        dry_run: If True, don't actually discover markets.

    Returns:
        Statistics about discovered markets.
    """
    if dry_run:
        logger.info("dry_run_mode", operation="market_discovery")
        return {"total_synced": 0, "by_category": {}, "by_type": {}, "by_status": {}}

    from scripts.populate_markets import discover_diverse_markets

    logger.info(
        "starting_market_discovery",
        target_markets=target_markets,
        categories=len(categories),
    )

    stats = discover_diverse_markets(
        status="open",
        categories=categories,
        target_markets=target_markets,
        batch_size=batch_size,
        limit_per_category=50,
        rate_limit_delay=rate_limit_delay,
        progress_file=progress_file,
    )

    logger.info(
        "market_discovery_completed",
        total_markets=stats["total_synced"],
        total_outcomes=stats["total_outcomes"],
    )

    return stats


def backfill_markets(
    time_periods: dict,
    rate_limit_delay: float,
    dry_run: bool = False,
    limit: Optional[int] = None,
) -> dict:
    """Backfill historical data for markets.

    Args:
        time_periods: Time period configuration.
        rate_limit_delay: Delay between API calls.
        dry_run: If True, don't actually backfill.
        limit: Maximum number of markets to backfill.

    Returns:
        Statistics about backfilled data.
    """
    if dry_run:
        logger.info("dry_run_mode", operation="backfill")
        return {"total_bars": 0, "by_timeframe": {}}

    database = get_database()
    backfill_service = BackfillService()

    try:
        with database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=limit or 10000)

        total_markets = len(markets)
        logger.info("starting_backfill", total_markets=total_markets)

        stats = {"total_bars": 0, "by_timeframe": defaultdict(int)}

        end_date = datetime.utcnow()

        # Backfill recent data (last 30 days, all timeframes)
        recent_days = time_periods["recent"]["days"]
        recent_start = end_date - timedelta(days=recent_days)
        recent_timeframes = [
            Timeframe[tf.upper().replace("M", "_MINUTE_").replace("H", "_HOUR_").replace("D", "_DAY_")]
            for tf in time_periods["recent"]["timeframes"]
        ]

        logger.info(
            "backfilling_recent",
            days=recent_days,
            timeframes=[tf.value for tf in recent_timeframes],
            markets=min(50, total_markets),  # Limit recent backfill to 50 markets
        )

        recent_count = 0
        for market in markets[:50]:  # Recent data for active markets only
            try:
                results = backfill_service.backfill_multi_timeframe(
                    market_id=market.id,
                    start_date=recent_start,
                    end_date=end_date,
                    timeframes=recent_timeframes,
                    rate_limit_delay=rate_limit_delay,
                )

                for timeframe, outcome_results in results.items():
                    bars = sum(outcome_results.values())
                    stats["by_timeframe"][timeframe] += bars
                    stats["total_bars"] += bars

                recent_count += 1
                if recent_count % 10 == 0:
                    logger.info(
                        "backfill_progress",
                        markets_processed=recent_count,
                        total_bars=stats["total_bars"],
                    )

            except Exception as e:
                logger.error(
                    "market_backfill_failed",
                    market_id=market.id,
                    error=str(e),
                    exc_info=True,
                )
                continue

        # Backfill historical data (resolved markets, 1h/1d)
        historical_days = time_periods["historical"]["days"]
        historical_start = end_date - timedelta(days=historical_days)
        historical_timeframes = [
            Timeframe[tf.upper().replace("M", "_MINUTE_").replace("H", "_HOUR_").replace("D", "_DAY_")]
            for tf in time_periods["historical"]["timeframes"]
        ]

        logger.info(
            "backfilling_historical",
            days=historical_days,
            timeframes=[tf.value for tf in historical_timeframes],
        )

        # Get resolved/closed markets for historical backfill
        with database.session() as session:
            from sqlalchemy import or_

            from polytrader.data.storage.models import MarketModel

            resolved_markets = (
                session.query(MarketModel)
                .filter(or_(MarketModel.status == "resolved", MarketModel.status == "closed"))
                .limit(50)
                .all()
            )

        historical_count = 0
        for market in resolved_markets:
            try:
                results = backfill_service.backfill_multi_timeframe(
                    market_id=market.id,
                    start_date=historical_start,
                    end_date=end_date,
                    timeframes=historical_timeframes,
                    rate_limit_delay=rate_limit_delay,
                )

                for timeframe, outcome_results in results.items():
                    bars = sum(outcome_results.values())
                    stats["by_timeframe"][timeframe] += bars
                    stats["total_bars"] += bars

                historical_count += 1
                if historical_count % 10 == 0:
                    logger.info(
                        "backfill_progress",
                        markets_processed=historical_count,
                        total_bars=stats["total_bars"],
                    )

            except Exception as e:
                logger.error(
                    "market_backfill_failed",
                    market_id=market.id,
                    error=str(e),
                    exc_info=True,
                )
                continue

        logger.info(
            "backfill_completed",
            total_bars=stats["total_bars"],
            by_timeframe=dict(stats["by_timeframe"]),
        )

        return stats

    finally:
        backfill_service.close()


def validate_data_quality(database: Database) -> dict:
    """Validate data quality.

    Args:
        database: Database instance.

    Returns:
        Validation results.
    """
    logger.info("starting_validation")

    validator = DataValidator(database)

    # Validate all markets
    market_validation = validator.validate_all_markets()

    # Validate data freshness
    freshness_validation = validator.validate_data_freshness(max_age_hours=24)

    validation_results = {
        "market_validation": market_validation,
        "freshness_validation": freshness_validation,
    }

    logger.info(
        "validation_completed",
        valid_markets=market_validation.get("valid_markets", 0),
        total_markets=market_validation.get("total_markets", 0),
        fresh_markets=freshness_validation.get("fresh_markets", 0),
    )

    return validation_results


def print_summary(
    config: dict,
    initial_stats: dict,
    final_stats: dict,
    market_stats: dict,
    backfill_stats: dict,
    validation_results: dict,
) -> None:
    """Print comprehensive summary.

    Args:
        config: Population configuration.
        initial_stats: Initial database statistics.
        final_stats: Final database statistics.
        market_stats: Market discovery statistics.
        backfill_stats: Backfill statistics.
        validation_results: Validation results.
    """
    print("\n" + "=" * 70)
    print("COMPREHENSIVE DATA POPULATION SUMMARY")
    print("=" * 70)

    print(f"\n📊 DATABASE STATISTICS")
    print(f"   Markets: {initial_stats['markets']} → {final_stats['markets']} (+{final_stats['markets'] - initial_stats['markets']})")
    print(f"   Outcomes: {initial_stats['outcomes']} → {final_stats['outcomes']} (+{final_stats['outcomes'] - initial_stats['outcomes']})")
    print(f"   Price Bars: {initial_stats['bars']} → {final_stats['bars']} (+{final_stats['bars'] - initial_stats['bars']})")

    print(f"\n📈 MARKET DISCOVERY")
    print(f"   Total Markets: {market_stats.get('total_synced', 0)}")
    print(f"   By Category (top 10):")
    for category, count in sorted(
        market_stats.get("by_category", {}).items(),
        key=lambda x: -x[1],
    )[:10]:
        print(f"      {category}: {count}")

    print(f"\n💾 BACKFILL RESULTS")
    print(f"   Total Bars Backfilled: {backfill_stats.get('total_bars', 0)}")
    print(f"   By Timeframe:")
    for timeframe, count in sorted(backfill_stats.get("by_timeframe", {}).items()):
        print(f"      {timeframe}: {count}")

    print(f"\n✅ VALIDATION RESULTS")
    market_val = validation_results.get("market_validation", {})
    print(f"   Valid Markets: {market_val.get('valid_markets', 0)}/{market_val.get('total_markets', 0)}")
    print(f"   Validation Rate: {market_val.get('validation_rate', 0):.1%}")

    freshness_val = validation_results.get("freshness_validation", {})
    print(f"   Fresh Markets (<24h): {freshness_val.get('fresh_markets', 0)}")
    print(f"   Stale Markets (>24h): {freshness_val.get('stale_markets', 0)}")

    print(f"\n🎯 TARGETS")
    print(f"   Markets: {final_stats['markets']}/{config['target_markets']} ({'✅' if final_stats['markets'] >= config['target_markets'] else '⚠️'})")
    print(f"   Outcomes: {final_stats['outcomes']}/{config['target_outcomes']} ({'✅' if final_stats['outcomes'] >= config['target_outcomes'] else '⚠️'})")
    print(f"   Bars: {final_stats['bars']}/{config['target_bars']} ({'✅' if final_stats['bars'] >= config['target_bars'] else '⚠️'})")

    print("\n" + "=" * 70 + "\n")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Comprehensive data population for platform testing"
    )
    parser.add_argument(
        "--target-markets",
        type=int,
        default=POPULATION_CONFIG["target_markets"],
        help="Target number of markets to discover",
    )
    parser.add_argument(
        "--target-bars",
        type=int,
        default=POPULATION_CONFIG["target_bars"],
        help="Target number of price bars",
    )
    parser.add_argument(
        "--skip-discovery",
        action="store_true",
        help="Skip market discovery (use existing markets)",
    )
    parser.add_argument(
        "--skip-backfill",
        action="store_true",
        help="Skip backfill (only discover markets)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run mode (don't make actual changes)",
    )
    parser.add_argument(
        "--progress-file",
        type=str,
        help="Path to progress file for resumability",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=POPULATION_CONFIG["rate_limit_delay"],
        help="Delay between API calls (seconds)",
    )

    args = parser.parse_args()

    config = POPULATION_CONFIG.copy()
    config["target_markets"] = args.target_markets
    config["target_bars"] = args.target_bars
    config["rate_limit_delay"] = args.rate_limit_delay

    progress_file = None
    if args.progress_file:
        progress_file = Path(args.progress_file)

    database = get_database()

    # Get initial statistics
    initial_stats = get_current_stats(database)

    print("\n" + "=" * 70)
    print("COMPREHENSIVE DATA POPULATION")
    print("=" * 70)
    print(f"Target Markets: {config['target_markets']}")
    print(f"Target Bars: {config['target_bars']}")
    print(f"Initial Markets: {initial_stats['markets']}")
    print(f"Initial Bars: {initial_stats['bars']}")
    print("=" * 70 + "\n")

    market_stats = {}
    backfill_stats = {}
    validation_results = {}

    try:
        # Step 1: Market Discovery
        if not args.skip_discovery:
            market_stats = discover_markets(
                target_markets=config["target_markets"],
                categories=config["categories"],
                batch_size=config["batch_size"],
                rate_limit_delay=config["rate_limit_delay"],
                progress_file=progress_file,
                dry_run=args.dry_run,
            )
        else:
            logger.info("skipping_market_discovery")
            market_stats = {"total_synced": initial_stats["markets"]}

        # Step 2: Backfill Historical Data
        if not args.skip_backfill:
            backfill_stats = backfill_markets(
                time_periods=config["time_periods"],
                rate_limit_delay=config["rate_limit_delay"],
                dry_run=args.dry_run,
            )
        else:
            logger.info("skipping_backfill")
            backfill_stats = {"total_bars": 0, "by_timeframe": {}}

        # Step 3: Validate Data Quality
        validation_results = validate_data_quality(database)

        # Get final statistics
        final_stats = get_current_stats(database)

        # Print summary
        print_summary(
            config=config,
            initial_stats=initial_stats,
            final_stats=final_stats,
            market_stats=market_stats,
            backfill_stats=backfill_stats,
            validation_results=validation_results,
        )

    except KeyboardInterrupt:
        print("\n\n⚠️  Population interrupted by user\n")
        sys.exit(1)
    except Exception as e:
        logger.error("population_failed", error=str(e), exc_info=True)
        print(f"\n❌ Population failed: {e}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
