#!/usr/bin/env python3
"""
Discover and sync current markets (2024+) from Gamma API.

The Gamma API returns markets sorted by creation date, not end date.
Current markets (2024+) are found at deeper offsets (around 4800-5600).
"""

import argparse
import sys
from datetime import datetime
import time

# Add src to path
sys.path.insert(0, "src")

from polytrader.data.ingestion import MarketDiscoveryService
from polytrader.data.polymarket import GammaClient
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Discover and sync current markets from Gamma API")
    parser.add_argument("--offset-start", type=int, default=4800, help="Starting offset (default: 4800)")
    parser.add_argument("--offset-end", type=int, default=5600, help="Ending offset (default: 5600)")
    parser.add_argument("--offset-step", type=int, default=100, help="Offset step (default: 100)")
    parser.add_argument("--limit", type=int, default=100, help="Limit per request (default: 100)")
    parser.add_argument("--max-markets", type=int, default=150, help="Maximum markets to sync (default: 150)")
    parser.add_argument("--rate-limit-delay", type=float, default=0.2, help="Delay between API calls (default: 0.2)")
    args = parser.parse_args()

    gamma_client = GammaClient()
    discovery_service = MarketDiscoveryService()

    print("=" * 80)
    print("Current Market Discovery (2024+)")
    print("=" * 80)
    print(f"\nSearching offsets {args.offset_start} to {args.offset_end} (step: {args.offset_step})")
    print(f"Target: {args.max_markets} markets")
    print()

    # Step 1: Discover current market IDs
    print("Step 1: Discovering current market IDs...")
    print("-" * 80)

    current_market_ids = set()
    cutoff_date = '2024-01-01'

    for offset in range(args.offset_start, args.offset_end, args.offset_step):
        try:
            markets = gamma_client.get_markets(status='open', limit=args.limit, offset=offset)
            
            found_in_batch = 0
            for event in markets:
                event_markets = event.get('markets', [])
                if not event_markets:
                    event_markets = [event]
                
                for market in event_markets:
                    end_date_str = market.get('endDate') or market.get('end_date')
                    if end_date_str and end_date_str >= cutoff_date:
                        market_id = market.get('id') or market.get('event_id')
                        if market_id and market_id not in current_market_ids:
                            current_market_ids.add(market_id)
                            found_in_batch += 1
            
            print(f"  Offset {offset:5d}: Found {found_in_batch:3d} new markets (total: {len(current_market_ids)})")
            
            if len(current_market_ids) >= args.max_markets:
                print(f"  Reached target of {args.max_markets} markets!")
                break
                
            time.sleep(args.rate_limit_delay)
        except Exception as e:
            logger.warning(f"Error at offset {offset}: {e}")
            time.sleep(0.5)

    print(f"\n📊 Found {len(current_market_ids)} unique current markets")
    
    if not current_market_ids:
        print("No current markets found. Exiting.")
        return

    # Step 2: Sync markets to database
    print("\nStep 2: Syncing markets to database...")
    print("-" * 80)

    market_ids_list = list(current_market_ids)[:args.max_markets]
    synced_count = 0
    failed_count = 0

    for i, market_id in enumerate(market_ids_list, 1):
        try:
            success = discovery_service.sync_market(market_id)
            if success:
                synced_count += 1
                if i % 10 == 0:
                    print(f"  Synced {i}/{len(market_ids_list)} markets...")
            else:
                failed_count += 1
                logger.warning(f"Failed to sync market {market_id}")
        except Exception as e:
            failed_count += 1
            logger.error(f"Error syncing market {market_id}: {e}")

        time.sleep(args.rate_limit_delay)

    print(f"\n📊 Sync Results:")
    print(f"   Total discovered: {len(current_market_ids)}")
    print(f"   Attempted to sync: {len(market_ids_list)}")
    print(f"   Successfully synced: {synced_count}")
    print(f"   Failed: {failed_count}")

    print("\n" + "=" * 80)
    print("Done!")
    print("=" * 80)


if __name__ == "__main__":
    main()
