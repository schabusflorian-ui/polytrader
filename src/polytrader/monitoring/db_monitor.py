"""
Database monitoring and alerting.

Provides real-time visibility into database health, performance, and capacity.
Use this to detect issues before they cause outages (like OOM crashes).

Usage:
    from polytrader.monitoring.db_monitor import DatabaseMonitor
    from polytrader.data.storage import get_database

    db = get_database()
    monitor = DatabaseMonitor(db)

    # Check for slow queries
    slow_queries = monitor.get_slow_queries(threshold_ms=5000)

    # Get connection stats
    stats = monitor.get_connection_stats()

    # Get table sizes for capacity planning
    sizes = monitor.get_table_sizes()
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from dataclasses import dataclass

from sqlalchemy import text

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SlowQuery:
    """Represents a slow or long-running query."""
    pid: int
    duration_seconds: float
    state: str
    query: str
    username: Optional[str] = None


@dataclass
class ConnectionStats:
    """Database connection statistics."""
    total: int
    active: int
    idle: int
    idle_in_transaction: int
    max_connections: int
    utilization_pct: float


@dataclass
class TableSize:
    """Table size information."""
    table_name: str
    total_size: str
    size_bytes: int
    row_count: int


@dataclass
class LongTransaction:
    """Long-running transaction that may be blocking."""
    pid: int
    username: str
    duration_seconds: float
    state: str
    query: str


class DatabaseMonitor:
    """Monitor database health and performance.

    Provides methods to detect:
    - Slow queries that may indicate performance issues
    - Connection pool exhaustion
    - Long transactions that may cause blocking
    - Table sizes for capacity planning
    """

    def __init__(self, database):
        """Initialize monitor with database instance.

        Args:
            database: Database instance from get_database().
        """
        self.database = database

    def get_slow_queries(self, threshold_ms: int = 5000) -> list[SlowQuery]:
        """Get currently running queries slower than threshold.

        Args:
            threshold_ms: Minimum query duration in milliseconds.

        Returns:
            List of SlowQuery objects.
        """
        with self.database.session() as session:
            try:
                result = session.execute(text("""
                    SELECT
                        pid,
                        EXTRACT(EPOCH FROM (now() - query_start)) as duration_seconds,
                        state,
                        LEFT(query, 500) as query,
                        usename
                    FROM pg_stat_activity
                    WHERE state != 'idle'
                      AND query_start IS NOT NULL
                      AND now() - query_start > make_interval(secs => :threshold_secs)
                    ORDER BY duration_seconds DESC
                    LIMIT 20
                """), {"threshold_secs": threshold_ms / 1000})

                queries = []
                for row in result:
                    queries.append(SlowQuery(
                        pid=row.pid,
                        duration_seconds=float(row.duration_seconds or 0),
                        state=row.state or "unknown",
                        query=row.query or "",
                        username=row.usename,
                    ))

                if queries:
                    logger.warning(
                        "slow_queries_detected",
                        count=len(queries),
                        threshold_ms=threshold_ms,
                        slowest_seconds=queries[0].duration_seconds if queries else 0,
                    )

                return queries

            except Exception as e:
                logger.error("slow_query_check_failed", error=str(e))
                return []

    def get_connection_stats(self) -> ConnectionStats:
        """Get connection pool statistics.

        Returns:
            ConnectionStats object with pool metrics.
        """
        with self.database.session() as session:
            try:
                # Get current connections
                result = session.execute(text("""
                    SELECT
                        count(*) as total,
                        count(*) FILTER (WHERE state = 'active') as active,
                        count(*) FILTER (WHERE state = 'idle') as idle,
                        count(*) FILTER (WHERE state = 'idle in transaction') as idle_in_transaction
                    FROM pg_stat_activity
                    WHERE datname = current_database()
                """)).fetchone()

                # Get max connections setting
                max_conn_result = session.execute(text(
                    "SHOW max_connections"
                )).fetchone()
                max_connections = int(max_conn_result[0])

                total = result.total or 0
                utilization = (total / max_connections * 100) if max_connections > 0 else 0

                stats = ConnectionStats(
                    total=total,
                    active=result.active or 0,
                    idle=result.idle or 0,
                    idle_in_transaction=result.idle_in_transaction or 0,
                    max_connections=max_connections,
                    utilization_pct=utilization,
                )

                # Log warning if utilization is high
                if utilization > 80:
                    logger.warning(
                        "high_connection_utilization",
                        utilization_pct=utilization,
                        total=total,
                        max=max_connections,
                    )

                return stats

            except Exception as e:
                logger.error("connection_stats_failed", error=str(e))
                return ConnectionStats(
                    total=0, active=0, idle=0, idle_in_transaction=0,
                    max_connections=0, utilization_pct=0
                )

    def get_table_sizes(self, limit: int = 20) -> list[TableSize]:
        """Get table sizes for capacity planning.

        Args:
            limit: Maximum number of tables to return.

        Returns:
            List of TableSize objects, ordered by size descending.
        """
        with self.database.session() as session:
            try:
                result = session.execute(text("""
                    SELECT
                        relname as table_name,
                        pg_size_pretty(pg_total_relation_size(relid)) as total_size,
                        pg_total_relation_size(relid) as size_bytes,
                        n_live_tup as row_count
                    FROM pg_stat_user_tables
                    ORDER BY pg_total_relation_size(relid) DESC
                    LIMIT :limit
                """), {"limit": limit})

                tables = []
                for row in result:
                    tables.append(TableSize(
                        table_name=row.table_name,
                        total_size=row.total_size,
                        size_bytes=row.size_bytes,
                        row_count=row.row_count or 0,
                    ))

                return tables

            except Exception as e:
                logger.error("table_sizes_failed", error=str(e))
                return []

    def get_long_transactions(self, threshold_minutes: int = 5) -> list[LongTransaction]:
        """Find transactions that may be blocking.

        Long transactions can cause:
        - Lock contention
        - Bloat from dead tuples
        - Replication lag

        Args:
            threshold_minutes: Minimum transaction age.

        Returns:
            List of LongTransaction objects.
        """
        with self.database.session() as session:
            try:
                result = session.execute(text("""
                    SELECT
                        pid,
                        usename,
                        EXTRACT(EPOCH FROM (now() - xact_start)) as duration_seconds,
                        state,
                        LEFT(query, 500) as query
                    FROM pg_stat_activity
                    WHERE xact_start IS NOT NULL
                      AND xact_start < now() - make_interval(mins => :threshold_minutes)
                      AND state != 'idle'
                    ORDER BY xact_start
                    LIMIT 20
                """), {"threshold_minutes": threshold_minutes})

                transactions = []
                for row in result:
                    transactions.append(LongTransaction(
                        pid=row.pid,
                        username=row.usename or "unknown",
                        duration_seconds=float(row.duration_seconds or 0),
                        state=row.state or "unknown",
                        query=row.query or "",
                    ))

                if transactions:
                    logger.warning(
                        "long_transactions_detected",
                        count=len(transactions),
                        threshold_minutes=threshold_minutes,
                        longest_seconds=transactions[0].duration_seconds if transactions else 0,
                    )

                return transactions

            except Exception as e:
                logger.error("long_transactions_check_failed", error=str(e))
                return []

    def get_database_size(self) -> dict:
        """Get total database size.

        Returns:
            Dict with size information.
        """
        with self.database.session() as session:
            try:
                result = session.execute(text("""
                    SELECT
                        pg_database_size(current_database()) as size_bytes,
                        pg_size_pretty(pg_database_size(current_database())) as size_pretty
                """)).fetchone()

                return {
                    "size_bytes": result.size_bytes,
                    "size_pretty": result.size_pretty,
                }

            except Exception as e:
                logger.error("database_size_failed", error=str(e))
                return {"size_bytes": 0, "size_pretty": "unknown"}

    def check_health(self) -> dict:
        """Run comprehensive health check.

        Returns:
            Dict with health status and any issues found.
        """
        issues = []
        warnings = []

        # Check connections
        conn_stats = self.get_connection_stats()
        if conn_stats.utilization_pct > 90:
            issues.append(f"Connection utilization critical: {conn_stats.utilization_pct:.1f}%")
        elif conn_stats.utilization_pct > 70:
            warnings.append(f"Connection utilization high: {conn_stats.utilization_pct:.1f}%")

        if conn_stats.idle_in_transaction > 5:
            warnings.append(f"Many idle in transaction: {conn_stats.idle_in_transaction}")

        # Check slow queries
        slow = self.get_slow_queries(threshold_ms=10000)
        if len(slow) > 0:
            issues.append(f"Slow queries detected: {len(slow)} (>10s)")

        # Check long transactions
        long_txns = self.get_long_transactions(threshold_minutes=10)
        if len(long_txns) > 0:
            warnings.append(f"Long transactions: {len(long_txns)} (>10min)")

        # Get database size
        db_size = self.get_database_size()

        return {
            "healthy": len(issues) == 0,
            "issues": issues,
            "warnings": warnings,
            "connections": {
                "total": conn_stats.total,
                "active": conn_stats.active,
                "utilization_pct": conn_stats.utilization_pct,
            },
            "database_size": db_size["size_pretty"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


def log_health_status():
    """Log current database health status.

    Convenience function for periodic monitoring.
    """
    from polytrader.data.storage import get_database

    db = get_database()
    monitor = DatabaseMonitor(db)
    health = monitor.check_health()

    if health["healthy"]:
        logger.info("database_health_ok", **health)
    else:
        logger.warning("database_health_issues", **health)

    return health