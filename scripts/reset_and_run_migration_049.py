#!/usr/bin/env python3
"""
Reset agent tables and run migration 049.

This script drops existing agent autonomy tables (from previous orphaned work)
and creates new ones with the correct schema from migration 049.

WARNING: This will delete all existing agent data!

Usage:
    python3 scripts/reset_and_run_migration_049.py --confirm
"""

import argparse
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from polytrader.data.storage.database import get_engine
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# Tables to drop (from previous implementation)
TABLES_TO_DROP = [
    "circuit_breaker_events",
    "agent_deployment_history",
    "agent_learning_events",
    "agent_regime_transitions",
    "live_performance_snapshots",
    "agent_strategy_parameters",
    "agent_deployment_state",
]


def drop_agent_tables():
    """Drop existing agent tables."""
    engine = get_engine()

    logger.info("Dropping existing agent tables...")

    with engine.begin() as conn:
        for table in TABLES_TO_DROP:
            try:
                conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
                logger.info(f"  Dropped table: {table}")
            except Exception as e:
                logger.warning(f"  Could not drop {table}: {str(e)}")

    logger.info("All agent tables dropped")


def run_migration_049():
    """Run migration 049 to create agent autonomy tables."""
    migration_file = Path(__file__).parent.parent / "migrations" / "049_add_agent_autonomy_tables.sql"

    if not migration_file.exists():
        logger.error(f"Migration file not found: {migration_file}")
        return False

    logger.info("Running migration 049: Add agent autonomy tables")

    try:
        # Read migration SQL
        with open(migration_file, "r") as f:
            sql = f.read()

        # Get database engine
        engine = get_engine()

        # Split into individual statements (handle dollar-quoted strings)
        statements = []
        current_statement = []
        in_dollar_quote = False
        dollar_quote_tag = None

        for line in sql.split("\n"):
            stripped = line.strip()

            # Skip comments outside of dollar quotes
            if not in_dollar_quote and stripped.startswith("--"):
                continue

            # Track dollar-quoted strings
            if "$$" in line:
                if not in_dollar_quote:
                    # Starting dollar quote
                    in_dollar_quote = True
                    # Extract tag if exists (e.g., $tag$)
                    if line.count("$$") == 1:
                        dollar_quote_tag = "$$"
                    else:
                        # Both start and end on same line
                        in_dollar_quote = False
                        dollar_quote_tag = None
                else:
                    # Ending dollar quote
                    in_dollar_quote = False
                    dollar_quote_tag = None

            if stripped:
                current_statement.append(line)

            # End of statement (if not in dollar quote and ends with semicolon)
            if not in_dollar_quote and stripped.endswith(";"):
                statement = "\n".join(current_statement).strip().rstrip(";")
                if statement and not statement.startswith("COMMENT"):
                    statements.append(statement)
                current_statement = []

        # If there's a remaining statement without semicolon
        if current_statement:
            statement = "\n".join(current_statement).strip()
            if statement and not statement.startswith("COMMENT"):
                statements.append(statement)

        logger.info(f"Executing {len(statements)} statements...")

        # Execute each statement
        with engine.begin() as conn:
            for i, statement in enumerate(statements, 1):
                try:
                    conn.execute(text(statement))
                    # Extract table name for logging
                    if "CREATE TABLE" in statement.upper():
                        table_name = statement.split("CREATE TABLE IF NOT EXISTS")[1].split("(")[0].strip()
                        logger.info(f"  [{i}/{len(statements)}] Created table: {table_name}")
                    elif "CREATE INDEX" in statement.upper():
                        logger.debug(f"  [{i}/{len(statements)}] Created index")
                    elif "CREATE TRIGGER" in statement.upper():
                        logger.debug(f"  [{i}/{len(statements)}] Created trigger")
                except Exception as e:
                    error_str = str(e).lower()
                    if "already exists" in error_str or "duplicate" in error_str:
                        logger.debug(f"  [{i}/{len(statements)}] Object already exists (skipped)")
                    else:
                        logger.error(f"  [{i}/{len(statements)}] Failed: {str(e)}")
                        raise

        logger.info("Migration 049 completed successfully")
        return True

    except Exception as e:
        logger.error(f"Migration 049 failed: {str(e)}", exc_info=True)
        return False


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Reset and run migration 049")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm that you want to drop existing agent tables",
    )
    args = parser.parse_args()

    if not args.confirm:
        print("\n⚠️  WARNING: This will delete all existing agent data!")
        print("Tables to be dropped:")
        for table in TABLES_TO_DROP:
            print(f"  - {table}")
        print("\nTo proceed, run with --confirm flag:")
        print("  python3 scripts/reset_and_run_migration_049.py --confirm\n")
        sys.exit(1)

    logger.info("=" * 80)
    logger.info("RESETTING AGENT TABLES AND RUNNING MIGRATION 049")
    logger.info("=" * 80)

    # Step 1: Drop existing tables
    drop_agent_tables()

    # Step 2: Run migration 049
    success = run_migration_049()

    logger.info("=" * 80)
    if success:
        logger.info("✅ Migration completed successfully")
        logger.info("=" * 80)
        sys.exit(0)
    else:
        logger.error("❌ Migration failed")
        logger.info("=" * 80)
        sys.exit(1)


if __name__ == "__main__":
    main()
