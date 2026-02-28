#!/usr/bin/env python3
"""
Find and test CURRENT (2026) markets from CLOB API.

Filters markets by end_date_iso or game_start_time to find only recent markets,
then tests them for historical data availability.

Usage:
    # Find markets ending in next 30 days
    python scripts/find_current_markets.py --days-ahead 30 --parallel --workers 20
    
    # Find markets from last 7 days
    python scripts/find_current_markets.py --days-back 7 --days-ahead 30
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Dict, List

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import CLOBClient

logger = get_logger(__name__)


def parse_iso_date(date_str: str) -> datetime:
    """Parse ISO date string to datetime."""
    if not date_str:
        return None
    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except:
        return None


def is_current_market(market: Dict, days_back: int = 7, days_ahead: int = 60) -> bool:
    """Check if market is current (recent or upcoming).
    
    Args:
        market: Market dictionary.
        days_back: Look back this many days.
        days_ahead: Look ahead this many days.
        
    Returns:
        True if market is within the time window.
    """
    now = datetime.now(timezone.utc)
    min_date = now - timedelta(days=days_back)
    max_date = now + timedelta(days=days_ahead)
    
    # Check end_date_iso
    end_date = parse_iso_date(market.get("end_date_iso"))
    if end_date and min_date <= end_date <= max_date:
        return True
    
    # Check game_start_time
    game_start = parse_iso_date(market.get("game_start_time"))
    if game_start and min_date <= game_start <= max_date:
        return True
    
    return False


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Find and test current (2026) markets",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Find markets in next 30 days
  python scripts/find_current_markets.py --days-ahead 30 --parallel
  
  # Find markets from last 7 days to next 60 days
  python scripts/find_current_markets.py --days-back 7 --days-ahead 60
  
  # Fetch many markets to find current ones
  python scripts/find_current_markets.py --fetch-limit 5000 --days-ahead 90
        """,
    )

    parser.add_argument(
        "--days-back",
        type=int,
        default=0,
        help="Look back this many days (default: 0)",
    )
    parser.add_argument(
        "--days-ahead",
        type=int,
        default=30,
        help="Look ahead this many days (default: 30)",
    )
    parser.add_argument(
        "--fetch-limit",
        type=int,
        default=2000,
        help="Max markets to fetch from CLOB (default: 2000)",
    )
    parser.add_argument(
        "--test-limit",
        type=int,
        default=100,
        help="Max current markets to test (default: 100)",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Test markets in parallel",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=20,
        help="Number of parallel workers (default: 20)",
    )
    parser.add_argument(
        "--cache-path",
        default="current_markets_cache.json",
        help="Path to cache file",
    )

    args = parser.parse_args()

    print(f"\n{'='*70}")
    print("CURRENT MARKET DISCOVERY (2026)")
    print(f"{'='*70}")
    print(f"Time Window:")
    print(f"  From: {args.days_back} days ago")
    print(f"  To: {args.days_ahead} days ahead")
    print(f"Fetch Limit: {args.fetch_limit} markets")
    print(f"Test Limit: {args.test_limit} markets")
    print(f"Parallel: {'Yes' if args.parallel else 'No'}")
    if args.parallel:
        print(f"Workers: {args.workers}")
    print(f"{'='*70}\n")

    # Fetch markets from CLOB
    print("Fetching markets from CLOB /markets endpoint...")
    http_client = httpx.Client(timeout=30)
    clob_client = CLOBClient()

    all_markets = []
    cursor = None
    fetched = 0

    while fetched < args.fetch_limit:
        params = {"limit": min(1000, args.fetch_limit - fetched)}
        if cursor:
            params["next_cursor"] = cursor

        try:
            response = http_client.get(
                "https://clob.polymarket.com/markets", params=params
            )

            if response.status_code != 200:
                break

            data = response.json()
            markets = data.get("data", [])

            if not markets:
                break

            all_markets.extend(markets)
            fetched += len(markets)
            cursor = data.get("next_cursor")

            print(f"Fetched {fetched} markets...")

            if not cursor:
                break

            time.sleep(0.1)

        except Exception as e:
            logger.error("fetch_error", error=str(e))
            break

    print(f"\nTotal fetched: {len(all_markets)}")

    # Filter for current markets
    print(f"\nFiltering for current markets (time window: {args.days_back} days back, {args.days_ahead} days ahead)...")
    current_markets = [
        m for m in all_markets
        if is_current_market(m, args.days_back, args.days_ahead)
    ]

    print(f"Current markets found: {len(current_markets)}")

    if not current_markets:
        print("\n❌ No current markets found in fetched data!")
        print("\nTips:")
        print("  - Try increasing --fetch-limit (e.g., 5000)")
        print("  - Try increasing --days-ahead (e.g., 90)")
        print("  - Check if markets are available on polymarket.com")
        return 1

    # Show sample
    print(f"\nSample current markets:")
    for i, m in enumerate(current_markets[:5], 1):
        end_date = parse_iso_date(m.get("end_date_iso"))
        game_start = parse_iso_date(m.get("game_start_time"))
        date_str = end_date or game_start
        print(f"{i}. {m.get('question', '')[:60]}")
        print(f"   Date: {date_str}")
        print(f"   Accepting orders: {m.get('accepting_orders', False)}")

    # Test current markets
    test_markets = current_markets[:args.test_limit]

    print(f"\n{'='*70}")
    print(f"Testing {len(test_markets)} current markets for historical data...")
    print(f"{'='*70}\n")

    def test_market(market: Dict) -> Dict:
        """Test market for data."""
        result = {
            "condition_id": market.get("condition_id"),
            "question": market.get("question", ""),
            "end_date": market.get("end_date_iso"),
            "has_data": False,
            "bar_count": 0,
        }

        tokens = market.get("tokens", [])
        if not tokens:
            return result

        token_id = tokens[0].get("token_id")
        if not token_id:
            return result

        market_slug = market.get("market_slug") or market.get("condition_id")

        try:
            history = clob_client.get_price_history(
                token_id=token_id,
                market_id=market_slug,
                interval="max",
            )

            if history and len(history) > 0:
                result["has_data"] = True
                result["bar_count"] = len(history)

        except Exception as e:
            logger.debug("test_failed", error=str(e))

        return result

    # Test markets
    results = []

    if args.parallel:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_market = {
                executor.submit(test_market, market): market
                for market in test_markets
            }

            completed = 0
            for future in as_completed(future_to_market):
                completed += 1
                result = future.result()
                results.append(result)

                status = "✓" if result["has_data"] else "✗"
                print(
                    f"[{completed}/{len(test_markets)}] {status} {result['condition_id'][-20:]}: "
                    f"{result['bar_count']} bars - {result['question'][:50]}"
                )
    else:
        for i, market in enumerate(test_markets, 1):
            result = test_market(market)
            results.append(result)

            status = "✓" if result["has_data"] else "✗"
            print(
                f"[{i}/{len(test_markets)}] {status} {result['condition_id'][-20:]}: "
                f"{result['bar_count']} bars - {result['question'][:50]}"
            )

            time.sleep(0.2)

    # Summary
    markets_with_data = [r for r in results if r["has_data"]]
    total_bars = sum(m["bar_count"] for m in markets_with_data)

    print(f"\n{'='*70}")
    print("RESULTS")
    print(f"{'='*70}")
    print(f"Current Markets Tested: {len(results)}")
    print(f"Markets with Data: {len(markets_with_data)}")
    print(f"Total Bars: {total_bars:,}")
    print(f"{'='*70}\n")

    # Save results
    cache_data = {
        "discovery_date": datetime.now(timezone.utc).isoformat(),
        "time_window": {
            "days_back": args.days_back,
            "days_ahead": args.days_ahead,
        },
        "total_fetched": len(all_markets),
        "current_markets_found": len(current_markets),
        "markets_tested": len(results),
        "markets_with_data": len(markets_with_data),
        "total_bars": total_bars,
        "results": results,
    }

    with open(args.cache_path, "w") as f:
        json.dump(cache_data, f, indent=2)

    print(f"✓ Results saved to {args.cache_path}\n")

    if markets_with_data:
        print("🎉 SUCCESS! Found markets with historical data!")
        return 0
    else:
        print("⚠️  No historical data found in current markets.")
        print("\nPossible reasons:")
        print("  - Markets are too new (no trading history yet)")
        print("  - Markets haven't had any trades")
        print("  - Historical data only available for active trading")
        return 1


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
