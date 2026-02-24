#!/usr/bin/env python3
"""
Verify Migration 085 was applied successfully.

Run this from Railway shell or as a one-off command:
    railway run python3 scripts/verify_migration_085.py
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from sqlalchemy import create_engine, text


def verify_migration():
    """Verify migration 085 columns exist."""
    database_url = os.environ.get('DATABASE_URL')

    if not database_url:
        print("ERROR: DATABASE_URL not set")
        return 1

    # Handle postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)

    print("=" * 60)
    print("MIGRATION 085 VERIFICATION")
    print("=" * 60)
    print()

    try:
        engine = create_engine(database_url)

        with engine.connect() as conn:
            # Check if kill_switch_state table exists
            table_exists = conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_name = 'kill_switch_state'
                )
            """)).scalar()

            if not table_exists:
                print("❌ ERROR: kill_switch_state table does not exist")
                print("   Run earlier migrations first")
                return 1

            print("✅ kill_switch_state table exists")
            print()

            # Check for migration 085 columns
            result = conn.execute(text("""
                SELECT column_name, data_type, column_default
                FROM information_schema.columns
                WHERE table_name = 'kill_switch_state'
                AND column_name IN (
                    'signal_generation_stopped',
                    'pending_orders_cancelled',
                    'positions_closed',
                    'should_close_positions'
                )
                ORDER BY column_name
            """)).fetchall()

            found_columns = {row[0]: (row[1], row[2]) for row in result}
            expected_columns = [
                'signal_generation_stopped',
                'pending_orders_cancelled',
                'positions_closed',
                'should_close_positions'
            ]

            print("Column Check:")
            print("-" * 60)

            all_exist = True
            for col in expected_columns:
                if col in found_columns:
                    data_type, default = found_columns[col]
                    print(f"✅ {col:35s} {data_type:15s} default={default}")
                else:
                    print(f"❌ {col:35s} MISSING")
                    all_exist = False

            print()

            # Check migration tracking
            migration_applied = conn.execute(text("""
                SELECT applied_at, status
                FROM _migrations
                WHERE filename = '085_add_kill_switch_action_columns.sql'
            """)).fetchone()

            if migration_applied:
                applied_at, status = migration_applied
                print(f"✅ Migration 085 recorded in _migrations table")
                print(f"   Applied: {applied_at}")
                print(f"   Status: {status}")
            else:
                print("⚠️  Migration 085 not recorded in _migrations table")
                print("   (Columns may have been added manually)")

            print()
            print("=" * 60)

            if all_exist:
                print("✅ MIGRATION 085 VERIFIED SUCCESSFULLY")
                print("=" * 60)
                print()
                print("All 4 kill switch action tracking columns exist.")
                print("Phase 1 database changes are complete.")
                print()
                print("Next steps:")
                print("1. Run validation: bash scripts/validate_phase1_production.sh")
                print("2. Start monitoring: python3 scripts/monitor_phase1_production.py --once")
                return 0
            else:
                print("❌ MIGRATION 085 NOT APPLIED")
                print("=" * 60)
                print()
                print("Some columns are missing. Migration needs to be applied.")
                print()
                print("To apply manually, run:")
                print("  python3 deployment/railway/run-migrations.py")
                return 1

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(verify_migration())
