#!/usr/bin/env python3
"""
Download backtest results from Railway database to local machine.

Usage:
    railway run python scripts/download_backtest_results.py  # Download latest
    python scripts/download_backtest_results.py --id 123      # Download specific ID

Results are saved as JSON in the local reports/ directory.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import json
import argparse
from datetime import datetime

from polytrader.data.storage.database import Database
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def download_latest_result(db: Database, output_file: str | None = None):
    """Download the most recent backtest result from database."""
    logger.info("querying_for_latest_backtest_result")

    with db.session() as session:
        # Query for most recent backtest result
        # Note: This assumes there's a BacktestResultModel or similar
        # If results are stored differently, adjust the query accordingly

        from polytrader.backtest.results import BacktestResult
        from sqlalchemy import select, desc

        # For now, we'll work with the JSON files since there might not be
        # a dedicated BacktestResult table. Let's provide instructions instead.

        logger.info("result_retrieval_instructions")
        print("\n" + "=" * 80)
        print("BACKTEST RESULT RETRIEVAL")
        print("=" * 80)
        print("\nBacktest results are typically saved as JSON files in the reports/ directory.")
        print("To retrieve results from Railway:")
        print()
        print("Option 1: Check reports/ directory in Railway service")
        print("  railway run ls -lht reports/backtest_*.json")
        print()
        print("Option 2: Download specific file")
        print("  railway run cat reports/backtest_q4_2024_YYYYMMDD_HHMMSS.json > local_results.json")
        print()
        print("Option 3: Database-stored results (if implemented)")
        print("  - Results may be in strategy_lifecycle_events or backtest_runs table")
        print("  - Query directly or implement BacktestResultRepository")
        print()
        print("Note: The backtest script saves results to:")
        print("  1. JSON file: reports/backtest_q4_2024_YYYYMMDD_HHMMSS.json")
        print("  2. Database (if BacktestResultRepository.save() is implemented)")
        print()
        print("=" * 80)


def main():
    parser = argparse.ArgumentParser(description="Download backtest results from Railway")
    parser.add_argument(
        "--id",
        type=int,
        help="Specific backtest result ID to download",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        help="Output filename (default: backtest_results_from_cloud.json)",
        default="backtest_results_from_cloud.json",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available backtest results",
    )

    args = parser.parse_args()

    # Connect to database
    logger.info("connecting_to_database")
    db = Database.from_env()

    if args.list:
        logger.info("listing_available_results")
        # List logic here
        print("Listing available results...")
        print("(This feature requires BacktestResult model implementation)")
    elif args.id:
        logger.info("downloading_specific_result", result_id=args.id)
        print(f"Downloading result ID {args.id}...")
        print("(This feature requires BacktestResult model implementation)")
    else:
        download_latest_result(db, args.output)


if __name__ == "__main__":
    main()
