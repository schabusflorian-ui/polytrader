#!/usr/bin/env python3
"""Verify migrations work by testing database operations."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

def test_migration_tables():
    """Test that migration tables exist and work."""
    print("Testing migration tables...")
    
    try:
        from polytrader.data.storage import Database, StrategyStateRepository
        
        # Use test database
        db = Database("sqlite:///./test_migrations.db")
        
        # Test StrategyStateRepository
        with db.session() as session:
            repo = StrategyStateRepository(session)
            
            # Test save state
            repo.save_state(
                strategy_name="test_strategy",
                strategy_version="1.0.0",
                state_data={"test": "data"},
                state_version="1.0.0",
            )
            session.commit()
            print("✓ Strategy state saved successfully")
            
            # Test load state
            state = repo.load_state("test_strategy", "1.0.0")
            assert state is not None, "State should be loaded"
            assert state["test"] == "data", "State data should match"
            print("✓ Strategy state loaded successfully")
            
            # Test delete state
            deleted = repo.delete_state("test_strategy", "1.0.0")
            assert deleted, "State should be deleted"
            session.commit()
            print("✓ Strategy state deleted successfully")
        
        print("\n✓ All migration table tests passed!")
        return True
        
    except Exception as e:
        print(f"✗ Migration table test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_migration_tables()
    sys.exit(0 if success else 1)
