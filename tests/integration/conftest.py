"""
Shared fixtures and configuration for integration tests.
"""

import pytest
from sqlalchemy import create_engine

from polytrader.data.storage.models import Base


def _can_create_all_tables_in_sqlite() -> bool:
    """Check if we can create all tables in SQLite.
    
    Some tables use PostgreSQL-specific types (ARRAY, JSONB) that SQLite doesn't support.
    This function tries to create all tables and returns False if it fails.
    """
    try:
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        return True
    except Exception:
        return False


# Shared marker for tests that need PostgreSQL-compatible database
requires_postgres_compatible_db = pytest.mark.skipif(
    not _can_create_all_tables_in_sqlite(),
    reason="Schema uses PostgreSQL-specific types (ARRAY/JSONB) not supported by SQLite"
)
