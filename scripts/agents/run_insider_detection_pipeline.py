#!/usr/bin/env python3
# FIRST LINE: Absolute earliest possible output
print(">>>INSIDER SCRIPT LOADED<<<", flush=True)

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

# Early diagnostics - before any imports
import sys
print("=" * 60, flush=True)
print("INSIDER DETECTION - SCRIPT STARTING", flush=True)
print(f"Python: {sys.version}", flush=True)
print("=" * 60, flush=True)

import argparse
import asyncio
import os
import signal
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parents[2]))

print("[STARTUP] Importing polytrader modules...", flush=True)
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
print("[STARTUP] Imports complete", flush=True)

print("[STARTUP] Setting up logging...", flush=True)
setup_logging()
logger = get_logger(__name__)
print("[STARTUP] Logging ready", flush=True)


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
            # Pass database for session-per-operation writes (prevents concurrency issues)
            detector = NewTraderDetector(session, database=self.database)
            await detector.initialize()  # Load known addresses from DB

            if self.mode == "realtime" and self.wss_url:
                logger.info(
                    "starting_realtime_detector",
                    wss_url=self.wss_url[:50] + "..." if len(self.wss_url) > 50 else self.wss_url,
                    expected_latency="<500ms"
                )
                await detector.run_realtime(wss_url=self.wss_url)
            else:
                logger.info(
                    "starting_polling_detector",
                    mode="polling",
                    note="5+ minute latency due to subgraph indexing delay"
                )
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

        refresh_interval = 30  # seconds - match cache TTL for minimal signal latency
        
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
    print("=" * 60, flush=True)
    print("INSIDER DETECTION PIPELINE - STARTING", flush=True)
    print("=" * 60, flush=True)

    # Import settings to get defaults
    from polytrader.core.config import get_settings
    settings = get_settings()

    # Determine default mode from config
    default_mode = settings.trader_detection_mode

    # Determine WebSocket URL - priority:
    # 1. Explicit POLYGON_WSS_URL env var
    # 2. Alchemy-constructed URL from ALCHEMY_API_KEY
    # 3. Config settings
    default_wss = os.environ.get("POLYGON_WSS_URL")
    if not default_wss:
        # Try to construct from Alchemy API key
        alchemy_key = settings.alchemy_api_key.get_secret_value() if settings.alchemy_api_key else ""
        if alchemy_key:
            default_wss = f"wss://polygon-mainnet.g.alchemy.com/v2/{alchemy_key}"
        elif settings.alchemy_polygon_wss_url:
            default_wss = settings.alchemy_polygon_wss_url
        elif settings.polygon_wss_url:
            default_wss = settings.polygon_wss_url

    parser = argparse.ArgumentParser(description="Insider Detection Pipeline")
    parser.add_argument("--mode", choices=["polling", "realtime", "websocket"], default=default_mode,
                        help=f"Detection mode (default: {default_mode} from config)")
    parser.add_argument("--wss-url", type=str, default=default_wss,
                        help="Polygon WebSocket URL for realtime mode")
    parser.add_argument("--no-conversion", action="store_true",
                        help="Disable signal conversion")
    parser.add_argument("--no-cache", action="store_true",
                        help="Disable cache refresh")
    args = parser.parse_args()
    
    # Normalize mode name (websocket == realtime)
    effective_mode = "realtime" if args.mode == "websocket" else args.mode

    # Validate realtime mode requires WSS URL
    if effective_mode == "realtime" and not args.wss_url:
        print("ERROR: WebSocket/realtime mode requires:", flush=True)
        print("  - ALCHEMY_API_KEY environment variable, or", flush=True)
        print("  - POLYGON_WSS_URL environment variable, or", flush=True)
        print("  - --wss-url command line argument", flush=True)
        print("", flush=True)
        print("Get a free Alchemy API key at: https://alchemy.com", flush=True)
        print("", flush=True)
        print("Falling back to POLLING mode (slower, ~5min latency)", flush=True)
        effective_mode = "polling"  # Graceful fallback instead of crash

    # Create pipeline
    pipeline = InsiderDetectionPipeline(
        mode=effective_mode,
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
