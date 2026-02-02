#!/usr/bin/env python3
"""Quick check of migration status."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()

with db.session() as session:
    # Check if column exists
    column_check = session.execute(text("""
        SELECT column_name 
        FROM information_schema.columns 
        WHERE table_name = 'markets' 
        AND column_name = 'condition_id'
    """)).first()
    
    if not column_check:
        print("❌ condition_id column does NOT exist!")
        print("   Run: psql -d polytrader -f migrations/035_add_condition_id_to_markets.sql")
        sys.exit(1)
    
    print("✅ condition_id column exists")
    
    # Count markets
    total = session.execute(text("SELECT COUNT(*) FROM markets")).scalar()
    with_condition_id = session.execute(text("""
        SELECT COUNT(*) FROM markets WHERE condition_id IS NOT NULL
    """)).scalar()
    without_condition_id = session.execute(text("""
        SELECT COUNT(*) FROM markets 
        WHERE condition_id IS NULL AND id NOT LIKE '0x%'
    """)).scalar()
    
    print(f"\n📊 Market Status:")
    print(f"   Total markets: {total:,}")
    print(f"   With condition_id: {with_condition_id:,} ({with_condition_id/total*100:.1f}%)")
    print(f"   Without condition_id (numeric IDs): {without_condition_id:,} ({without_condition_id/total*100:.1f}%)")
    
    if without_condition_id > 0:
        print(f"\n⚠️  {without_condition_id:,} markets need condition_id populated")
        print(f"   Run: python3 scripts/fix_market_id_mismatch.py --update-markets --limit {min(1000, without_condition_id)}")
    else:
        print("\n✅ All markets have condition_id populated!")
