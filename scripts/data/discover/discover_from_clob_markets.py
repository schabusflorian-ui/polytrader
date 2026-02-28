#!/usr/bin/env python3
"""
Discover active markets directly from CLOB /markets endpoint.

This script uses the newly discovered CLOB /markets endpoint which lists
all markets with their token IDs, making it perfect for finding tradeable markets.

Usage:
    python scripts/discover_from_clob_markets.py --accepting-orders --limit 100
    
    # Parallel testing for speed
    python scripts/discover_from_clob_markets.py --limit 500 --parallel --workers 20
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Dict, List

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import CLOBClient

logger = get_logger(__name__)


class CLOBMarketDiscovery:
    """Discovers markets directly from CLOB /markets endpoint."""

    def __init__(self, cache_path: str = "clob_markets_cache.json"):
        """Initialize CLOB market discovery.

        Args:
            cache_path: Path to save results.
        """
        self.clob_client = CLOBClient()
        self.http_client = httpx.Client(timeout=30)
        self.cache_path = cache_path

    def get_markets_from_clob(
        self,
        limit: int = 1000,
        accepting_orders_only: bool = False,
    ) -> List[Dict]:
        """Get markets from CLOB /markets endpoint.

        Args:
            limit: Maximum number of markets to fetch.
            accepting_orders_only: Filter for markets accepting orders.

        Returns:
            List of market dictionaries.
        """
        logger.info("fetching_clob_markets", limit=limit)

        all_markets = []
        cursor = None

        while len(all_markets) < limit:
            params = {"limit": min(1000, limit - len(all_markets))}
            if cursor:
                params["next_cursor"] = cursor

            try:
                response = self.http_client.get(
                    "https://clob.polymarket.com/markets", params=params
                )

                if response.status_code != 200:
                    logger.error(
                        "clob_markets_failed",
                        status_code=response.status_code,
                        text=response.text[:200],
                    )
                    break

                data = response.json()
                markets = data.get("data", [])

                if not markets:
                    break

                # Filter if needed
                if accepting_orders_only:
                    markets = [m for m in markets if m.get("accepting_orders")]

                all_markets.extend(markets)
                cursor = data.get("next_cursor")

                logger.info(
                    "clob_markets_fetched",
                    batch=len(markets),
                    total=len(all_markets),
                    has_cursor=bool(cursor),
                )

                if not cursor:
                    break

                time.sleep(0.1)  # Rate limiting

            except Exception as e:
                logger.error("clob_fetch_error", error=str(e))
                break

        logger.info("clob_markets_complete", total=len(all_markets))
        return all_markets[:limit]

    def test_market_for_data(self, market: Dict) -> Dict:
        """Test if a market has historical data.

        Args:
            market: Market dictionary from CLOB.

        Returns:
            Test result dictionary.
        """
        condition_id = market.get("condition_id")
        question = market.get("question", "Unknown")

        result = {
            "condition_id": condition_id,
            "question": question,
            "accepting_orders": market.get("accepting_orders", False),
            "active": market.get("active", False),
            "closed": market.get("closed", False),
            "has_data": False,
            "tokens_tested": 0,
            "best_interval": None,
            "bar_count": 0,
            "timeframes": [],
        }

        # Get tokens from market
        tokens = market.get("tokens", [])
        if not tokens:
            return result

        # Test first token
        token_info = tokens[0]
        token_id = token_info.get("token_id")
        if not token_id:
            return result

        result["tokens_tested"] = 1

        # Try different intervals
        intervals = ["max", "1d", "1h"]
        for interval in intervals:
            try:
                # Use market slug as market_id (CLOB expects this)
                market_slug = market.get("market_slug") or condition_id

                history = self.clob_client.get_price_history(
                    token_id=token_id,
                    market_id=market_slug,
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

                time.sleep(0.05)  # Brief delay

            except Exception as e:
                logger.debug(
                    "interval_test_failed",
                    condition_id=condition_id,
                    interval=interval,
                    error=str(e),
                )

        return result

    def test_markets_parallel(
        self, markets: List[Dict], max_workers: int = 10
    ) -> List[Dict]:
        """Test markets in parallel.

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
                        f"[{completed}/{len(markets)}] {status} {result['condition_id'][-20:]}: "
                        f"{bars} bars - {result['question'][:50]}"
                    )

                except Exception as e:
                    logger.error(
                        "parallel_test_failed",
                        condition_id=market.get("condition_id"),
                        error=str(e),
                    )

        markets_with_data = [r for r in results if r["has_data"]]
        logger.info(
            "parallel_testing_complete",
            total=len(results),
            with_data=len(markets_with_data),
        )

        return results

    def save_results(self, results: List[Dict]) -> None:
        """Save results to cache.

        Args:
            results: List of test results.
        """
        markets_with_data = [r for r in results if r["has_data"]]

        cache_data = {
            "discovery_date": datetime.now(timezone.utc).isoformat(),
            "total_tested": len(results),
            "markets_with_data": len(markets_with_data),
            "total_bars": sum(m["bar_count"] for m in markets_with_data),
            "markets": results,
        }

        with open(self.cache_path, "w") as f:
            json.dump(cache_data, f, indent=2)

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
        description="Discover markets from CLOB /markets endpoint",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test 100 markets accepting orders
  python scripts/discover_from_clob_markets.py --accepting-orders --limit 100
  
  # Test 500 markets in parallel
  python scripts/discover_from_clob_markets.py --limit 500 --parallel --workers 20
  
  # Test all available markets
  python scripts/discover_from_clob_markets.py --limit 10000 --parallel --workers 30
        """,
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of markets to test (default: 100)",
    )
    parser.add_argument(
        "--accepting-orders",
        action="store_true",
        help="Filter for markets accepting orders",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Test markets in parallel",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Number of parallel workers (default: 10)",
    )
    parser.add_argument(
        "--cache-path",
        default="clob_markets_cache.json",
        help="Path to cache file (default: clob_markets_cache.json)",
    )

    args = parser.parse_args()

    print(f"\n{'='*70}")
    print("CLOB MARKETS DISCOVERY")
    print(f"{'='*70}")
    print(f"Source: CLOB /markets endpoint")
    print(f"Limit: {args.limit} markets")
    print(f"Accepting Orders Only: {args.accepting_orders}")
    print(f"Parallel: {'Yes' if args.parallel else 'No'}")
    if args.parallel:
        print(f"Workers: {args.workers}")
    print(f"{'='*70}\n")

    discovery = CLOBMarketDiscovery(cache_path=args.cache_path)

    # Fetch markets
    print("Fetching markets from CLOB API...\n")
    markets = discovery.get_markets_from_clob(
        limit=args.limit,
        accepting_orders_only=args.accepting_orders,
    )

    if not markets:
        print("No markets found.")
        return 1

    print(f"\nFound {len(markets)} markets to test\n")
    print(f"{'='*70}\n")

    # Test markets
    if args.parallel:
        results = discovery.test_markets_parallel(markets, max_workers=args.workers)
    else:
        # Sequential testing
        results = []
        for i, market in enumerate(markets, 1):
            print(
                f"[{i}/{len(markets)}] Testing {market.get('condition_id', '')[-20:]}: "
                f"{market.get('question', '')[:50]}..."
            )
            result = discovery.test_market_for_data(market)
            results.append(result)

            if result["has_data"]:
                print(
                    f"  ✓ Found data: {result['bar_count']} bars "
                    f"(interval={result['best_interval']})"
                )
            time.sleep(0.2)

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
                f"{i:2d}. {market['condition_id'][-20:]}: {market['bar_count']:,} bars "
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
