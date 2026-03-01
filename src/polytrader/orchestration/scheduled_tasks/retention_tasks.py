"""
Data Retention Scheduled Tasks

This module contains scheduled tasks for data retention cleanup:
- Orderbook snapshots cleanup (30 days default)
- OHLCV bars cleanup (1 year default)
- Trades cleanup (2 years default)

These tasks implement application-level retention as a fallback when
TimescaleDB automatic retention is not available.

See: src/polytrader/data/storage/retention_manager.py
See: docs/audit/F6_RETENTION_POLICY_REPORT.md
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from polytrader.data.storage.retention_manager import RetentionManager

if TYPE_CHECKING:
    from typing import Any

logger = get_logger(__name__)


class RetentionTasks:
    """Scheduled tasks for data retention cleanup.

    Contains tasks for:
    - Orderbook snapshots cleanup
    - OHLCV bars cleanup
    - Trades cleanup
    - Combined cleanup (all tables)
    """

    def __init__(
        self,
        database: Database,
        settings: Any,
    ) -> None:
        """Initialize retention tasks.

        Args:
            database: Database instance.
            settings: Application settings.
        """
        self.database = database
        self.settings = settings
        self.retention_manager = RetentionManager(database)

        logger.info("retention_tasks_initialized")

    async def cleanup_orderbook_snapshots_task(self) -> None:
        """Scheduled task for daily cleanup of old orderbook snapshots.

        Removes snapshots older than configured retention period (default 30 days).
        This is the highest-impact cleanup as orderbook grows fastest.

        Expected impact:
        - Current: 576k rows/day
        - At 30 days: ~17M rows
        - Cleanup removes everything older than cutoff
        """
        try:
            logger.info("orderbook_retention_task_starting")
            start = time.perf_counter()

            # Override via settings if needed
            days = getattr(
                self.settings,
                "orderbook_retention_days",
                None  # Use RetentionManager default (30 days)
            )

            result = await self.retention_manager.cleanup_orderbook_snapshots(days=days)

            duration_seconds = time.perf_counter() - start

            # WARNING level so it appears in Railway logs (INFO is filtered)
            logger.warning(
                "orderbook_retention_task_completed",
                deleted=result["deleted"],
                retention_days=result["retention_days"],
                duration_seconds=round(duration_seconds, 2),
            )

        except Exception as e:
            logger.error(
                "orderbook_retention_task_failed",
                error=str(e),
                exc_info=True
            )

    async def cleanup_ohlcv_bars_task(self) -> None:
        """Scheduled task for daily cleanup of old OHLCV bars.

        Removes bars older than configured retention period (default 1 year).
        """
        try:
            logger.info("ohlcv_retention_task_starting")
            start = time.perf_counter()

            days = getattr(
                self.settings,
                "ohlcv_retention_days",
                None  # Use RetentionManager default (365 days)
            )

            result = await self.retention_manager.cleanup_ohlcv_bars(days=days)

            duration_seconds = time.perf_counter() - start

            logger.warning(
                "ohlcv_retention_task_completed",
                deleted=result["deleted"],
                retention_days=result["retention_days"],
                duration_seconds=round(duration_seconds, 2),
            )

        except Exception as e:
            logger.error(
                "ohlcv_retention_task_failed",
                error=str(e),
                exc_info=True
            )

    async def cleanup_trades_task(self) -> None:
        """Scheduled task for daily cleanup of old trades.

        Removes trades older than configured retention period (default 2 years).
        """
        try:
            logger.info("trades_retention_task_starting")
            start = time.perf_counter()

            days = getattr(
                self.settings,
                "trades_retention_days",
                None  # Use RetentionManager default (730 days)
            )

            result = await self.retention_manager.cleanup_trades(days=days)

            duration_seconds = time.perf_counter() - start

            logger.warning(
                "trades_retention_task_completed",
                deleted=result["deleted"],
                retention_days=result["retention_days"],
                duration_seconds=round(duration_seconds, 2),
            )

        except Exception as e:
            logger.error(
                "trades_retention_task_failed",
                error=str(e),
                exc_info=True
            )

    async def cleanup_all_task(self) -> None:
        """Scheduled task for comprehensive cleanup of all tables.

        This runs all retention cleanup tasks sequentially.
        Use this as a single scheduled job instead of scheduling individual tasks.

        WARNING: This may take 30-60 minutes on first run (large DELETE operations).
        Subsequent runs should be faster as only delta data is deleted.
        """
        try:
            logger.info("retention_cleanup_all_task_starting")
            start = time.perf_counter()

            results = await self.retention_manager.cleanup_all()

            duration_seconds = time.perf_counter() - start
            total_deleted = sum(r["deleted"] for r in results.values())

            logger.warning(
                "retention_cleanup_all_task_completed",
                total_deleted=total_deleted,
                factor_scores_deleted=results.get("market_factor_scores", {}).get("deleted", 0),
                strategy_results_deleted=results.get("strategy_results", {}).get("deleted", 0),
                flow_metrics_deleted=results.get("market_flow_metrics", {}).get("deleted", 0),
                orderbook_deleted=results.get("orderbook_snapshots", {}).get("deleted", 0),
                ohlcv_deleted=results.get("ohlcv_bars", {}).get("deleted", 0),
                trades_deleted=results.get("trades", {}).get("deleted", 0),
                duration_seconds=round(duration_seconds, 2),
            )

        except Exception as e:
            logger.error(
                "retention_cleanup_all_task_failed",
                error=str(e),
                exc_info=True
            )

    async def retention_stats_task(self) -> None:
        """Scheduled task to log retention statistics.

        Logs current row counts and how many old rows exist per table.
        Useful for monitoring retention health.
        """
        try:
            logger.debug("retention_stats_task_starting")

            stats = await self.retention_manager.get_retention_stats()

            # Log stats for each table
            for table_name, table_stats in stats.items():
                logger.info(
                    "retention_stats",
                    table=table_name,
                    total_rows=table_stats["total_rows"],
                    old_rows=table_stats["old_rows"],
                    retention_days=table_stats["retention_days"],
                    cutoff=table_stats["cutoff"],
                )

        except Exception as e:
            logger.error(
                "retention_stats_task_failed",
                error=str(e),
                exc_info=True
            )
