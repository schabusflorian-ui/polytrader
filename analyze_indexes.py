#!/usr/bin/env python3
import os, psycopg2

conn = psycopg2.connect(os.environ['DATABASE_URL'])
c = conn.cursor()

print('\n=== INDEX SAFETY ANALYSIS ===\n')

print('1. Statistics age (when was pg_stat reset?):')
c.execute("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
stats_reset = c.fetchone()[0]
print(f'   Stats reset: {stats_reset}')
if stats_reset:
    from datetime import datetime, timezone
    age_days = (datetime.now(timezone.utc) - stats_reset).days
    print(f'   Age: {age_days} days')
    if age_days < 7:
        print('   ⚠️  WARNING: Stats are recent - indexes might not have been used yet!')
    else:
        print('   ✅ Stats are mature - 0 scans likely means truly unused')

print('\n2. Total indexes:')
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes")
total = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan = 0 AND indexrelname NOT LIKE 'pg_toast%'")
unused = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM pg_stat_user_indexes WHERE idx_scan > 0")
used = c.fetchone()[0]
print(f'   Total: {total}')
print(f'   Unused (0 scans): {unused}')
print(f'   Used (>0 scans): {used}')
print(f'   % Unused: {100.0 * unused / total:.1f}%')

print('\n3. Breakdown of unused indexes by type:')
c.execute("""
    SELECT
        CASE
            WHEN indexrelname LIKE '%_pkey' THEN 'Primary Key'
            WHEN indexrelname LIKE '%_key' OR indexrelname LIKE 'uq_%' OR indexrelname LIKE '%_unique%' THEN 'Unique Constraint'
            ELSE 'Regular Index'
        END AS index_type,
        COUNT(*),
        pg_size_pretty(SUM(pg_relation_size(indexrelid))) AS total_size
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE 'pg_toast%'
    GROUP BY index_type
    ORDER BY SUM(pg_relation_size(indexrelid)) DESC
""")
for row in c.fetchall():
    print(f'   {row[0]}: {row[1]} indexes ({row[2]})')

print('\n4. Largest unused REGULAR indexes (safe to drop):')
c.execute("""
    SELECT relname, indexrelname, pg_size_pretty(pg_relation_size(indexrelid)), idx_scan
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE 'pg_toast%'
    AND indexrelname NOT LIKE '%_pkey'
    AND indexrelname NOT LIKE '%_key'
    AND indexrelname NOT LIKE 'uq_%'
    ORDER BY pg_relation_size(indexrelid) DESC
    LIMIT 15
""")
regular_indexes = c.fetchall()
if regular_indexes:
    total_size = 0
    for row in regular_indexes:
        print(f'   {row[0]}/{row[1]}: {row[2]}')
    c.execute("""
        SELECT SUM(pg_relation_size(indexrelid))
        FROM pg_stat_user_indexes
        WHERE idx_scan = 0
        AND indexrelname NOT LIKE 'pg_toast%'
        AND indexrelname NOT LIKE '%_pkey'
        AND indexrelname NOT LIKE '%_key'
        AND indexrelname NOT LIKE 'uq_%'
    """)
    print(f'\n   Total regular unused indexes: {c.fetchone()[0] / (1024**3):.2f} GB')

print('\n5. Sample of USED indexes (for comparison):')
c.execute("""
    SELECT relname, indexrelname, idx_scan, pg_size_pretty(pg_relation_size(indexrelid))
    FROM pg_stat_user_indexes
    WHERE idx_scan > 0
    ORDER BY idx_scan DESC
    LIMIT 10
""")
for row in c.fetchall():
    print(f'   {row[0]}/{row[1]}: {row[2]:,} scans ({row[3]})')

print('\n6. Recommendation:')
c.execute("""
    SELECT COUNT(*)
    FROM pg_stat_user_indexes
    WHERE idx_scan = 0
    AND indexrelname NOT LIKE 'pg_toast%'
    AND indexrelname NOT LIKE '%_pkey'
    AND indexrelname NOT LIKE '%_key'
    AND indexrelname NOT LIKE 'uq_%'
""")
safe_to_drop = c.fetchone()[0]
print(f'   Safe to drop: {safe_to_drop} regular indexes')
print(f'   DO NOT drop: Primary keys and unique constraints')
if age_days >= 7:
    print(f'   ✅ Statistics are {age_days} days old - safe to proceed')
else:
    print(f'   ⚠️  Statistics are only {age_days} days old - wait longer or verify manually')

c.close()
conn.close()
