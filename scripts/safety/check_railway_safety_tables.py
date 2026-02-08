#!/usr/bin/env python3
"""
Check if safety control tables exist in Railway database.
"""
import os
import sys
from sqlalchemy import create_engine, text, inspect


def check_safety_tables():
    """Check if safety control tables exist in the database."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("❌ ERROR: DATABASE_URL not set")
        sys.exit(1)

    print(f"Connecting to database...")

    try:
        engine = create_engine(database_url)
        inspector = inspect(engine)

        # Get all table names
        all_tables = inspector.get_table_names()

        # Check for safety-related tables
        safety_tables = [t for t in all_tables if 'safety' in t.lower() or 'kill_switch' in t.lower()]

        print(f"\n{'='*80}")
        print(f"DATABASE SAFETY TABLES CHECK")
        print(f"{'='*80}\n")

        print(f"Total tables in database: {len(all_tables)}")
        print(f"Safety-related tables found: {len(safety_tables)}\n")

        if safety_tables:
            print("✓ Safety tables found:")
            for table in sorted(safety_tables):
                print(f"  - {table}")
        else:
            print("⚠️  No safety tables found")

        # Check specific expected tables
        print(f"\n{'='*80}")
        print("EXPECTED SAFETY TABLES CHECK")
        print(f"{'='*80}\n")

        expected_tables = [
            "safety_audit_log",
            "kill_switch_status",
        ]

        for table in expected_tables:
            if table in all_tables:
                print(f"✓ {table} exists")

                # Get row count
                with engine.connect() as conn:
                    result = conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
                    count = result.scalar()
                    print(f"  Rows: {count}")
            else:
                print(f"✗ {table} NOT FOUND")

        # Check for safety audit log entries
        if "safety_audit_log" in all_tables:
            print(f"\n{'='*80}")
            print("SAFETY AUDIT LOG - RECENT EVENTS")
            print(f"{'='*80}\n")

            with engine.connect() as conn:
                # Check recent events
                result = conn.execute(text("""
                    SELECT event_type, COUNT(*) as count
                    FROM safety_audit_log
                    WHERE created_at > NOW() - INTERVAL '7 days'
                    GROUP BY event_type
                    ORDER BY count DESC
                    LIMIT 10
                """))

                rows = result.fetchall()
                if rows:
                    print("Event types (last 7 days):")
                    for row in rows:
                        print(f"  - {row[0]}: {row[1]} events")
                else:
                    print("⚠️  No events in last 7 days")

        # Check kill switch status
        if "kill_switch_status" in all_tables:
            print(f"\n{'='*80}")
            print("KILL SWITCH STATUS")
            print(f"{'='*80}\n")

            with engine.connect() as conn:
                result = conn.execute(text("""
                    SELECT is_active, reason, activated_by, activated_at
                    FROM kill_switch_status
                    ORDER BY id DESC
                    LIMIT 1
                """))

                row = result.fetchone()
                if row:
                    is_active, reason, activated_by, activated_at = row
                    print(f"Status: {'🔴 ACTIVE' if is_active else '✓ Inactive'}")
                    if is_active:
                        print(f"Reason: {reason}")
                        print(f"Activated by: {activated_by}")
                        print(f"Activated at: {activated_at}")
                else:
                    print("⚠️  No kill switch status records")

        print(f"\n{'='*80}")
        print("✓ Database check complete")
        print(f"{'='*80}\n")

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    check_safety_tables()
