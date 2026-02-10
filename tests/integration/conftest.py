"""
Shared fixtures and configuration for integration tests.
"""

import pytest
from sqlalchemy import create_engine
from polytrader.data.storage import get_database


def _can_create_all_tables_in_sqlite() -> bool:
    """Check if we can create all tables in SQLite.

    Some tables use PostgreSQL-specific types (ARRAY, JSONB) that SQLite doesn't support.
    This function tries to create all tables and returns False if it fails.
    """
    try:
        from polytrader.data.storage.models import Base
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        return True
    except Exception:
        return False


def _has_postgres_available() -> bool:
    """Check if PostgreSQL database is available for testing.

    Attempts to connect to the database configured in the application.
    Returns True if PostgreSQL is available, False otherwise.
    """
    try:
        from polytrader.data.storage import get_database
        db = get_database()
        # Check if using PostgreSQL
        if 'postgresql' in str(db.database_url):
            # Try to connect
            with db.engine.connect() as conn:
                return True
        return False
    except Exception:
        return False


# Shared marker for tests that need PostgreSQL-compatible database
# Now checks if PostgreSQL is actually available, not just if SQLite can handle schema
requires_postgres_compatible_db = pytest.mark.skipif(
    not _has_postgres_available(),
    reason="PostgreSQL database required for integration tests (schema uses ARRAY/JSONB types)"
)


@pytest.fixture
def test_database():
    """Provide real database connection for integration tests.

    Uses the actual configured database (PostgreSQL in production/staging).
    Tests should clean up their own data in teardown.
    """
    db = get_database()
    yield db
    # Database cleanup happens in individual tests
