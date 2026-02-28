#!/usr/bin/env python3
"""
Discover markets with available historical data.

Systematically tests markets to identify which ones have historical price data
available from the CLOB API, prioritizing by liquidity.

Usage:
    # Test top 50 markets by liquidity
    python scripts/discover_markets_with_data.py --top 50
    
    # Test all markets
    python scripts/discover_markets_with_data.py --all
    
    # Progressive strategy (top 50, then expand if needed)
    python scripts/discover_markets_with_data.py --progressive
    
    # Show results from previous discovery
    python scripts/discover_markets_with_data.py --show-cache
"""

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal objects."""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)

logger = get_logger(__name__)


class HistoricalDataDiscovery:
    """Discovers markets with available historical data."""

    def __init__(self, cache_path: str = "discovered_markets_cache.json"):
        """Initialize discovery service.

        Args:
            cache_path: Path to save discovery results.
        """
        self.clob_client = CLOBClient()
        self.database = get_database()
        self.cache_path = cache_path
        self.rate_limit_delay = 0.3  # seconds between API calls

    def test_market(
        self, market_id: str, outcome_id: str, question: str, liquidity: float
    ) -> Dict:
        """Test if a market has historical data.

        Args:
            market_id: Market ID.
            outcome_id: Outcome/token ID to test.
            question: Market question (for logging).
            liquidity: Market liquidity (for logging).

        Returns:
            Dictionary with test results.
        """
        result = {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "question": question,
            "liquidity": liquidity,
            "has_data": False,
            "best_interval": None,
            "bar_count": 0,
            "date_range": None,
            "timeframes_available": [],
        }

        # Try intervals in order of likelihood
        intervals = ["max", "1d", "1h"]

        for interval in intervals:
            try:
                logger.info(
                    "testing_market",
                    market_id=market_id,
                    interval=interval,
                    question=question[:50],
                )

                history = self.clob_client.get_price_history(
                    token_id=outcome_id, market_id=market_id, interval=interval
                )

                if history and len(history) > 0:
                    # Found data!
                    if not result["has_data"]:
                        result["has_data"] = True
                        result["best_interval"] = interval
                        result["bar_count"] = len(history)
                        result["date_range"] = self._get_date_range(history)

                    result["timeframes_available"].append(interval)

                    logger.info(
                        "market_has_data",
                        market_id=market_id,
                        interval=interval,
                        bars=len(history),
                        question=question[:50],
                    )

                time.sleep(self.rate_limit_delay)

            except Exception as e:
                logger.warning(
                    "test_failed",
                    market_id=market_id,
                    interval=interval,
                    error=str(e),
                )
                time.sleep(self.rate_limit_delay)
                continue

        return result

    def _get_date_range(self, history: List[Dict]) -> Dict:
        """Extract date range from history data.

        Args:
            history: List of price history data points.

        Returns:
            Dictionary with start and end dates.
        """
        if not history:
            return None

        timestamps = [h["timestamp"] for h in history]
        start_ts = min(timestamps)
        end_ts = max(timestamps)

        return {
            "start": datetime.fromtimestamp(start_ts).isoformat(),
            "end": datetime.fromtimestamp(end_ts).isoformat(),
            "days": (end_ts - start_ts) / 86400,
        }

    def discover_top_markets(self, limit: int = 50) -> List[Dict]:
        """Discover historical data for top markets by liquidity.

        Args:
            limit: Number of top markets to test.

        Returns:
            List of discovery results.
        """
        logger.info("discovering_top_markets", limit=limit)

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Get all markets sorted by liquidity
            all_markets = market_repo.list_open(limit=10000)
            markets_with_liquidity = [
                m for m in all_markets if m.liquidity and m.liquidity > 0
            ]
            markets_with_liquidity.sort(key=lambda m: m.liquidity, reverse=True)

            top_markets = markets_with_liquidity[:limit]

            logger.info(
                "testing_markets",
                total_markets=len(all_markets),
                with_liquidity=len(markets_with_liquidity),
                testing=len(top_markets),
            )

            results = []
            for i, market in enumerate(top_markets, 1):
                # Get first outcome for testing
                outcomes = outcome_repo.get_by_market(market.id)
                if not outcomes or not outcomes[0].clob_token_id:
                    logger.warning(
                        "market_no_outcome", market_id=market.id, index=f"{i}/{len(top_markets)}"
                    )
                    continue

                outcome = outcomes[0]

                print(
                    f"[{i}/{len(top_markets)}] Testing {market.id} "
                    f"(${market.liquidity:,.0f} liquidity): {market.question[:60]}..."
                )

                result = self.test_market(
                    market_id=market.id,
                    outcome_id=outcome.clob_token_id,
                    question=market.question,
                    liquidity=market.liquidity,
                )

                results.append(result)

                if result["has_data"]:
                    print(
                        f"  ✓ Found data: {result['bar_count']} bars "
                        f"with interval={result['best_interval']}"
                    )
                else:
                    print(f"  ✗ No data available")

        return results

    def discover_all_markets(self) -> List[Dict]:
        """Discover historical data for all markets.

        Returns:
            List of discovery results.
        """
        logger.info("discovering_all_markets")

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            all_markets = market_repo.list_open(limit=10000)

            logger.info("testing_all_markets", total=len(all_markets))

            results = []
            for i, market in enumerate(all_markets, 1):
                outcomes = outcome_repo.get_by_market(market.id)
                if not outcomes or not outcomes[0].clob_token_id:
                    continue

                outcome = outcomes[0]

                print(
                    f"[{i}/{len(all_markets)}] Testing {market.id}: "
                    f"{market.question[:60]}..."
                )

                result = self.test_market(
                    market_id=market.id,
                    outcome_id=outcome.clob_token_id,
                    question=market.question,
                    liquidity=market.liquidity or 0,
                )

                results.append(result)

                if result["has_data"]:
                    print(
                        f"  ✓ Found data: {result['bar_count']} bars "
                        f"with interval={result['best_interval']}"
                    )

        return results

    def discover_progressive(self, initial_limit: int = 50, target_markets: int = 20) -> List[Dict]:
        """Progressive discovery strategy.

        Starts with top markets, expands if insufficient data found.

        Args:
            initial_limit: Number of top markets to test initially.
            target_markets: Minimum number of markets with data to find.

        Returns:
            List of discovery results.
        """
        logger.info(
            "progressive_discovery",
            initial_limit=initial_limit,
            target_markets=target_markets,
        )

        # Phase 1: Test top markets
        print(f"\n{'='*70}")
        print(f"PHASE 1: Testing top {initial_limit} markets by liquidity")
        print(f"{'='*70}\n")

        results = self.discover_top_markets(limit=initial_limit)
        markets_with_data = [r for r in results if r["has_data"]]

        print(f"\nPhase 1 Results: {len(markets_with_data)} markets with data")

        # Phase 2: Expand if needed
        if len(markets_with_data) < target_markets:
            print(f"\n{'='*70}")
            print(
                f"PHASE 2: Expanding search (found {len(markets_with_data)}/{target_markets})"
            )
            print(f"{'='*70}\n")

            # Get market IDs already tested
            tested_ids = {r["market_id"] for r in results}

            # Test remaining markets
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)

                all_markets = market_repo.list_open(limit=10000)
                remaining_markets = [m for m in all_markets if m.id not in tested_ids]

                logger.info("testing_remaining_markets", count=len(remaining_markets))

                for i, market in enumerate(remaining_markets, 1):
                    outcomes = outcome_repo.get_by_market(market.id)
                    if not outcomes or not outcomes[0].clob_token_id:
                        continue

                    outcome = outcomes[0]

                    print(
                        f"[{i}/{len(remaining_markets)}] Testing {market.id}: "
                        f"{market.question[:60]}..."
                    )

                    result = self.test_market(
                        market_id=market.id,
                        outcome_id=outcome.clob_token_id,
                        question=market.question,
                        liquidity=market.liquidity or 0,
                    )

                    results.append(result)

                    if result["has_data"]:
                        print(
                            f"  ✓ Found data: {result['bar_count']} bars "
                            f"with interval={result['best_interval']}"
                        )
                        markets_with_data.append(result)

                        # Stop if we've found enough
                        if len(markets_with_data) >= target_markets * 2:
                            print(
                                f"\nFound {len(markets_with_data)} markets with data. Stopping early."
                            )
                            break

        return results

    def save_cache(self, results: List[Dict]) -> None:
        """Save discovery results to cache file.

        Args:
            results: List of discovery results.
        """
        markets_with_data = [r for r in results if r["has_data"]]

        cache_data = {
            "discovery_date": datetime.now(timezone.utc).isoformat(),
            "total_tested": len(results),
            "markets_with_data": len(markets_with_data),
            "markets": results,
        }

        with open(self.cache_path, "w") as f:
            json.dump(cache_data, f, indent=2, cls=DecimalEncoder)

        logger.info(
            "cache_saved",
            path=self.cache_path,
            total=len(results),
            with_data=len(markets_with_data),
        )

        print(f"\n✓ Results saved to {self.cache_path}")

    def load_cache(self) -> Optional[Dict]:
        """Load discovery results from cache file.

        Returns:
            Cache data or None if not found.
        """
        cache_path = Path(self.cache_path)
        if not cache_path.exists():
            return None

        with open(cache_path, "r") as f:
            return json.load(f)

    def show_cache_summary(self) -> None:
        """Display summary of cached discovery results."""
        cache = self.load_cache()

        if not cache:
            print(f"No cache file found at {self.cache_path}")
            return

        print(f"\n{'='*70}")
        print("HISTORICAL DATA DISCOVERY SUMMARY")
        print(f"{'='*70}")
        print(f"Discovery Date: {cache['discovery_date']}")
        print(f"Total Markets Tested: {cache['total_tested']}")
        print(f"Markets with Data: {cache['markets_with_data']}")
        print(f"{'='*70}\n")

        markets_with_data = [m for m in cache["markets"] if m["has_data"]]

        if not markets_with_data:
            print("No markets with historical data found.")
            return

        # Group by interval
        by_interval = {}
        for market in markets_with_data:
            interval = market["best_interval"]
            by_interval[interval] = by_interval.get(interval, 0) + 1

        print("Markets by Best Interval:")
        for interval, count in sorted(by_interval.items()):
            print(f"  {interval}: {count} markets")

        print()

        # Calculate total bars
        total_bars = sum(m["bar_count"] for m in markets_with_data)
        avg_bars = total_bars / len(markets_with_data)

        print(f"Total OHLCV Bars: {total_bars:,}")
        print(f"Average Bars per Market: {avg_bars:.0f}")
        print()

        # Show top 10 by bar count
        sorted_markets = sorted(
            markets_with_data, key=lambda m: m["bar_count"], reverse=True
        )

        print("Top 10 Markets by Data Volume:")
        for i, market in enumerate(sorted_markets[:10], 1):
            days = market["date_range"]["days"] if market["date_range"] else 0
            print(
                f"{i:2d}. {market['market_id']}: {market['bar_count']:,} bars "
                f"({days:.0f} days) - {market['question'][:50]}..."
            )

        print(f"\n{'='*70}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover markets with historical data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test top 50 markets by liquidity (quick)
  python scripts/discover_markets_with_data.py --top 50
  
  # Progressive strategy (recommended)
  python scripts/discover_markets_with_data.py --progressive
  
  # Test all markets (comprehensive)
  python scripts/discover_markets_with_data.py --all
  
  # Show cached results
  python scripts/discover_markets_with_data.py --show-cache
        """,
    )

    parser.add_argument(
        "--top", type=int, help="Test top N markets by liquidity"
    )
    parser.add_argument(
        "--all", action="store_true", help="Test all markets in database"
    )
    parser.add_argument(
        "--progressive",
        action="store_true",
        help="Progressive strategy (top markets, then expand if needed)",
    )
    parser.add_argument(
        "--show-cache", action="store_true", help="Show cached discovery results"
    )
    parser.add_argument(
        "--cache-path",
        default="discovered_markets_cache.json",
        help="Path to cache file (default: discovered_markets_cache.json)",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.3,
        help="Delay between API calls in seconds (default: 0.3)",
    )

    args = parser.parse_args()

    discovery = HistoricalDataDiscovery(cache_path=args.cache_path)
    discovery.rate_limit_delay = args.rate_limit_delay

    # Show cache
    if args.show_cache:
        discovery.show_cache_summary()
        return 0

    # Run discovery
    results = None

    if args.progressive or (not args.top and not args.all):
        # Default to progressive
        results = discovery.discover_progressive(initial_limit=50, target_markets=20)
    elif args.top:
        results = discovery.discover_top_markets(limit=args.top)
    elif args.all:
        results = discovery.discover_all_markets()

    if results:
        # Save results
        discovery.save_cache(results)

        # Show summary
        print(f"\n{'='*70}")
        print("DISCOVERY COMPLETE")
        print(f"{'='*70}")

        markets_with_data = [r for r in results if r["has_data"]]
        total_bars = sum(m["bar_count"] for m in markets_with_data)

        print(f"Tested: {len(results)} markets")
        print(f"Found data: {len(markets_with_data)} markets")
        print(f"Total bars: {total_bars:,}")

        if markets_with_data:
            avg_bars = total_bars / len(markets_with_data)
            print(f"Average bars per market: {avg_bars:.0f}")

            # Estimate data quality for Agent 01
            print(f"\n{'='*70}")
            print("AGENT 01 READINESS ASSESSMENT")
            print(f"{'='*70}")

            if len(markets_with_data) >= 50 and total_bars >= 50000:
                print("✅ EXCEEDS ideal requirements!")
                print(f"   Markets: {len(markets_with_data)}/50+")
                print(f"   Bars: {total_bars:,}/50,000+")
            elif len(markets_with_data) >= 20 and total_bars >= 10000:
                print("✅ Meets minimum requirements")
                print(f"   Markets: {len(markets_with_data)}/20+")
                print(f"   Bars: {total_bars:,}/10,000+")
            else:
                print("⚠️  Below minimum requirements")
                print(f"   Markets: {len(markets_with_data)}/20 needed")
                print(f"   Bars: {total_bars:,}/10,000 needed")

        print(f"{'='*70}")

    return 0


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        logger.error("discovery_error", error=str(e))
        import traceback

        traceback.print_exc()
        sys.exit(1)
