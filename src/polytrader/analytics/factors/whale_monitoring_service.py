"""
Whale Monitoring Service - Standalone Async Service for Whale Data Processing

This service handles all whale monitoring tasks independently from the trading loop:
- Tier 1 (HOT):      Every 2 min  - active whales or open positions
- Tier 2 (WARM):     Every 5 min  - active in last 7 days
- Tier 3 (COLD):     Every 15 min - all other curated whales
- Trade derivation:  Every 5 min  - derive trades from snapshots
- Tier demotion:     Every 15 min - demote inactive whales
- Snapshot collect:  Every 15 min - collect position snapshots
- Leaderboard:       Every 6 hours - discover new whales
- Lifecycle check:   Daily        - validate/remove whales
- Profile updates:   Daily        - update trader profiles

Architecture: Independent microservice that can scale separately from trading loop.
The trading loop only consumes whale data from the database.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text

from polytrader.core.logging import get_logger, sampled_warning
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class WhaleMonitoringService:
    """
    Standalone async service for whale monitoring and data processing.

    This service extracts whale monitoring from the trading loop to:
    - Reduce scheduler contention in trading loop
    - Separate data collection from trading decisions
    - Allow independent scaling and deployment
    """

    # Default intervals (can be overridden via constructor)
    DEFAULT_TIER1_INTERVAL = 2  # minutes
    DEFAULT_TIER2_INTERVAL = 5  # minutes
    DEFAULT_TIER3_INTERVAL = 15  # minutes
    DEFAULT_ALERT_THRESHOLD = 10000  # USD

    def __init__(
        self,
        database: Optional[Database] = None,
        tier1_interval_minutes: int = DEFAULT_TIER1_INTERVAL,
        tier2_interval_minutes: int = DEFAULT_TIER2_INTERVAL,
        tier3_interval_minutes: int = DEFAULT_TIER3_INTERVAL,
        alert_threshold_usd: float = DEFAULT_ALERT_THRESHOLD,
    ):
        """Initialize whale monitoring service.

        Args:
            database: Database instance (uses global if None)
            tier1_interval_minutes: Interval for HOT whales (default: 2 min)
            tier2_interval_minutes: Interval for WARM whales (default: 5 min)
            tier3_interval_minutes: Interval for COLD whales (default: 15 min)
            alert_threshold_usd: Minimum position change for alerts (default: $10K)
        """
        self.database = database or get_database()
        # Align with FactorCalculationService / TaskScheduler: grace for event-loop jitter,
        # coalesce missed runs, single instance per job (avoids "Run time of job was missed" noise).
        self.scheduler = AsyncIOScheduler(
            job_defaults={
                "misfire_grace_time": 60,
                "coalesce": True,
                "max_instances": 1,
            }
        )

        self.tier1_interval = tier1_interval_minutes
        self.tier2_interval = tier2_interval_minutes
        self.tier3_interval = tier3_interval_minutes
        self.alert_threshold = Decimal(str(alert_threshold_usd))

        self._whale_activity_tracker = None
        self._shutdown_event = asyncio.Event()
        self._tma_write_lock = asyncio.Lock()  # Serializes trader_market_activity writes
        self.is_running = False

        # Stats tracking
        self._stats = {
            "tier1_runs": 0,
            "tier2_runs": 0,
            "tier3_runs": 0,
            "derivation_runs": 0,
            "snapshot_runs": 0,
            "lifecycle_runs": 0,
            "errors": 0,
            "started_at": None,
        }

        logger.info(
            "whale_monitoring_service_initialized",
            tier1_interval=tier1_interval_minutes,
            tier2_interval=tier2_interval_minutes,
            tier3_interval=tier3_interval_minutes,
            alert_threshold_usd=alert_threshold_usd,
        )

    async def start(self):
        """Start the whale monitoring service with scheduled jobs."""
        if self.is_running:
            logger.warning("whale_monitoring_service_already_running")
            return

        self._stats["started_at"] = datetime.now(timezone.utc)

        # Initialize whale activity tracker
        await self._initialize_tracker()

        # Tier 1: Hot whales (high-frequency, 2 min)
        self.scheduler.add_job(
            self._monitor_tier1_hot,
            "interval",
            minutes=self.tier1_interval,
            id="whale_tier1_hot",
            replace_existing=True,
            next_run_time=datetime.now(),  # Run immediately on start
        )

        # Tier 2: Warm whales (5 min)
        self.scheduler.add_job(
            self._monitor_tier2_warm,
            "interval",
            minutes=self.tier2_interval,
            id="whale_tier2_warm",
            replace_existing=True,
        )

        # Tier 3: Cold whales (15 min)
        self.scheduler.add_job(
            self._monitor_tier3_cold,
            "interval",
            minutes=self.tier3_interval,
            id="whale_tier3_cold",
            replace_existing=True,
        )

        # Trade derivation (every 5 min)
        self.scheduler.add_job(
            self._derive_whale_trades,
            "interval",
            minutes=5,
            id="whale_trade_derivation",
            replace_existing=True,
        )

        # Tier demotion check (every 15 min)
        self.scheduler.add_job(
            self._check_tier_demotions,
            "interval",
            minutes=15,
            id="whale_tier_demotion",
            replace_existing=True,
        )

        # Snapshot collection (every 15 min)
        self.scheduler.add_job(
            self._collect_whale_snapshots,
            "interval",
            minutes=15,
            id="whale_snapshot_collection",
            replace_existing=True,
        )

        # Leaderboard discovery (every 6 hours)
        self.scheduler.add_job(
            self._discover_from_leaderboard,
            "interval",
            hours=6,
            id="whale_leaderboard_discovery",
            replace_existing=True,
        )

        # Lifecycle check (daily at 00:00 UTC)
        self.scheduler.add_job(
            self._run_lifecycle_check,
            "cron",
            hour=0,
            minute=0,
            id="whale_lifecycle_check",
            replace_existing=True,
        )

        # Trader profile updates (daily at 01:00 UTC)
        self.scheduler.add_job(
            self._update_trader_profiles,
            "cron",
            hour=1,
            minute=0,
            id="whale_profile_updates",
            replace_existing=True,
        )

        # Whale profile sync from derived trades (daily at 01:30 UTC)
        # Runs after _update_trader_profiles (01:00) and before performance
        # history (02:00) to ensure whale win_rates are fresh for ranking.
        self.scheduler.add_job(
            self._sync_whale_profiles,
            "cron",
            hour=1,
            minute=30,
            id="whale_profile_sync",
            replace_existing=True,
        )

        # Performance history (daily at 02:00 UTC)
        self.scheduler.add_job(
            self._save_trader_performance_history,
            "cron",
            hour=2,
            minute=0,
            id="whale_performance_history",
            replace_existing=True,
        )

        # Run API profile sync once at startup (5-minute delay) so deploys
        # pick up win_rate fixes immediately instead of waiting for 01:30 UTC.
        self.scheduler.add_job(
            self._sync_whale_profiles,
            "date",
            run_date=datetime.now(timezone.utc) + timedelta(minutes=5),
            id="whale_profile_sync_startup",
            replace_existing=True,
        )

        self.scheduler.start()
        self.is_running = True

        logger.info(
            "whale_monitoring_service_started",
            jobs_scheduled=len(self.scheduler.get_jobs()),
            tier1_interval_min=self.tier1_interval,
            tier2_interval_min=self.tier2_interval,
            tier3_interval_min=self.tier3_interval,
        )

    async def stop(self):
        """Stop the whale monitoring service gracefully."""
        if not self.is_running:
            return

        self._shutdown_event.set()
        self.scheduler.shutdown(wait=True)
        self.is_running = False

        logger.info(
            "whale_monitoring_service_stopped",
            stats=self._stats,
        )

    async def _initialize_tracker(self):
        """Initialize whale activity tracker on startup."""
        try:
            from polytrader.analytics.factors.whale_activity_tracker import (
                WhaleActivityTracker,
            )

            async with self.database.async_session() as session:
                self._whale_activity_tracker = WhaleActivityTracker(session)
                await self._whale_activity_tracker.initialize_from_database()
                await self._whale_activity_tracker.initialize_curated_whales()

            logger.info(
                "whale_activity_tracker_initialized",
                tier_stats=self._whale_activity_tracker.get_tier_stats(),
            )

        except Exception as e:
            logger.error(
                "whale_activity_tracker_init_failed",
                error=str(e),
                exc_info=True,
            )
            self._stats["errors"] += 1

    async def _get_whale_activity_tracker(self):
        """Get or recreate whale activity tracker."""
        if self._whale_activity_tracker is None:
            await self._initialize_tracker()
        return self._whale_activity_tracker

    # -------------------------------------------------------------------------
    # Tier Monitoring Methods
    # -------------------------------------------------------------------------

    async def _monitor_tier1_hot(self):
        """Monitor Tier 1 (HOT) whale positions - high-frequency monitoring."""
        try:
            from polytrader.analytics.factors.whale_activity_tracker import WhaleTier

            tracker = await self._get_whale_activity_tracker()
            hot_whales = await tracker.get_whales_by_tier(WhaleTier.HOT)

            logger.info(
                "whale_tier1_monitoring",
                whale_count=len(hot_whales) if hot_whales else 0,
                tier="hot",
            )

            if not hot_whales:
                return

            await self._monitor_whale_batch(
                whale_addresses=hot_whales,
                tier="hot",
            )

            self._stats["tier1_runs"] += 1

        except Exception as e:
            logger.error("whale_tier1_monitoring_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    async def _monitor_tier2_warm(self):
        """Monitor Tier 2 (WARM) whale positions."""
        try:
            from polytrader.analytics.factors.whale_activity_tracker import WhaleTier

            tracker = await self._get_whale_activity_tracker()
            warm_whales = await tracker.get_whales_by_tier(WhaleTier.WARM)

            logger.info(
                "whale_tier2_monitoring",
                whale_count=len(warm_whales) if warm_whales else 0,
                tier="warm",
            )

            if not warm_whales:
                return

            await self._monitor_whale_batch(
                whale_addresses=warm_whales,
                tier="warm",
            )

            self._stats["tier2_runs"] += 1

        except Exception as e:
            logger.error("whale_tier2_monitoring_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    async def _monitor_tier3_cold(self):
        """Monitor Tier 3 (COLD) whale positions."""
        try:
            from polytrader.analytics.factors.whale_activity_tracker import WhaleTier

            tracker = await self._get_whale_activity_tracker()
            cold_whales = await tracker.get_whales_by_tier(WhaleTier.COLD)

            logger.info(
                "whale_tier3_monitoring",
                whale_count=len(cold_whales) if cold_whales else 0,
                tier="cold",
            )

            if not cold_whales:
                return

            await self._monitor_whale_batch(
                whale_addresses=cold_whales,
                tier="cold",
            )

            self._stats["tier3_runs"] += 1

        except Exception as e:
            logger.error("whale_tier3_monitoring_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    async def _monitor_whale_batch(
        self,
        whale_addresses: List[str],
        tier: str,
    ):
        """Monitor a batch of whales with activity tracking.

        Args:
            whale_addresses: List of whale addresses to monitor.
            tier: Tier name for logging (hot/warm/cold).
        """
        from polytrader.analytics.factors.whale_position_monitor import (
            WhalePositionMonitor,
        )

        logger.info(
            "whale_monitoring_batch_starting",
            tier=tier,
            whale_count=len(whale_addresses),
        )

        changes_detected = 0
        tracker = await self._get_whale_activity_tracker()

        async with self.database.async_session() as session:
            monitor = WhalePositionMonitor(session, tma_lock=self._tma_write_lock)

            for address in whale_addresses:
                try:
                    changes = await monitor.monitor_whale(
                        whale_address=address,
                        alert_threshold=self.alert_threshold,
                    )

                    if changes:
                        changes_detected += len(changes)

                        # Record activity for tier promotion
                        for change in changes:
                            await tracker.record_activity(
                                address=address,
                                activity_type="position_change",
                            )

                except Exception as whale_err:
                    sampled_warning(
                        logger,
                        "whale_monitoring_individual_failed",
                        tier=tier,
                        address=address[:10],
                        error=str(whale_err)[:100],
                    )

                # Brief pause between whales to respect rate limits
                await asyncio.sleep(0.1)

        logger.info(
            "whale_monitoring_batch_completed",
            tier=tier,
            whale_count=len(whale_addresses),
            changes_detected=changes_detected,
        )

    # -------------------------------------------------------------------------
    # Trade Derivation
    # -------------------------------------------------------------------------

    async def _derive_whale_trades(self):
        """Derive trades from whale position snapshots."""
        try:
            from polytrader.analytics.factors.whale_trade_deriver import (
                WhaleTradeDeriver,
            )

            logger.info("whale_trade_derivation_starting")

            async with self.database.async_session() as session:
                deriver = WhaleTradeDeriver(session, tma_lock=self._tma_write_lock)

                # Process snapshots from the last 2 hours (with overlap for safety)
                # Snapshots are bucketed at 15-minute intervals, so 2h gives ~8 timestamps
                since = datetime.now(timezone.utc) - timedelta(hours=2)
                stats = await deriver.derive_all_trades(since_timestamp=since)

                if stats["events_detected"] > 0:
                    # Sync to downstream tables
                    await deriver.sync_all_downstream()

                    logger.info(
                        "whale_trade_derivation_completed",
                        whales_processed=stats["whales_processed"],
                        events_detected=stats["events_detected"],
                        trades_opened=stats["trades_opened"],
                        trades_closed=stats["trades_closed"],
                    )
                else:
                    logger.info("whale_trade_derivation_no_events")

            self._stats["derivation_runs"] += 1

        except Exception as e:
            logger.error("whale_trade_derivation_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Tier Management
    # -------------------------------------------------------------------------

    async def _check_tier_demotions(self):
        """Check and process whale tier demotions."""
        try:
            logger.info("whale_tier_demotion_check_starting")
            tracker = await self._get_whale_activity_tracker()
            demotions = await tracker.check_demotions()

            logger.info(
                "whale_tier_demotion_check_completed",
                demotion_count=len(demotions) if demotions else 0,
            )

        except Exception as e:
            logger.error("whale_demotion_check_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Snapshot Collection
    # -------------------------------------------------------------------------

    async def _collect_whale_snapshots(self):
        """Collect whale position snapshots for real-time tracking."""
        try:
            from polytrader.analytics.factors.whale_position_monitor import (
                WhalePositionMonitor,
            )
            from polytrader.data.polymarket.data_client import DataClient

            logger.info("whale_snapshot_collection_starting")

            async with self.database.async_session() as session:
                data_client = DataClient()
                monitor = WhalePositionMonitor(session, data_client, tma_lock=self._tma_write_lock)

                # Collect snapshots for all tracked whales
                stats = await monitor.save_historical_snapshots(
                    whale_addresses=None,  # Uses all discovered whales
                    limit_per_whale=100,
                )

                logger.info(
                    "whale_snapshot_collection_completed",
                    whales_processed=stats.get("whales_processed", 0),
                    positions_saved=stats.get("total_positions_saved", 0),
                    errors=stats.get("errors", 0),
                )

            self._stats["snapshot_runs"] += 1

        except Exception as e:
            logger.error("whale_snapshot_collection_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Whale Discovery
    # -------------------------------------------------------------------------

    async def _discover_from_leaderboard(self):
        """Proactively discover new whales from Polymarket leaderboard."""
        try:
            from polytrader.analytics.factors.whale_discovery import WhaleDiscovery
            from polytrader.data.polymarket.data_client import DataClient

            logger.info("whale_leaderboard_discovery_starting")

            async with self.database.async_session() as session:
                data_client = DataClient()
                discovery = WhaleDiscovery(session, data_client=data_client)

                # Run full scheduled discovery cycle
                stats = await discovery.run_scheduled_discovery()

                logger.info(
                    "whale_leaderboard_discovery_completed",
                    discovered_7d=stats.get("7d_discovered", 0),
                    discovered_30d=stats.get("30d_discovered", 0),
                    discovered_all_time=stats.get("all_time_discovered", 0),
                    profiles_updated=stats.get("profiles_updated", 0),
                    errors=len(stats.get("errors", [])),
                )

        except Exception as e:
            logger.error(
                "whale_leaderboard_discovery_failed", error=str(e), exc_info=True
            )
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Lifecycle Management
    # -------------------------------------------------------------------------

    async def _run_lifecycle_check(self):
        """Daily whale lifecycle check for validation and removal."""
        try:
            from polytrader.analytics.factors.whale_lifecycle_manager import (
                WhaleLifecycleManager,
            )

            logger.info("whale_lifecycle_check_starting")

            async with self.database.async_session() as session:
                manager = WhaleLifecycleManager(session)
                results = await manager.run_lifecycle_check()

                # Aggregate results
                actions = {"validated": 0, "removed": 0, "marked_inactive": 0, "none": 0}
                for result in results:
                    actions[result.action_taken] = actions.get(result.action_taken, 0) + 1

                logger.info(
                    "whale_lifecycle_check_completed",
                    total_checked=len(results),
                    validated=actions["validated"],
                    removed=actions["removed"],
                    marked_inactive=actions["marked_inactive"],
                    no_action=actions["none"],
                )

            self._stats["lifecycle_runs"] += 1

        except Exception as e:
            logger.error("whale_lifecycle_check_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Profile Updates
    # -------------------------------------------------------------------------

    async def _update_trader_profiles(self):
        """Update trader profiles and rankings."""
        try:
            from polytrader.analytics.factors.trader_profiler import TraderProfiler

            logger.info("trader_profile_update_starting")

            async with self.database.async_session() as session:
                profiler = TraderProfiler(session)
                updated_count = await profiler.update_all_trader_profiles(
                    lookback_days=90
                )

                logger.info(
                    "trader_profile_update_completed",
                    profiles_updated=updated_count,
                )

        except Exception as e:
            logger.error("trader_profile_update_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    async def _sync_whale_profiles(self):
        """Daily catch-up: refresh whale profiles from Polymarket API.

        Fetches real cashPnl data from the Polymarket API for all whales
        in whale_derived_trades, giving authoritative win_rate values
        instead of estimating from (unreliable) derived trade closures.
        """
        try:
            from polytrader.analytics.factors.trader_profiler import TraderProfiler

            logger.info("whale_profile_sync_starting")

            async with self.database.async_session() as session:
                # Get whale addresses that have derived trades
                result = await session.execute(
                    text("SELECT DISTINCT whale_address FROM whale_derived_trades")
                )
                whale_addresses = [row.whale_address for row in result.fetchall()]

                if not whale_addresses:
                    logger.info("whale_profile_sync_no_whales")
                    return

                profiler = TraderProfiler(session)
                profiles = await profiler.batch_profile_from_api(
                    whale_addresses, max_concurrent=3
                )

                successful = len([p for p in profiles.values() if p is not None])
                logger.info(
                    "whale_profile_sync_completed",
                    total=len(whale_addresses),
                    successful=successful,
                    failed=len(whale_addresses) - successful,
                )

        except Exception as e:
            logger.error("whale_profile_sync_failed", error=str(e), exc_info=True)
            self._stats["errors"] += 1

    async def _save_trader_performance_history(self):
        """Save daily trader performance history snapshot."""
        try:
            from polytrader.analytics.factors.performance_ranker import PerformanceRanker

            logger.info("trader_performance_history_starting")

            async with self.database.async_session() as session:
                ranker = PerformanceRanker(session)

                # Calculate rankings and save history
                rankings = await ranker.calculate_all_rankings(save_history=True)

                logger.info(
                    "trader_performance_history_completed",
                    rankings_calculated=rankings,
                    history_saved=rankings.get("history_saved", 0),
                )

        except Exception as e:
            logger.error(
                "trader_performance_history_failed", error=str(e), exc_info=True
            )
            self._stats["errors"] += 1

    # -------------------------------------------------------------------------
    # Status and Utilities
    # -------------------------------------------------------------------------

    def get_status(self) -> Dict:
        """Get service status and statistics.

        Returns:
            Dictionary with service status and stats.
        """
        jobs = self.scheduler.get_jobs() if self.is_running else []

        uptime = None
        if self._stats["started_at"]:
            uptime = (datetime.now(timezone.utc) - self._stats["started_at"]).total_seconds()

        return {
            "running": self.is_running,
            "uptime_seconds": uptime,
            "jobs_scheduled": len(jobs),
            "tier1_interval_minutes": self.tier1_interval,
            "tier2_interval_minutes": self.tier2_interval,
            "tier3_interval_minutes": self.tier3_interval,
            "stats": self._stats,
            "next_runs": {
                job.id: job.next_run_time.isoformat() if job.next_run_time else None
                for job in jobs
            },
        }


# -----------------------------------------------------------------------------
# Standalone Entry Point
# -----------------------------------------------------------------------------


async def main():
    """Run whale monitoring service as standalone process."""
    import os
    import signal

    # Configuration from environment
    tier1_interval = int(os.getenv("WHALE_TIER1_INTERVAL", "2"))
    tier2_interval = int(os.getenv("WHALE_TIER2_INTERVAL", "5"))
    tier3_interval = int(os.getenv("WHALE_TIER3_INTERVAL", "15"))
    alert_threshold = float(os.getenv("WHALE_ALERT_THRESHOLD_USD", "10000"))

    service = WhaleMonitoringService(
        tier1_interval_minutes=tier1_interval,
        tier2_interval_minutes=tier2_interval,
        tier3_interval_minutes=tier3_interval,
        alert_threshold_usd=alert_threshold,
    )

    # Signal handlers for graceful shutdown
    def handle_signal(signum, frame):
        logger.info("shutdown_signal_received", signal=signum)
        asyncio.create_task(service.stop())

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logger.info("starting_whale_monitoring_service")

    try:
        await service.start()

        # Keep running until interrupted
        while service.is_running:
            await asyncio.sleep(60)
            status = service.get_status()
            logger.debug("whale_monitoring_service_status", **status)

    except KeyboardInterrupt:
        logger.info("shutdown_requested")
    finally:
        await service.stop()
        logger.info("whale_monitoring_service_shutdown_complete")


if __name__ == "__main__":
    from polytrader.core.logging import setup_logging

    setup_logging()
    asyncio.run(main())
