#!/usr/bin/env python3
"""
Update prices for open markets only.

This script focuses on keeping current market prices updated,
which is essential for signal generation.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.ingestion.market_discovery import MarketDiscoveryService
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel

setup_logging()
logger = get_logger(__name__)

def main():
    """Update prices for all open markets."""
    
    db = get_database()
    discovery = MarketDiscoveryService(database=db)
    
    print("=" * 80)
    print("UPDATING OPEN MARKET PRICES")
    print("=" * 80)
    print()
    
    try:
        with db.session() as session:
            # Get open markets only
            markets = session.query(MarketModel).filter(
                MarketModel.status == 'open'
            ).all()
            
            total = len(markets)
            print(f"Found {total:,} open markets")
            print(f"Starting price updates...")
            print()
            
            success = 0
            failed = 0
            
            for i, market in enumerate(markets, 1):
                try:
                    discovery.update_market_prices(market.id)
                    success += 1
                    
                    if i % 100 == 0:
                        print(f"Progress: {i:,}/{total:,} ({i/total*100:.1f}%) - Success: {success:,}, Failed: {failed:,}")
                    
                    # Small delay to avoid rate limiting
                    time.sleep(0.05)
                    
                except Exception as e:
                    failed += 1
                    logger.warning("price_update_failed", market_id=market.id, error=str(e))
            
            print()
            print("=" * 80)
            print("UPDATE COMPLETE")
            print("=" * 80)
            print(f"Total markets: {total:,}")
            print(f"Success: {success:,}")
            print(f"Failed: {failed:,}")
            print(f"Success rate: {success/total*100:.1f}%")
            print()
            
            # Check valid prices
            from sqlalchemy import func, case
            result = session.execute("""
                SELECT 
                    COUNT(*) as total,
                    COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) as valid,
                    ROUND(100.0 * COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) / COUNT(*), 2) as valid_pct
                FROM outcomes
            """).fetchone()
            
            print(f"Outcome Prices:")
            print(f"  Total: {result.total:,}")
            print(f"  Valid (0 < price < 1): {result.valid:,}")
            print(f"  Valid %: {result.valid_pct}%")
            print()
            
    finally:
        discovery.close()

if __name__ == "__main__":
    main()
