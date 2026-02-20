#!/usr/bin/env python3
"""
Run migration 074 - Add signal audit columns.

Adds num_contributing_sources, is_single_trusted_source, and primary_source
columns to unified_signals table for easier querying of signal composition.

Usage:
    python3 scripts/run_migration_074.py
"""

import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from polytrader.data.storage.database import get_engine
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_migration_074():
    """Run migration 074 to add signal audit columns."""
    migration_file = Path(__file__).parent.parent / "migrations" / "074_add_signal_audit_columns.sql"

    if not migration_file.exists():
        logger.error(f"Migration file not found: {migration_file}")
        return False

    logger.info("Running migration 074: Add signal audit columns")

    try:
        # Read migration SQL
        with open(migration_file, "r") as f:
            sql = f.read()

        # Get database engine
        engine = get_engine()

        logger.info(f"Database: {engine.url}")

        # Split into individual statements
        statements = []
        current_statement = []
        for line in sql.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            current_statement.append(line)
            if stripped.endswith(";"):
                statement = "\n".join(current_statement).strip().rstrip(";")
                if statement:
                    statements.append(statement)
                current_statement = []

        # If there's a remaining statement without semicolon
        if current_statement:
            statement = "\n".join(current_statement).strip()
            if statement:
                statements.append(statement)

        logger.info(f"Executing {len(statements)} statements...")

        # Execute each statement
        with engine.begin() as conn:
            for i, statement in enumerate(statements, 1):
                try:
                    conn.execute(text(statement))
                    # Log based on statement type
                    if "ALTER TABLE" in statement.upper():
                        logger.info(f"  [{i}/{len(statements)}] Added column")
                    elif "CREATE INDEX" in statement.upper():
                        logger.info(f"  [{i}/{len(statements)}] Created index")
                    elif "UPDATE" in statement.upper():
                        logger.info(f"  [{i}/{len(statements)}] Backfilled data")
                    else:
                        logger.debug(f"  [{i}/{len(statements)}] Executed statement")
                except Exception as e:
                    error_str = str(e).lower()
                    if "already exists" in error_str or "duplicate" in error_str:
                        logger.debug(f"  [{i}/{len(statements)}] Object already exists (skipped)")
                    else:
                        logger.error(f"  [{i}/{len(statements)}] Failed: {str(e)}")
                        raise

        logger.info("Migration 074 completed successfully")
        return True

    except Exception as e:
        logger.error(f"Migration 074 failed: {str(e)}", exc_info=True)
        return False


if __name__ == "__main__":
    success = run_migration_074()
    sys.exit(0 if success else 1)
