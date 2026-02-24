#!/usr/bin/env python3
"""
Diagnostic script to check portfolio_correlations table state.

Checks:
- Table existence
- Row counts (total, 24h, 1h)
- Correlation distribution
- Recent samples
"""
import os
import sys
sys.path.insert(0, 'src')

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

print("=" * 80)
print("PORTFOLIO CORRELATIONS TABLE CHECK")
print("=" * 80)
print()

with db.session() as session:
    # 1. Check if table exists
    result = session.execute(text("""
        SELECT EXISTS (
            SELECT FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_name = 'portfolio_correlations'
        )
    """))
    table_exists = result.scalar()

    if table_exists:
        print("✓ Table portfolio_correlations EXISTS")
    else:
        print("✗ Table portfolio_correlations MISSING")
        print("\nERROR: Cannot proceed without table. Check migrations.")
        sys.exit(1)

    print()

    # 2. Row counts by freshness
    print("ROW COUNTS BY FRESHNESS")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '24 hours') as fresh_24h,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '1 hour') as fresh_1h,
            MIN(calculation_timestamp) as oldest,
            MAX(calculation_timestamp) as newest,
            EXTRACT(EPOCH FROM (NOW() - MAX(calculation_timestamp)))/3600 as hours_since_newest
        FROM portfolio_correlations
    """))
    row = result.fetchone()

    print(f"Total rows:          {row.total:,}")
    print(f"Fresh (24h):         {row.fresh_24h:,}")
    print(f"Fresh (1h):          {row.fresh_1h:,}")
    print(f"Oldest correlation:  {row.oldest}")
    print(f"Newest correlation:  {row.newest}")
    if row.newest:
        print(f"Hours since newest:  {row.hours_since_newest:.2f}h")

    print()

    if row.fresh_24h == 0:
        print("⚠️  WARNING: No fresh correlations in last 24 hours!")
        print("   This explains why database retrieval is failing.")
        print()

    # 3. Correlation distribution (if we have recent data)
    if row.fresh_24h > 0:
        print("CORRELATION DISTRIBUTION (Last 24h)")
        print("-" * 80)
        result = session.execute(text("""
            SELECT
                CASE
                    WHEN ABS(correlation) < 0.3 THEN 'low (<0.3)'
                    WHEN ABS(correlation) < 0.5 THEN 'medium (0.3-0.5)'
                    WHEN ABS(correlation) < 0.7 THEN 'high (0.5-0.7)'
                    ELSE 'very_high (>0.7)'
                END as bucket,
                COUNT(*) as count,
                ROUND(AVG(correlation)::numeric, 4) as avg_correlation,
                ROUND(MIN(correlation)::numeric, 4) as min_corr,
                ROUND(MAX(correlation)::numeric, 4) as max_corr
            FROM portfolio_correlations
            WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
            GROUP BY bucket
            ORDER BY bucket
        """))

        for row in result:
            print(f"{row.bucket:20} {row.count:6,} rows  avg={row.avg_correlation:7.4f}  min={row.min_corr:7.4f}  max={row.max_corr:7.4f}")

        print()

        # Check for suspicious 0.5 defaults
        result = session.execute(text("""
            SELECT COUNT(*) as count_exact_half
            FROM portfolio_correlations
            WHERE ABS(correlation - 0.5) < 0.001
            AND calculation_timestamp > NOW() - INTERVAL '24 hours'
        """))
        count_half = result.scalar()

        if count_half > 0:
            print(f"⚠️  SUSPICIOUS: {count_half} correlations are exactly 0.5 (may indicate defaults)")

        print()

    # 4. Sample recent correlations
    print("RECENT CORRELATIONS (Last 10)")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            position_id_1,
            position_id_2,
            ROUND(correlation::numeric, 4) as correlation,
            calculation_timestamp,
            lookback_hours,
            n_observations,
            EXTRACT(EPOCH FROM AGE(NOW(), calculation_timestamp))/3600 as age_hours
        FROM portfolio_correlations
        ORDER BY calculation_timestamp DESC
        LIMIT 10
    """))

    rows = result.fetchall()
    if rows:
        print(f"{'Pos1':10} {'Pos2':10} {'Corr':8} {'Lookback':10} {'N_Obs':8} {'Age(h)':10} {'Timestamp':20}")
        for row in rows:
            print(f"{row.position_id_1:10} {row.position_id_2:10} {row.correlation:8.4f} {row.lookback_hours:10} {row.n_observations or 0:8} {row.age_hours:10.2f} {row.calculation_timestamp}")
    else:
        print("No correlations found.")

    print()

    # 5. Check for duplicates (constraint violations)
    print("CONSTRAINT VIOLATION CHECK")
    print("-" * 80)
    result = session.execute(text("""
        SELECT
            position_id_1,
            position_id_2,
            lookback_hours,
            COUNT(*) as duplicate_count
        FROM portfolio_correlations
        GROUP BY position_id_1, position_id_2, lookback_hours
        HAVING COUNT(*) > 1
        LIMIT 10
    """))

    duplicates = result.fetchall()
    if duplicates:
        print(f"⚠️  WARNING: Found {len(duplicates)} duplicate entries!")
        for dup in duplicates:
            print(f"   Pos {dup.position_id_1} <-> {dup.position_id_2} (lookback={dup.lookback_hours}h): {dup.duplicate_count} duplicates")
    else:
        print("✓ No duplicate entries found (constraint is working)")

    print()

    # 6. Summary and diagnosis
    print("=" * 80)
    print("DIAGNOSIS")
    print("=" * 80)

    result = session.execute(text("""
        SELECT
            COUNT(*) as total,
            COUNT(*) FILTER (WHERE calculation_timestamp > NOW() - INTERVAL '24 hours') as fresh_24h
        FROM portfolio_correlations
    """))
    row = result.fetchone()

    if row.total == 0:
        print("❌ EMPTY TABLE - No correlations ever stored")
        print("   → Check if correlation calculation is happening")
        print("   → Check migration status")
        print("   → Check storage logs")
    elif row.fresh_24h == 0:
        print("❌ STALE DATA - No correlations in last 24 hours")
        print("   → Database retrieval will fail (24h window)")
        print("   → System falls back to price/category calculation")
        print("   → Check why storage stopped")
    elif row.fresh_24h < 10:
        print("⚠️  LOW VOLUME - Very few correlations in last 24 hours")
        print("   → May not cover all active position pairs")
        print("   → Some pairs will use fallback calculation")
    else:
        print("✓ TABLE POPULATED - Correlations are being stored")
        print("   → If still seeing singular matrices, correlations may be legitimately high")
        print("   → Check correlation distribution above")

print()
print("=" * 80)
