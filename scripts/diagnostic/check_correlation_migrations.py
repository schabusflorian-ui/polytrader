#!/usr/bin/env python3
"""
Diagnostic script to verify portfolio_correlations migrations.

Checks:
- Migration application status (024, 080, 081)
- Constraint existence
- Table structure
"""
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("PORTFOLIO CORRELATIONS MIGRATION CHECK")
print("=" * 80)
print()

with db.session() as session:
    # 1. Check migration application status
    print("MIGRATION STATUS")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            filename,
            status,
            applied_at,
            EXTRACT(EPOCH FROM AGE(NOW(), applied_at))/3600 as hours_since_applied
        FROM _migrations
        WHERE filename LIKE '%correlation%'
        ORDER BY filename
    """))

    migrations = result.fetchall()
    if migrations:
        print(f"{'Migration':50} {'Status':12} {'Applied':20} {'Hours Ago':12}")
        print("-" * 80)
        for m in migrations:
            hours = f"{m.hours_since_applied:.1f}h" if m.hours_since_applied else "N/A"
            print(f"{m.filename:50} {m.status:12} {str(m.applied_at)[:19]:20} {hours:12}")

        # Check for expected migrations
        expected = [
            '024_add_portfolio_correlation.sql',
            '080_add_portfolio_correlation_constraint.sql',
            '081_fix_portfolio_correlation_constraint.sql'
        ]
        found = [m.filename for m in migrations]

        print()
        for exp in expected:
            if exp in found:
                print(f"✓ {exp}")
            else:
                print(f"✗ {exp} - MISSING!")

    else:
        print("✗ No correlation-related migrations found!")

    print()

    # 2. Verify constraint exists
    print("CONSTRAINT VERIFICATION")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            constraint_name,
            constraint_type
        FROM information_schema.table_constraints
        WHERE table_name = 'portfolio_correlations'
        ORDER BY constraint_name
    """))

    constraints = result.fetchall()
    if constraints:
        for c in constraints:
            print(f"  {c.constraint_type:15} {c.constraint_name}")

        # Check for specific constraint
        constraint_names = [c.constraint_name for c in constraints]
        if 'uq_portfolio_correlation' in constraint_names:
            print()
            print("✓ Unique constraint 'uq_portfolio_correlation' exists")
        else:
            print()
            print("✗ Expected constraint 'uq_portfolio_correlation' NOT FOUND")
            print("  Migration 080/081 may not have been applied")

    else:
        print("✗ No constraints found on portfolio_correlations table")

    print()

    # 3. Check constraint columns
    print("CONSTRAINT COLUMNS")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            tc.constraint_name,
            kcu.column_name,
            kcu.ordinal_position
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
        WHERE tc.table_name = 'portfolio_correlations'
        AND tc.constraint_type = 'UNIQUE'
        ORDER BY tc.constraint_name, kcu.ordinal_position
    """))

    cols = result.fetchall()
    if cols:
        current_constraint = None
        for col in cols:
            if col.constraint_name != current_constraint:
                current_constraint = col.constraint_name
                print(f"\n{col.constraint_name}:")
            print(f"  [{col.ordinal_position}] {col.column_name}")

        # Expected columns for uq_portfolio_correlation
        expected_cols = ['position_id_1', 'position_id_2', 'lookback_hours']
        actual_cols = [c.column_name for c in cols if c.constraint_name == 'uq_portfolio_correlation']

        print()
        if set(actual_cols) == set(expected_cols):
            print(f"✓ Constraint columns match expected: {expected_cols}")
        else:
            print(f"⚠️  Constraint columns mismatch!")
            print(f"   Expected: {expected_cols}")
            print(f"   Actual:   {actual_cols}")

    else:
        print("No unique constraints found")

    print()

    # 4. Table structure check
    print("TABLE STRUCTURE")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            column_name,
            data_type,
            is_nullable,
            column_default
        FROM information_schema.columns
        WHERE table_schema = 'public'
        AND table_name = 'portfolio_correlations'
        ORDER BY ordinal_position
    """))

    columns = result.fetchall()
    if columns:
        print(f"{'Column':30} {'Type':20} {'Nullable':10} {'Default':20}")
        print("-" * 80)
        for col in columns:
            default = str(col.column_default)[:18] if col.column_default else ''
            print(f"{col.column_name:30} {col.data_type:20} {col.is_nullable:10} {default:20}")

        print()
        print(f"✓ Table has {len(columns)} columns")

    print()

    # 5. Index check
    print("INDEXES")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            indexname,
            indexdef
        FROM pg_indexes
        WHERE tablename = 'portfolio_correlations'
        ORDER BY indexname
    """))

    indexes = result.fetchall()
    if indexes:
        for idx in indexes:
            print(f"  {idx.indexname}")
            print(f"    {idx.indexdef}")
            print()
    else:
        print("No indexes found")

    print()

    # 6. Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)

    # Re-query for summary
    result = session.execute(text("""
        SELECT COUNT(*) FROM _migrations
        WHERE filename LIKE '%correlation%' AND status = 'applied'
    """))
    applied_count = result.scalar()

    result = session.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.table_constraints
            WHERE table_name = 'portfolio_correlations'
            AND constraint_name = 'uq_portfolio_correlation'
        )
    """))
    constraint_exists = result.scalar()

    if applied_count >= 3 and constraint_exists:
        print("✓ All migrations applied successfully")
        print("✓ Unique constraint properly configured")
        print()
        print("Database schema is correct. If correlations are missing,")
        print("the issue is with data population, not schema.")
    elif applied_count < 3:
        print(f"⚠️  Only {applied_count}/3 migrations applied")
        print("   Run pending migrations to fix schema")
    elif not constraint_exists:
        print("⚠️  Constraint missing despite migrations applied")
        print("   Migration may have failed. Check PostgreSQL logs")

print()
print("=" * 80)
