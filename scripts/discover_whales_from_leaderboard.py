#!/usr/bin/env python3
"""
Proactive Whale Discovery from Polymarket Leaderboard.

This script fetches the Polymarket leaderboard and auto-adds top performers
to our curated whale list. Run this manually or let the scheduler run it
every 6 hours.

Usage:
    python3 scripts/discover_whales_from_leaderboard.py [--period 30d] [--min-profit 100000] [--dry-run]

Arguments:
    --period: Leaderboard period - "7d", "30d", "all" (default: all three)
    --min-profit: Minimum profit in USD to qualify (default: 100000)
    --min-roi: Minimum ROI to qualify (default: 0.10)
    --dry-run: Don't actually add whales, just show what would be added
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.whale_discovery import WhaleDiscovery
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses

logger = get_logger(__name__)


async def run_discovery(
    period: str = None,
    min_profit: float = 100000,
    min_roi: float = 0.10,
    dry_run: bool = False,
) -> dict:
    """Run whale discovery from leaderboard.

    Args:
        period: Specific period to check ("7d", "30d", "all") or None for all
        min_profit: Minimum profit threshold
        min_roi: Minimum ROI threshold
        dry_run: If True, don't actually add whales

    Returns:
        Discovery statistics
    """
    database = get_database()
    await database.connect()

    stats = {
        "periods_checked": [],
        "whales_discovered": 0,
        "whales_added": 0,
        "existing_whales": len(get_all_whale_addresses()),
        "errors": [],
    }

    try:
        async with database.async_session() as session:
            data_client = DataClient()
            discovery = WhaleDiscovery(session, data_client=data_client)

            periods = [period] if period else ["7d", "30d", "all"]

            for p in periods:
                print(f"\n{'='*60}")
                print(f"Checking {p} leaderboard...")
                print(f"{'='*60}")

                # Adjust thresholds for 7d period
                effective_min_profit = min_profit / 2 if p == "7d" else min_profit
                effective_min_roi = min_roi * 0.8 if p == "7d" else min_roi

                try:
                    discovered = await discovery.discover_from_leaderboard(
                        period=p,
                        min_profit=effective_min_profit,
                        min_roi=effective_min_roi,
                        top_n=20,
                        auto_add=not dry_run,
                    )

                    stats["periods_checked"].append(p)
                    stats["whales_discovered"] += len(discovered)

                    if discovered:
                        print(f"\nDiscovered {len(discovered)} new whales from {p} leaderboard:")
                        for whale in discovered:
                            print(f"  - {whale.address[:10]}... (${whale.estimated_size:,.0f} volume)")
                            if not dry_run:
                                stats["whales_added"] += 1
                    else:
                        print(f"No new qualifying whales found in {p} leaderboard")

                except Exception as e:
                    stats["errors"].append(f"{p}: {str(e)}")
                    print(f"Error checking {p} leaderboard: {e}")

            # Show summary
            print(f"\n{'='*60}")
            print("DISCOVERY SUMMARY")
            print(f"{'='*60}")
            print(f"Periods checked: {', '.join(stats['periods_checked'])}")
            print(f"Existing whales before: {stats['existing_whales']}")
            print(f"New whales discovered: {stats['whales_discovered']}")
            print(f"Whales added: {stats['whales_added']}")
            print(f"New total whales: {len(get_all_whale_addresses())}")

            if dry_run:
                print("\n[DRY RUN] No whales were actually added")

            if stats["errors"]:
                print(f"\nErrors encountered: {len(stats['errors'])}")
                for error in stats["errors"]:
                    print(f"  - {error}")

    finally:
        await database.disconnect()

    return stats


async def test_leaderboard_api():
    """Test the leaderboard API endpoint."""
    print("Testing leaderboard API...")

    data_client = DataClient()

    for period in ["7d", "30d", "all"]:
        print(f"\nFetching {period} leaderboard...")
        try:
            leaderboard = data_client.get_leaderboard(period=period, limit=10)

            if leaderboard:
                print(f"  Found {len(leaderboard)} entries")
                print("  Top 5:")
                for entry in leaderboard[:5]:
                    print(f"    #{entry['rank']}: {entry['username']} - ${entry['profit']:,.0f} profit, {entry['roi']:.1%} ROI")
            else:
                print(f"  No entries returned (API may not be available)")

        except Exception as e:
            print(f"  Error: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Discover whales from Polymarket leaderboard"
    )
    parser.add_argument(
        "--period",
        choices=["7d", "30d", "all"],
        help="Specific period to check (default: all three)"
    )
    parser.add_argument(
        "--min-profit",
        type=float,
        default=100000,
        help="Minimum profit in USD to qualify (default: 100000)"
    )
    parser.add_argument(
        "--min-roi",
        type=float,
        default=0.10,
        help="Minimum ROI to qualify (default: 0.10)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't actually add whales, just show what would be added"
    )
    parser.add_argument(
        "--test-api",
        action="store_true",
        help="Test the leaderboard API endpoint"
    )

    args = parser.parse_args()

    setup_logging()

    if args.test_api:
        asyncio.run(test_leaderboard_api())
    else:
        asyncio.run(run_discovery(
            period=args.period,
            min_profit=args.min_profit,
            min_roi=args.min_roi,
            dry_run=args.dry_run,
        ))


if __name__ == "__main__":
    main()
