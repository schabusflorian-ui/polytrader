#!/usr/bin/env python3
"""
Refresh market data from Gamma API.

Runs market discovery to fetch latest markets from Polymarket.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import get_logger
from polytrader.data.ingestion.market_discovery import MarketDiscoveryService
from polytrader.data.storage import get_database

logger = get_logger(__name__)


def main():
    """Run market discovery."""
    print("\n" + "="*80)
    print("  MARKET DATA REFRESH")
    print("="*80)
    print("  Fetching latest markets from Polymarket Gamma API...")
    print("="*80 + "\n")

    try:
        # Initialize service
        database = get_database()
        service = MarketDiscoveryService(database=database)

        # Run discovery - fetch first 1000 open markets
        logger.info("market_discovery_starting")
        markets_synced = service.discover_markets(
            status="open",
            limit=100,  # Batch size
            max_markets=1000,  # Fetch up to 1000 markets
            incremental=True,  # Skip existing
        )

        print("\n" + "="*80)
        print("  RESULTS")
        print("="*80)
        print(f"  Markets synced: {markets_synced}")
        print("="*80 + "\n")

        logger.info("market_discovery_completed_successfully", markets_synced=markets_synced)

        return markets_synced > 0

    except Exception as e:
        logger.error("market_discovery_failed", error=str(e), exc_info=True)
        print(f"\n✗ Market discovery FAILED: {e}\n")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
