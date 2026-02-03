#!/usr/bin/env python3
"""
Unified Data Collection Service

Manages all data collection services with health checks and auto-restart:
- Real-time OHLCV collection via WebSocket
- Orderbook snapshot collection
- Market discovery refresh

Features:
- Automatic restart of failed collectors
- Health monitoring and logging
- Graceful shutdown handling
- Configurable collection parameters

Usage:
    # Start all collectors
    python scripts/core/start/start_unified_collection.py

    # Start specific collectors
    python scripts/core/start/start_unified_collection.py --collectors ohlcv,orderbook

    # Dry run (show what would be started)
    python scripts/core/start/start_unified_collection.py --dry-run
"""

# Early debug output before any imports that might fail
import sys
print("[COLLECTION] Script starting...", flush=True)
print(f"[COLLECTION] Python: {sys.version}", flush=True)
print(f"[COLLECTION] sys.path: {sys.path[:3]}...", flush=True)

import argparse
import asyncio
import signal
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

print("[COLLECTION] Standard imports OK", flush=True)

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "src"))
print(f"[COLLECTION] Added to path: {Path(__file__).parent.parent.parent.parent / 'src'}", flush=True)

try:
    from polytrader.core.config import get_settings
    print("[COLLECTION] Imported config", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing config: {e}", flush=True)
    raise

try:
    from polytrader.core.logging import get_logger, setup_logging
    print("[COLLECTION] Imported logging", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing logging: {e}", flush=True)
    raise

try:
    from polytrader.data.storage import get_database
    print("[COLLECTION] Imported storage", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing storage: {e}", flush=True)
    raise

print("[COLLECTION] All imports successful", flush=True)

logger = get_logger(__name__)


class CollectorStatus(Enum):
    """Status of a collector."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    FAILED = "failed"
    RESTARTING = "restarting"


@dataclass
class CollectorStats:
    """Statistics for a collector."""
    start_count: int = 0
    restart_count: int = 0
    last_start: Optional[datetime] = None
    last_error: Optional[str] = None
    last_error_time: Optional[datetime] = None
    data_points_collected: int = 0


@dataclass
class CollectorConfig:
    """Configuration for a collector."""
    name: str
    enabled: bool = True
    start_func: Optional[Callable] = None
    restart_delay_seconds: int = 30
    max_restarts_per_hour: int = 5
    health_check_interval_seconds: int = 60


class UnifiedCollectionService:
    """Manages multiple data collection services."""

    def __init__(
        self,
        ohlcv_enabled: bool = True,
        orderbook_enabled: bool = True,
        market_discovery_enabled: bool = True,
        ohlcv_limit: int = 200,
        ohlcv_interval_minutes: int = 5,
        orderbook_limit: int = 100,
        orderbook_interval_seconds: int = 300,
        market_discovery_interval_minutes: int = 15,
    ):
        """Initialize unified collection service.

        Args:
            ohlcv_enabled: Enable OHLCV collection.
            orderbook_enabled: Enable orderbook collection.
            market_discovery_enabled: Enable periodic market discovery.
            ohlcv_limit: Max markets for OHLCV collection.
            ohlcv_interval_minutes: OHLCV bar interval.
            orderbook_limit: Max markets for orderbook collection.
            orderbook_interval_seconds: Orderbook snapshot interval.
            market_discovery_interval_minutes: Market discovery interval.
        """
        self.database = get_database()
        self.settings = get_settings()
        self.running = False

        # Collector configurations
        self.collectors = {
            "ohlcv": CollectorConfig(
                name="OHLCV Real-time",
                enabled=ohlcv_enabled,
                restart_delay_seconds=30,
                max_restarts_per_hour=5,
            ),
            "orderbook": CollectorConfig(
                name="Orderbook Snapshots",
                enabled=orderbook_enabled,
                restart_delay_seconds=30,
                max_restarts_per_hour=5,
            ),
            "market_discovery": CollectorConfig(
                name="Market Discovery",
                enabled=market_discovery_enabled,
                restart_delay_seconds=60,
                max_restarts_per_hour=3,
            ),
        }

        # Collector parameters
        self.ohlcv_limit = ohlcv_limit
        self.ohlcv_interval = ohlcv_interval_minutes
        self.orderbook_limit = orderbook_limit
        self.orderbook_interval = orderbook_interval_seconds
        self.market_discovery_interval = market_discovery_interval_minutes

        # Collector state
        self.collector_status: dict[str, CollectorStatus] = {}
        self.collector_stats: dict[str, CollectorStats] = {}
        self.collector_tasks: dict[str, Optional[asyncio.Task]] = {}

        # Initialize state
        for name in self.collectors:
            self.collector_status[name] = CollectorStatus.STOPPED
            self.collector_stats[name] = CollectorStats()
            self.collector_tasks[name] = None

        # Restart tracking (for rate limiting)
        self.restart_times: dict[str, list[datetime]] = {name: [] for name in self.collectors}

        logger.info(
            "unified_collection_initialized",
            ohlcv_enabled=ohlcv_enabled,
            orderbook_enabled=orderbook_enabled,
            market_discovery_enabled=market_discovery_enabled,
        )

    async def start(self) -> None:
        """Start all enabled collectors."""
        self.running = True

        print("=" * 80)
        print("UNIFIED DATA COLLECTION SERVICE")
        print("=" * 80)
        print()

        # Print enabled collectors
        for name, config in self.collectors.items():
            status = "ENABLED" if config.enabled else "DISABLED"
            print(f"  [{status}] {config.name}")
        print()
        print("=" * 80)
        print()

        # Start collectors
        tasks = []
        for name, config in self.collectors.items():
            if config.enabled:
                task = asyncio.create_task(self._run_collector(name))
                tasks.append(task)

        # Start health monitor
        health_task = asyncio.create_task(self._health_monitor())
        tasks.append(health_task)

        # Wait for all tasks
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            logger.info("unified_collection_cancelled")

    async def stop(self) -> None:
        """Stop all collectors gracefully."""
        self.running = False

        # Cancel all tasks
        for name, task in self.collector_tasks.items():
            if task and not task.done():
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass

        logger.info("unified_collection_stopped")
        self._print_final_stats()

    async def _run_collector(self, name: str) -> None:
        """Run a collector with auto-restart on failure."""
        config = self.collectors[name]

        while self.running:
            try:
                self.collector_status[name] = CollectorStatus.STARTING
                self.collector_stats[name].start_count += 1
                self.collector_stats[name].last_start = datetime.utcnow()

                logger.info(f"collector_starting", collector=name)
                print(f"[{datetime.utcnow().strftime('%H:%M:%S')}] Starting {config.name}...")

                # Run the actual collector
                if name == "ohlcv":
                    await self._run_ohlcv_collector()
                elif name == "orderbook":
                    await self._run_orderbook_collector()
                elif name == "market_discovery":
                    await self._run_market_discovery()

            except asyncio.CancelledError:
                self.collector_status[name] = CollectorStatus.STOPPED
                break

            except Exception as e:
                self.collector_status[name] = CollectorStatus.FAILED
                self.collector_stats[name].last_error = str(e)
                self.collector_stats[name].last_error_time = datetime.utcnow()

                logger.error(
                    "collector_failed",
                    collector=name,
                    error=str(e),
                    exc_info=True,
                )

                print(f"[{datetime.utcnow().strftime('%H:%M:%S')}] ERROR: {config.name} failed: {e}")

                # Check restart rate limit
                if not self._can_restart(name):
                    print(f"[{datetime.utcnow().strftime('%H:%M:%S')}] {config.name}: Too many restarts, waiting...")
                    await asyncio.sleep(300)  # Wait 5 minutes before trying again
                    continue

                # Restart with delay
                self.collector_status[name] = CollectorStatus.RESTARTING
                self.collector_stats[name].restart_count += 1
                self.restart_times[name].append(datetime.utcnow())

                print(f"[{datetime.utcnow().strftime('%H:%M:%S')}] Restarting {config.name} in {config.restart_delay_seconds}s...")
                await asyncio.sleep(config.restart_delay_seconds)

        self.collector_status[name] = CollectorStatus.STOPPED

    def _can_restart(self, name: str) -> bool:
        """Check if collector can be restarted (rate limiting)."""
        config = self.collectors[name]
        cutoff = datetime.utcnow() - timedelta(hours=1)
        recent_restarts = [t for t in self.restart_times[name] if t > cutoff]
        self.restart_times[name] = recent_restarts  # Cleanup old entries
        return len(recent_restarts) < config.max_restarts_per_hour

    async def _run_ohlcv_collector(self) -> None:
        """Run OHLCV real-time collector."""
        from polytrader.data.ingestion import RealtimeIngestionService
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        self.collector_status["ohlcv"] = CollectorStatus.RUNNING

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Get markets to collect
            markets = market_repo.list_open(limit=self.ohlcv_limit)

            if not markets:
                logger.warning("ohlcv_no_markets")
                return

            # Get outcomes
            market_outcomes = []
            for market in markets:
                outcomes = outcome_repo.get_by_market(market.id)
                if outcomes and outcomes[0].clob_token_id:
                    market_outcomes.append((market.id, outcomes[0].id))

        if not market_outcomes:
            logger.warning("ohlcv_no_valid_outcomes")
            await asyncio.sleep(60)
            return

        logger.info(
            "ohlcv_collector_starting",
            markets=len(market_outcomes),
            interval_minutes=self.ohlcv_interval,
        )

        # Import and run the collector
        from collections import defaultdict
        from decimal import Decimal

        from polytrader.core.types import Timeframe
        from polytrader.data.storage import OHLCVBarRepository

        ingestion = RealtimeIngestionService(self.database)
        price_buffer: dict[str, list[tuple[datetime, Decimal]]] = defaultdict(list)
        last_save = datetime.utcnow()
        save_interval = timedelta(minutes=self.ohlcv_interval)

        async def handle_price(data: dict) -> None:
            """Handle price update."""
            try:
                outcome_id = data.get("asset") or data.get("asset_id") or data.get("outcome_id") or data.get("token_id")
                price = data.get("price")

                if price is None:
                    price_changes = data.get("price_changes", [])
                    if price_changes:
                        price_data = price_changes[0]
                        price = price_data.get("price")
                        if not outcome_id:
                            outcome_id = price_data.get("asset_id")

                if outcome_id and price is not None:
                    price_buffer[outcome_id].append((datetime.utcnow(), Decimal(str(price))))
                    self.collector_stats["ohlcv"].data_points_collected += 1

            except Exception as e:
                logger.debug("price_handler_error", error=str(e))

        async def save_bars() -> None:
            """Save OHLCV bars from buffer."""
            nonlocal last_save, price_buffer

            if not price_buffer:
                return

            bars_created = 0

            try:
                with self.database.session() as session:
                    bar_repo = OHLCVBarRepository(session)
                    outcome_repo = OutcomeRepository(session)

                    for outcome_id, ticks in list(price_buffer.items()):
                        if not ticks:
                            continue

                        outcome = outcome_repo.get(outcome_id)
                        if not outcome:
                            continue

                        prices = [p for _, p in ticks]
                        timestamps = [t for t, _ in ticks]

                        from polytrader.core.models_polymarket import OHLCVBar

                        bar = OHLCVBar(
                            market_id=outcome.market_id,
                            outcome_id=outcome_id,
                            timeframe=Timeframe.MINUTE_5,
                            timestamp=timestamps[0],
                            open=prices[0],
                            high=max(prices),
                            low=min(prices),
                            close=prices[-1],
                            volume=Decimal(len(ticks)),
                        )
                        bar_repo.create(bar)
                        bars_created += 1
                        price_buffer[outcome_id].clear()

                    session.commit()

                if bars_created > 0:
                    logger.info("ohlcv_bars_saved", count=bars_created)

            except Exception as e:
                logger.error("ohlcv_save_error", error=str(e))

        # Start ingestion
        await ingestion.start(
            market_outcomes=market_outcomes,
            on_price_update=handle_price,
        )

        # Run collection loop
        while self.running and self.collector_status["ohlcv"] == CollectorStatus.RUNNING:
            await asyncio.sleep(10)

            # Save bars periodically
            if datetime.utcnow() - last_save >= save_interval:
                await save_bars()
                last_save = datetime.utcnow()

    async def _run_orderbook_collector(self) -> None:
        """Run orderbook snapshot collector."""
        from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        self.collector_status["orderbook"] = CollectorStatus.RUNNING

        ingestion = OrderbookIngestionService(self.database)

        while self.running and self.collector_status["orderbook"] == CollectorStatus.RUNNING:
            try:
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    outcome_repo = OutcomeRepository(session)

                    markets = market_repo.list_open(limit=self.orderbook_limit)

                    for market in markets:
                        if not self.running:
                            break

                        outcomes = outcome_repo.get_by_market(market.id)
                        if not outcomes:
                            continue

                        for outcome in outcomes:
                            if not outcome.clob_token_id:
                                continue

                            try:
                                success = ingestion.ingest_snapshot(market.id, outcome.clob_token_id)
                                if success:
                                    self.collector_stats["orderbook"].data_points_collected += 1
                            except Exception as e:
                                logger.debug("orderbook_snapshot_error", error=str(e))

                logger.info(
                    "orderbook_cycle_complete",
                    snapshots=self.collector_stats["orderbook"].data_points_collected,
                )

            except Exception as e:
                logger.error("orderbook_cycle_error", error=str(e))

            # Wait for next cycle
            await asyncio.sleep(self.orderbook_interval)

    async def _run_market_discovery(self) -> None:
        """Run periodic market discovery."""
        from polytrader.data.ingestion import MarketDiscoveryService

        self.collector_status["market_discovery"] = CollectorStatus.RUNNING

        discovery = MarketDiscoveryService(database=self.database)

        while self.running and self.collector_status["market_discovery"] == CollectorStatus.RUNNING:
            try:
                logger.info("market_discovery_starting")
                await discovery.discover_markets()
                self.collector_stats["market_discovery"].data_points_collected += 1
                logger.info("market_discovery_complete")

            except Exception as e:
                logger.error("market_discovery_error", error=str(e))

            # Wait for next discovery
            await asyncio.sleep(self.market_discovery_interval * 60)

    async def _health_monitor(self) -> None:
        """Monitor health of all collectors."""
        while self.running:
            await asyncio.sleep(60)

            status_line = []
            for name, config in self.collectors.items():
                if not config.enabled:
                    continue

                status = self.collector_status[name]
                stats = self.collector_stats[name]
                emoji = {
                    CollectorStatus.RUNNING: "✓",
                    CollectorStatus.STOPPED: "○",
                    CollectorStatus.FAILED: "✗",
                    CollectorStatus.RESTARTING: "↻",
                    CollectorStatus.STARTING: "…",
                }[status]

                status_line.append(f"{emoji} {name}({stats.data_points_collected})")

            if status_line:
                print(f"[{datetime.utcnow().strftime('%H:%M:%S')}] Health: {' | '.join(status_line)}")

    def _print_final_stats(self) -> None:
        """Print final statistics."""
        print()
        print("=" * 80)
        print("COLLECTION SUMMARY")
        print("=" * 80)

        for name, config in self.collectors.items():
            if not config.enabled:
                continue

            stats = self.collector_stats[name]
            print(f"\n{config.name}:")
            print(f"  Start count: {stats.start_count}")
            print(f"  Restart count: {stats.restart_count}")
            print(f"  Data points: {stats.data_points_collected}")
            if stats.last_error:
                print(f"  Last error: {stats.last_error}")

        print()
        print("=" * 80)


async def main():
    """Main entry point."""
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Unified data collection service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Start all collectors
  python scripts/core/start/start_unified_collection.py

  # Start specific collectors
  python scripts/core/start/start_unified_collection.py --collectors ohlcv,orderbook

  # Custom limits
  python scripts/core/start/start_unified_collection.py --ohlcv-limit 100 --orderbook-limit 50

  # Dry run
  python scripts/core/start/start_unified_collection.py --dry-run
        """,
    )

    parser.add_argument(
        "--collectors",
        type=str,
        default="ohlcv,orderbook,market_discovery",
        help="Comma-separated list of collectors to run (default: all)",
    )
    parser.add_argument(
        "--ohlcv-limit",
        type=int,
        default=200,
        help="Max markets for OHLCV collection (default: 200)",
    )
    parser.add_argument(
        "--ohlcv-interval",
        type=int,
        default=5,
        help="OHLCV bar interval in minutes (default: 5)",
    )
    parser.add_argument(
        "--orderbook-limit",
        type=int,
        default=100,
        help="Max markets for orderbook collection (default: 100)",
    )
    parser.add_argument(
        "--orderbook-interval",
        type=int,
        default=300,
        help="Orderbook snapshot interval in seconds (default: 300)",
    )
    parser.add_argument(
        "--discovery-interval",
        type=int,
        default=15,
        help="Market discovery interval in minutes (default: 15)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be started without starting",
    )

    args = parser.parse_args()

    # Parse collectors
    enabled_collectors = [c.strip().lower() for c in args.collectors.split(",")]

    if args.dry_run:
        print("DRY RUN - Would start:")
        for c in enabled_collectors:
            print(f"  - {c}")
        return 0

    # Create service
    service = UnifiedCollectionService(
        ohlcv_enabled="ohlcv" in enabled_collectors,
        orderbook_enabled="orderbook" in enabled_collectors,
        market_discovery_enabled="market_discovery" in enabled_collectors,
        ohlcv_limit=args.ohlcv_limit,
        ohlcv_interval_minutes=args.ohlcv_interval,
        orderbook_limit=args.orderbook_limit,
        orderbook_interval_seconds=args.orderbook_interval,
        market_discovery_interval_minutes=args.discovery_interval,
    )

    # Handle shutdown signals
    loop = asyncio.get_event_loop()

    def shutdown_handler(sig):
        print(f"\nReceived {sig.name}, shutting down...")
        asyncio.create_task(service.stop())

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda s=sig: shutdown_handler(s))

    # Start service
    try:
        await service.start()
    except KeyboardInterrupt:
        pass
    finally:
        await service.stop()

    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
