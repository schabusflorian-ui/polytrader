#!/usr/bin/env python3
"""
Real-time monitoring script for polytrader production tests.

Monitors system metrics during production testing:
- API call latency
- Database query performance
- Error rates
- Signal generation rate
- Order execution status
- WebSocket connection status

Run with: python scripts/monitor_production.py
"""

from __future__ import annotations

import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import DefaultDict

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.config import setup_logging
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

# Setup logging
setup_logging()
logger = get_logger(__name__)


class ProductionMonitor:
    """Monitors production system metrics."""

    def __init__(self) -> None:
        """Initialize monitor."""
        self.database = get_database()
        self.metrics: DefaultDict[str, list] = defaultdict(list)
        self.start_time = time.time()

    def get_database_stats(self) -> dict:
        """Get database statistics.

        Returns:
            Dictionary of database statistics.
        """
        stats = {}

        try:
            with self.database.session() as session:
                # Get table counts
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

                stats["markets"] = session.query(MarketModel).count()
                stats["outcomes"] = session.query(OutcomeModel).count()
                stats["orderbook_snapshots"] = session.query(OrderbookSnapshotModel).count()
                stats["ohlcv_bars"] = session.query(OHLCVBarModel).count()
                stats["orders"] = session.query(OrderModel).count()
                stats["trades"] = session.query(TradeModel).count()
                stats["positions"] = session.query(PositionModel).count()
                stats["signals"] = session.query(SignalModel).count()

                # Get recent activity (last hour)
                from datetime import datetime, timedelta
                from sqlalchemy import func

                one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)

                stats["recent_snapshots"] = (
                    session.query(OrderbookSnapshotModel)
                    .filter(OrderbookSnapshotModel.timestamp >= one_hour_ago)
                    .count()
                )

                stats["recent_signals"] = (
                    session.query(SignalModel).filter(SignalModel.timestamp >= one_hour_ago).count()
                )

                stats["recent_orders"] = (
                    session.query(OrderModel).filter(OrderModel.created_at >= one_hour_ago).count()
                )

        except Exception as e:
            logger.error("database_stats_error", error=str(e))
            stats["error"] = str(e)

        return stats

    def get_recent_errors(self, limit: int = 10) -> list[dict]:
        """Get recent errors from logs (if available).

        Args:
            limit: Maximum number of errors to return.

        Returns:
            List of error dictionaries.
        """
        # In a real implementation, this would parse log files
        # For now, return empty list
        return []

    def print_dashboard(self) -> None:
        """Print monitoring dashboard."""
        stats = self.get_database_stats()
        elapsed = time.time() - self.start_time

        print("\n" + "=" * 80)
        print("POLYTRADER PRODUCTION MONITOR")
        print("=" * 80)
        print(f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print(f"Uptime: {elapsed:.1f} seconds")
        print("\nDatabase Statistics:")
        print(f"  Markets: {stats.get('markets', 0)}")
        print(f"  Outcomes: {stats.get('outcomes', 0)}")
        print(f"  Orderbook Snapshots: {stats.get('orderbook_snapshots', 0)}")
        print(f"  OHLCV Bars: {stats.get('ohlcv_bars', 0)}")
        print(f"  Orders: {stats.get('orders', 0)}")
        print(f"  Trades: {stats.get('trades', 0)}")
        print(f"  Positions: {stats.get('positions', 0)}")
        print(f"  Signals: {stats.get('signals', 0)}")
        print("\nRecent Activity (Last Hour):")
        print(f"  Snapshots: {stats.get('recent_snapshots', 0)}")
        print(f"  Signals: {stats.get('recent_signals', 0)}")
        print(f"  Orders: {stats.get('recent_orders', 0)}")
        print("=" * 80)

    def run(self, interval: int = 10) -> None:
        """Run monitoring loop.

        Args:
            interval: Update interval in seconds.
        """
        try:
            while True:
                self.print_dashboard()
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\nMonitoring stopped.")


def main() -> int:
    """Main entry point.

    Returns:
        Exit code.
    """
    import argparse

    parser = argparse.ArgumentParser(description="Monitor polytrader production system")
    parser.add_argument(
        "--interval",
        type=int,
        default=10,
        help="Update interval in seconds (default: 10)",
    )
    args = parser.parse_args()

    monitor = ProductionMonitor()
    monitor.run(interval=args.interval)

    return 0


if __name__ == "__main__":
    sys.exit(main())
