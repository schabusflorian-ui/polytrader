#!/usr/bin/env python3
"""
Initialize database schema on Railway.

Run this once after deploying to Railway to set up the database tables.
Can be run via Railway CLI:
    railway run python deployment/railway/init-database.py

Or locally with DATABASE_URL set:
    DATABASE_URL=your-railway-db-url python deployment/railway/init-database.py
"""

import os
import sys

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from polytrader.data.storage import get_database
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def init_database():
    """Initialize database with all required tables."""
    print("=" * 60)
    print("POLYTRADER DATABASE INITIALIZATION")
    print("=" * 60)
    print()
    
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL environment variable not set")
        print("Run this via Railway CLI: railway run python deployment/railway/init-database.py")
        return 1
    
    # Mask password in URL for display
    display_url = database_url.split('@')[-1] if '@' in database_url else 'local'
    print(f"Database: {display_url}")
    print()
    
    try:
        # Initialize database connection
        print("Connecting to database...")
        db = get_database()
        
        # Create all tables
        print("Creating tables...")
        from polytrader.data.storage.base import Base
        Base.metadata.create_all(db.engine)
        print("Tables created successfully!")
        
        # Verify tables exist
        print()
        print("Verifying tables...")
        with db.engine.connect() as conn:
            from sqlalchemy import text
            result = conn.execute(text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public'
                ORDER BY table_name
            """))
            tables = [row[0] for row in result]
            
        print(f"Found {len(tables)} tables:")
        for table in tables:
            print(f"  - {table}")
        
        # Check for required tables
        required_tables = ['markets', 'outcomes', 'ohlcv_bars', 'accounts', 'positions', 'orders']
        missing = [t for t in required_tables if t not in tables]
        
        if missing:
            print()
            print(f"WARNING: Missing tables: {missing}")
            print("You may need to run migrations.")
        else:
            print()
            print("All required tables present!")
        
        print()
        print("=" * 60)
        print("DATABASE INITIALIZATION COMPLETE")
        print("=" * 60)
        return 0
        
    except Exception as e:
        print(f"ERROR: {e}")
        logger.exception("Database initialization failed")
        return 1


if __name__ == "__main__":
    sys.exit(init_database())
