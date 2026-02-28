#!/usr/bin/env python3
"""
Real-time data collection service.

Collects live price/orderbook data from WebSocket and stores it in the database.
This builds historical datasets over time since API historical data is unavailable.

Usage:
    # Start collecting data for all current markets
    python scripts/start_realtime_collection.py --all
    
    # Start collecting for specific markets
    python scripts/start_realtime_collection.py --market-ids 506323 506193
    
    # Limit number of markets
    python scripts/start_realtime_collection.py --all --limit 50
    
    # Save OHLCV bars every N minutes
    python scripts/start_realtime_collection.py --all --ohlcv-interval 5

Note: This runs indefinitely. Use Ctrl+C to stop gracefully.
"""

import argparse
import asyncio
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Tuple

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.ingestion import RealtimeIngestionService
from polytrader.data.storage import (
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
    get_database,
)

logger = get_logger(__name__)

# In-memory price tracking for OHLCV bar creation
PriceTick = Tuple[datetime, Decimal]  # (timestamp, price)
price_buffer: Dict[str, List[PriceTick]] = defaultdict(list)


class RealtimeCollector:
    """Manages real-time data collection and OHLCV bar creation."""

    def __init__(self, ohlcv_interval_minutes: int = 5):
        """Initialize collector.

        Args:
            ohlcv_interval_minutes: Minutes between OHLCV bar creation (default: 5).
        """
        self.database = get_database()
        self.ingestion_service = RealtimeIngestionService(self.database)
        self.ohlcv_interval = timedelta(minutes=ohlcv_interval_minutes)
        self.last_ohlcv_save = datetime.now(timezone.utc)
        self.running = False

    async def start(self, market_outcomes: List[Tuple[str, str]]) -> None:
        """Start collecting real-time data.

        Args:
            market_outcomes: List of (market_id, outcome_id) tuples to collect.
        """
        if not market_outcomes:
            logger.warning("no_markets_to_collect", message="No markets to collect")
            return

        logger.info(
            "starting_realtime_collection",
            markets=len(market_outcomes),
            ohlcv_interval_minutes=self.ohlcv_interval.total_seconds() / 60,
        )

        # Start ingestion service with custom handlers
        await self.ingestion_service.start(
            market_outcomes=market_outcomes,
            on_price_update=self._handle_price_update,
            on_orderbook_update=self._handle_orderbook_update,
        )

        self.running = True

        # Start periodic OHLCV bar creation
        asyncio.create_task(self._periodic_ohlcv_creation())

        # Keep running
        try:
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("keyboard_interrupt", message="Stopping gracefully...")
            await self.stop()

    async def stop(self) -> None:
        """Stop collection and save remaining data."""
        self.running = False

        # Save any remaining OHLCV bars
        await self._create_ohlcv_bars()

        logger.info("realtime_collection_stopped")

    async def _handle_price_update(self, data: dict) -> None:
        """Handle price update from WebSocket.

        Args:
            data: Price update data from WebSocket.
        """
        try:
            # Polymarket WebSocket uses various field names
            outcome_id = data.get("asset") or data.get("asset_id") or data.get("outcome_id") or data.get("token_id")
            
            # Price can be in different locations
            price = data.get("price")
            if price is None:
                # Check for price_change array format (new format as of Sept 2025)
                price_changes = data.get("price_changes", [])
                if price_changes and len(price_changes) > 0:
                    price_data = price_changes[0]
                    price = price_data.get("price")
                    if not outcome_id:
                        outcome_id = price_data.get("asset_id")

            if not outcome_id or price is None:
                logger.debug(
                    "price_update_skipped",
                    has_outcome=outcome_id is not None,
                    has_price=price is not None,
                    data_keys=list(data.keys())[:10]
                )
                return

            # Buffer price tick for OHLCV creation
            timestamp = datetime.now(timezone.utc)
            price_decimal = Decimal(str(price))
            price_buffer[outcome_id].append((timestamp, price_decimal))

            # Log periodically (every 100 ticks per outcome)
            if len(price_buffer[outcome_id]) % 100 == 0:
                logger.info(
                    "price_update_buffered",
                    outcome_id=outcome_id[:16] + "...",
                    price=float(price),
                    buffer_size=len(price_buffer[outcome_id]),
                )

        except Exception as e:
            logger.error("price_update_error", error=str(e), data=data)

    async def _handle_orderbook_update(self, data: dict) -> None:
        """Handle orderbook update from WebSocket.

        Args:
            data: Orderbook update data from WebSocket.
        """
        # Orderbook updates are already handled by ingestion service
        # We just log them here
        try:
            market_id = data.get("market")
            outcome_id = data.get("asset") or data.get("outcome_id")

            if market_id and outcome_id:
                logger.debug(
                    "orderbook_update",
                    market_id=market_id,
                    outcome_id=outcome_id[:16] + "...",
                )
        except Exception as e:
            logger.error("orderbook_update_error", error=str(e))

    async def _periodic_ohlcv_creation(self) -> None:
        """Periodically create OHLCV bars from buffered price ticks."""
        while self.running:
            await asyncio.sleep(10)  # Check every 10 seconds

            # Check if it's time to create bars
            now = datetime.now(timezone.utc)
            if now - self.last_ohlcv_save >= self.ohlcv_interval:
                await self._create_ohlcv_bars()
                self.last_ohlcv_save = now

    async def _create_ohlcv_bars(self) -> None:
        """Create OHLCV bars from buffered price ticks."""
        if not price_buffer:
            logger.debug("ohlcv_buffer_empty", message="No price updates received - buffer is empty")
            return
        
        # Log buffer status
        total_ticks = sum(len(ticks) for ticks in price_buffer.values())
        logger.debug(
            "ohlcv_creation_started",
            outcomes_with_data=len([k for k, v in price_buffer.items() if v]),
            total_ticks=total_ticks
        )

        bars_created = 0

        try:
            with self.database.session() as session:
                bar_repo = OHLCVBarRepository(session)
                outcome_repo = OutcomeRepository(session)

                for outcome_id, ticks in list(price_buffer.items()):
                    if not ticks:
                        continue

                    # Get outcome and market_id
                    outcome = outcome_repo.get(outcome_id) or outcome_repo.get_by_clob_token_id(outcome_id)
                    if not outcome:
                        logger.warning(
                            "outcome_not_found",
                            outcome_id=outcome_id[:16] + "...",
                        )
                        continue

                    market_id = outcome.market_id

                    # Calculate OHLCV
                    prices = [price for _, price in ticks]
                    timestamps = [ts for ts, _ in ticks]

                    open_price = prices[0]
                    high_price = max(prices)
                    low_price = min(prices)
                    close_price = prices[-1]
                    volume = Decimal(len(ticks))  # Use tick count as proxy for volume
                    timestamp = timestamps[0]  # Use first tick timestamp

                    # Determine timeframe based on interval
                    if self.ohlcv_interval.total_seconds() <= 300:  # 5 minutes
                        timeframe = Timeframe.MINUTE_5
                    elif self.ohlcv_interval.total_seconds() <= 3600:  # 1 hour
                        timeframe = Timeframe.HOUR_1
                    else:
                        timeframe = Timeframe.DAY_1

                    # Create bar
                    from polytrader.core.models import OHLCVBar

                    bar = OHLCVBar(
                        market_id=market_id,
                        outcome_id=outcome.id,  # Use outcome.id, not clob_token_id
                        timeframe=timeframe,
                        timestamp=timestamp,
                        open=open_price,
                        high=high_price,
                        low=low_price,
                        close=close_price,
                        volume=volume,
                    )

                    bar_repo.create(bar)
                    bars_created += 1

                    # Clear buffer for this outcome
                    price_buffer[outcome_id].clear()

                session.commit()

            if bars_created > 0:
                logger.info(
                    "ohlcv_bars_created",
                    count=bars_created,
                    timeframe=timeframe.value,
                )

        except Exception as e:
            logger.error("ohlcv_bar_creation_error", error=str(e))


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Real-time data collection service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Collect data for all current markets (limited to 50)
  python scripts/start_realtime_collection.py --all --limit 50
  
  # Collect for specific markets
  python scripts/start_realtime_collection.py --market-ids 506323 506193
  
  # Use 1-minute OHLCV intervals
  python scripts/start_realtime_collection.py --all --ohlcv-interval 1

Note: This service runs indefinitely. Use Ctrl+C to stop gracefully.
      Historical data is unavailable via API, so this builds datasets over time.
        """,
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="Collect data for all current markets (2024+)",
    )
    parser.add_argument(
        "--market-ids",
        nargs="+",
        help="Specific market IDs to collect",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum number of markets to collect (default: 50)",
    )
    parser.add_argument(
        "--ohlcv-interval",
        type=int,
        default=5,
        help="Minutes between OHLCV bar creation (default: 5)",
    )

    args = parser.parse_args()

    # Get database and repositories
    db = get_database()
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        # Get markets to collect
        if args.all:
            print(f"Fetching top {args.limit} open markets by volume...")
            # Get top markets by volume (list_open already orders by volume DESC)
            markets = market_repo.list_open(limit=args.limit * 2)  # Fetch extra for filtering
            
            # Filter for markets that are likely to have valid CLOB data
            current_markets = []
            for market in markets:
                # Skip markets with no liquidity (likely delisted)
                if market.liquidity is None or market.liquidity <= 0:
                    continue
                # Skip markets with very old volume_24h (likely inactive)
                if market.volume_24h is None or market.volume_24h <= 0:
                    continue
                current_markets.append(market)
                if len(current_markets) >= args.limit:
                    break

            print(f"Found {len(current_markets)} active open markets (with liquidity > 0)")

        elif args.market_ids:
            print(f"Fetching {len(args.market_ids)} specified markets...")
            current_markets = []
            for market_id in args.market_ids:
                market = market_repo.get(market_id)
                if market:
                    current_markets.append(market)
                else:
                    print(f"Warning: Market {market_id} not found")
        else:
            print("Error: Must specify --all or --market-ids")
            return 1

        if not current_markets:
            print("No markets to collect. Run market discovery first to populate markets.")
            print("  python scripts/core/start/initialize_database.py")
            return 0

        # Get outcomes for markets - filter for valid CLOB token IDs
        market_outcomes = []
        skipped_no_token = 0
        for market in current_markets:
            outcomes = outcome_repo.get_by_market(market.id)
            if not outcomes:
                continue
            # Find outcome with valid CLOB token ID
            valid_outcome = None
            for outcome in outcomes:
                if outcome.clob_token_id and len(outcome.clob_token_id) > 10:
                    valid_outcome = outcome
                    break
            if valid_outcome:
                # Use clob_token_id for WebSocket subscription (not outcome.id)
                # The WebSocket API expects the large decimal token ID
                market_outcomes.append((market.id, valid_outcome.clob_token_id))
            else:
                skipped_no_token += 1
        
        if skipped_no_token > 0:
            print(f"Skipped {skipped_no_token} markets without valid CLOB token IDs")

        print(f"\n{'='*70}")
        print(f"STARTING REAL-TIME DATA COLLECTION")
        print(f"{'='*70}")
        print(f"Markets: {len(market_outcomes)}")
        print(f"OHLCV Interval: {args.ohlcv_interval} minutes")
        print(f"{'='*70}\n")
        print("Press Ctrl+C to stop gracefully...")
        print()

    # Start collector
    collector = RealtimeCollector(ohlcv_interval_minutes=args.ohlcv_interval)
    await collector.start(market_outcomes)

    return 0


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
