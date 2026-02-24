#!/usr/bin/env python3
"""
Run Phase 1 Database Cleanup via Python.

This script connects to the PostgreSQL database and executes the Phase 1 cleanup:
1. Kill idle-in-transaction connections older than 5 minutes
2. Run VACUUM ANALYZE on key tables
3. Report metrics (dead rows, cache hit rate, connection pool)

Usage:
    python scripts/maintenance/run_phase1.py
"""

import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from polytrader.data.storage.database import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def run_phase1():
    """Execute Phase 1 database cleanup."""

    logger.info("phase1_starting", message="Phase 1: Database Cleanup - Starting")

    db = get_database()

    # Read SQL file
    sql_file = project_root / "scripts" / "maintenance" / "phase1_database_cleanup.sql"
    with open(sql_file, 'r') as f:
        sql_content = f.read()

    # Execute SQL directly
    with db.engine.begin() as conn:
        # Split by semicolons and execute each statement
        statements = sql_content.split(';')

        for i, statement in enumerate(statements):
            statement = statement.strip()
            if not statement or statement.startswith('\\echo'):
                # Skip empty statements and psql meta-commands
                continue

            # Replace psql meta-commands with SQL equivalents or skip them
            if statement.startswith('\\'):
                logger.debug("skipping_psql_meta_command", statement=statement[:50])
                continue

            try:
                logger.info("executing_statement", statement_num=i+1, statement=statement[:100])
                result = conn.execute(statement)

                # Try to fetch results if available
                try:
                    if result.returns_rows:
                        rows = result.fetchall()
                        if rows:
                            logger.info("statement_results", rows=len(rows), first_row=str(rows[0]) if rows else None)
                            for row in rows:
                                print(f"  {row}")
                except Exception as e:
                    logger.debug("no_results_to_fetch", error=str(e))

            except Exception as e:
                logger.error("statement_failed", statement=statement[:100], error=str(e))
                # Continue with next statement

    logger.info("phase1_complete", message="Phase 1: Database Cleanup - Complete")


if __name__ == "__main__":
    try:
        run_phase1()
        print("\n✅ Phase 1 complete! Run verify_database_health.sql to check results.")
    except Exception as e:
        logger.error("phase1_failed", error=str(e), exc_info=True)
        print(f"\n❌ Phase 1 failed: {e}")
        sys.exit(1)
