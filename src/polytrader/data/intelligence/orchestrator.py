"""
Intelligence Orchestrator - Coordinates intelligence gathering and analysis.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.intelligence.analyzer import IntelligenceAnalyzer
from polytrader.data.intelligence.cache import get_intelligence_cache
from polytrader.data.intelligence.collector import IntelligenceCollector
from polytrader.data.intelligence.discovery import IntelligenceDiscovery
from polytrader.data.storage import Database, get_database
from polytrader.orchestration.events import EventBus

logger = get_logger(__name__)


class IntelligenceOrchestrator:
    """Orchestrates continuous intelligence gathering and analysis."""

    def __init__(
        self,
        database: Optional[Database] = None,
        event_bus: Optional[EventBus] = None,
    ):
        """Initialize intelligence orchestrator.

        Args:
            database: Database instance (uses global if None).
            event_bus: Event bus for publishing intelligence events (optional).
        """
        self.settings = get_settings()
        self.database = database or get_database()
        self.event_bus = event_bus
        self.cache = get_intelligence_cache()

        # Initialize components
        self.discovery = IntelligenceDiscovery(database=self.database)
        self.collector = IntelligenceCollector(database=self.database)
        self.analyzer = IntelligenceAnalyzer(
            database=self.database, cache=self.cache, event_bus=self.event_bus
        )

        # Initialize scheduler for periodic tasks
        # Set high misfire_grace_time to allow jobs to run even if delayed
        # (e.g., when discovery job takes 4 minutes, analysis can still run)
        self.scheduler = AsyncIOScheduler(
            job_defaults={'misfire_grace_time': 900}  # 15 minutes
        )

        # Add event listeners for job errors and missed executions
        self.scheduler.add_listener(
            self._job_error_listener, EVENT_JOB_ERROR
        )
        self.scheduler.add_listener(
            self._job_missed_listener, EVENT_JOB_MISSED
        )

        self.running = False
        self._tasks: list[asyncio.Task] = []

        logger.info(
            "intelligence_orchestrator_initialized",
            discovery_interval=self.settings.intelligence_discovery_interval_minutes,
            collection_interval=self.settings.intelligence_collection_interval_minutes,
            analysis_interval=self.settings.intelligence_analysis_interval_minutes,
        )

    async def start(self) -> None:
        """Start the intelligence orchestrator with scheduled jobs."""
        if self.running:
            logger.warning("intelligence_orchestrator_already_running")
            return

        logger.info("intelligence_orchestrator_starting")

        # Schedule market discovery (default: every 15 minutes)
        self.scheduler.add_job(
            self.discover_markets,
            "interval",
            minutes=self.settings.intelligence_discovery_interval_minutes,
            id="intelligence_discovery",
            replace_existing=True,
            next_run_time=datetime.now(),  # Run immediately on start
        )

        # Schedule data collection (default: every 5 minutes)
        self.scheduler.add_job(
            self.collect_data,
            "interval",
            minutes=self.settings.intelligence_collection_interval_minutes,
            id="intelligence_collection",
            replace_existing=True,
            next_run_time=datetime.now(),  # Run immediately on start
        )

        # Schedule market analysis (default: every 60 minutes)
        self.scheduler.add_job(
            self.analyze_markets,
            "interval",
            minutes=self.settings.intelligence_analysis_interval_minutes,
            id="intelligence_analysis",
            replace_existing=True,
            next_run_time=datetime.now(),  # Run immediately on start for DB persistence
        )

        self.scheduler.start()
        self.running = True

        logger.info(
            "intelligence_orchestrator_started",
            jobs_scheduled=len(self.scheduler.get_jobs()),
        )

    async def stop(self) -> None:
        """Stop the intelligence orchestrator."""
        if not self.running:
            return

        logger.info("intelligence_orchestrator_stopping")

        # Shutdown the scheduler (wait for running jobs to complete)
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)

        self.running = False

        # Cancel all running tasks
        for task in self._tasks:
            if not task.done():
                task.cancel()

        # Wait for tasks to complete
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

        self._tasks.clear()

        logger.info("intelligence_orchestrator_stopped")

    async def discover_markets(self) -> None:
        """Run market discovery cycle."""
        if not self.settings.intelligence_enabled:
            logger.debug("intelligence_service_disabled")
            return

        timeout_seconds = getattr(
            self.settings,
            "intelligence_discovery_timeout_seconds",
            300,
        )
        start_time = datetime.now(timezone.utc)
        try:
            logger.info("intelligence_discovery_started")

            # Discover new markets with timeout (M-041)
            count = await asyncio.wait_for(
                self.discovery.discover_markets(),
                timeout=float(timeout_seconds),
            )

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.info(
                "intelligence_discovery_completed",
                markets_discovered=count,
                duration_seconds=duration,
            )

        except asyncio.TimeoutError:
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.warning(
                "intelligence_discovery_timeout",
                timeout_seconds=timeout_seconds,
                duration_seconds=duration,
                message="Discovery exceeded timeout; will retry next cycle",
            )
        except Exception as e:
            logger.error("intelligence_discovery_failed", error=str(e), exc_info=True)

    async def collect_data(self) -> None:
        """Run data collection cycle."""
        if not self.settings.intelligence_enabled:
            logger.debug("intelligence_service_disabled")
            return

        try:
            logger.info("intelligence_collection_started")
            start_time = datetime.now(timezone.utc)

            # Collect data for all markets
            stats = await self.collector.collect_all()

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.info(
                "intelligence_collection_completed",
                markets_collected=stats.get("markets_collected", 0),
                errors=stats.get("errors", 0),
                duration_seconds=duration,
            )

        except Exception as e:
            logger.error("intelligence_collection_failed", error=str(e), exc_info=True)

    async def analyze_markets(self) -> None:
        """Run market analysis cycle."""
        if not self.settings.intelligence_enabled:
            logger.debug("intelligence_service_disabled")
            return

        try:
            logger.info("intelligence_analysis_started")
            start_time = datetime.now(timezone.utc)

            # Analyze all markets
            stats = await self.analyzer.analyze_all_markets()

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.info(
                "intelligence_analysis_completed",
                markets_analyzed=stats.get("markets_analyzed", 0),
                opportunities_detected=stats.get("opportunities_detected", 0),
                alerts_generated=stats.get("alerts_generated", 0),
                duration_seconds=duration,
            )

        except Exception as e:
            logger.error("intelligence_analysis_failed", error=str(e), exc_info=True)

    def _job_error_listener(self, event):
        """Log when a job execution fails."""
        logger.error(
            "scheduler_job_error",
            job_id=event.job_id,
            exception=str(event.exception),
            traceback=event.traceback,
        )

    def _job_missed_listener(self, event):
        """Log when a job execution is missed."""
        logger.warning(
            "scheduler_job_missed",
            job_id=event.job_id,
            scheduled_run_time=event.scheduled_run_time.isoformat() if event.scheduled_run_time else None,
        )

    def get_stats(self) -> dict:
        """Get orchestrator statistics.

        Returns:
            Dictionary with statistics.
        """
        return {
            "running": self.running,
            "cache_stats": self.cache.get_stats(),
            "discovery_stats": self.discovery.get_stats(),
            "collector_stats": self.collector.get_stats(),
            "analyzer_stats": self.analyzer.get_stats(),
        }

    def get_status(self) -> dict:
        """Get scheduler status and next run times.

        Returns:
            Dictionary with scheduler status.
        """
        jobs = self.scheduler.get_jobs() if self.running else []

        return {
            "running": self.running,
            "jobs_scheduled": len(jobs),
            "discovery_interval_minutes": self.settings.intelligence_discovery_interval_minutes,
            "collection_interval_minutes": self.settings.intelligence_collection_interval_minutes,
            "analysis_interval_minutes": self.settings.intelligence_analysis_interval_minutes,
            "next_runs": {
                job.id: job.next_run_time.isoformat() if job.next_run_time else None
                for job in jobs
            },
        }
