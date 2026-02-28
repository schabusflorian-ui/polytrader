"""
Data Retention Manager - Automated cleanup of old data.

Implements application-level retention policies for high-growth tables:
- market_flow_metrics: 14 days (default, configurable)
- strategy_results: 30 days (default, configurable)
- market_factor_scores: 7 days (default, configurable)
- orderbook_snapshots: 30 days (default, configurable)
- ohlcv_bars: 1 year (default, configurable)
- trades: 2 years (default, configurable)

This is a workaround for Railway Postgres not having TimescaleDB.
See: migrations/014_add_retention_policies.sql (requires TimescaleDB)
See: docs/audit/F6_RETENTION_POLICY_REPORT.md

Usage:
    retention_manager = RetentionManager(database)

    # Clean up all tables
    result = await retention_manager.cleanup_all()

    # Clean up specific table
    result = await retention_manager.cleanup_orderbook_snapshots(days=30)
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, TYPE_CHECKING

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.data.storage import Database

logger = get_logger(__name__)


# Default retention periods (can be overridden via environment variables)
DEFAULT_ORDERBOOK_RETENTION_DAYS = 30  # Aggressive (576k rows/day → ~17M rows max)
DEFAULT_OHLCV_RETENTION_DAYS = 365  # 1 year
DEFAULT_TRADES_RETENTION_DAYS = 730  # 2 years
DEFAULT_FACTOR_SCORES_RETENTION_DAYS = 7  # 7 days (~150K rows max; only 2h needed for live trading)


class RetentionManager:
    """
    Manages data retention policies for high-growth tables.

    This manager implements application-level retention as a fallback
    when TimescaleDB automatic retention is not available.
    """

    def __init__(self, database: "Database"):
        """
        Initialize RetentionManager.

        Args:
            database: Database instance for async operations
        """
        self.database = database
        self.logger = logger

        # Get retention periods from config (with defaults)
        settings = get_settings()
        self.orderbook_retention_days = getattr(
            settings,
            "orderbook_retention_days",
            DEFAULT_ORDERBOOK_RETENTION_DAYS
        )
        self.ohlcv_retention_days = getattr(
            settings,
            "ohlcv_retention_days",
            DEFAULT_OHLCV_RETENTION_DAYS
        )
        self.trades_retention_days = getattr(
            settings,
            "trades_retention_days",
            DEFAULT_TRADES_RETENTION_DAYS
        )
        self.flow_metrics_retention_days = getattr(
            settings,
            "flow_metrics_retention_days",
            14
        )
        self.strategy_results_retention_days = getattr(
            settings,
            "strategy_results_retention_days",
            30
        )
        self.factor_scores_retention_days = getattr(
            settings,
            "factor_scores_retention_days",
            DEFAULT_FACTOR_SCORES_RETENTION_DAYS
        )

    async def cleanup_orderbook_snapshots(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old orderbook snapshots with batching.

        Deletes old records in batches to avoid long-running transactions
        that can cause idle-in-transaction connections.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch (default 10,000)

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.orderbook_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            # First, get count of rows to be deleted (for logging)
            count_query = text("""
                SELECT COUNT(*) as count
                FROM orderbook_snapshots
                WHERE timestamp < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "orderbook_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            # Delete old records in batches to release locks between operations
            logger.info(
                "orderbook_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                # Delete one batch using CTID for efficient batching
                delete_query = text("""
                    DELETE FROM orderbook_snapshots
                    WHERE ctid IN (
                        SELECT ctid FROM orderbook_snapshots
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                # Commit after each batch to release locks
                await sess.commit()

                logger.info(
                    "orderbook_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                # Stop if no more rows deleted
                if deleted_count == 0:
                    break

                # Brief pause every 10 batches to prevent overwhelming DB
                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "orderbook_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_ohlcv_bars(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old OHLCV bars with batching.

        Deletes old records in batches to avoid long-running transactions
        that can cause idle-in-transaction connections.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch (default 10,000)

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.ohlcv_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            # Get count first
            count_query = text("""
                SELECT COUNT(*) as count
                FROM ohlcv_bars
                WHERE timestamp < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "ohlcv_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            # Delete old records in batches to release locks between operations
            logger.info(
                "ohlcv_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                # Delete one batch using CTID for efficient batching
                delete_query = text("""
                    DELETE FROM ohlcv_bars
                    WHERE ctid IN (
                        SELECT ctid FROM ohlcv_bars
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                # Commit after each batch to release locks
                await sess.commit()

                logger.info(
                    "ohlcv_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                # Stop if no more rows deleted
                if deleted_count == 0:
                    break

                # Brief pause every 10 batches to prevent overwhelming DB
                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "ohlcv_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_trades(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old trades with batching.

        Deletes old records in batches to avoid long-running transactions
        that can cause idle-in-transaction connections.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch (default 10,000)

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.trades_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            # Get count first
            count_query = text("""
                SELECT COUNT(*) as count
                FROM trades
                WHERE timestamp < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "trades_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            # Delete old records in batches to release locks between operations
            logger.info(
                "trades_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                # Delete one batch using CTID for efficient batching
                delete_query = text("""
                    DELETE FROM trades
                    WHERE ctid IN (
                        SELECT ctid FROM trades
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                # Commit after each batch to release locks
                await sess.commit()

                logger.info(
                    "trades_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                # Stop if no more rows deleted
                if deleted_count == 0:
                    break

                # Brief pause every 10 batches to prevent overwhelming DB
                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "trades_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_market_flow_metrics(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old market flow metrics with batching.

        This is the highest-growth table (~2.9M rows/day, ~2 GB/day).
        Default retention: 14 days.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.flow_metrics_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            count_query = text("""
                SELECT COUNT(*) as count
                FROM market_flow_metrics
                WHERE timestamp < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "flow_metrics_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            logger.info(
                "flow_metrics_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                delete_query = text("""
                    DELETE FROM market_flow_metrics
                    WHERE ctid IN (
                        SELECT ctid FROM market_flow_metrics
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                await sess.commit()

                logger.info(
                    "flow_metrics_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                if deleted_count == 0:
                    break

                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "flow_metrics_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_strategy_results(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old strategy results with batching.

        Second largest unbounded table (~350 MB/day growth).
        Default retention: 30 days.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.strategy_results_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            count_query = text("""
                SELECT COUNT(*) as count
                FROM strategy_results
                WHERE timestamp < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "strategy_results_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            logger.info(
                "strategy_results_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                delete_query = text("""
                    DELETE FROM strategy_results
                    WHERE ctid IN (
                        SELECT ctid FROM strategy_results
                        WHERE timestamp < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                await sess.commit()

                logger.info(
                    "strategy_results_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                if deleted_count == 0:
                    break

                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "strategy_results_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_market_factor_scores(
        self,
        days: Optional[int] = None,
        session: Optional[AsyncSession] = None,
        batch_size: int = 10000,
    ) -> Dict[str, int]:
        """
        Clean up old market factor scores with batching.

        Factor scores are stored every 15-60 min but only 2-hour freshness
        is needed for live trading. Default retention: 7 days.

        Args:
            days: Days to retain (overrides config if provided)
            session: Optional database session
            batch_size: Number of rows to delete per batch

        Returns:
            Dict with 'deleted' count and 'retention_days'
        """
        retention_days = days or self.factor_scores_retention_days

        async def _cleanup(sess: AsyncSession) -> Dict[str, int]:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

            count_query = text("""
                SELECT COUNT(*) as count
                FROM market_factor_scores
                WHERE score_date < :cutoff
            """)
            result = await sess.execute(count_query, {"cutoff": cutoff})
            total_to_delete = result.scalar()

            if total_to_delete == 0:
                logger.info(
                    "factor_scores_retention_no_old_data",
                    retention_days=retention_days,
                    cutoff=cutoff.isoformat()
                )
                return {"deleted": 0, "retention_days": retention_days}

            logger.info(
                "factor_scores_retention_starting",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_rows=total_to_delete,
                batch_size=batch_size,
                estimated_batches=total_to_delete // batch_size + 1
            )

            total_deleted = 0
            batch_num = 0

            while True:
                batch_num += 1

                delete_query = text("""
                    DELETE FROM market_factor_scores
                    WHERE ctid IN (
                        SELECT ctid FROM market_factor_scores
                        WHERE score_date < :cutoff
                        LIMIT :batch_size
                    )
                """)

                result = await sess.execute(delete_query, {
                    "cutoff": cutoff,
                    "batch_size": batch_size
                })
                deleted_count = result.rowcount
                total_deleted += deleted_count

                await sess.commit()

                logger.info(
                    "factor_scores_retention_batch",
                    batch=batch_num,
                    deleted=deleted_count,
                    total_deleted=total_deleted,
                    remaining=total_to_delete - total_deleted
                )

                if deleted_count == 0:
                    break

                if batch_num % 10 == 0:
                    await asyncio.sleep(0.1)

            logger.warning(
                "factor_scores_retention_completed",
                retention_days=retention_days,
                cutoff=cutoff.isoformat(),
                total_deleted=total_deleted,
                batches=batch_num
            )

            return {"deleted": total_deleted, "retention_days": retention_days}

        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)

    async def cleanup_all(
        self,
        session: Optional[AsyncSession] = None,
    ) -> Dict[str, Dict[str, int]]:
        """
        Clean up all tables with retention policies.

        Args:
            session: Optional database session

        Returns:
            Dict of table_name -> cleanup_result
        """
        results = {}

        # Clean up each table sequentially to avoid overwhelming the database.
        # Highest-growth tables first for maximum impact.
        results["market_flow_metrics"] = await self.cleanup_market_flow_metrics(session=session)
        results["strategy_results"] = await self.cleanup_strategy_results(session=session)
        results["market_factor_scores"] = await self.cleanup_market_factor_scores(session=session)
        results["orderbook_snapshots"] = await self.cleanup_orderbook_snapshots(session=session)
        results["ohlcv_bars"] = await self.cleanup_ohlcv_bars(session=session)
        results["trades"] = await self.cleanup_trades(session=session)

        total_deleted = sum(r["deleted"] for r in results.values())

        # VACUUM ANALYZE tables that had large deletions (>100k rows)
        # to reclaim space and update planner statistics.
        VACUUM_THRESHOLD = 100_000
        for table_name, result in results.items():
            if result["deleted"] >= VACUUM_THRESHOLD:
                await self.vacuum_table(table_name)

        logger.warning(
            "retention_cleanup_all_completed",
            total_deleted=total_deleted,
            flow_metrics_deleted=results["market_flow_metrics"]["deleted"],
            strategy_results_deleted=results["strategy_results"]["deleted"],
            factor_scores_deleted=results["market_factor_scores"]["deleted"],
            orderbook_deleted=results["orderbook_snapshots"]["deleted"],
            ohlcv_deleted=results["ohlcv_bars"]["deleted"],
            trades_deleted=results["trades"]["deleted"]
        )

        return results

    async def get_retention_stats(self) -> Dict[str, Dict]:
        """
        Get statistics about current data retention status.

        Returns:
            Dict of table_name -> {total_rows, old_rows, retention_days, cutoff}
        """
        async with self.database.async_session() as session:
            stats = {}

            # Orderbook snapshots
            cutoff_orderbook = datetime.now(timezone.utc) - timedelta(days=self.orderbook_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE timestamp < :cutoff) as old_rows
                FROM orderbook_snapshots
            """), {"cutoff": cutoff_orderbook})
            row = result.one()
            stats["orderbook_snapshots"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.orderbook_retention_days,
                "cutoff": cutoff_orderbook.isoformat()
            }

            # OHLCV bars
            cutoff_ohlcv = datetime.now(timezone.utc) - timedelta(days=self.ohlcv_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE timestamp < :cutoff) as old_rows
                FROM ohlcv_bars
            """), {"cutoff": cutoff_ohlcv})
            row = result.one()
            stats["ohlcv_bars"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.ohlcv_retention_days,
                "cutoff": cutoff_ohlcv.isoformat()
            }

            # Trades
            cutoff_trades = datetime.now(timezone.utc) - timedelta(days=self.trades_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE timestamp < :cutoff) as old_rows
                FROM trades
            """), {"cutoff": cutoff_trades})
            row = result.one()
            stats["trades"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.trades_retention_days,
                "cutoff": cutoff_trades.isoformat()
            }

            # Market flow metrics
            cutoff_flow = datetime.now(timezone.utc) - timedelta(days=self.flow_metrics_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE timestamp < :cutoff) as old_rows
                FROM market_flow_metrics
            """), {"cutoff": cutoff_flow})
            row = result.one()
            stats["market_flow_metrics"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.flow_metrics_retention_days,
                "cutoff": cutoff_flow.isoformat()
            }

            # Market factor scores
            cutoff_factor = datetime.now(timezone.utc) - timedelta(days=self.factor_scores_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE score_date < :cutoff) as old_rows
                FROM market_factor_scores
            """), {"cutoff": cutoff_factor})
            row = result.one()
            stats["market_factor_scores"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.factor_scores_retention_days,
                "cutoff": cutoff_factor.isoformat()
            }

            # Strategy results
            cutoff_strategy = datetime.now(timezone.utc) - timedelta(days=self.strategy_results_retention_days)
            result = await session.execute(text("""
                SELECT
                    COUNT(*) as total_rows,
                    COUNT(*) FILTER (WHERE timestamp < :cutoff) as old_rows
                FROM strategy_results
            """), {"cutoff": cutoff_strategy})
            row = result.one()
            stats["strategy_results"] = {
                "total_rows": row.total_rows,
                "old_rows": row.old_rows,
                "retention_days": self.strategy_results_retention_days,
                "cutoff": cutoff_strategy.isoformat()
            }

            return stats

    async def vacuum_table(self, table_name: str, analyze: bool = True) -> None:
        """Run VACUUM on a table to reclaim space after large deletions.

        VACUUM cannot run inside a transaction, so this uses AUTOCOMMIT
        isolation. Regular VACUUM does not lock the table (reads/writes
        continue), but it only marks space for reuse — it does NOT shrink
        the table on disk. Use VACUUM FULL for that (takes exclusive lock).

        PostgreSQL's autovacuum handles routine maintenance, so this should
        only be called after large bulk deletions (millions of rows).

        Args:
            table_name: Table to vacuum (must be a known retention table).
            analyze: Also update table statistics (default: True).
        """
        allowed_tables = {
            "market_flow_metrics",
            "strategy_results",
            "market_factor_scores",
            "orderbook_snapshots",
            "ohlcv_bars",
            "trades",
        }
        if table_name not in allowed_tables:
            raise ValueError(
                f"Unknown table '{table_name}'. Allowed: {sorted(allowed_tables)}"
            )

        verb = "VACUUM ANALYZE" if analyze else "VACUUM"
        logger.info("vacuum_starting", table=table_name, analyze=analyze)

        try:
            # VACUUM must run outside a transaction (AUTOCOMMIT mode)
            engine = self.database.async_engine
            async with engine.connect() as conn:
                await conn.execution_options(isolation_level="AUTOCOMMIT")
                await conn.execute(text(f"{verb} {table_name}"))

            logger.warning("vacuum_completed", table=table_name, analyze=analyze)

        except Exception as e:
            logger.error(
                "vacuum_failed",
                table=table_name,
                error=str(e),
                exc_info=True,
            )
