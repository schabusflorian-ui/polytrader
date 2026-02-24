#!/usr/bin/env python3
import os, psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

conn = psycopg2.connect(os.environ['DATABASE_URL'])
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
c = conn.cursor()

print("="*70)
print("KILL ALL IDLE-IN-TRANSACTION CONNECTIONS")
print("="*70)

print("\n1. Current idle-in-transaction connections:")
c.execute("""
    SELECT pid, usename, application_name, NOW() - state_change AS duration
    FROM pg_stat_activity
    WHERE state = 'idle in transaction'
    ORDER BY state_change ASC
""")
rows = c.fetchall()
if rows:
    print(f"   Found {len(rows)} connections:")
    for row in rows:
        print(f"   - PID {row[0]}: {row[1]} ({row[2] or 'N/A'}) - {row[3]}")
else:
    print("   None found")

print("\n2. Killing ALL idle-in-transaction connections...")
c.execute("""
    SELECT pg_terminate_backend(pid), pid
    FROM pg_stat_activity
    WHERE state = 'idle in transaction'
    AND pid != pg_backend_pid()
""")
killed = c.fetchall()
if killed:
    print(f"   Killed {len(killed)} connections:")
    for row in killed:
        if row[0]:  # Successfully terminated
            print(f"   ✓ PID {row[1]}")
        else:
            print(f"   ✗ PID {row[1]} (failed)")
else:
    print("   No connections to kill")

print("\n3. Verifying cleanup:")
c.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE state = 'idle in transaction'")
remaining = c.fetchone()[0]
print(f"   Remaining idle-in-transaction: {remaining}")

print("\n" + "="*70)
print("✅ CLEANUP COMPLETE" if remaining == 0 else "⚠️  SOME CONNECTIONS REMAIN")
print("="*70)

c.close()
conn.close()
