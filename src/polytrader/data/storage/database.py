"""
Database connection and session management.
"""

from __future__ import annotations

import os
import random
import time
from contextlib import contextmanager, asynccontextmanager
from typing import Generator, AsyncGenerator

from datetime import datetime as _datetime, timezone as _tz

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.exc import OperationalError

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig

logger = get_logger(__name__)

# Default pool sizes - conservative for Railway PostgreSQL
# Railway Pro: ~100 max connections shared across ALL 9 services
# Defaults are conservative (5 per pool type); high-concurrency services
# MUST override via env vars in Railway dashboard.
#
# Required Railway env vars per service (set in dashboard, not in code):
#   - paper-trading:    DB_SYNC_POOL_SIZE=8  DB_SYNC_MAX_OVERFLOW=4  DB_ASYNC_POOL_SIZE=5  DB_ASYNC_MAX_OVERFLOW=3
#   - polytrader-factors: DB_SYNC_POOL_SIZE=3 DB_SYNC_MAX_OVERFLOW=2 DB_ASYNC_POOL_SIZE=15 DB_ASYNC_MAX_OVERFLOW=10
#   - api:              DB_SYNC_POOL_SIZE=3  DB_SYNC_MAX_OVERFLOW=2  DB_ASYNC_POOL_SIZE=5  DB_ASYNC_MAX_OVERFLOW=3
#   - data-collection:  DB_SYNC_POOL_SIZE=3  DB_SYNC_MAX_OVERFLOW=2  DB_ASYNC_POOL_SIZE=1  DB_ASYNC_MAX_OVERFLOW=0
#   - orderbook-collection: (same as data-collection)
#   - polytrader-whales: (same as data-collection)
#   - whale-monitoring, insider-detection, intelligence: DB_SYNC_POOL_SIZE=3 DB_ASYNC_POOL_SIZE=3
DEFAULT_SYNC_POOL_SIZE = 3   # Conservative default; override via DB_SYNC_POOL_SIZE env var
DEFAULT_SYNC_MAX_OVERFLOW = 2
DEFAULT_ASYNC_POOL_SIZE = 3   # Conservative default; factor service needs 15+10 via env var
DEFAULT_ASYNC_MAX_OVERFLOW = 2
DEFAULT_POOL_TIMEOUT = 30  # Seconds to wait for a connection before giving up
# Recycle connections before server idle timeout (Railway proxy ~5-7 min)
DEFAULT_POOL_RECYCLE_SECONDS = 280  # Safely under Railway's ~5 min proxy timeout

# Startup retry configuration
# Increased for Railway's variable startup times (services may start before PostgreSQL is ready)
MAX_CONNECTION_RETRIES = 10
INITIAL_RETRY_DELAY_SECONDS = 2.0
MAX_RETRY_DELAY_SECONDS = 30.0

# Startup jitter to stagger service connections
# Increased for better service staggering on Railway
STARTUP_JITTER_MAX_SECONDS = 10.0

_database: Database | None = None


def _is_railway() -> bool:
    """Check if running on Railway platform.

    Railway auto-sets these env vars - no manual config needed.
    """
    return bool(
        os.environ.get("RAILWAY_SERVICE_NAME")
        or os.environ.get("RAILWAY_ENVIRONMENT_NAME")
        or os.environ.get("RAILWAY_PROJECT_NAME")
    )


class Database:
    """Database connection manager."""

    def __init__(self, database_url: str, echo: bool = False) -> None:
        """Initialize database connection.

        Args:
            database_url: Database connection URL.
            echo: Enable SQL query logging.
        """
        self.database_url = database_url
        # Optimized connection pooling for high-frequency writes
        # pool_size: Base number of connections to maintain
        # max_overflow: Additional connections that can be created on demand
        # pool_timeout: Seconds to wait before giving up on getting a connection
        # pool_recycle: Recycle connections after this many seconds (prevent stale connections)
        # pool_pre_ping: Verify connections before using (prevents connection errors)
        # connect_args: Additional connection arguments for performance
        # Configure connection args and pool settings based on database type
        is_sqlite = "sqlite" in database_url
        is_postgres = "postgresql" in database_url or "postgres" in database_url
        
        connect_args = {}
        engine_kwargs = {
            "echo": echo,
        }
        
        if is_postgres:
            # PostgreSQL-specific connection arguments
            # Increased statement_timeout for backfill operations (5 minutes)
            connect_args = {
                "connect_timeout": 10,  # Connection timeout in seconds
                "application_name": "polytrader",  # Identify connections in pg_stat_activity
                "options": "-c statement_timeout=300000 -c lock_timeout=10000 -c idle_in_transaction_session_timeout=60000",  # 5 min statement, 10s lock, 60s idle-in-tx kill
                "keepalives": 1,
                "keepalives_idle": 60,
                "keepalives_interval": 10,
                "keepalives_count": 3,
            }
            # Connection pool limits - CONSERVATIVE for Railway PostgreSQL
            # Railway PostgreSQL Pro: ~50 max connections SHARED across ALL services
            # With 5-6 services, each service gets ~8 connections max
            # Configurable via env vars for tuning per-service
            sync_pool_size = int(os.environ.get("DB_SYNC_POOL_SIZE", DEFAULT_SYNC_POOL_SIZE))
            sync_max_overflow = int(os.environ.get("DB_SYNC_MAX_OVERFLOW", DEFAULT_SYNC_MAX_OVERFLOW))
            pool_recycle = get_settings().db_pool_recycle_seconds
            if "DB_POOL_RECYCLE_SECONDS" in os.environ:
                pool_recycle = int(os.environ["DB_POOL_RECYCLE_SECONDS"])

            pool_timeout = int(os.environ.get("DB_POOL_TIMEOUT", DEFAULT_POOL_TIMEOUT))
            engine_kwargs.update({
                "pool_pre_ping": True,  # Verify connections before using
                "pool_size": sync_pool_size,
                "max_overflow": sync_max_overflow,
                "pool_timeout": pool_timeout,  # Configurable via DB_POOL_TIMEOUT
                "pool_recycle": pool_recycle,  # Recycle before server idle timeout (Railway ~10–20 min)
            })
            logger.info(
                "postgres_sync_pool_configured",
                pool_size=sync_pool_size,
                max_overflow=sync_max_overflow,
            )
        elif is_sqlite:
            # SQLite-specific connection arguments
            connect_args = {
                "check_same_thread": False,  # Allow multi-threaded access
                "timeout": 30,  # Connection timeout in seconds
            }
            # SQLite uses NullPool, so pool settings don't apply
        
        engine_kwargs["connect_args"] = connect_args
        self.engine = create_engine(database_url, **engine_kwargs)
        
        # Fix: DB columns are TIMESTAMP WITHOUT TIME ZONE but all values are UTC.
        # psycopg2 returns naive datetimes for these columns. Register a connect
        # event that installs a custom adapter so all timestamps come back UTC-aware.
        if is_postgres:
            self._register_utc_timestamps(self.engine)
        self.SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
        )
        
        # Create async engine and session maker
        # Convert sync URL to async (postgresql:// -> postgresql+asyncpg://, sqlite:// -> sqlite+aiosqlite://)
        async_url = database_url
        if "postgresql://" in async_url:
            async_url = async_url.replace("postgresql://", "postgresql+asyncpg://")
        elif "sqlite:///" in async_url:
            async_url = async_url.replace("sqlite:///", "sqlite+aiosqlite:///")
        
        # Create async engine with similar settings
        async_engine_kwargs = {"echo": echo}
        if is_postgres:
            async_pool_size = int(os.environ.get("DB_ASYNC_POOL_SIZE", DEFAULT_ASYNC_POOL_SIZE))
            async_max_overflow = int(os.environ.get("DB_ASYNC_MAX_OVERFLOW", DEFAULT_ASYNC_MAX_OVERFLOW))
            pool_recycle = get_settings().db_pool_recycle_seconds
            if "DB_POOL_RECYCLE_SECONDS" in os.environ:
                pool_recycle = int(os.environ["DB_POOL_RECYCLE_SECONDS"])

            pool_timeout = int(os.environ.get("DB_POOL_TIMEOUT", DEFAULT_POOL_TIMEOUT))
            # asyncpg uses server_settings dict (not psycopg2's options string).
            # Override database-level idle_in_transaction_session_timeout (60s from
            # migration 087) with a higher value for async workloads where concurrent
            # tasks may legitimately idle while other tasks execute queries.
            async_idle_timeout = os.environ.get("DB_ASYNC_IDLE_IN_TX_TIMEOUT_MS", "300000")
            async_engine_kwargs.update({
                "pool_pre_ping": True,
                "pool_size": async_pool_size,
                "max_overflow": async_max_overflow,
                "pool_timeout": pool_timeout,  # Configurable via DB_POOL_TIMEOUT
                "pool_recycle": pool_recycle,  # Recycle before server idle timeout (Railway ~10–20 min)
                "connect_args": {
                    "server_settings": {
                        "statement_timeout": "300000",  # 5 min (matches sync engine)
                        "idle_in_transaction_session_timeout": async_idle_timeout,
                    },
                },
            })
            logger.info(
                "postgres_async_pool_configured",
                pool_size=async_pool_size,
                max_overflow=async_max_overflow,
            )
        
        self.async_engine = create_async_engine(async_url, **async_engine_kwargs)
        self.AsyncSessionLocal = async_sessionmaker(
            self.async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,  # Prevent unexpected flushes that could cause MissingGreenlet errors
        )
        
        # Initialize circuit breaker for database operations
        self.circuit_breaker = get_circuit_breaker(
            "database",
            config=CircuitBreakerConfig(
                failure_threshold=5,
                timeout_seconds=30,
                expected_exception=Exception,  # Catch all database exceptions
            ),
        )
        
        logger.info("database_initialized", url=self.get_safe_url())


    @staticmethod
    def _register_utc_timestamps(engine) -> None:
        """Register psycopg2 type casters so TIMESTAMP columns return UTC-aware datetimes.

        The database uses TIMESTAMP WITHOUT TIME ZONE columns but all stored
        values are implicitly UTC. psycopg2 returns naive datetimes for these
        columns. This method registers custom type casters on each new
        connection so that all TIMESTAMP and TIMESTAMPTZ values come back as
        timezone-aware UTC datetimes.
        """
        @event.listens_for(engine, "connect")
        def _on_connect(dbapi_conn, connection_record):
            try:
                import psycopg2.extensions

                utc_tz = _tz.utc

                def _cast_timestamp_utc(value, cursor):
                    if value is None:
                        return None
                    # Use psycopg2 built-in parser first
                    dt = psycopg2.extensions.PYDATETIME(value, cursor)
                    if dt is not None and dt.tzinfo is None:
                        dt = dt.replace(tzinfo=utc_tz)
                    return dt

                # OIDs: 1114 = TIMESTAMP, 1184 = TIMESTAMPTZ
                TIMESTAMP_OID = 1114
                TIMESTAMPTZ_OID = 1184

                timestamp_caster = psycopg2.extensions.new_type(
                    (TIMESTAMP_OID,), "TIMESTAMP_UTC", _cast_timestamp_utc
                )
                timestamptz_caster = psycopg2.extensions.new_type(
                    (TIMESTAMPTZ_OID,), "TIMESTAMPTZ_UTC", _cast_timestamp_utc
                )

                psycopg2.extensions.register_type(timestamp_caster, dbapi_conn)
                psycopg2.extensions.register_type(timestamptz_caster, dbapi_conn)
            except ImportError:
                pass  # Not using psycopg2 (e.g. in tests with SQLite)

    def get_safe_url(self) -> str:
        """Get database URL with credentials masked.

        Returns:
            Masked database URL.
        """
        if "@" in self.database_url and ":" in self.database_url.split("@")[0]:
            parts = self.database_url.split("@")
            if len(parts) == 2:
                user_pass = parts[0].split("://")[-1]
                if ":" in user_pass:
                    user = user_pass.split(":")[0]
                    scheme = self.database_url.split("://")[0]
                    return f"{scheme}://{user}:***@{parts[1]}"
        return self.database_url

    def get_pool_status(self) -> dict:
        """Get connection pool status and metrics.

        Returns:
            Dictionary with pool metrics.
        """
        pool = self.engine.pool
        return {
            "size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
            "utilization": pool.checkedout() / max(1, pool.size() + pool.overflow()),
            "max_overflow": getattr(pool, "_max_overflow", 0),
        }

    def get_async_pool_status(self) -> dict:
        """Get async connection pool status and metrics.

        Returns:
            Dictionary with async pool metrics.
        """
        pool = self.async_engine.pool
        return {
            "size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
            "utilization": pool.checkedout() / max(1, pool.size() + pool.overflow()),
            "max_overflow": getattr(pool, "_max_overflow", 0),
        }

    def verify_connection(self) -> bool:
        """Verify database connection is working.

        Returns:
            True if connection is successful, False otherwise.
        """
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("database_connection_verified")
            return True
        except OperationalError as e:
            logger.error("database_connection_failed", error=str(e), exc_info=True)
            return False

    @contextmanager
    def session(self) -> Generator[Session, None, None]:
        """Get database session context manager.

        Yields:
            SQLAlchemy session.

        Example:
            ```python
            with db.session() as session:
                market = session.query(MarketModel).first()
            ```
        """
        # Use circuit breaker to protect database operations; retry once on connection reset (root cause fix)
        
        def _create_session():
            try:
                return self.SessionLocal()
            except OperationalError as e:
                err_str = str(e).lower()
                if "connection" in err_str or "reset" in err_str or "peer" in err_str:
                    logger.debug("session_acquire_retry_connection_reset", error=str(e))
                    return self.SessionLocal()
                raise
        session = self.circuit_breaker.call(_create_session)
        try:
            yield session
            # Commit is also protected
            self.circuit_breaker.call(session.commit)
        except Exception as e:
            session.rollback()
            raise
        finally:
            session.close()

    @asynccontextmanager
    async def async_session(self) -> AsyncGenerator[AsyncSession, None]:
        """Get async database session context manager.

        Yields:
            SQLAlchemy async session.

        Example:
            ```python
            async with db.async_session() as session:
                result = await session.execute(select(MarketModel))
                markets = result.scalars().all()
            ```
        """
        session = self.AsyncSessionLocal()
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            raise
        finally:
            await session.close()

    @asynccontextmanager
    async def async_readonly_session(self) -> AsyncGenerator[AsyncSession, None]:
        """Get async session with AUTOCOMMIT isolation for read-only workloads.

        Eliminates idle-in-transaction timeouts in concurrent async scenarios
        by running each query as its own auto-committed micro-transaction.
        The connection is never in "idle in transaction" state between queries,
        so PostgreSQL's idle_in_transaction_session_timeout never triggers.

        Only use for pure read operations — writes will auto-commit individually
        without transactional atomicity.

        Implementation note: Must set AUTOCOMMIT on the raw connection BEFORE
        binding it to a session. Using session.connection() would trigger
        autobegin, making isolation_level changes impossible.

        Yields:
            SQLAlchemy async session in AUTOCOMMIT mode.
        """
        async with self.async_engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            session = AsyncSession(bind=conn, expire_on_commit=False, autoflush=False)
            try:
                yield session
            finally:
                await session.close()

    def create_tables(self) -> None:
        """Create all database tables."""
        from polytrader.data.storage.models import Base
        from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
        from sqlalchemy.dialects.postgresql import JSONB

        # For SQLite, replace JSONB with JSON in table metadata
        if "sqlite" in self.database_url:
            for table in Base.metadata.tables.values():
                for column in table.columns:
                    # Check if column type is JSONB and replace with JSON for SQLite
                    if isinstance(column.type, JSONB):
                        column.type = SQLiteJSON()

        Base.metadata.create_all(bind=self.engine)
        logger.info("database_tables_created")

    def drop_tables(self) -> None:
        """Drop all database tables (use with caution!)."""
        from polytrader.data.storage.models import Base

        Base.metadata.drop_all(bind=self.engine)
        logger.warning("database_tables_dropped")


def get_database(verify: bool = True, retry: bool = True, jitter: bool = True) -> Database:
    """Get or create the global database instance with retry logic.

    Args:
        verify: Whether to verify the connection works (default True).
        retry: Whether to retry on connection failure (default True).
        jitter: Whether to add random startup delay to stagger connections (default True).

    Returns:
        Database instance.

    Raises:
        OperationalError: If connection fails after all retries.
    """
    global _database
    if _database is None:
        settings = get_settings()
        delay = INITIAL_RETRY_DELAY_SECONDS
        last_error = None

        # Add random jitter to stagger service startups
        if jitter and _is_railway():
            jitter_delay = random.uniform(0, STARTUP_JITTER_MAX_SECONDS)
            logger.info("database_startup_jitter", delay_seconds=jitter_delay)
            time.sleep(jitter_delay)

        for attempt in range(1, MAX_CONNECTION_RETRIES + 1):
            try:
                logger.info(
                    "database_connection_attempt",
                    attempt=attempt,
                    max_attempts=MAX_CONNECTION_RETRIES,
                )
                # IMPORTANT: Never echo SQL on Railway - log rate limits (500/sec) get exceeded
                # Only echo in local development AND when not on Railway
                enable_echo = settings.is_development() and not _is_railway()
                db = Database(settings.database_url, echo=enable_echo)

                if verify:
                    if not db.verify_connection():
                        raise OperationalError(
                            "Connection verification failed", None, None
                        )

                _database = db
                logger.info(
                    "database_connection_established",
                    attempt=attempt,
                )
                return _database

            except (OperationalError, ConnectionError, TimeoutError) as e:
                last_error = e
                if not retry or attempt == MAX_CONNECTION_RETRIES:
                    # Extract host from database URL for diagnostics
                    db_host = "unknown"
                    try:
                        if "@" in settings.database_url:
                            db_host = settings.database_url.split("@")[-1].split("/")[0]
                    except (IndexError, AttributeError):
                        pass  # URL parsing failed, keep default "unknown"

                    logger.error(
                        "database_connection_failed_final",
                        attempt=attempt,
                        max_attempts=MAX_CONNECTION_RETRIES,
                        error=str(e),
                        database_host=db_host,
                        is_railway=_is_railway(),
                    )
                    raise

                logger.warning(
                    "database_connection_retry",
                    attempt=attempt,
                    delay_seconds=delay,
                    error=str(e),
                )
                time.sleep(delay)
                # Exponential backoff with cap
                delay = min(delay * 2, MAX_RETRY_DELAY_SECONDS)

        # Should not reach here, but just in case
        if last_error:
            raise last_error

    return _database


def get_engine():
    """Get the SQLAlchemy engine from the global database instance.

    Returns:
        SQLAlchemy Engine instance.
    """
    return get_database().engine
