#!/usr/bin/env python3
"""
Cleanup script for test data.

Removes test data from database to reset for new test runs.
Use with caution - this will delete data!

Run with: python scripts/cleanup_test_data.py [--confirm]
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.config import setup_logging
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

# Setup logging
setup_logging()
logger = get_logger(__name__)


def cleanup_test_data(confirm: bool = False) -> bool:
    """Clean up test data from database.

    Args:
        confirm: If True, actually perform cleanup. If False, only show what would be deleted.

    Returns:
        True if cleanup was successful (or dry-run completed).
    """
    database = get_database()

    if not confirm:
        logger.warning("DRY RUN MODE - No data will be deleted")
        logger.warning("Run with --confirm to actually delete data")

    try:
        with database.session() as session:
            from polytrader.data.storage.models import (
                MarketModel,
                OHLCVBarModel,
                OrderModel,
                OrderbookSnapshotModel,
                OutcomeModel,
                PositionModel,
                SignalModel,
                TradeModel,
            )

            # Get counts before deletion
            counts = {
                "markets": session.query(MarketModel).count(),
                "outcomes": session.query(OutcomeModel).count(),
                "orderbook_snapshots": session.query(OrderbookSnapshotModel).count(),
                "ohlcv_bars": session.query(OHLCVBarModel).count(),
                "orders": session.query(OrderModel).count(),
                "trades": session.query(TradeModel).count(),
                "positions": session.query(PositionModel).count(),
                "signals": session.query(SignalModel).count(),
            }

            logger.info("Current data counts:", **counts)

            if confirm:
                logger.warning("DELETING ALL DATA - This cannot be undone!")

                # Delete in order (respecting foreign keys)
                session.query(TradeModel).delete()
                session.query(OrderModel).delete()
                session.query(PositionModel).delete()
                session.query(SignalModel).delete()
                session.query(OrderbookSnapshotModel).delete()
                session.query(OHLCVBarModel).delete()
                session.query(OutcomeModel).delete()
                session.query(MarketModel).delete()

                session.commit()

                logger.info("Data cleanup completed")
            else:
                logger.info("Would delete:")
                for table, count in counts.items():
                    if count > 0:
                        logger.info(f"  {table}: {count} rows")

        return True

    except Exception as e:
        logger.error("cleanup_failed", error=str(e), exc_info=True)
        return False


def main() -> int:
    """Main entry point.

    Returns:
        Exit code.
    """
    import argparse

    parser = argparse.ArgumentParser(description="Clean up test data from database")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually delete data (required for deletion)",
    )
    args = parser.parse_args()

    if not args.confirm:
        print("WARNING: This is a DRY RUN. No data will be deleted.")
        print("Use --confirm to actually delete data.")
        print()

    success = cleanup_test_data(confirm=args.confirm)

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
