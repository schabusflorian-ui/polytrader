"""
Database connection and session management.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig

logger = get_logger(__name__)

_database: Database | None = None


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
            connect_args = {
                "connect_timeout": 10,  # Connection timeout in seconds
                "application_name": "polytrader",  # Identify connections in pg_stat_activity
                "options": "-c statement_timeout=30000 -c lock_timeout=10000",  # Query timeouts
            }
            engine_kwargs.update({
                "pool_pre_ping": True,  # Verify connections before using
                "pool_size": 20,  # Increased for high-frequency writes
                "max_overflow": 40,  # More overflow for burst traffic
                "pool_timeout": 30,  # Wait up to 30 seconds for connection
                "pool_recycle": 3600,  # Recycle connections after 1 hour
            })
        elif is_sqlite:
            # SQLite-specific connection arguments
            connect_args = {
                "check_same_thread": False,  # Allow multi-threaded access
                "timeout": 30,  # Connection timeout in seconds
            }
            # SQLite uses NullPool, so pool settings don't apply
        
        engine_kwargs["connect_args"] = connect_args
        self.engine = create_engine(database_url, **engine_kwargs)
        self.SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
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
        # Use circuit breaker to protect database operations
        def _create_session():
            return self.SessionLocal()
        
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


def get_database() -> Database:
    """Get or create the global database instance.

    Returns:
        Database instance.
    """
    global _database
    if _database is None:
        settings = get_settings()
        _database = Database(settings.database_url, echo=settings.is_development())
    return _database
