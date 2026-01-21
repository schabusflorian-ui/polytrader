#!/usr/bin/env python3
"""
Quick fix: Update prices for markets that actually have OHLCV data.
These are the active markets we're trying to trade.
"""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import OutcomeRepository
from polytrader.data.storage.models import OHLCVBarModel
from sqlalchemy import func, distinct

setup_logging()
logger = get_logger(__name__)

def main():
    """Update prices for markets with OHLCV data only."""
    
    db = get_database()
    gamma = GammaClient()
    
    print("=" * 80)
    print("QUICK PRICE FIX - Markets with OHLCV Data")
    print("=" * 80)
    print()
    
    try:
        with db.session() as session:
            # Get markets that have OHLCV data (these are the ones we're scanning!)
            market_ids = session.query(distinct(OHLCVBarModel.market_id)).all()
            market_ids = [m[0] for m in market_ids]
            
            print(f"Found {len(market_ids):,} markets with OHLCV data")
            print("These are the markets Agent 01 is scanning!")
            print()
            
            success = 0
            failed = 0
            updated = 0
            
            for i, market_id in enumerate(market_ids, 1):
                try:
                    # Get outcomes from API
                    outcomes_data = gamma.get_market_outcomes(market_id)
                    
                    outcome_repo = OutcomeRepository(session)
                    
                    for outcome_data in outcomes_data:
                        outcome = gamma.parse_outcome(outcome_data, market_id)
                        
                        # Update price
                        db_outcome = outcome_repo.get(outcome.id)
                        if db_outcome and db_outcome.price != outcome.price:
                            outcome_repo.update_price(outcome.id, outcome.price)
                            updated += 1
                    
                    success += 1
                    
                    if i % 50 == 0:
                        print(f"Progress: {i:,}/{len(market_ids):,} - Success: {success:,}, Failed: {failed:,}, Prices updated: {updated:,}")
                    
                except Exception as e:
                    failed += 1
                    if "422" not in str(e) and "404" not in str(e):
                        logger.warning("update_failed", market_id=market_id[:16], error=str(e)[:50])
            
            print()
            print("=" * 80)
            print("COMPLETE")
            print("=" * 80)
            print(f"Total markets: {len(market_ids):,}")
            print(f"Success: {success:,}")
            print(f"Failed: {failed:,}")
            print(f"Prices updated: {updated:,}")
            print()
            
            # Check final state
            result = session.execute("""
                SELECT 
                    COUNT(*) as total,
                    COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) as valid,
                    ROUND(100.0 * COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) / COUNT(*), 1) as valid_pct
                FROM outcomes
            """).fetchone()
            
            print(f"Final Outcome Prices:")
            print(f"  Total: {result.total:,}")
            print(f"  Valid (0 < price < 1): {result.valid:,}")
            print(f"  Valid %: {result.valid_pct}%")
            print()
            
            if result.valid_pct > 10:
                print("✅ SUCCESS! Prices updated. Signals should appear in next scan!")
            else:
                print("⚠️  Valid price % still low. May need alternative approach.")
            
    finally:
        gamma.close()

if __name__ == "__main__":
    main()
