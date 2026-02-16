#!/usr/bin/env python3
"""
Clear Railway database and do fresh backfill upload.

This ensures a clean state before uploading all data.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

def get_railway_db():
    """Get Railway database connection."""
    target_url = os.environ.get("DATABASE_URL")
    if not target_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Convert internal Railway URL to public proxy
    if "postgres.railway.internal" in target_url:
        print("Converting Railway URL to public proxy...")
        target_url = target_url.replace("postgres.railway.internal", "turntable.proxy.rlwy.net")
        target_url = target_url.replace(":5432/", ":55916/")

    engine = create_engine(target_url, echo=False)
    return engine

def clear_database(engine):
    """Clear all data from Railway database."""
    with engine.connect() as conn:
        print("\n🧹 Clearing Railway database...")

        # Drop foreign key constraints
        print("   Disabling constraints...")
        conn.execute(text("TRUNCATE ohlcv_bars CASCADE"))
        print("   ✓ Cleared OHLCV bars")

        conn.execute(text("TRUNCATE outcomes CASCADE"))
        print("   ✓ Cleared outcomes")

        conn.execute(text("TRUNCATE markets CASCADE"))
        print("   ✓ Cleared markets")

        conn.commit()
        print("\n✓ Database cleared and ready for fresh upload")

def main():
    print("=" * 80)
    print("CLEAR RAILWAY DATABASE & PREPARE FOR FRESH UPLOAD")
    print("=" * 80)

    engine = get_railway_db()
    print("✓ Connected to Railway")

    clear_database(engine)

    print("\n" + "=" * 80)
    print("Ready to run upload:")
    print("  railway run bash -c 'python3 scripts/railway/upload_backfill_direct.py'")
    print("=" * 80)

if __name__ == "__main__":
    main()
