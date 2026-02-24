#!/usr/bin/env python3
import os, psycopg2

conn = psycopg2.connect(os.environ['DATABASE_URL'])
c = conn.cursor()

print("="*70)
print("DATABASE HEALTH CHECK")
print("="*70)

print("\n📊 Dead Rows:")
c.execute("SELECT SUM(n_dead_tup) FROM pg_stat_user_tables")
dead = c.fetchone()[0] or 0
print(f"   Total: {dead:,}")

print("\n📈 Cache Hit Rate:")
c.execute("SELECT ROUND(100.0 * SUM(heap_blks_hit) / NULLIF(SUM(heap_blks_hit) + SUM(heap_blks_read), 0), 2) FROM pg_statio_user_tables")
rate = c.fetchone()[0]
print(f"   {rate}%")

print("\n🔌 Connections:")
c.execute("SELECT state, COUNT(*) FROM pg_stat_activity WHERE state IS NOT NULL GROUP BY state ORDER BY COUNT(*) DESC")
for row in c.fetchall():
    print(f"   {row[0]}: {row[1]}")

print("\n🧹 Last VACUUM (manual):")
c.execute("SELECT relname, last_vacuum FROM pg_stat_user_tables WHERE last_vacuum IS NOT NULL ORDER BY last_vacuum DESC LIMIT 5")
for row in c.fetchall():
    print(f"   {row[0]}: {row[1]}")

print("\n" + "="*70)

c.close()
conn.close()
