#!/usr/bin/env python3
"""Quick check of resolution status."""

import psycopg2

DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'polytrader',
    'user': 'polytrader',
    'password': 'polytrader123'
}

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()

# Check historical markets
cur.execute("SELECT COUNT(*) FROM markets WHERE end_date < '2024-01-01' OR resolution_date IS NOT NULL")
historical = cur.fetchone()[0]

# Check resolved
cur.execute("SELECT COUNT(*) FROM markets WHERE resolved_outcome_id IS NOT NULL")
resolved = cur.fetchone()[0]

print(f"Historical markets: {historical}")
print(f"Resolved markets: {resolved}")
print(f"Still need resolution: {historical - resolved}")

cur.close()
conn.close()
