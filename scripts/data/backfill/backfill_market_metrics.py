#!/usr/bin/env python3
"""
Backfill historical market metrics.

Calculates metrics for existing OHLCV data and saves to market_metrics table.
This is useful for populating metrics after initial data collection.

Usage:
    # Backfill all markets
    python scripts/backfill_market_metrics.py --all
    
    # Backfill specific market
    python scripts/backfill_market_metrics.py --market-id 0x...
    
    # Backfill with specific timeframe
    python scripts/backfill_market_metrics.py --all --timeframe 5m
    
    # Dry run (calculate but don't save)
    python scripts/backfill_market_metrics.py --all --dry-run
"""

import argparse
import sys
from datetime import datetime, timezone
from typing import Optional

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.data.metrics.calculator import MarketMetricsCalculator
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository, OutcomeRepository
from polytrader.data.storage.repositories.metrics_repository import MarketMetricsRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository

logger = get_logger(__name__)


def backfill_market_metrics(
    market_id: Optional[str] = None,
    timeframe: str = "5m",
    dry_run: bool = False,
    verbose: bool = False,
) -> dict:
    """Backfill metrics for markets.
    
    Args:
        market_id: Specific market ID (None = all markets).
        timeframe: Timeframe to calculate metrics for.
        dry_run: If True, calculate but don't save to database.
        verbose: If True, print detailed progress.
        
    Returns:
        Dictionary with backfill statistics.
    """
    db = get_database()
    
    stats = {
        'markets_processed': 0,
        'markets_with_ohlcv': 0,
        'markets_without_ohlcv': 0,
        'outcomes_processed': 0,
        'outcomes_with_data': 0,
        'outcomes_without_data': 0,
        'metrics_calculated': 0,
        'metrics_saved': 0,
        'errors': 0,
        'start_time': datetime.now(timezone.utc),
    }
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        metrics_repo = MarketMetricsRepository(session)
        calculator = MarketMetricsCalculator(session)
        
        # Get markets to process
        if market_id:
            markets = [market_repo.get(market_id)]
            if not markets[0]:
                logger.error("market_not_found", market_id=market_id)
                return stats
        else:
            # Get all open markets
            markets = market_repo.list_open(limit=10000)
            if verbose:
                print(f"Found {len(markets)} open markets to process")
        
        # Process each market
        for market in markets:
            if not market:
                continue
                
            try:
                stats['markets_processed'] += 1
                
                if verbose:
                    print(f"\n[{stats['markets_processed']}] Market: {market.question[:60]}...")
                    print(f"  ID: {market.id[:16]}...")
                
                # Get outcomes for this market
                outcomes = outcome_repo.get_by_market(market.id)
                
                if not outcomes:
                    if verbose:
                        print("  ⚠ No outcomes found, skipping")
                    stats['markets_without_ohlcv'] += 1
                    continue
                
                # Check if market has any OHLCV data
                market_has_data = False
                
                # Process each outcome
                for outcome in outcomes:
                    try:
                        stats['outcomes_processed'] += 1
                        
                        # Check if we have OHLCV data
                        bars = ohlcv_repo.get_recent(
                            market_id=market.id,
                            outcome_id=outcome.id,
                            timeframe=timeframe,
                            limit=100
                        )
                        
                        if len(bars) < 10:
                            stats['outcomes_without_data'] += 1
                            if verbose:
                                print(f"  ⚠ Outcome {outcome.name}: insufficient data ({len(bars)} bars)")
                            continue
                        
                        market_has_data = True
                        stats['outcomes_with_data'] += 1
                        
                        # Calculate metrics
                        metrics = calculator.calculate_all_metrics(
                            market_id=market.id,
                            outcome_id=outcome.id,
                            timeframe=timeframe
                        )
                        
                        stats['metrics_calculated'] += 1
                        
                        # Save metrics (unless dry run)
                        if not dry_run:
                            metrics_repo.create(metrics)
                            session.commit()
                            stats['metrics_saved'] += 1
                        
                        if verbose:
                            value_ratio = float(metrics.value_ratio) if metrics.value_ratio else None
                            edge = float(metrics.edge) if metrics.edge else None
                            liquidity = float(metrics.liquidity_score) if metrics.liquidity_score else None
                            
                            print(f"  ✓ Outcome {outcome.name}: "
                                  f"Value={value_ratio:.2f if value_ratio else 0:.2f}, "
                                  f"Edge={edge * 100 if edge else 0:.1f}%, "
                                  f"Liquidity={liquidity if liquidity else 0:.0f}/100")
                    
                    except Exception as e:
                        stats['errors'] += 1
                        logger.error("outcome_metrics_failed", outcome_id=outcome.id[:16], error=str(e))
                        if verbose:
                            print(f"  ✗ Outcome {outcome.name}: {str(e)}")
                
                # Track market data availability
                if market_has_data:
                    stats['markets_with_ohlcv'] += 1
                else:
                    stats['markets_without_ohlcv'] += 1
            
            except Exception as e:
                stats['errors'] += 1
                stats['markets_without_ohlcv'] += 1
                logger.error("market_metrics_failed", market_id=market.id[:16], error=str(e))
                if verbose:
                    print(f"  ✗ Market failed: {str(e)}")
    
    # Finalize stats
    stats['end_time'] = datetime.now(timezone.utc)
    stats['duration_seconds'] = (stats['end_time'] - stats['start_time']).total_seconds()
    
    return stats


def print_summary(stats: dict, dry_run: bool = False):
    """Print backfill summary with detailed data collection verification.
    
    Args:
        stats: Backfill statistics dictionary.
        dry_run: Whether this was a dry run.
    """
    print("\n" + "=" * 70)
    print("MARKET METRICS BACKFILL SUMMARY")
    print("=" * 70)
    
    if dry_run:
        print("⚠ DRY RUN - No data was saved")
        print()
    
    print("DATA COLLECTION VERIFICATION:")
    print("-" * 70)
    print(f"Markets Processed:        {stats['markets_processed']:,}")
    print(f"  ✓ Markets with OHLCV:   {stats['markets_with_ohlcv']:,}")
    print(f"  ✗ Markets without data: {stats['markets_without_ohlcv']:,}")
    print()
    print(f"Outcomes Processed:       {stats['outcomes_processed']:,}")
    print(f"  ✓ Outcomes with data:   {stats['outcomes_with_data']:,}")
    print(f"  ✗ Outcomes without data: {stats['outcomes_without_data']:,}")
    print()
    print("METRICS CALCULATION:")
    print("-" * 70)
    print(f"Metrics Calculated:       {stats['metrics_calculated']:,}")
    
    if not dry_run:
        print(f"Metrics Saved:            {stats['metrics_saved']:,}")
    
    print(f"Errors:                   {stats['errors']:,}")
    print(f"Duration:                 {stats['duration_seconds']:.1f} seconds")
    
    if stats['metrics_calculated'] > 0:
        rate = stats['metrics_calculated'] / stats['duration_seconds']
        print(f"Rate:                     {rate:.1f} metrics/second")
    
    print()
    print("=" * 70)
    
    # Success/failure assessment
    if stats['errors'] > 0:
        print(f"\n⚠ {stats['errors']} errors occurred. Check logs for details.")
    elif stats['metrics_calculated'] == 0:
        print("\n❌ NO DATA COLLECTED")
        print("   - No metrics were calculated")
        print("   - Markets may lack OHLCV data")
        print("   - Run data collection first: python scripts/collect_trades_to_db.py")
    elif stats['metrics_saved'] == 0 and not dry_run:
        print("\n⚠ NO DATA SAVED")
        print("   - Metrics were calculated but not saved")
        print("   - Check for database errors")
    else:
        print("\n✅ BACKFILL COMPLETED SUCCESSFULLY")
        print(f"   - {stats['metrics_saved']:,} metrics saved to database")
        print(f"   - {stats['markets_with_ohlcv']:,} markets had OHLCV data")
        print()
        print("Next steps:")
        print("  1. View metrics: python scripts/query_market_metrics.py")
        print("  2. Find opportunities: see docs/MARKET_METRICS_GUIDE.md")
        print("  3. Monitor performance: curl http://localhost:8000/api/metrics")
    
    print("=" * 70)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill historical market metrics",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Backfill all markets
  python scripts/backfill_market_metrics.py --all --verbose
  
  # Backfill specific market
  python scripts/backfill_market_metrics.py --market-id 0x123abc... --verbose
  
  # Dry run (preview without saving)
  python scripts/backfill_market_metrics.py --all --dry-run --verbose
  
  # Backfill hourly data
  python scripts/backfill_market_metrics.py --all --timeframe 1h
        """
    )
    
    parser.add_argument(
        "--all",
        action="store_true",
        help="Backfill all open markets"
    )
    parser.add_argument(
        "--market-id",
        type=str,
        help="Backfill specific market by ID"
    )
    parser.add_argument(
        "--timeframe",
        type=str,
        default="5m",
        help="Timeframe for metrics (default: 5m)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Calculate metrics but don't save to database"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print detailed progress"
    )
    
    args = parser.parse_args()
    
    # Validation
    if not args.all and not args.market_id:
        parser.error("Must specify either --all or --market-id")
    
    if args.all and args.market_id:
        parser.error("Cannot specify both --all and --market-id")
    
    # Run backfill
    print("=" * 70)
    print("MARKET METRICS BACKFILL")
    print("=" * 70)
    
    if args.dry_run:
        print("Mode: DRY RUN (no data will be saved)")
    else:
        print("Mode: LIVE (metrics will be saved to database)")
    
    print(f"Timeframe: {args.timeframe}")
    
    if args.market_id:
        print(f"Target: Single market ({args.market_id[:16]}...)")
    else:
        print("Target: All open markets")
    
    print()
    
    try:
        stats = backfill_market_metrics(
            market_id=args.market_id,
            timeframe=args.timeframe,
            dry_run=args.dry_run,
            verbose=args.verbose,
        )
        
        print_summary(stats, dry_run=args.dry_run)
        
        # Exit code based on data collection
        if stats['errors'] > 0:
            sys.exit(1)
        elif stats['metrics_calculated'] == 0:
            sys.exit(2)  # No data collected
        elif not args.dry_run and stats['metrics_saved'] == 0:
            sys.exit(3)  # Calculated but not saved
        else:
            sys.exit(0)
    
    except KeyboardInterrupt:
        print("\n\nBackfill interrupted by user")
        sys.exit(130)
    
    except Exception as e:
        logger.error("backfill_failed", error=str(e), exc_info=True)
        print(f"\n✗ Backfill failed: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
