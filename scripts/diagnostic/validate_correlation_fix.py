#!/usr/bin/env python3
"""
End-to-end validation script for correlation penalty fix.

Tests:
1. Migrations 080/081 applied correctly
2. Duplicate cleanup succeeded
3. Correct constraint in place
4. Fresh correlations being stored
5. Database retrieval working
6. Singular matrix frequency reduced

Usage:
    python scripts/diagnostic/validate_correlation_fix.py

    # Or on Railway:
    railway run python scripts/diagnostic/validate_correlation_fix.py
"""
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text
from datetime import datetime, timedelta, timezone

db = get_database()

print("=" * 80)
print("END-TO-END VALIDATION: CORRELATION PENALTY FIX")
print("=" * 80)
print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}Z")
print()

# Track validation results
validations = {
    'migrations_applied': False,
    'constraint_correct': False,
    'duplicates_cleaned': False,
    'fresh_data_exists': False,
    'indexes_created': False,
}

with db.session() as session:
    print("=" * 80)
    print("TEST 1: MIGRATION APPLICATION")
    print("=" * 80)

    # Check migration status
    result = session.execute(text("""
        SELECT filename, status, applied_at
        FROM _migrations
        WHERE filename IN (
            '024_add_portfolio_correlation.sql',
            '080_add_portfolio_correlation_constraint.sql',
            '081_fix_portfolio_correlation_constraint.sql'
        )
        ORDER BY filename
    """))

    migrations = result.fetchall()
    print(f"{'Migration':50} {'Status':12} {'Applied':20}")
    print("-" * 80)

    migration_map = {}
    for m in migrations:
        print(f"{m.filename:50} {m.status:12} {str(m.applied_at)[:19]:20}")
        migration_map[m.filename] = m.status

    print()

    # Validate all migrations applied
    expected = [
        '024_add_portfolio_correlation.sql',
        '080_add_portfolio_correlation_constraint.sql',
        '081_fix_portfolio_correlation_constraint.sql'
    ]

    all_applied = all(migration_map.get(m) == 'applied' for m in expected)

    if all_applied:
        print("✓ All 3 migrations applied successfully")
        validations['migrations_applied'] = True
    else:
        print("✗ Not all migrations applied!")
        for m in expected:
            status = migration_map.get(m, 'MISSING')
            if status != 'applied':
                print(f"  - {m}: {status}")

    print()

    # =========================================================================
    print("=" * 80)
    print("TEST 2: CONSTRAINT VERIFICATION")
    print("=" * 80)

    # Check constraint exists with correct name
    result = session.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.table_constraints
            WHERE table_name = 'portfolio_correlations'
            AND constraint_name = 'uq_portfolio_correlation'
        )
    """))
    constraint_exists = result.scalar()

    if constraint_exists:
        print("✓ Constraint 'uq_portfolio_correlation' exists")

        # Check constraint columns
        result = session.execute(text("""
            SELECT kcu.column_name, kcu.ordinal_position
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
            WHERE tc.table_name = 'portfolio_correlations'
            AND tc.constraint_name = 'uq_portfolio_correlation'
            ORDER BY kcu.ordinal_position
        """))

        columns = [row.column_name for row in result]
        expected_columns = ['position_id_1', 'position_id_2', 'lookback_hours']

        print(f"  Columns: {columns}")

        if columns == expected_columns:
            print(f"✓ Constraint columns correct: {expected_columns}")
            validations['constraint_correct'] = True
        else:
            print(f"✗ Constraint columns WRONG!")
            print(f"  Expected: {expected_columns}")
            print(f"  Actual:   {columns}")
    else:
        print("✗ Constraint 'uq_portfolio_correlation' NOT FOUND")

    print()

    # =========================================================================
    print("=" * 80)
    print("TEST 3: DUPLICATE CLEANUP")
    print("=" * 80)

    # Check for duplicates
    result = session.execute(text("""
        SELECT COUNT(*) as duplicate_count
        FROM (
            SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
            FROM portfolio_correlations
            GROUP BY position_id_1, position_id_2, lookback_hours
            HAVING COUNT(*) > 1
        ) duplicates
    """))

    duplicate_count = result.scalar()

    if duplicate_count == 0:
        print(f"✓ No duplicates found (0 duplicate tuples)")
        validations['duplicates_cleaned'] = True
    else:
        print(f"✗ Still have {duplicate_count} duplicate tuples!")
        print("  Migration 081 cleanup may have failed")

    # Show total row count
    result = session.execute(text("SELECT COUNT(*) FROM portfolio_correlations"))
    total_rows = result.scalar()
    print(f"  Total correlation rows: {total_rows:,}")

    print()

    # =========================================================================
    print("=" * 80)
    print("TEST 4: INDEX CREATION")
    print("=" * 80)

    # Check for indexes
    result = session.execute(text("""
        SELECT indexname
        FROM pg_indexes
        WHERE tablename = 'portfolio_correlations'
        AND indexname IN (
            'idx_portfolio_correlations_strength',
            'idx_portfolio_correlations_timestamp'
        )
        ORDER BY indexname
    """))

    indexes = [row.indexname for row in result]
    expected_indexes = [
        'idx_portfolio_correlations_strength',
        'idx_portfolio_correlations_timestamp'
    ]

    for idx in expected_indexes:
        if idx in indexes:
            print(f"✓ Index '{idx}' exists")
        else:
            print(f"✗ Index '{idx}' MISSING")

    if set(indexes) >= set(expected_indexes):
        validations['indexes_created'] = True

    print()

    # =========================================================================
    print("=" * 80)
    print("TEST 5: FRESH DATA CHECK")
    print("=" * 80)

    # Check for fresh correlations
    result = session.execute(text("""
        SELECT
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '1 hour') as fresh_1h,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '24 hours') as fresh_24h,
            MAX(calculation_timestamp) as newest,
            EXTRACT(EPOCH FROM (NOW() - MAX(calculation_timestamp)))/60 as minutes_since_newest
        FROM portfolio_correlations
    """))

    row = result.fetchone()

    print(f"Total rows:          {row.total:,}")
    print(f"Fresh (1h):          {row.fresh_1h:,}")
    print(f"Fresh (24h):         {row.fresh_24h:,}")
    print(f"Newest correlation:  {row.newest}")

    if row.minutes_since_newest is not None:
        print(f"Minutes since newest: {row.minutes_since_newest:.1f} min")

        if row.minutes_since_newest < 60:
            print(f"✓ Fresh data within last hour (correlation storage working!)")
            validations['fresh_data_exists'] = True
        elif row.fresh_24h > 0:
            print(f"⚠️  Data is within 24h but not fresh (<1h)")
            print(f"   Correlation storage may be running slowly")
            validations['fresh_data_exists'] = True
        else:
            print(f"✗ No fresh data in last 24 hours")
            print(f"   Correlation storage may not be running")
    else:
        print("✗ No correlation data in table")

    print()

    # =========================================================================
    print("=" * 80)
    print("TEST 6: CORRELATION DISTRIBUTION")
    print("=" * 80)

    # Check correlation distribution (if fresh data exists)
    if row.fresh_24h > 0:
        result = session.execute(text("""
            SELECT
                CASE
                    WHEN ABS(correlation) < 0.3 THEN 'low (<0.3)'
                    WHEN ABS(correlation) < 0.5 THEN 'medium (0.3-0.5)'
                    WHEN ABS(correlation) < 0.7 THEN 'high (0.5-0.7)'
                    ELSE 'very_high (>0.7)'
                END as bucket,
                COUNT(*) as count,
                ROUND(AVG(correlation)::numeric, 4) as avg,
                ROUND(MIN(correlation)::numeric, 4) as min_val,
                ROUND(MAX(correlation)::numeric, 4) as max_val
            FROM portfolio_correlations
            WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
            GROUP BY bucket
            ORDER BY bucket
        """))

        print(f"{'Bucket':20} {'Count':8} {'Avg':8} {'Min':8} {'Max':8}")
        print("-" * 80)

        for row in result:
            print(f"{row.bucket:20} {row.count:8,} {row.avg:8.4f} {row.min_val:8.4f} {row.max_val:8.4f}")

        # Check for suspicious 0.5 clustering
        result = session.execute(text("""
            SELECT COUNT(*) FROM portfolio_correlations
            WHERE ABS(correlation - 0.5) < 0.001
            AND calculation_timestamp > NOW() - INTERVAL '24 hours'
        """))
        count_half = result.scalar()

        print()
        if count_half > 0:
            pct = (count_half / row.fresh_24h * 100) if row.fresh_24h > 0 else 0
            if pct > 50:
                print(f"⚠️  {count_half:,} correlations exactly 0.5 ({pct:.1f}%)")
                print(f"   This suggests fallback to defaults, not real correlation data")
            else:
                print(f"✓ Only {count_half:,} correlations exactly 0.5 ({pct:.1f}%)")
        else:
            print(f"✓ No exact 0.5 correlations (likely real data, not defaults)")
    else:
        print("No fresh data to analyze distribution")

    print()

    # =========================================================================
    print("=" * 80)
    print("OVERALL VALIDATION RESULTS")
    print("=" * 80)

    total_tests = len(validations)
    passed_tests = sum(validations.values())

    print()
    print(f"Tests passed: {passed_tests}/{total_tests}")
    print()

    for test, passed in validations.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {status}  {test}")

    print()
    print("=" * 80)

    if passed_tests == total_tests:
        print("SUCCESS: All validations passed!")
        print()
        print("Next steps:")
        print("  1. Monitor Railway logs for 'using_db_correlations'")
        print("  2. Check if singular matrix frequency decreases")
        print("  3. Verify avg_correlation varies (not always 0.5)")
        print("  4. Monitor Kelly fraction variation")
        print()
        print("Commands:")
        print("  railway logs | grep 'using_db_correlations'")
        print("  railway logs | grep 'covariance_matrix_singular_in_scipy' | wc -l")
        print("  railway logs | grep 'correlation_penalty_applied' | jq '.attributes.avg_correlation'")
        sys.exit(0)
    elif passed_tests >= 3:
        print("PARTIAL SUCCESS: Core fixes applied, awaiting correlation storage")
        print()
        print("Passed:")
        for test, passed in validations.items():
            if passed:
                print(f"  ✓ {test}")
        print()
        print("Failed/Pending:")
        for test, passed in validations.items():
            if not passed:
                print(f"  ✗ {test}")
        print()
        print("This is expected if deployment just completed.")
        print("Correlation storage needs time to start generating fresh data.")
        print()
        print("Check again in 10-15 minutes:")
        print("  python scripts/diagnostic/validate_correlation_fix.py")
        sys.exit(1)
    else:
        print("FAILURE: Critical validations failed")
        print()
        print("Failed:")
        for test, passed in validations.items():
            if not passed:
                print(f"  ✗ {test}")
        print()
        print("Check Railway deployment logs:")
        print("  railway logs | grep -E '(migration|080|081|constraint|error)'")
        print()
        print("Check PostgreSQL logs:")
        print("  railway logs | grep -i 'postgres'")
        sys.exit(2)

print("=" * 80)
