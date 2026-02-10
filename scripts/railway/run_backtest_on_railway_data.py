#!/usr/bin/env python3
"""
Run backtest using Railway PostgreSQL database.

This script connects to Railway database and runs the full backtest
against all historical data in the cloud database.

Usage:
    railway run python scripts/railway/run_backtest_on_railway_data.py
    railway run python scripts/railway/run_backtest_on_railway_data.py --markets 1000 --verbose
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
import json
import argparse
from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage.database import Database
from polytrader.backtest.engine import BacktestEngine
from polytrader.backtest.config import BacktestConfig, ExecutionMode

setup_logging()
logger = get_logger(__name__)


def get_railway_database():
    """Get Railway database connection from environment."""
    railway_db_url = os.environ.get("DATABASE_URL")
    if not railway_db_url:
        raise ValueError(
            "DATABASE_URL environment variable not set. "
            "Are you running with 'railway run'?"
        )
    return Database(railway_db_url)


def main():
    parser = argparse.ArgumentParser(
        description="Run backtest using Railway database"
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default="2024-10-01",
        help="Start date for backtest (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default="2024-12-31",
        help="End date for backtest (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--markets",
        type=int,
        default=None,
        help="Limit to specific number of markets (for testing)",
    )
    parser.add_argument(
        "--initial-capital",
        type=float,
        default=10000,
        help="Initial capital for backtest",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose logging"
    )
    args = parser.parse_args()

    print("=" * 80)
    print("BACKTEST ON RAILWAY DATABASE")
    print("=" * 80)
    print()

    # Connect to Railway database
    try:
        db = get_railway_database()
        print("✓ Connected to Railway database")
    except Exception as e:
        print(f"✗ Failed to connect to Railway database: {e}")
        print()
        print("Make sure you're running with: railway run python ...")
        sys.exit(1)

    print()

    # Parse dates
    try:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )
    except ValueError as e:
        print(f"✗ Invalid date format: {e}")
        sys.exit(1)

    # Create backtest config
    config = BacktestConfig(
        start_date=start_date,
        end_date=end_date,
        initial_capital=Decimal(str(args.initial_capital)),
        execution_mode=ExecutionMode.PAPER,
        max_position_size_pct=0.25,  # Kelly fix: 25% max per position
        bankruptcy_threshold_pct=0.10,  # Kelly fix: 10% minimum equity
        enable_logging=args.verbose,
    )

    print(f"Configuration:")
    print(f"  Start Date:        {config.start_date.date()}")
    print(f"  End Date:          {config.end_date.date()}")
    print(f"  Initial Capital:   ${config.initial_capital:,.2f}")
    print(f"  Execution Mode:    {config.execution_mode.value}")
    print(f"  Max Position Size: {config.max_position_size_pct:.1%}")
    print(f"  Bankruptcy Limit:  {config.bankruptcy_threshold_pct:.1%}")
    print()

    # Create and run backtest engine
    try:
        logger.info(
            "backtest_starting",
            start_date=config.start_date.isoformat(),
            end_date=config.end_date.isoformat(),
            initial_capital=str(config.initial_capital),
        )

        engine = BacktestEngine(db, config)

        # Get markets to backtest
        with db.session() as session:
            from sqlalchemy import func
            from polytrader.data.storage.models import MarketModel

            market_count = session.query(func.count(MarketModel.id)).scalar()
            print(f"Markets in Railway database: {market_count:,}")
            print()

            if args.markets:
                print(f"Limiting backtest to {args.markets:,} markets (for testing)")
                print()

        # Run backtest
        print("Running backtest...")
        print()

        result = engine.run_backtest(
            markets_override=args.markets,
            max_markets=args.markets,
        )

        # Display results
        print()
        print("=" * 80)
        print("BACKTEST RESULTS")
        print("=" * 80)
        print()
        print(f"Total Trades:           {len(result.trades):,}")
        print(f"Winning Trades:         {len([t for t in result.trades if t.pnl > 0]):,}")
        print(f"Losing Trades:          {len([t for t in result.trades if t.pnl < 0]):,}")
        print()
        print(f"Initial Equity:         ${config.initial_capital:,.2f}")
        print(f"Final Equity:           ${result.final_equity:,.2f}")
        print(f"Total Return:           {result.total_return:.2%}")
        print()
        print(f"Max Drawdown:           {result.max_drawdown:.2%}")
        print(f"Sharpe Ratio:           {result.sharpe_ratio:.2f}")
        print(f"Profit Factor:          {result.profit_factor:.2f}")
        print()

        # Check Kelly fixes worked
        print("=" * 80)
        print("KELLY FIX VALIDATION")
        print("=" * 80)
        print()

        # Check bankruptcy protection
        min_equity = min((eq for _, eq in result.equity_curve), default=result.final_equity)
        bankruptcy_threshold = config.initial_capital * (1 - config.bankruptcy_threshold_pct)
        bankruptcy_protected = min_equity >= bankruptcy_threshold

        print(f"Minimum Equity:         ${min_equity:,.2f}")
        print(f"Bankruptcy Threshold:   ${bankruptcy_threshold:,.2f}")
        print(f"Protected:              {'✓ YES' if bankruptcy_protected else '✗ NO'}")
        print()

        # Check position sizes
        max_position_size = 0
        for trade in result.trades:
            if hasattr(trade, "quantity") and hasattr(trade, "entry_price"):
                equity_at_trade = config.initial_capital + sum(
                    t.pnl for t in result.trades[: result.trades.index(trade)]
                )
                position_value = trade.quantity * trade.entry_price
                position_pct = position_value / equity_at_trade if equity_at_trade > 0 else 0
                max_position_size = max(max_position_size, position_pct)

        position_limit_respected = max_position_size <= config.max_position_size_pct * 1.01

        print(f"Max Position Size:      {max_position_size:.2%}")
        print(f"Position Limit:         {config.max_position_size_pct:.2%}")
        print(f"Respected:              {'✓ YES' if position_limit_respected else '✗ NO'}")
        print()

        if bankruptcy_protected and position_limit_respected:
            print("✓ Kelly fixes validated - constraints working correctly")
        else:
            print("✗ Kelly fixes may not be working - review violations above")

        print()

        # Save results
        results_file = f"backtest_railway_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        print(f"Saving results to {results_file}...")

        with open(results_file, "w") as f:
            json.dump(
                {
                    "config": {
                        "start_date": config.start_date.isoformat(),
                        "end_date": config.end_date.isoformat(),
                        "initial_capital": str(config.initial_capital),
                        "max_position_size_pct": config.max_position_size_pct,
                        "bankruptcy_threshold_pct": config.bankruptcy_threshold_pct,
                    },
                    "results": {
                        "total_trades": len(result.trades),
                        "winning_trades": len([t for t in result.trades if t.pnl > 0]),
                        "losing_trades": len([t for t in result.trades if t.pnl < 0]),
                        "initial_equity": str(config.initial_capital),
                        "final_equity": str(result.final_equity),
                        "total_return": str(result.total_return),
                        "max_drawdown": str(result.max_drawdown),
                        "sharpe_ratio": result.sharpe_ratio,
                        "profit_factor": result.profit_factor,
                        "kelly_fixes": {
                            "bankruptcy_protected": bankruptcy_protected,
                            "position_limit_respected": position_limit_respected,
                            "min_equity": str(min_equity),
                            "max_position_size": str(max_position_size),
                        },
                    },
                },
                f,
                indent=2,
                default=str,
            )

        print(f"✓ Results saved to {results_file}")
        print()

        logger.info(
            "backtest_complete",
            total_trades=len(result.trades),
            final_equity=str(result.final_equity),
            total_return=str(result.total_return),
            kelly_fixes_validated=bankruptcy_protected and position_limit_respected,
        )

        sys.exit(0)

    except Exception as e:
        logger.error("backtest_failed", error=str(e), exc_info=True)
        print(f"✗ Backtest failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
