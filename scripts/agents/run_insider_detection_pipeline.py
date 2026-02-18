#!/usr/bin/env python3
"""
Run the complete Insider Detection Pipeline.

This script orchestrates all components of the insider detection system:
1. NewTraderDetector - Real-time trade detection (polling or WebSocket mode)
2. FreshWalletSignalConverter - Convert alerts to trading signals
3. Signal cache refresh - Keep InsiderSignalStrategy cache up to date

Usage:
    # Polling mode (MVP)
    python scripts/agents/run_insider_detection_pipeline.py
    
    # Real-time WebSocket mode
    python scripts/agents/run_insider_detection_pipeline.py --mode realtime --wss-url wss://...
    
    # Paper trading mode (conservative sizing)
    PAPER_TRADING_MODE=true python scripts/agents/run_insider_detection_pipeline.py
    
Environment Variables:
    PAPER_TRADING_MODE: Set to "true" for conservative position sizing
    POLYGON_WSS_URL: WebSocket URL for real-time mode
    INSIDER_STRATEGY_ENABLED: Set to "true" to enable signal generation
"""

import argparse
import asyncio
import os
import signal
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parents[2]))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


class InsiderDetectionPipeline:
    """Orchestrates the full insider detection pipeline."""
    
    def __init__(
        self,
        mode: str = "polling",
        wss_url: str = None,
        enable_signal_conversion: bool = True,
        enable_cache_refresh: bool = True,
    ):
        """Initialize the pipeline.
        
        Args:
            mode: Detection mode ('polling' or 'realtime')
            wss_url: WebSocket URL for realtime mode
            enable_signal_conversion: Enable FreshWalletSignalConverter
            enable_cache_refresh: Enable InsiderSignalStrategy cache refresh
        """
        self.mode = mode
        self.wss_url = wss_url
        self.enable_signal_conversion = enable_signal_conversion
        self.enable_cache_refresh = enable_cache_refresh
        
        self._running = False
        self._shutdown_event = asyncio.Event()
        
        self.database = get_database()
    
    async def run(self):
        """Run the complete pipeline."""
        self._running = True
        # Check both PAPER_TRADING (standard) and PAPER_TRADING_MODE (legacy)
        paper_trading = (
            os.environ.get("PAPER_TRADING", "").lower() == "true"
            or os.environ.get("PAPER_TRADING_MODE", "").lower() == "true"
        )
        
        print("\n" + "=" * 60)
        print("INSIDER DETECTION PIPELINE")
        print("=" * 60)
        print(f"Mode:               {self.mode}")
        print(f"Paper Trading:      {paper_trading}")
        print(f"Signal Conversion:  {self.enable_signal_conversion}")
        print(f"Cache Refresh:      {self.enable_cache_refresh}")
        print(f"Started:            {datetime.utcnow().isoformat()}")
        print("=" * 60 + "\n")
        
        tasks = []
        
        # 1. Start trader detector
        detector_task = asyncio.create_task(
            self._run_detector(),
            name="trader_detector"
        )
        tasks.append(detector_task)
        
        # 2. Start signal converter
        if self.enable_signal_conversion:
            converter_task = asyncio.create_task(
                self._run_signal_converter(),
                name="signal_converter"
            )
            tasks.append(converter_task)
        
        # 3. Start cache refresher
        if self.enable_cache_refresh:
            cache_task = asyncio.create_task(
                self._run_cache_refresher(),
                name="cache_refresher"
            )
            tasks.append(cache_task)
        
        # Wait for shutdown
        try:
            await self._shutdown_event.wait()
        except asyncio.CancelledError:
            pass
        
        # Cancel all tasks
        for task in tasks:
            task.cancel()
        
        await asyncio.gather(*tasks, return_exceptions=True)
        
        print("\n" + "=" * 60)
        print("PIPELINE STOPPED")
        print("=" * 60 + "\n")
    
    async def _run_detector(self):
        """Run the NewTraderDetector."""
        from polytrader.analytics.new_trader_detector import NewTraderDetector

        async with self.database.async_session() as session:
            detector = NewTraderDetector(session)
            await detector.initialize()  # Load known addresses from DB

            if self.mode == "realtime" and self.wss_url:
                logger.info("starting_realtime_detector", wss_url=self.wss_url[:30] + "...")
                await detector.run_realtime(wss_url=self.wss_url)
            else:
                logger.info("starting_polling_detector")
                await detector.run()
    
    async def _run_signal_converter(self):
        """Run the FreshWalletSignalConverter."""
        from polytrader.analytics.fresh_wallet_signal_converter import FreshWalletSignalConverter
        
        async with self.database.async_session() as session:
            converter = FreshWalletSignalConverter(session)
            logger.info("starting_signal_converter")
            await converter.run()
    
    async def _run_cache_refresher(self):
        """Periodically refresh InsiderSignalStrategy cache."""
        from polytrader.signals.polymarket.strategies.insider_signal_strategy import InsiderSignalStrategy
        
        refresh_interval = 60  # seconds
        
        async with self.database.async_session() as session:
            strategy = InsiderSignalStrategy(session=session)
            logger.info("starting_cache_refresher", interval=refresh_interval)
            
            while self._running:
                try:
                    await strategy.refresh_signal_cache()
                except Exception as e:
                    logger.error("cache_refresh_failed", error=str(e))
                
                await asyncio.sleep(refresh_interval)
    
    def stop(self):
        """Signal the pipeline to stop."""
        self._running = False
        self._shutdown_event.set()


def main():
    parser = argparse.ArgumentParser(description="Insider Detection Pipeline")
    parser.add_argument("--mode", choices=["polling", "realtime"], default="polling",
                        help="Detection mode")
    parser.add_argument("--wss-url", type=str, default=os.environ.get("POLYGON_WSS_URL"),
                        help="Polygon WebSocket URL for realtime mode")
    parser.add_argument("--no-conversion", action="store_true",
                        help="Disable signal conversion")
    parser.add_argument("--no-cache", action="store_true",
                        help="Disable cache refresh")
    args = parser.parse_args()
    
    # Validate realtime mode requires WSS URL
    if args.mode == "realtime" and not args.wss_url:
        print("ERROR: Realtime mode requires --wss-url or POLYGON_WSS_URL env var")
        sys.exit(1)
    
    # Create pipeline
    pipeline = InsiderDetectionPipeline(
        mode=args.mode,
        wss_url=args.wss_url,
        enable_signal_conversion=not args.no_conversion,
        enable_cache_refresh=not args.no_cache,
    )
    
    # Handle shutdown signals
    def signal_handler(signum, frame):
        print("\nReceived shutdown signal...")
        pipeline.stop()
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Run
    asyncio.run(pipeline.run())


if __name__ == "__main__":
    main()
