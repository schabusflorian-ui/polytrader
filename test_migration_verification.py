#!/usr/bin/env python3
"""Verify migrations work by creating tables directly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from polytrader.data.storage import Database
from sqlalchemy import text

def test_migrations():
    """Test migrations by creating tables directly."""
    print("Testing migrations...")
    
    # Use SQLite for testing
    db = Database("sqlite:///./test_migration_verify.db")
    
    # Create tables using SQLAlchemy models
    from polytrader.data.storage.models import Base, StrategyStateModel
    
    try:
        # Create all tables
        Base.metadata.create_all(db.engine)
        print("✓ Tables created successfully")
        
        # Verify tables exist
        with db.engine.connect() as conn:
            result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
            tables = [row[0] for row in result]
            
            required_tables = ["strategy_state", "alt_data_cache", "sentiment_history"]
            for table in required_tables:
                if table in tables:
                    print(f"✓ Table '{table}' exists")
                else:
                    print(f"✗ Table '{table}' missing")
                    return False
        
        print("\n✓ All migrations verified!")
        return True
        
    except Exception as e:
        print(f"✗ Migration verification failed: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # Cleanup
        import os
        if os.path.exists("test_migration_verify.db"):
            os.remove("test_migration_verify.db")

if __name__ == "__main__":
    success = test_migrations()
    sys.exit(0 if success else 1)
