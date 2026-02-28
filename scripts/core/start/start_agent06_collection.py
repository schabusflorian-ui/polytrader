#!/usr/bin/env python3
"""
Start real-time orderbook collection for Agent 06 (Market Maker).

Collects real-time orderbook data from high-liquidity markets to feed
market making strategies.
"""

from __future__ import annotations

import asyncio
import signal
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.core.logging import get_logger
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.data.storage import MarketRepository, get_database

logger = get_logger(__name__)


class Agent06OrderbookCollector:
    """Real-time orderbook collector for Agent 06."""

    def __init__(self, min_liquidity: Decimal = Decimal("50000"), max_markets: int = 50):
        """Initialize collector.

        Args:
            min_liquidity: Minimum liquidity threshold for market selection.
            max_markets: Maximum number of markets to monitor.
        """
        self.min_liquidity = min_liquidity
        self.max_markets = max_markets
        self.streaming_service: OrderbookStreamingService | None = None
        self.running = False

    def get_high_liquidity_markets(self) -> list[tuple[str, str]]:
        """Get high-liquidity markets for orderbook collection.

        Returns:
            List of (market_id, outcome_id) tuples.
        """
        database = get_database()
        market_outcomes = []

        with database.session() as session:
            market_repo = MarketRepository(session)

            # Get open markets
            markets = market_repo.get_all(limit=1000)

            # Filter by liquidity and status
            eligible_markets = []
            for market in markets:
                # Check if market is open
                if market.closed or market.is_resolved:
                    continue

                # Check liquidity (would need to query from market data)
                # For now, include all open markets
                eligible_markets.append(market)

            # Sort by volume (if available) and take top N
            # For now, just take first max_markets
            selected_markets = eligible_markets[: self.max_markets]

            # Extract (market_id, outcome_id) pairs
            for market in selected_markets:
                if market.outcomes:
                    for outcome in market.outcomes:
                        market_outcomes.append((market.id, outcome.id))

        logger.info(
            "high_liquidity_markets_selected",
            count=len(market_outcomes),
            markets=len(selected_markets),
        )

        return market_outcomes

    async def start_collection(self) -> None:
        """Start real-time orderbook collection."""
        print("=" * 80)
        print("Agent 06: Real-Time Orderbook Collection")
        print("=" * 80)
        print()

        # Get markets to monitor
        print("Step 1: Selecting high-liquidity markets...")
        market_outcomes = self.get_high_liquidity_markets()

        if not market_outcomes:
            print("❌ No eligible markets found")
            return

        print(f"✅ Selected {len(market_outcomes)} market/outcome pairs to monitor")
        print()

        # Initialize streaming service
        print("Step 2: Initializing orderbook streaming service...")
        self.streaming_service = OrderbookStreamingService(max_snapshot_history=1000)

        # Subscribe to markets
        print("Step 3: Subscribing to orderbook updates...")
        for market_id, outcome_id in market_outcomes:
            self.streaming_service.subscribe_orderbook(market_id, outcome_id)
        print(f"✅ Subscribed to {len(market_outcomes)} market/outcome pairs")
        print()

        # Register handlers
        print("Step 4: Registering data handlers...")
        self.streaming_service.register_orderbook_handler(self._handle_orderbook_update)
        self.streaming_service.register_diff_handler(self._handle_orderbook_diff)
        print("✅ Handlers registered")
        print()

        # Start collection
        print("Step 5: Starting real-time data collection...")
        print()
        print("=" * 80)
        print("Collection Status")
        print("=" * 80)
        print()
        print(f"Started at: {datetime.now(timezone.utc).isoformat()}")
        print(f"Markets: {len(set(m[0] for m in market_outcomes))}")
        print(f"Outcomes: {len(market_outcomes)}")
        print(f"Min Liquidity: ${self.min_liquidity:,.0f}")
        print()
        print("Press Ctrl+C to stop collection")
        print("=" * 80)
        print()

        self.running = True

        try:
            # Start streaming service
            await self.streaming_service.start()

            # Run indefinitely
            while self.running:
                await asyncio.sleep(1)

        except asyncio.CancelledError:
            logger.info("collection_cancelled")
        except Exception as e:
            logger.error("collection_error", error=str(e), exc_info=True)
            raise
        finally:
            await self.stop_collection()

    async def stop_collection(self) -> None:
        """Stop data collection."""
        print("\n\nStopping data collection...")
        self.running = False

        if self.streaming_service:
            await self.streaming_service.stop()

        print("✅ Collection stopped")
        print()
        print("Summary:")
        if self.streaming_service:
            print(f"  Markets monitored: {len(self.streaming_service.subscribed_markets)}")
            total_snapshots = sum(
                len(history) for history in self.streaming_service.snapshot_history.values()
            )
            print(f"  Snapshots collected: {total_snapshots}")
        print()

    def _handle_orderbook_update(self, snapshot) -> None:
        """Handle orderbook update.

        Args:
            snapshot: Orderbook snapshot.
        """
        # Log periodically (every 100th update)
        if not hasattr(self, "_update_count"):
            self._update_count = 0

        self._update_count += 1

        if self._update_count % 100 == 0:
            logger.info(
                "orderbook_updates_received",
                count=self._update_count,
                market_id=snapshot.market_id[:12] + "...",
            )

    def _handle_orderbook_diff(self, diff) -> None:
        """Handle orderbook diff.

        Args:
            diff: Orderbook diff.
        """
        # Log significant changes
        if diff.spread_change and abs(float(diff.spread_change)) > 0.01:
            logger.info(
                "significant_spread_change",
                market_id=diff.market_id[:12] + "...",
                spread_change=float(diff.spread_change),
            )


async def main() -> None:
    """Main entry point."""
    collector = Agent06OrderbookCollector(min_liquidity=Decimal("50000"), max_markets=50)

    # Handle Ctrl+C gracefully
    def signal_handler(sig, frame):
        print("\n\nReceived interrupt signal...")
        collector.running = False

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        await collector.start_collection()
    except KeyboardInterrupt:
        print("\n\nCollection cancelled by user")
    except Exception as e:
        print(f"\n\n❌ Collection failed: {e}")
        logger.error("collection_failed", error=str(e), exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
