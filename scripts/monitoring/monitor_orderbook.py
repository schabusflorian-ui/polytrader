#!/usr/bin/env python3
"""
Monitor orderbook streaming and signal generation.

Displays real-time orderbook metrics, signals, and performance.
"""

import asyncio
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

logger = get_logger(__name__)


class OrderbookMonitor:
    """Monitor orderbook streaming and analysis."""

    def __init__(self):
        """Initialize monitor."""
        setup_logging()
        self.settings = get_settings()
        self.database = get_database()
        self.streaming = OrderbookStreamingService(database=self.database)
        self.analyzer = OrderbookAnalyzer(database=self.database, streaming_service=self.streaming)

        # Statistics
        self.snapshot_count = 0
        self.signal_count = 0
        self.start_time = datetime.now(timezone.utc)

    async def run(self, markets: list[tuple[str, str]], duration_seconds: int = 60):
        """Run monitoring for specified markets.

        Args:
            markets: List of (market_id, outcome_id) tuples to monitor.
            duration_seconds: How long to monitor (seconds).
        """
        print("=" * 80)
        print("ORDERBOOK MONITORING")
        print("=" * 80)
        print(f"Monitoring {len(markets)} markets for {duration_seconds} seconds...")
        print()

        # Subscribe to markets
        for market_id, outcome_id in markets:
            self.streaming.subscribe_orderbook(market_id, outcome_id)
            print(f"✓ Subscribed: {market_id[:8]}.../{outcome_id[:8]}...")

        # Register handlers
        self.streaming.register_orderbook_handler(self._on_orderbook_update)

        # Start streaming
        try:
            print("\nStarting orderbook streaming...")
            await self.streaming.start()
            print("✓ Streaming started\n")

            # Monitor for specified duration
            print("=" * 80)
            print("LIVE METRICS")
            print("=" * 80)

            end_time = datetime.now(timezone.utc).timestamp() + duration_seconds
            update_interval = 5  # Update display every 5 seconds

            while datetime.now(timezone.utc).timestamp() < end_time:
                await asyncio.sleep(update_interval)
                self._display_metrics()

            print("\n" + "=" * 80)
            print("MONITORING COMPLETE")
            print("=" * 80)
            self._display_final_summary()

        except KeyboardInterrupt:
            print("\n\nMonitoring interrupted by user")
        finally:
            await self.streaming.stop()
            print("\n✓ Streaming stopped")

    def _on_orderbook_update(self, snapshot):
        """Handle orderbook update."""
        self.snapshot_count += 1

        # Analyze orderbook
        try:
            signals = self.analyzer.analyze_order_book(snapshot.market_id, snapshot.outcome_id)
            if signals and abs(signals.signal_strength) > 0.3:
                self.signal_count += 1
                self._display_signal(signals)
        except Exception as e:
            logger.error("analysis_failed", error=str(e))

    def _display_signal(self, signals):
        """Display signal information."""
        direction = "🟢 BUY" if signals.signal_strength > 0 else "🔴 SELL"
        print(f"\n{direction} Signal Detected!")
        print(f"  Market: {signals.market_id[:16]}...")
        print(f"  Strength: {signals.signal_strength:+.2f}")
        print(f"  Confidence: {signals.confidence:.2f}")
        print(f"  Imbalance: {signals.imbalance_ratio:.2f}x")
        print(f"  Net Flow: {signals.net_flow:+.2f}")
        print(f"  Informed Score: {signals.informed_score:.2f}")
        if signals.whale_direction:
            print(f"  🐋 Whale: {signals.whale_direction}")

    def _display_metrics(self):
        """Display current metrics."""
        uptime = (datetime.now(timezone.utc) - self.start_time).total_seconds()
        snapshot_rate = self.snapshot_count / uptime if uptime > 0 else 0

        print(f"\r[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
              f"Snapshots: {self.snapshot_count} "
              f"({snapshot_rate:.1f}/sec) | "
              f"Signals: {self.signal_count} | "
              f"Uptime: {int(uptime)}s", end="", flush=True)

    def _display_final_summary(self):
        """Display final summary."""
        uptime = (datetime.now(timezone.utc) - self.start_time).total_seconds()
        snapshot_rate = self.snapshot_count / uptime if uptime > 0 else 0

        print(f"\nTotal Snapshots: {self.snapshot_count}")
        print(f"Average Rate: {snapshot_rate:.2f} snapshots/sec")
        print(f"Total Signals: {self.signal_count}")
        print(f"Signal Rate: {(self.signal_count / uptime * 60):.2f} signals/min")
        print(f"Total Duration: {int(uptime)} seconds")

        # Display subscribed markets
        print(f"\nSubscribed Markets: {len(self.streaming.subscribed_markets)}")
        for market_id, outcome_id in list(self.streaming.subscribed_markets)[:5]:
            print(f"  - {market_id[:16]}.../{outcome_id[:16]}...")
        if len(self.streaming.subscribed_markets) > 5:
            print(f"  ... and {len(self.streaming.subscribed_markets) - 5} more")


async def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Monitor orderbook streaming")
    parser.add_argument(
        "--markets",
        type=str,
        help="Comma-separated list of market_id:outcome_id pairs",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Monitoring duration in seconds (default: 60)",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Automatically discover and monitor active markets",
    )

    args = parser.parse_args()

    monitor = OrderbookMonitor()

    # Determine which markets to monitor
    markets = []

    if args.auto:
        # Auto-discover active markets
        print("Auto-discovering active markets...")
        from polytrader.data.storage.models import MarketModel
        from polytrader.data.storage.repositories import OutcomeRepository

        with monitor.database.session() as session:
            active_markets = session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).limit(10).all()

            outcome_repo = OutcomeRepository(session)
            for market in active_markets:
                outcomes = outcome_repo.get_by_market(market.id)
                for outcome in outcomes[:1]:  # Just first outcome per market
                    markets.append((market.id, outcome.id))

        print(f"Found {len(markets)} active markets")

    elif args.markets:
        # Parse provided markets
        for pair in args.markets.split(","):
            if ":" in pair:
                market_id, outcome_id = pair.split(":", 1)
                markets.append((market_id.strip(), outcome_id.strip()))

    if not markets:
        print("Error: No markets specified. Use --markets or --auto")
        print("\nExamples:")
        print("  python scripts/monitor_orderbook.py --auto")
        print("  python scripts/monitor_orderbook.py --markets market1:outcome1,market2:outcome2")
        return 1

    # Run monitoring
    await monitor.run(markets, duration_seconds=args.duration)

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
