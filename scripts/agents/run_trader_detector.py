#!/usr/bin/env python3
"""
Run the New Trader Detection Service.

This script starts the MVP trader detection service which:
1. Polls for recent trades every 60 seconds
2. Detects new trader addresses
3. Profiles significant traders via Polymarket API
4. Adds profitable traders to whale tracking

Usage:
    python scripts/agents/run_trader_detector.py [options]

Options:
    --poll-interval     Seconds between polls (default: 60)
    --min-trade-size    Minimum trade size in USD (default: 1000)
    --high-value        Threshold for immediate profiling (default: 10000)
    --lookback          Minutes to look back on each poll (default: 5)
    --dry-run           Don't save to database, just log

Example:
    # Start with default settings
    python scripts/agents/run_trader_detector.py

    # Faster polling with lower thresholds (testing)
    python scripts/agents/run_trader_detector.py --poll-interval 30 --min-trade-size 500

    # Production settings with higher thresholds
    python scripts/agents/run_trader_detector.py --min-trade-size 5000 --high-value 25000
"""

import argparse
import asyncio
import signal
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.logging import get_logger
from polytrader.core.config import get_settings
from polytrader.data.storage import get_database
from polytrader.analytics.new_trader_detector import (
    NewTraderDetector,
    NewTraderCandidate,
    create_new_trader_detector,
)

logger = get_logger(__name__)


class TraderDetectorRunner:
    """Runner for the new trader detection service."""
    
    def __init__(
        self,
        mode: str = "polling",
        poll_interval: int = 60,
        min_trade_size: float = 1000,
        high_value_threshold: float = 10000,
        lookback_minutes: int = 5,
        wss_url: str = None,
        dry_run: bool = False,
    ):
        self.mode = mode
        self.poll_interval = poll_interval
        self.min_trade_size = Decimal(str(min_trade_size))
        self.high_value_threshold = Decimal(str(high_value_threshold))
        self.lookback_minutes = lookback_minutes
        self.wss_url = wss_url
        self.dry_run = dry_run
        
        self.detector: NewTraderDetector = None
        self._shutdown_event = asyncio.Event()
        
        logger.info(
            "trader_detector_runner_initialized",
            mode=mode,
            poll_interval=poll_interval,
            min_trade_size=min_trade_size,
            high_value_threshold=high_value_threshold,
            lookback_minutes=lookback_minutes,
            wss_url=wss_url[:50] + "..." if wss_url and len(wss_url) > 50 else wss_url,
            dry_run=dry_run,
        )
    
    async def setup(self) -> None:
        """Setup the detector."""
        database = get_database()
        async with database.async_session() as session:
            self.detector = await create_new_trader_detector(
                session=session,
                poll_interval_seconds=self.poll_interval,
                min_trade_size_usd=self.min_trade_size,
                high_value_threshold_usd=self.high_value_threshold,
                lookback_minutes=self.lookback_minutes,
            )
            
            # Register callbacks
            self.detector.on_new_trader(self._on_new_trader)
            self.detector.on_profile_complete(self._on_profile_complete)
    
    async def _on_new_trader(self, candidate: NewTraderCandidate) -> None:
        """Callback for new trader discoveries."""
        logger.info(
            "NEW_TRADER_DISCOVERED",
            address=candidate.address[:10] + "...",
            trade_size=float(candidate.discovery_trade.size_usd),
            market=candidate.discovery_trade.market_id[:30] if candidate.discovery_trade.market_id else None,
            side=candidate.discovery_trade.side,
        )
    
    async def _on_profile_complete(self, candidate: NewTraderCandidate) -> None:
        """Callback for completed profiles."""
        if candidate.is_worth_tracking:
            logger.info(
                "TRADER_ADDED_TO_TRACKING",
                address=candidate.address[:10] + "...",
                win_rate=f"{candidate.win_rate:.1%}" if candidate.win_rate else "N/A",
                total_pnl=float(candidate.total_pnl) if candidate.total_pnl else 0,
                total_volume=float(candidate.total_volume),
            )
        else:
            logger.debug(
                "trader_profiled_not_tracking",
                address=candidate.address[:10] + "...",
                win_rate=candidate.win_rate,
            )
    
    async def run(self) -> None:
        """Run the detector service."""
        await self.setup()
        
        logger.info(
            "trader_detector_starting",
            mode=self.mode,
            poll_interval=self.poll_interval if self.mode == "polling" else None,
        )
        
        # Print startup banner
        print("\n" + "=" * 60)
        if self.mode == "realtime":
            print("NEW TRADER DETECTION SERVICE (REAL-TIME)")
        else:
            print("NEW TRADER DETECTION SERVICE (POLLING)")
        print("=" * 60)
        print(f"Started at: {datetime.now(timezone.utc).isoformat()}")
        print(f"Mode: {self.mode}")
        if self.mode == "polling":
            print(f"Poll interval: {self.poll_interval}s")
            print(f"Lookback: {self.lookback_minutes} minutes")
        else:
            print(f"WebSocket URL: {self.wss_url[:50]}..." if self.wss_url else "From config")
            print(f"Latency: ~2 seconds (block time)")
        print(f"Min trade size: ${float(self.min_trade_size):,.0f}")
        print(f"High value threshold: ${float(self.high_value_threshold):,.0f}")
        print(f"Dry run: {self.dry_run}")
        print(f"Known addresses loaded: {len(self.detector.known_addresses)}")
        print("=" * 60)
        print("\nWatching for new traders... (Ctrl+C to stop)\n")
        
        try:
            if self.mode == "realtime":
                await self._run_realtime()
            else:
                await self._run_polling()
        
        except asyncio.CancelledError:
            logger.info("detector_cancelled")
        
        finally:
            # Print final stats
            if self.detector:
                stats = self.detector.get_stats()
                print("\n" + "=" * 60)
                print("DETECTION SESSION SUMMARY")
                print("=" * 60)
                print(f"Mode: {self.mode}")
                if self.mode == "polling":
                    print(f"Polls completed: {stats['polls_completed']}")
                print(f"Trades processed: {stats['trades_processed']}")
                print(f"New addresses found: {stats['new_addresses_found']}")
                print(f"Profiles completed: {stats['profiles_completed']}")
                print(f"Traders added to tracking: {stats['traders_added_to_tracking']}")
                print(f"Known addresses (total): {stats['known_addresses']}")
    
    async def _run_polling(self) -> None:
        """Run in polling mode."""
        while not self._shutdown_event.is_set():
            try:
                # Poll and detect
                database = get_database()
                async with database.async_session() as session:
                    self.detector.session = session
                    
                    new_traders = await self.detector.poll_and_detect()
                    
                    if new_traders:
                        print(f"\n[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                              f"Discovered {len(new_traders)} new trader(s)")
                    
                    # Process profiling queue
                    profiles_completed = await self.detector.process_profiling_queue()
                    
                    if profiles_completed:
                        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                              f"Profiled {profiles_completed} trader(s)")
                
                # Log stats periodically
                stats = self.detector.get_stats()
                if stats['polls_completed'] % 10 == 0:  # Every 10 polls
                    logger.info(
                        "detector_stats",
                        polls=stats['polls_completed'],
                        trades_processed=stats['trades_processed'],
                        new_addresses=stats['new_addresses_found'],
                        profiles=stats['profiles_completed'],
                        tracking=stats['traders_added_to_tracking'],
                    )
            
            except Exception as e:
                logger.error("detection_loop_error", error=str(e))
            
            # Wait for next poll or shutdown
            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self.poll_interval
                )
                break  # Shutdown requested
            except asyncio.TimeoutError:
                pass  # Continue polling
    
    async def _run_realtime(self) -> None:
        """Run in real-time mode using Polygon WebSocket."""
        try:
            from polytrader.data.polygon.event_subscriber import PolygonEventSubscriber
        except ImportError:
            print("\nERROR: web3 package not installed.")
            print("Install with: pip install web3>=7.0.0")
            return
        
        settings = get_settings()
        wss_url = self.wss_url or settings.polygon_wss_url
        
        if not wss_url:
            print("\nERROR: No WebSocket URL configured.")
            print("Either:")
            print("  1. Pass --wss-url argument")
            print("  2. Set POLYGON_WSS_URL environment variable")
            print("  3. Set polygon_wss_url in config")
            return
        
        print(f"\nConnecting to Polygon WebSocket...")
        
        # Create subscriber
        subscriber = PolygonEventSubscriber(wss_url=wss_url)
        
        # Trade counter for logging
        trade_count = [0]
        
        # Define trade handler
        async def on_trade(trade):
            trade_count[0] += 1
            
            # Get database session
            database = get_database()
            async with database.async_session() as session:
                self.detector.session = session
                
                result = await self.detector.process_realtime_trade(trade)
                
                if result:
                    print(f"\n[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                          f"NEW: {result.address[:10]}... ${float(trade.usd_value):,.0f}")
                
                # Periodically process profiling queue
                if trade_count[0] % 20 == 0:
                    profiles = await self.detector.process_profiling_queue()
                    if profiles > 0:
                        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                              f"Profiled {profiles} trader(s)")
        
        # Define error handler
        async def on_error(e):
            logger.error("websocket_error", error=str(e))
            print(f"\n[ERROR] WebSocket: {e}")
        
        # Background task for shutdown signal
        async def check_shutdown():
            await self._shutdown_event.wait()
            subscriber.stop()
        
        shutdown_task = asyncio.create_task(check_shutdown())
        
        try:
            # Run subscription (blocks until stopped)
            await subscriber.subscribe(on_trade=on_trade, on_error=on_error)
        finally:
            shutdown_task.cancel()
            try:
                await shutdown_task
            except asyncio.CancelledError:
                pass
    
    def shutdown(self) -> None:
        """Signal shutdown."""
        self._shutdown_event.set()


def setup_signal_handlers(runner: TraderDetectorRunner) -> None:
    """Setup signal handlers for graceful shutdown."""
    def signal_handler(signum, frame):
        print("\n\nShutdown requested...")
        runner.shutdown()
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


def main():
    parser = argparse.ArgumentParser(
        description="Run the New Trader Detection Service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument(
        "--mode",
        choices=["polling", "realtime"],
        default="polling",
        help="Detection mode: 'polling' (default) or 'realtime' (WebSocket)"
    )
    parser.add_argument(
        "--poll-interval",
        type=int,
        default=60,
        help="Seconds between polls in polling mode (default: 60)"
    )
    parser.add_argument(
        "--min-trade-size",
        type=float,
        default=1000,
        help="Minimum trade size in USD to consider (default: 1000)"
    )
    parser.add_argument(
        "--high-value",
        type=float,
        default=10000,
        help="Threshold for immediate profiling in USD (default: 10000)"
    )
    parser.add_argument(
        "--lookback",
        type=int,
        default=5,
        help="Minutes to look back on each poll (default: 5)"
    )
    parser.add_argument(
        "--wss-url",
        type=str,
        default=None,
        help="Polygon WebSocket URL for realtime mode (or set POLYGON_WSS_URL env)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't save to database, just log discoveries"
    )
    
    args = parser.parse_args()
    
    # Validate realtime mode requirements
    if args.mode == "realtime" and not args.wss_url:
        import os
        if not os.environ.get("POLYGON_WSS_URL"):
            print("\nNote: Running in realtime mode requires a Polygon WebSocket URL.")
            print("Either pass --wss-url or set POLYGON_WSS_URL environment variable.")
            print("Get a free WebSocket endpoint from:")
            print("  - Alchemy: https://www.alchemy.com/")
            print("  - QuickNode: https://www.quicknode.com/")
            print("  - Infura: https://www.infura.io/")
            print()
    
    # Create runner
    runner = TraderDetectorRunner(
        mode=args.mode,
        poll_interval=args.poll_interval,
        min_trade_size=args.min_trade_size,
        high_value_threshold=args.high_value,
        lookback_minutes=args.lookback,
        wss_url=args.wss_url,
        dry_run=args.dry_run,
    )
    
    # Setup signal handlers
    setup_signal_handlers(runner)
    
    # Run
    asyncio.run(runner.run())


if __name__ == "__main__":
    main()
