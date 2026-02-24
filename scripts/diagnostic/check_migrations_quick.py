#!/usr/bin/env python3
"""Quick check of migration status - designed for Railway"""
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

with db.session() as session:
    result = session.execute(text("""
        SELECT filename, status
        FROM _migrations
        WHERE filename LIKE '%correlation%'
        ORDER BY filename
    """))

    print("Correlation Migrations:")
    for row in result:
        print(f"  {row.filename}: {row.status}")

    print()

    # Check constraint
    result = session.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.table_constraints
            WHERE table_name = 'portfolio_correlations'
            AND constraint_name = 'uq_portfolio_correlation'
        )
    """))

    constraint_exists = result.scalar()
    print(f"Constraint 'uq_portfolio_correlation' exists: {constraint_exists}")

    # Check fresh data
    result = session.execute(text("""
        SELECT
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '1 hour') as fresh_1h,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '24 hours') as fresh_24h,
            MAX(calculation_timestamp) as newest
        FROM portfolio_correlations
    """))

    row = result.fetchone()
    print(f"Fresh (1h): {row.fresh_1h}, Fresh (24h): {row.fresh_24h}")
    print(f"Newest: {row.newest}")
