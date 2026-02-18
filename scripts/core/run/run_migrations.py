#!/usr/bin/env python3
"""
Run database migrations.

Supports both PostgreSQL and SQLite databases.
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.config import get_settings
from polytrader.data.storage import Database, get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_migration_sql(database: Database, migration_file: Path) -> bool:
    """Run a migration SQL file.
    
    Args:
        database: Database instance.
        migration_file: Path to migration SQL file.
    
    Returns:
        True if successful, False otherwise.
    """
    try:
        with open(migration_file, "r") as f:
            sql = f.read()
        
        # Adapt SQL for SQLite if needed
        if "sqlite" in database.database_url.lower():
            # Replace PostgreSQL-specific syntax
            sql = sql.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
            sql = sql.replace("JSONB", "JSON")
            sql = sql.replace("TIMESTAMP WITH TIME ZONE", "TIMESTAMP")
            sql = sql.replace("TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            # Remove COMMENT ON statements (not supported in SQLite)
            lines = sql.split("\n")
            sql = "\n".join([line for line in lines if not line.strip().startswith("COMMENT ON")])
            # Remove IF NOT EXISTS from CREATE INDEX (SQLite doesn't support it in all versions)
            sql = sql.replace("CREATE INDEX IF NOT EXISTS", "CREATE INDEX")
            sql = sql.replace("CREATE UNIQUE INDEX IF NOT EXISTS", "CREATE UNIQUE INDEX")
        
        # Execute migration
        from sqlalchemy import text
        
        # For SQLite, we need to handle IF NOT EXISTS differently
        if "sqlite" in database.database_url.lower():
            # Remove IF NOT EXISTS from CREATE INDEX for SQLite
            sql_for_exec = sql.replace("CREATE INDEX IF NOT EXISTS", "CREATE INDEX")
            sql_for_exec = sql_for_exec.replace("CREATE UNIQUE INDEX IF NOT EXISTS", "CREATE UNIQUE INDEX")
        else:
            sql_for_exec = sql
        
        # Split into statements (handle multi-line CREATE TABLE)
        # First, remove comments
        lines = sql_for_exec.split("\n")
        sql_clean = "\n".join([line for line in lines if not line.strip().startswith("--")])
        
        # Split by semicolon, but preserve multi-line statements
        statements = []
        current_statement = []
        for line in sql_clean.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            current_statement.append(line)
            if stripped.endswith(";"):
                statement = "\n".join(current_statement).strip()
                if statement and not statement.startswith("COMMENT"):
                    statements.append(statement.rstrip(";"))
                current_statement = []
        
        # If there's a remaining statement without semicolon
        if current_statement:
            statement = "\n".join(current_statement).strip()
            if statement and not statement.startswith("COMMENT"):
                statements.append(statement)
        
        # Execute CREATE TABLE statements first, then indexes
        create_table_statements = [s for s in statements if "CREATE TABLE" in s.upper()]
        create_index_statements = [s for s in statements if ("CREATE INDEX" in s.upper() or "CREATE UNIQUE" in s.upper()) and "CREATE TABLE" not in s.upper()]
        
        # For SQLite, we need to commit tables before creating indexes
        if "sqlite" in database.database_url.lower():
            # Create tables in one transaction
            with database.engine.begin() as conn:
                for statement in create_table_statements:
                    try:
                        conn.execute(text(statement))
                        logger.debug(f"Created table: {statement[:50]}...")
                    except Exception as e:
                        error_str = str(e).lower()
                        if "already exists" in error_str or "duplicate" in error_str:
                            logger.debug(f"Table already exists: {statement[:50]}...")
                        else:
                            raise
            
            # Create indexes in separate transaction (after tables are committed)
            with database.engine.begin() as conn:
                for statement in create_index_statements:
                    try:
                        conn.execute(text(statement))
                        logger.debug(f"Created index: {statement[:50]}...")
                    except Exception as e:
                        error_str = str(e).lower()
                        if "already exists" in error_str or "duplicate" in error_str:
                            logger.debug(f"Index already exists: {statement[:50]}...")
                        else:
                            raise
        else:
            # For PostgreSQL, can do everything in one transaction
            with database.engine.begin() as conn:
                # Create tables
                for statement in create_table_statements:
                    try:
                        conn.execute(text(statement))
                    except Exception as e:
                        error_str = str(e).lower()
                        if "already exists" in error_str or "duplicate" in error_str:
                            logger.debug(f"Table already exists: {statement[:50]}...")
                        else:
                            raise
                
                # Create indexes
                for statement in create_index_statements:
                    try:
                        conn.execute(text(statement))
                    except Exception as e:
                        error_str = str(e).lower()
                        if "already exists" in error_str or "duplicate" in error_str:
                            logger.debug(f"Index already exists: {statement[:50]}...")
                        else:
                            raise
        
        logger.info(f"Migration applied: {migration_file.name}")
        return True
    except Exception as e:
        logger.error(f"Migration failed: {migration_file.name}", error=str(e))
        return False


def main():
    """Run all pending migrations."""
    # Get database from settings or environment
    database_url = os.getenv("DATABASE_URL") or os.getenv("TEST_DATABASE_URL")
    if not database_url:
        try:
            settings = get_settings()
            database_url = settings.database_url
        except Exception as e:
            logger.warning(f"Could not load settings: {e}. Using default test database.")
            database_url = "sqlite:///./test_migrations.db"
    
    if not database_url:
        logger.error("No database URL found. Set DATABASE_URL or TEST_DATABASE_URL environment variable.")
        sys.exit(1)
    
    database = Database(database_url)
    
    # Find migration files (migrations are at project root)
    # Path: scripts/core/run/run_migrations.py -> need to go up 3 levels to reach root
    migrations_dir = Path(__file__).resolve().parents[3] / "migrations"
    migration_files = sorted([
        migrations_dir / "007_add_strategy_state.sql",
        migrations_dir / "008_add_alt_data_tables.sql",
        migrations_dir / "040_insider_detection_v2_no_timescale.sql",
        migrations_dir / "067_add_phase2_factor_columns.sql",
    ])
    
    logger.info(f"Running migrations on: {database.get_safe_url()}")
    
    success_count = 0
    for migration_file in migration_files:
        if migration_file.exists():
            if run_migration_sql(database, migration_file):
                success_count += 1
        else:
            logger.warning(f"Migration file not found: {migration_file}")
    
    logger.info(f"Migrations completed: {success_count}/{len(migration_files)} successful")
    
    if success_count == len(migration_files):
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
