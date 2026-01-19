#!/usr/bin/env python3
"""
Data quality validation script.

Validates data integrity for markets, outcomes, and price data in the database.

Usage:
    python scripts/validate_data_quality.py [--market-id <id>] [--all] [--min-bars <n>]
"""

from __future__ import annotations

import argparse
import sys

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import DataValidator

setup_logging()
logger = get_logger(__name__)


def validate_all() -> int:
    """Validate all markets in database.

    Returns:
        Exit code (0 = success, 1 = validation errors found).
    """
    validator = DataValidator()

    logger.info("starting_validation")
    result = validator.validate_all_markets()

    print("\n" + "=" * 70)
    print("DATA QUALITY VALIDATION")
    print("=" * 70)

    print(f"\n📊 MARKETS")
    print(f"   Total Markets: {result['total_markets']}")
    print(f"   Valid Markets: {result['valid_markets']}")
    print(f"   Invalid Markets: {result['invalid_markets']}")
    print(f"   Validation Rate: {result['validation_rate']:.1%}")

    if result["issues"]:
        print(f"\n❌ ISSUES FOUND ({len(result['issues'])} markets with issues):")
        for issue_set in result["issues"][:20]:  # Show first 20
            print(f"\n   Market: {issue_set['market_id']}")
            print(f"   Issues ({len(issue_set['issues'])}):")
            for issue in issue_set["issues"][:5]:  # Show first 5 issues per market
                print(f"      • {issue}")
            if len(issue_set["issues"]) > 5:
                print(f"      ... and {len(issue_set['issues']) - 5} more")

        print("\n" + "=" * 70)
        print(f"⚠️  VALIDATION FAILED: {result['invalid_markets']} markets have issues")
        print("=" * 70 + "\n")
        return 1
    else:
        print("\n" + "=" * 70)
        print("✅ VALIDATION PASSED: All markets are valid")
        print("=" * 70 + "\n")
        return 0


def validate_market(market_id: str, min_bars: int = 1) -> int:
    """Validate a specific market.

    Args:
        market_id: Market ID to validate.
        min_bars: Minimum number of bars expected.

    Returns:
        Exit code (0 = success, 1 = validation errors found).
    """
    validator = DataValidator()

    logger.info("validating_market", market_id=market_id)

    # Validate market structure
    market_result = validator.validate_market(market_id)

    print("\n" + "=" * 70)
    print(f"MARKET VALIDATION: {market_id}")
    print("=" * 70)

    print(f"\n📊 MARKET STRUCTURE")
    print(f"   Valid: {'✅ Yes' if market_result['valid'] else '❌ No'}")
    print(f"   Outcomes: {market_result.get('outcome_count', 0)}")

    if market_result["issues"]:
        print(f"\n   Issues ({len(market_result['issues'])}):")
        for issue in market_result["issues"]:
            print(f"      • {issue}")

    # Validate price data
    price_result = validator.validate_price_data(
        market_id=market_id,
        min_bars=min_bars,
        timeframe=Timeframe.HOUR_1,
    )

    print(f"\n📈 PRICE DATA")
    print(f"   Valid: {'✅ Yes' if price_result['valid'] else '❌ No'}")

    if price_result["stats"]:
        print(f"   Outcomes with data:")
        for outcome_id, stats in price_result["stats"].items():
            print(f"      • {stats['outcome_name']} ({outcome_id}): {stats['bar_count']} bars")

    if price_result["issues"]:
        print(f"\n   Issues ({len(price_result['issues'])}):")
        for issue in price_result["issues"][:10]:  # Show first 10
            print(f"      • {issue}")
        if len(price_result["issues"]) > 10:
            print(f"      ... and {len(price_result['issues']) - 10} more")

    # Overall result
    is_valid = market_result["valid"] and price_result["valid"]

    print("\n" + "=" * 70)
    if is_valid:
        print("✅ VALIDATION PASSED")
    else:
        print("❌ VALIDATION FAILED")
    print("=" * 70 + "\n")

    return 0 if is_valid else 1


def validate_freshness() -> int:
    """Validate data freshness.

    Returns:
        Exit code (0 = success, 1 = stale data found).
    """
    validator = DataValidator()

    logger.info("validating_freshness")
    result = validator.validate_data_freshness(max_age_hours=24)

    print("\n" + "=" * 70)
    print("DATA FRESHNESS VALIDATION")
    print("=" * 70)

    print(f"\n🕒 FRESHNESS METRICS")
    print(f"   Fresh Markets (updated <24h): {result['fresh_markets']}")
    print(f"   Stale Markets (updated >24h): {result['stale_markets']}")

    if result["stale_market_ids"]:
        print(f"\n   Stale Market IDs (first 20):")
        for market_id in result["stale_market_ids"][:20]:
            print(f"      • {market_id}")

    print("\n" + "=" * 70)
    if result["stale_markets"] > 0:
        print(f"⚠️  WARNING: {result['stale_markets']} markets have stale data")
    else:
        print("✅ All markets have fresh data")
    print("=" * 70 + "\n")

    return 0 if result["stale_markets"] == 0 else 1


def validate_comprehensive() -> int:
    """Run comprehensive validation including cross-sectional and temporal coverage.

    Returns:
        Exit code (0 = success, 1 = validation errors found).
    """
    validator = DataValidator()

    logger.info("starting_comprehensive_validation")

    # Market structure validation
    market_result = validator.validate_all_markets()

    # Cross-sectional diversity validation
    cross_sectional_result = validator.validate_cross_sectional_diversity()

    # Temporal coverage validation
    temporal_result = validator.validate_all_timeframes()

    # Data freshness validation
    freshness_result = validator.validate_data_freshness(max_age_hours=24)

    print("\n" + "=" * 70)
    print("COMPREHENSIVE DATA QUALITY VALIDATION")
    print("=" * 70)

    # Market structure
    print(f"\n📊 MARKET STRUCTURE")
    print(f"   Total Markets: {market_result['total_markets']}")
    print(f"   Valid Markets: {market_result['valid_markets']}")
    print(f"   Invalid Markets: {market_result['invalid_markets']}")
    print(f"   Validation Rate: {market_result['validation_rate']:.1%}")

    # Cross-sectional diversity
    print(f"\n📈 CROSS-SECTIONAL DIVERSITY")
    cross_stats = cross_sectional_result["stats"]
    print(f"   Total Markets: {cross_stats['total_markets']}")
    print(f"   Total Outcomes: {cross_stats['total_outcomes']}")
    print(f"   By Type:")
    for market_type, count in sorted(cross_stats["by_type"].items(), key=lambda x: -x[1]):
        print(f"      {market_type}: {count}")
    print(f"   By Category (top 10):")
    for category, count in sorted(cross_stats["by_category"].items(), key=lambda x: -x[1])[:10]:
        print(f"      {category}: {count}")
    print(f"   By Status:")
    for status, count in sorted(cross_stats["by_status"].items(), key=lambda x: -x[1]):
        print(f"      {status}: {count}")

    if cross_sectional_result["issues"]:
        print(f"\n   ⚠️  Issues:")
        for issue in cross_sectional_result["issues"][:5]:
            print(f"      • {issue}")

    # Temporal coverage
    print(f"\n🕒 TEMPORAL COVERAGE")
    for timeframe, result in temporal_result["by_timeframe"].items():
        stats = result["stats"]
        print(f"   {timeframe}:")
        print(f"      Markets with data: {stats['markets_with_data']}")
        print(f"      Markets without data: {stats['markets_without_data']}")
        print(f"      Total bars: {stats['total_bars']}")
        print(f"      Markets with gaps: {stats['markets_with_gaps']}")

        if result["issues"]:
            print(f"      ⚠️  Issues: {len(result['issues'])}")

    # Data freshness
    print(f"\n🕒 DATA FRESHNESS")
    print(f"   Fresh Markets (<24h): {freshness_result['fresh_markets']}")
    print(f"   Stale Markets (>24h): {freshness_result['stale_markets']}")

    # Overall validation
    all_valid = (
        market_result["validation_rate"] >= 0.95
        and cross_sectional_result["valid"]
        and temporal_result["valid"]
    )

    all_issues = (
        market_result.get("issues", [])
        + cross_sectional_result.get("issues", [])
        + temporal_result.get("issues", [])
    )

    print("\n" + "=" * 70)
    if all_valid and not all_issues:
        print("✅ COMPREHENSIVE VALIDATION PASSED")
    else:
        print(f"⚠️  VALIDATION ISSUES FOUND: {len(all_issues)} issues")
        if all_issues:
            print(f"\n   Sample issues (first 10):")
            for issue in all_issues[:10]:
                if isinstance(issue, str):
                    print(f"      • {issue}")
                elif isinstance(issue, dict) and "issues" in issue:
                    for sub_issue in issue["issues"][:2]:
                        print(f"      • {sub_issue}")
    print("=" * 70 + "\n")

    return 0 if all_valid and not all_issues else 1


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Validate data quality")
    parser.add_argument("--market-id", type=str, help="Validate specific market")
    parser.add_argument("--all", action="store_true", help="Validate all markets")
    parser.add_argument("--comprehensive", action="store_true", help="Run comprehensive validation")
    parser.add_argument("--freshness", action="store_true", help="Validate data freshness")
    parser.add_argument(
        "--min-bars",
        type=int,
        default=1,
        help="Minimum number of bars expected (for market validation)",
    )

    args = parser.parse_args()

    exit_code = 0

    try:
        if args.comprehensive:
            exit_code = validate_comprehensive()
        elif args.freshness:
            exit_code = validate_freshness()
        elif args.market_id:
            exit_code = validate_market(args.market_id, min_bars=args.min_bars)
        elif args.all:
            exit_code = validate_all()
        else:
            parser.print_help()
            exit_code = 1

    except Exception as e:
        logger.error("validation_failed", error=str(e), exc_info=True)
        print(f"\n❌ Validation failed: {e}\n")
        exit_code = 1

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
