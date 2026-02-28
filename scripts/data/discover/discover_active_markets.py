#!/usr/bin/env python3
"""
Discover active markets with real trading activity and historical data.

This script uses smart filtering (volume, liquidity, recency) and parallel testing
to systematically find markets that have actual historical price data available.

Usage:
    # Quick test with high-confidence filters
    python scripts/discover_active_markets.py --min-volume 5000 --min-liquidity 1000 --limit 100
    
    # Broader search
    python scripts/discover_active_markets.py --min-volume 1000 --limit 500
    
    # Systematic search through ALL markets
    python scripts/discover_active_markets.py --systematic --parallel --workers 20
    
    # Test specific categories
    python scripts/discover_active_markets.py --categories politics,crypto,sports
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Set

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import CLOBClient, GammaClient
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal objects."""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


class ActiveMarketDiscovery:
    """Discovers active markets with historical data using smart filters."""

    def __init__(
        self,
        min_volume_24h: float = 0,
        min_liquidity: float = 0,
        max_age_days: int = 365,
        cache_path: str = "active_markets_cache.json",
    ):
        """Initialize active market discovery.

        Args:
            min_volume_24h: Minimum 24h volume filter.
            min_liquidity: Minimum liquidity filter.
            max_age_days: Maximum market age in days.
            cache_path: Path to save results.
        """
        self.gamma_client = GammaClient()
        self.clob_client = CLOBClient()
        self.database = get_database()
        self.min_volume_24h = min_volume_24h
        self.min_liquidity = min_liquidity
        self.max_age_days = max_age_days
        self.cache_path = cache_path
        self.rate_limit_delay = 0.2  # seconds between API calls

    def discover_from_gamma(
        self,
        limit: int = 100,
        offset: int = 0,
        categories: Optional[List[str]] = None,
    ) -> List[Dict]:
        """Discover markets from Gamma API with filters.

        Args:
            limit: Maximum number of markets to fetch.
            offset: Pagination offset.
            categories: Filter by specific categories.

        Returns:
            List of market dictionaries.
        """
        logger.info(
            "discovering_from_gamma",
            limit=limit,
            offset=offset,
            min_volume=self.min_volume_24h,
            min_liquidity=self.min_liquidity,
        )

        all_markets = []

        if categories:
            # Fetch by category
            for category in categories:
                try:
                    markets = self.gamma_client.get_markets(
                        status="open", category=category, limit=limit, offset=offset
                    )
                    all_markets.extend(markets)
                    logger.info("category_fetched", category=category, count=len(markets))
                except Exception as e:
                    logger.warning("category_fetch_failed", category=category, error=str(e))
        else:
            # Fetch all open markets
            markets = self.gamma_client.get_markets(status="open", limit=limit, offset=offset)
            all_markets.extend(markets)

        # Apply filters
        filtered_markets = self._apply_filters(all_markets)

        logger.info(
            "gamma_discovery_complete",
            fetched=len(all_markets),
            after_filters=len(filtered_markets),
        )

        return filtered_markets

    def _apply_filters(self, markets: List[Dict]) -> List[Dict]:
        """Apply volume, liquidity, and age filters to markets.

        Args:
            markets: List of market dictionaries.

        Returns:
            Filtered list of markets.
        """
        from datetime import timezone
        
        filtered = []
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.max_age_days)

        for market in markets:
            # Volume filter
            volume_24h = float(market.get("volume24h", 0) or 0)
            if volume_24h < self.min_volume_24h:
                continue

            # Liquidity filter
            liquidity = float(market.get("liquidity", 0) or 0)
            if liquidity < self.min_liquidity:
                continue

            # Age filter (if startDate is available)
            start_date_str = market.get("startDate") or market.get("start_date")
            if start_date_str:
                try:
                    start_date = datetime.fromisoformat(
                        start_date_str.replace("Z", "+00:00")
                    )
                    if start_date < cutoff_date:
                        continue
                except (ValueError, AttributeError):
                    pass

            filtered.append(market)

        return filtered

    def discover_paginated(
        self, max_markets: int = 1000, categories: Optional[List[str]] = None
    ) -> List[Dict]:
        """Discover markets using pagination through Gamma API.

        Args:
            max_markets: Maximum total markets to discover.
            categories: Filter by specific categories.

        Returns:
            List of market dictionaries.
        """
        logger.info("paginated_discovery", max_markets=max_markets)

        all_markets = []
        offset = 0
        limit = 100

        while len(all_markets) < max_markets:
            try:
                markets = self.discover_from_gamma(
                    limit=limit, offset=offset, categories=categories
                )

                if not markets:
                    logger.info("no_more_markets", offset=offset)
                    break

                all_markets.extend(markets)
                offset += limit

                print(
                    f"Discovered {len(all_markets)} markets so far (offset={offset})..."
                )

                time.sleep(self.rate_limit_delay)

            except Exception as e:
                logger.error("pagination_error", offset=offset, error=str(e))
                break

        logger.info("paginated_discovery_complete", total=len(all_markets))
        return all_markets[:max_markets]

    def test_market_for_data(self, market: Dict) -> Dict:
        """Test if a market has historical data.

        Args:
            market: Market dictionary.

        Returns:
            Test result dictionary.
        """
        market_id = market.get("id")
        question = market.get("question") or market.get("title", "")
        
        result = {
            "market_id": market_id,
            "question": question,
            "volume_24h": float(market.get("volume24h", 0) or 0),
            "liquidity": float(market.get("liquidity", 0) or 0),
            "category": market.get("category"),
            "has_data": False,
            "outcomes_tested": 0,
            "best_interval": None,
            "bar_count": 0,
            "timeframes": [],
        }

        # Get outcomes
        try:
            # Parse outcomes from market data
            outcomes_raw = market.get("outcomes", [])
            clob_token_ids_raw = market.get("clobTokenIds", [])

            # Handle JSON strings
            if isinstance(outcomes_raw, str):
                import json as json_lib
                outcomes_raw = json_lib.loads(outcomes_raw)
            if isinstance(clob_token_ids_raw, str):
                import json as json_lib
                clob_token_ids_raw = json_lib.loads(clob_token_ids_raw)

            if not isinstance(outcomes_raw, list) or not isinstance(clob_token_ids_raw, list):
                logger.warning("invalid_outcome_format", market_id=market_id)
                return result

            # Test first outcome
            if outcomes_raw and clob_token_ids_raw:
                token_id = clob_token_ids_raw[0]
                result["outcomes_tested"] = 1

                # Try different intervals
                intervals = ["max", "1d", "1h"]
                for interval in intervals:
                    try:
                        history = self.clob_client.get_price_history(
                            token_id=token_id,
                            market_id=market_id,
                            interval=interval,
                        )

                        if history and len(history) > 0:
                            if not result["has_data"]:
                                result["has_data"] = True
                                result["best_interval"] = interval
                                result["bar_count"] = len(history)

                            result["timeframes"].append({
                                "interval": interval,
                                "bars": len(history),
                            })

                        time.sleep(0.1)  # Brief delay between intervals

                    except Exception as e:
                        logger.debug(
                            "interval_test_failed",
                            market_id=market_id,
                            interval=interval,
                            error=str(e),
                        )

        except Exception as e:
            logger.warning("market_test_failed", market_id=market_id, error=str(e))

        return result

    def test_markets_parallel(
        self, markets: List[Dict], max_workers: int = 10
    ) -> List[Dict]:
        """Test markets in parallel for speed.

        Args:
            markets: List of market dictionaries.
            max_workers: Number of parallel workers.

        Returns:
            List of test results.
        """
        logger.info("parallel_testing", markets=len(markets), workers=max_workers)

        results = []
        completed = 0

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_market = {
                executor.submit(self.test_market_for_data, market): market
                for market in markets
            }

            for future in as_completed(future_to_market):
                completed += 1
                market = future_to_market[future]

                try:
                    result = future.result()
                    results.append(result)

                    status = "✓" if result["has_data"] else "✗"
                    bars = result["bar_count"]
                    
                    print(
                        f"[{completed}/{len(markets)}] {status} {result['market_id']}: "
                        f"{bars} bars - {result['question'][:50]}"
                    )

                except Exception as e:
                    logger.error(
                        "parallel_test_failed",
                        market_id=market.get("id"),
                        error=str(e),
                    )

        markets_with_data = [r for r in results if r["has_data"]]
        logger.info(
            "parallel_testing_complete",
            total=len(results),
            with_data=len(markets_with_data),
        )

        return results

    def test_markets_sequential(self, markets: List[Dict]) -> List[Dict]:
        """Test markets sequentially (slower but more reliable).

        Args:
            markets: List of market dictionaries.

        Returns:
            List of test results.
        """
        logger.info("sequential_testing", markets=len(markets))

        results = []
        for i, market in enumerate(markets, 1):
            print(
                f"[{i}/{len(markets)}] Testing {market.get('id')}: "
                f"{market.get('question', '')[:50]}..."
            )

            result = self.test_market_for_data(market)
            results.append(result)

            if result["has_data"]:
                print(
                    f"  ✓ Found data: {result['bar_count']} bars "
                    f"(interval={result['best_interval']})"
                )
            else:
                print(f"  ✗ No data")

            time.sleep(self.rate_limit_delay)

        return results

    def save_results(self, results: List[Dict]) -> None:
        """Save discovery results to cache.

        Args:
            results: List of test results.
        """
        markets_with_data = [r for r in results if r["has_data"]]

        cache_data = {
            "discovery_date": datetime.now(timezone.utc).isoformat(),
            "filters": {
                "min_volume_24h": self.min_volume_24h,
                "min_liquidity": self.min_liquidity,
                "max_age_days": self.max_age_days,
            },
            "total_tested": len(results),
            "markets_with_data": len(markets_with_data),
            "total_bars": sum(m["bar_count"] for m in markets_with_data),
            "markets": results,
        }

        with open(self.cache_path, "w") as f:
            json.dump(cache_data, f, indent=2, cls=DecimalEncoder)

        logger.info(
            "results_saved",
            path=self.cache_path,
            total=len(results),
            with_data=len(markets_with_data),
        )

        print(f"\n✓ Results saved to {self.cache_path}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover active markets with historical data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # High-confidence targets (quick)
  python scripts/discover_active_markets.py --min-volume 5000 --min-liquidity 1000 --limit 100
  
  # Broader search
  python scripts/discover_active_markets.py --min-volume 1000 --limit 500
  
  # Systematic search through all markets
  python scripts/discover_active_markets.py --systematic --parallel --workers 20
  
  # Specific categories
  python scripts/discover_active_markets.py --categories politics,crypto,sports --limit 200
        """,
    )

    parser.add_argument(
        "--min-volume",
        type=float,
        default=0,
        help="Minimum 24h volume filter (default: 0)",
    )
    parser.add_argument(
        "--min-liquidity",
        type=float,
        default=0,
        help="Minimum liquidity filter (default: 0)",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=365,
        help="Maximum market age in days (default: 365)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of markets to test (default: 100)",
    )
    parser.add_argument(
        "--systematic",
        action="store_true",
        help="Use systematic pagination to find all markets",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Test markets in parallel for speed",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Number of parallel workers (default: 10)",
    )
    parser.add_argument(
        "--categories",
        type=str,
        help="Comma-separated list of categories to filter (e.g., politics,crypto,sports)",
    )
    parser.add_argument(
        "--cache-path",
        default="active_markets_cache.json",
        help="Path to cache file (default: active_markets_cache.json)",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.2,
        help="Delay between API calls in seconds (default: 0.2)",
    )

    args = parser.parse_args()

    # Parse categories
    categories = None
    if args.categories:
        categories = [c.strip() for c in args.categories.split(",")]

    # Initialize discovery
    discovery = ActiveMarketDiscovery(
        min_volume_24h=args.min_volume,
        min_liquidity=args.min_liquidity,
        max_age_days=args.max_age_days,
        cache_path=args.cache_path,
    )
    discovery.rate_limit_delay = args.rate_limit_delay

    print(f"\n{'='*70}")
    print("ACTIVE MARKET DISCOVERY")
    print(f"{'='*70}")
    print(f"Filters:")
    print(f"  Min Volume (24h): ${args.min_volume:,.0f}")
    print(f"  Min Liquidity: ${args.min_liquidity:,.0f}")
    print(f"  Max Age: {args.max_age_days} days")
    if categories:
        print(f"  Categories: {', '.join(categories)}")
    print(f"  Limit: {args.limit} markets")
    print(f"  Parallel: {'Yes' if args.parallel else 'No'}")
    if args.parallel:
        print(f"  Workers: {args.workers}")
    print(f"{'='*70}\n")

    # Discover markets
    if args.systematic:
        print("Using systematic pagination to discover markets...\n")
        markets = discovery.discover_paginated(
            max_markets=args.limit, categories=categories
        )
    else:
        print("Discovering markets from Gamma API...\n")
        markets = discovery.discover_from_gamma(
            limit=args.limit, categories=categories
        )

    if not markets:
        print("No markets found matching filters.")
        return 1

    print(f"\nFound {len(markets)} markets to test\n")
    print(f"{'='*70}\n")

    # Test markets
    if args.parallel:
        results = discovery.test_markets_parallel(markets, max_workers=args.workers)
    else:
        results = discovery.test_markets_sequential(markets)

    # Save results
    discovery.save_results(results)

    # Summary
    markets_with_data = [r for r in results if r["has_data"]]
    total_bars = sum(m["bar_count"] for m in markets_with_data)

    print(f"\n{'='*70}")
    print("DISCOVERY COMPLETE")
    print(f"{'='*70}")
    print(f"Markets Tested: {len(results)}")
    print(f"Markets with Data: {len(markets_with_data)}")
    print(f"Total Bars: {total_bars:,}")

    if markets_with_data:
        avg_bars = total_bars / len(markets_with_data)
        print(f"Average Bars per Market: {avg_bars:.0f}")

        # Show top markets
        sorted_markets = sorted(
            markets_with_data, key=lambda m: m["bar_count"], reverse=True
        )

        print(f"\nTop 10 Markets by Data Volume:")
        for i, market in enumerate(sorted_markets[:10], 1):
            print(
                f"{i:2d}. {market['market_id']}: {market['bar_count']:,} bars "
                f"({market['best_interval']}) - {market['question'][:50]}..."
            )

    print(f"{'='*70}\n")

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
