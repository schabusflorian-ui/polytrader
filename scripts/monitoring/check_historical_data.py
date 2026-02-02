#!/usr/bin/env python3
"""
Check historical data availability for backtesting.

Verifies what historical data exists in the database and identifies
suitable time periods for backtesting.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database, MarketRepository, OHLCVBarRepository
from polytrader.core.types import Timeframe

setup_logging()
logger = get_logger(__name__)


def check_historical_data() -> dict:
    """Check historical data availability.
    
    Returns:
        Dictionary with data availability information.
    """
    database = get_database()
    
    # Get all markets using session context
    with database.session() as session:
        from sqlalchemy import func
        from polytrader.data.storage.models import MarketModel
        
        total_markets = session.query(func.count(MarketModel.id)).scalar()
        markets = session.query(MarketModel).limit(100).all()
        market_ids = [m.id for m in markets]
    
    logger.info("checking_historical_data", total_markets=total_markets)
    
    # Check OHLCV data
    ohlcv_stats = {}
    with database.session() as session:
        ohlcv_repo = OHLCVBarRepository(session)
        
        for timeframe in [Timeframe.MINUTE_1, Timeframe.MINUTE_5, Timeframe.HOUR_1, Timeframe.DAY_1]:
            from polytrader.data.storage.models import OHLCVBarModel
            
            timeframe_bars = session.query(OHLCVBarModel).filter(
                OHLCVBarModel.timeframe == timeframe.value
            ).limit(100000).all()
        
            if timeframe_bars:
                earliest = min(b.timestamp for b in timeframe_bars)
                latest = max(b.timestamp for b in timeframe_bars)
                count = len(timeframe_bars)
                
                ohlcv_stats[timeframe.value] = {
                    "count": count,
                    "earliest": earliest.isoformat(),
                    "latest": latest.isoformat(),
                    "days_span": (latest - earliest).days,
                }
            else:
                ohlcv_stats[timeframe.value] = {
                    "count": 0,
                    "earliest": None,
                    "latest": None,
                    "days_span": 0,
                }
    
    # Find markets with data
    markets_with_data = 0
    markets_without_data = 0
    
    with database.session() as session:
        from polytrader.data.storage.models import OHLCVBarModel, MarketModel
        
        for market_id in market_ids[:100]:  # Check first 100 markets
            has_bars = session.query(OHLCVBarModel).filter(
                OHLCVBarModel.market_id == market_id
            ).limit(1).first()
            
            if has_bars:
                markets_with_data += 1
            else:
                markets_without_data += 1
    
    # Summary
    summary = {
        "total_markets": total_markets,
        "markets_checked": min(100, total_markets),
        "markets_with_data": markets_with_data,
        "markets_without_data": markets_without_data,
        "ohlcv_stats": ohlcv_stats,
    }
    
    return summary


def print_summary(summary: dict) -> None:
    """Print data availability summary.
    
    Args:
        summary: Summary dictionary from check_historical_data.
    """
    print("\n" + "=" * 60)
    print("HISTORICAL DATA AVAILABILITY CHECK")
    print("=" * 60)
    
    print(f"\nTotal Markets: {summary['total_markets']}")
    print(f"Markets Checked: {summary['markets_checked']}")
    print(f"Markets with Data: {summary['markets_with_data']}")
    print(f"Markets without Data: {summary['markets_without_data']}")
    
    print("\nOHLCV Data by Timeframe:")
    print("-" * 60)
    
    for timeframe, stats in summary['ohlcv_stats'].items():
        print(f"\n{timeframe.upper()}:")
        print(f"  Bars: {stats['count']:,}")
        if stats['earliest']:
            print(f"  Earliest: {stats['earliest']}")
            print(f"  Latest: {stats['latest']}")
            print(f"  Span: {stats['days_span']} days")
        else:
            print(f"  Status: No data")
    
    # Recommendations
    print("\n" + "=" * 60)
    print("RECOMMENDATIONS")
    print("=" * 60)
    
    best_timeframe = None
    best_span = 0
    
    for timeframe, stats in summary['ohlcv_stats'].items():
        if stats['days_span'] > best_span:
            best_span = stats['days_span']
            best_timeframe = timeframe
    
    if best_timeframe and best_span > 0:
        print(f"\n✓ Best timeframe for backtesting: {best_timeframe}")
        print(f"  Available span: {best_span} days")
        
        if best_span >= 180:
            print(f"  ✓ Sufficient data for 6-month backtests")
        elif best_span >= 90:
            print(f"  ⚠ Limited to 3-month backtests")
        else:
            print(f"  ✗ Insufficient data - need to backfill")
    else:
        print("\n✗ No historical data found - need to backfill")
        print("  Run: python scripts/backfill_historical.py --all --days 180")
    
    print("\n" + "=" * 60)


def main() -> None:
    """Main entry point."""
    try:
        summary = check_historical_data()
        print_summary(summary)
    except Exception as e:
        logger.error("check_failed", error=str(e))
        print(f"\n✗ Error checking historical data: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
