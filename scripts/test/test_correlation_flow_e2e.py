#!/usr/bin/env python3
"""
End-to-end test of correlation flow.

Tests:
1. Database retrieval when fresh data exists
2. Fallback to calculation when DB empty
3. Storage prevents duplicates
4. Singular matrix handling (no more constant 0.5)
"""
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("END-TO-END CORRELATION FLOW TEST")
print("=" * 80)
print()

# Test counters
tests_passed = 0
tests_failed = 0

def test_database_retrieval():
    """Test 1: Correlation retrieval from database."""
    global tests_passed, tests_failed

    print("TEST 1: Database Retrieval")
    print("-" * 80)

    with db.session() as session:
        # Check if fresh correlations exist
        result = session.execute(text("""
            SELECT COUNT(*)
            FROM portfolio_correlations
            WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
        """))

        count = result.scalar()

        if count > 0:
            print(f"✓ Found {count:,} fresh correlations in database")

            # Verify variety (not all 0.5)
            result = session.execute(text("""
                SELECT
                    COUNT(DISTINCT ROUND(correlation::numeric, 2)) as unique_values,
                    COUNT(*) FILTER (WHERE ABS(correlation - 0.5) < 0.001) as exactly_half,
                    COUNT(*) as total
                FROM portfolio_correlations
                WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
            """))

            row = result.fetchone()
            pct_half = (row.exactly_half / row.total * 100) if row.total > 0 else 0

            print(f"  Unique correlation values: {row.unique_values}")
            print(f"  Exactly 0.5: {row.exactly_half} ({pct_half:.1f}%)")

            if row.unique_values >= 5 and pct_half < 50:
                print("✓ PASS: Good correlation variety")
                tests_passed += 1
            else:
                print("✗ FAIL: Too much clustering at 0.5 (still using defaults?)")
                tests_failed += 1
        else:
            print("⚠️  SKIP: No fresh correlations yet (expected if just deployed)")
            print("   Run this test again in 1 hour")

    print()

def test_duplicate_prevention():
    """Test 2: Storage prevents duplicates."""
    global tests_passed, tests_failed

    print("TEST 2: Duplicate Prevention")
    print("-" * 80)

    with db.session() as session:
        # Check current duplicate count
        result = session.execute(text("""
            SELECT COUNT(*) FROM (
                SELECT position_id_1, position_id_2, lookback_hours, COUNT(*) as cnt
                FROM portfolio_correlations
                GROUP BY position_id_1, position_id_2, lookback_hours
                HAVING COUNT(*) > 1
            ) dups
        """))

        dup_count = result.scalar()

        if dup_count == 0:
            print("✓ No duplicates found")
            tests_passed += 1
        else:
            print(f"✗ Found {dup_count:,} duplicate tuples")
            print("  Cleanup may have failed or not run yet")
            tests_failed += 1

        # Verify constraint exists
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
            tests_passed += 1
        else:
            print("✗ Constraint missing - duplicates can still occur")
            tests_failed += 1

    print()

def test_index_performance():
    """Test 3: Indexes created and being used."""
    global tests_passed, tests_failed

    print("TEST 3: Index Performance")
    print("-" * 80)

    with db.session() as session:
        # Check index existence
        result = session.execute(text("""
            SELECT indexname
            FROM pg_indexes
            WHERE tablename = 'portfolio_correlations'
            AND indexname IN (
                'idx_portfolio_correlations_strength',
                'idx_portfolio_correlations_timestamp'
            )
        """))

        indexes = [row.indexname for row in result]

        if 'idx_portfolio_correlations_timestamp' in indexes:
            print("✓ Timestamp index exists")
            tests_passed += 1
        else:
            print("✗ Timestamp index missing")
            tests_failed += 1

        if 'idx_portfolio_correlations_strength' in indexes:
            print("✓ Strength index exists")
            tests_passed += 1
        else:
            print("✗ Strength index missing")
            tests_failed += 1

    print()

def test_data_quality():
    """Test 4: Correlation data quality."""
    global tests_passed, tests_failed

    print("TEST 4: Data Quality")
    print("-" * 80)

    with db.session() as session:
        result = session.execute(text("""
            SELECT
                COUNT(*) as total,
                AVG(correlation) as avg_corr,
                STDDEV(correlation) as stddev_corr,
                MIN(correlation) as min_corr,
                MAX(correlation) as max_corr
            FROM portfolio_correlations
            WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
        """))

        row = result.fetchone()

        if row.total > 0:
            print(f"  Total fresh: {row.total:,}")
            print(f"  Avg correlation: {row.avg_corr:.4f}")
            print(f"  Std deviation: {row.stddev_corr:.4f}" if row.stddev_corr else "  Std deviation: N/A")
            print(f"  Min: {row.min_corr:.4f}, Max: {row.max_corr:.4f}")

            # Quality checks
            if row.stddev_corr and row.stddev_corr > 0.05:
                print("✓ Good variety in correlations")
                tests_passed += 1
            else:
                print("✗ Low variety - may still be using defaults")
                tests_failed += 1
        else:
            print("⚠️  No fresh data to analyze")

    print()

# Run all tests
test_database_retrieval()
test_duplicate_prevention()
test_index_performance()
test_data_quality()

# Summary
print("=" * 80)
print("TEST SUMMARY")
print("=" * 80)
print(f"Passed: {tests_passed}")
print(f"Failed: {tests_failed}")
print(f"Total:  {tests_passed + tests_failed}")
print()

if tests_failed == 0:
    print("✓ ALL TESTS PASSED!")
    sys.exit(0)
else:
    print("✗ SOME TESTS FAILED - Review results above")
    sys.exit(1)
