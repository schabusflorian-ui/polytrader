#!/usr/bin/env python3
"""
Continuous Price Updater - Keeps outcome prices fresh.

Updates prices every 5 minutes from latest OHLCV bar data.
This prevents the "stale price" issue that blocked signals.
"""

import time
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)

def update_prices_from_ohlcv():
    """Update outcome prices from latest OHLCV bars (fast, no API calls)."""
    
    db = get_database()
    
    try:
        with db.session() as session:
            # Update prices from OHLCV close prices
            result = session.execute(text("""
                UPDATE outcomes o
                SET price = (
                    SELECT ohlcv.close 
                    FROM ohlcv_bars ohlcv 
                    WHERE ohlcv.outcome_id = o.id 
                    ORDER BY ohlcv.timestamp DESC 
                    LIMIT 1
                ),
                updated_at = NOW()
                WHERE EXISTS (
                    SELECT 1 FROM ohlcv_bars ohlcv2 
                    WHERE ohlcv2.outcome_id = o.id
                    AND ohlcv2.timestamp > NOW() - INTERVAL '2 hours'
                )
            """))
            
            rows_updated = result.rowcount
            session.commit()
            
            # Check valid price percentage
            check_result = session.execute(text("""
                SELECT 
                    COUNT(*) as total,
                    COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) as valid,
                    ROUND(100.0 * COUNT(CASE WHEN price > 0 AND price < 1 THEN 1 END) / COUNT(*), 1) as valid_pct
                FROM outcomes
            """)).fetchone()
            
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            logger.info(
                "prices_updated",
                timestamp=timestamp,
                rows_updated=rows_updated,
                valid_prices=check_result.valid,
                valid_pct=check_result.valid_pct,
            )
            
            print(f"[{timestamp}] Updated {rows_updated:,} prices | Valid: {check_result.valid:,} ({check_result.valid_pct}%)")
            
            # Alert if valid price % drops too low
            if check_result.valid_pct < 20:
                logger.warning(
                    "low_valid_price_percentage",
                    valid_pct=check_result.valid_pct,
                    message="Valid price percentage below 20%!"
                )
                print(f"  ⚠️  WARNING: Valid price % is low ({check_result.valid_pct}%)")
            
            return rows_updated, check_result.valid_pct
            
    except Exception as e:
        logger.error("price_update_failed", error=str(e), exc_info=True)
        print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] ERROR: {e}")
        return 0, 0

def main():
    """Run continuous price updates."""
    
    print("=" * 80)
    print("CONTINUOUS PRICE UPDATER")
    print("=" * 80)
    print()
    print("Updates outcome prices from OHLCV bars every 5 minutes")
    print("This prevents stale prices from blocking signal generation")
    print()
    print("Press Ctrl+C to stop")
    print("=" * 80)
    print()
    
    # Run initial update
    print("Running initial update...")
    update_prices_from_ohlcv()
    print()
    
    try:
        while True:
            print(f"Sleeping 5 minutes until next update...")
            time.sleep(300)  # 5 minutes
            
            update_prices_from_ohlcv()
            
    except KeyboardInterrupt:
        print("\n\n" + "=" * 80)
        print("PRICE UPDATER STOPPED")
        print("=" * 80)
        print()

if __name__ == "__main__":
    main()
