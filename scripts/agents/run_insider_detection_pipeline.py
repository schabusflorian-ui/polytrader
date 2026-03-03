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
from datetime import datetime, timedelta, timezone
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
    """Orchestrates the full insider detection pipeline.

    Supports automatic fallback from WebSocket to polling mode when
    Alchemy rate limits are hit, with periodic retry of WebSocket mode.
    """

    # Cooldown before retrying WebSocket after fallback (30 minutes)
    WEBSOCKET_RETRY_COOLDOWN_MINUTES = 30

    def __init__(
        self,
        mode: str = "polling",
        wss_url: str = None,
        enable_signal_conversion: bool = True,
        enable_cache_refresh: bool = True,
        lookback_minutes: int = 30,
    ):
        """Initialize the pipeline.

        Args:
            mode: Detection mode ('polling' or 'realtime')
            wss_url: WebSocket URL for realtime mode
            enable_signal_conversion: Enable FreshWalletSignalConverter
            enable_cache_refresh: Enable InsiderSignalStrategy cache refresh
            lookback_minutes: How far back to look on each poll (must exceed subgraph delay)
        """
        self._initial_mode = mode  # What we want to run
        self._current_mode = mode  # What we're actually running
        self.wss_url = wss_url
        self.enable_signal_conversion = enable_signal_conversion
        self.enable_cache_refresh = enable_cache_refresh
        self.lookback_minutes = lookback_minutes

        self._running = False
        self._shutdown_event = asyncio.Event()
        self._mode_switch_event = asyncio.Event()  # Signal mode change
        self._fallback_count = 0  # Track how many times we've fallen back
        self._last_fallback_time = None  # When we last fell back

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
        print(f"Mode:               {self._current_mode}")
        print(f"Initial Mode:       {self._initial_mode}")
        print(f"Fallback Enabled:   {self._initial_mode == 'realtime' and self.wss_url}")
        print(f"Paper Trading:      {paper_trading}")
        print(f"Signal Conversion:  {self.enable_signal_conversion}")
        print(f"Cache Refresh:      {self.enable_cache_refresh}")
        print(f"Started:            {datetime.now(timezone.utc).isoformat()}")
        print("=" * 60 + "\n")
        
        tasks = []

        # 1. Start trader detector
        print("[PIPELINE] Starting trader detector...", flush=True)
        detector_task = asyncio.create_task(
            self._run_detector(),
            name="trader_detector"
        )
        tasks.append(detector_task)

        # Stagger startup to avoid database connection pool exhaustion
        await asyncio.sleep(2)

        # 2. Start signal converter
        if self.enable_signal_conversion:
            print("[PIPELINE] Starting signal converter...", flush=True)
            converter_task = asyncio.create_task(
                self._run_signal_converter(),
                name="signal_converter"
            )
            tasks.append(converter_task)
            await asyncio.sleep(2)

        # 3. Start cache refresher
        if self.enable_cache_refresh:
            print("[PIPELINE] Starting cache refresher...", flush=True)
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
    
    def _trigger_fallback(self):
        """Callback triggered when WebSocket fails after max retries.

        Switches to polling mode and schedules a retry of WebSocket mode.
        """
        self._fallback_count += 1
        self._last_fallback_time = datetime.now(timezone.utc)
        self._current_mode = "polling"

        logger.warning(
            "websocket_fallback_triggered",
            fallback_count=self._fallback_count,
            retry_in_minutes=self.WEBSOCKET_RETRY_COOLDOWN_MINUTES,
            message="Switching to polling mode due to Alchemy rate limits",
        )
        print(f"\n{'='*60}", flush=True)
        print("FALLBACK: WebSocket -> Polling Mode", flush=True)
        print(f"Reason: Alchemy rate limit (HTTP 429)", flush=True)
        print(f"Retry WebSocket in: {self.WEBSOCKET_RETRY_COOLDOWN_MINUTES} minutes", flush=True)
        print(f"{'='*60}\n", flush=True)

        # Signal the detector loop to switch modes
        self._mode_switch_event.set()

    async def _run_detector(self):
        """Run the NewTraderDetector with automatic fallback support.

        If WebSocket mode fails, automatically falls back to polling mode
        and periodically retries WebSocket.
        """
        print("[DETECTOR] Starting detector initialization...", flush=True)
        from polytrader.analytics.new_trader_detector import NewTraderDetector

        print("[DETECTOR] Acquiring database session...", flush=True)
        async with self.database.async_session() as session:
            print("[DETECTOR] Database session acquired", flush=True)
            # Pass database for session-per-operation writes (prevents concurrency issues)
            detector = NewTraderDetector(
                session,
                database=self.database,
                lookback_minutes=self.lookback_minutes,
            )

            # Initialize with timeout to prevent indefinite hang on slow DB queries
            try:
                await asyncio.wait_for(detector.initialize(), timeout=30.0)
                logger.info(
                    "detector_initialized_successfully",
                    known_addresses_count=len(detector.known_addresses)
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "detector_initialization_timeout",
                    timeout_seconds=30,
                    message="Database queries timed out - starting with empty known_addresses set. "
                            "Addresses will be learned dynamically as trades are processed."
                )
                # Continue without pre-loaded addresses - they'll be learned at runtime

            while self._running:
                # Clear mode switch event at start of each iteration
                self._mode_switch_event.clear()

                if self._current_mode == "realtime" and self.wss_url:
                    logger.info(
                        "starting_realtime_detector",
                        wss_url=self.wss_url[:50] + "..." if len(self.wss_url) > 50 else self.wss_url,
                        expected_latency="<500ms",
                        fallback_count=self._fallback_count,
                    )
                    # Run realtime with fallback callback
                    await detector.run_realtime(
                        wss_url=self.wss_url,
                        on_fallback=self._trigger_fallback,
                    )
                    # If we get here, either shutdown or fallback was triggered
                    if not self._running:
                        break
                    # Wait a moment before checking mode again
                    await asyncio.sleep(1)

                else:
                    # Polling mode
                    logger.info(
                        "starting_polling_detector",
                        mode="polling",
                        note="~25 minute latency due to Goldsky subgraph indexing delay (~23 min)",
                        is_fallback=self._fallback_count > 0,
                    )

                    # If this is a fallback, schedule WebSocket retry
                    if self._initial_mode == "realtime" and self.wss_url:
                        retry_task = asyncio.create_task(
                            self._schedule_websocket_retry(),
                            name="websocket_retry"
                        )
                    else:
                        retry_task = None

                    try:
                        # Run polling mode
                        # Create a task so we can cancel it on mode switch
                        polling_task = asyncio.create_task(detector.run())

                        # Wait for either polling to complete or mode switch signal
                        done, pending = await asyncio.wait(
                            [polling_task, asyncio.create_task(self._mode_switch_event.wait())],
                            return_when=asyncio.FIRST_COMPLETED,
                        )

                        # Cancel any pending tasks
                        for task in pending:
                            task.cancel()
                            try:
                                await task
                            except asyncio.CancelledError:
                                pass

                    finally:
                        if retry_task:
                            retry_task.cancel()
                            try:
                                await retry_task
                            except asyncio.CancelledError:
                                pass

                    if not self._running:
                        break

    async def _schedule_websocket_retry(self):
        """Wait for cooldown period, then try switching back to WebSocket mode."""
        cooldown_seconds = self.WEBSOCKET_RETRY_COOLDOWN_MINUTES * 60

        logger.info(
            "websocket_retry_scheduled",
            retry_in_seconds=cooldown_seconds,
            retry_at=(datetime.now(timezone.utc) + timedelta(seconds=cooldown_seconds)).isoformat(),
        )

        await asyncio.sleep(cooldown_seconds)

        if self._running and self._initial_mode == "realtime":
            logger.info(
                "websocket_retry_attempting",
                fallback_count=self._fallback_count,
            )
            print(f"\n{'='*60}", flush=True)
            print("RETRY: Attempting WebSocket mode again...", flush=True)
            print(f"{'='*60}\n", flush=True)

            self._current_mode = "realtime"
            self._mode_switch_event.set()
    
    async def _run_signal_converter(self):
        """Run the FreshWalletSignalConverter."""
        print("[CONVERTER] Starting signal converter...", flush=True)
        from polytrader.analytics.fresh_wallet_signal_converter import FreshWalletSignalConverter

        print("[CONVERTER] Acquiring database session...", flush=True)
        async with self.database.async_session() as session:
            print("[CONVERTER] Database session acquired", flush=True)
            converter = FreshWalletSignalConverter(session)
            logger.info("starting_signal_converter")
            await converter.run()
    
    async def _run_cache_refresher(self):
        """Periodically refresh InsiderSignalStrategy cache."""
        print("[CACHE] Starting cache refresher...", flush=True)
        from polytrader.signals.polymarket.strategies.insider_signal_strategy import InsiderSignalStrategy

        refresh_interval = 30  # seconds - match cache TTL for minimal signal latency

        print("[CACHE] Acquiring database session...", flush=True)
        async with self.database.async_session() as session:
            print("[CACHE] Database session acquired", flush=True)
            strategy = InsiderSignalStrategy(session=session)
            logger.info("starting_cache_refresher", interval=refresh_interval)
            
            while self._running:
                try:
                    await strategy.refresh_signal_cache()
                except Exception as e:
                    # Rollback to clear aborted transaction state
                    try:
                        await session.rollback()
                    except Exception:
                        pass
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
        lookback_minutes=settings.trader_detection_lookback_minutes,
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
