#!/usr/bin/env python3
"""
Initialize database with markets and outcomes.

This script populates the database with markets from the Gamma API,
enabling Agents 01, 03, and 06 to operate.
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.data.ingestion.market_discovery import MarketDiscoveryService
from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def main():
    """Initialize database with markets."""
    print("=" * 70)
    print("DATABASE INITIALIZATION")
    print("=" * 70)
    print()
    
    print("📊 Initializing MarketDiscoveryService...")
    service = MarketDiscoveryService()
    
    print("🔍 Discovering markets from Gamma API...")
    print("   Status: open")
    print("   Limit: 500 (all available)")
    print()
    
    try:
        count = service.discover_markets(
            status="open",
            limit=500,
            incremental=False  # Full sync on first run
        )
        
        print()
        print("=" * 70)
        print("✅ DATABASE INITIALIZATION COMPLETE")
        print("=" * 70)
        print(f"   Markets synced: {count}")
        print()
        print("Agents now enabled:")
        print("   ✅ Agent 01 (Value Hunter) - READY")
        print("   ✅ Agent 03 (Arbitrage Specialist) - READY")
        print("   ✅ Agent 06 (Market Maker) - READY")
        print()
        print("Next steps:")
        print("   1. Collect whale data: python3 scripts/discover_whales.py --limit 200 --min-trades 5 --save-to-db")
        print("   2. Start OHLCV collection: python3 scripts/start_realtime_collection.py --all --limit 100")
        print()
        
        return 0
        
    except Exception as e:
        print()
        print("❌ DATABASE INITIALIZATION FAILED")
        print(f"   Error: {e}")
        logger.error("database_initialization_failed", error=str(e), exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
