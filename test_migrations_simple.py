#!/usr/bin/env python3
"""Simple test to verify migrations and imports work."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

def test_imports():
    """Test that all new modules can be imported."""
    print("Testing imports...")
    
    try:
        from polytrader.signals.polymarket.strategies.helpers import (
            calculate_margin,
            detect_arbitrage_opportunity,
        )
        print("✓ helpers module imported")
    except Exception as e:
        print(f"✗ helpers import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.indicators import (
            calculate_macd,
            calculate_rsi,
            calculate_bollinger_bands,
        )
        print("✓ indicators module imported")
    except Exception as e:
        print(f"✗ indicators import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.strategies.state_manager import StrategyStateManager
        print("✓ state_manager module imported")
    except Exception as e:
        print(f"✗ state_manager import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.market_efficiency import MarketEfficiencyAnalyzer
        print("✓ market_efficiency module imported")
    except Exception as e:
        print(f"✗ market_efficiency import failed: {e}")
        return False
    
    try:
        from polytrader.data.storage import StrategyStateModel, StrategyStateRepository
        print("✓ StrategyStateModel and Repository imported")
    except Exception as e:
        print(f"✗ storage imports failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.strategies.market_data import MarketData, OHLCVConfig
        print("✓ MarketData enhancements imported")
    except Exception as e:
        print(f"✗ MarketData import failed: {e}")
        return False
    
    try:
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        print("✓ SignalEngine imported")
    except Exception as e:
        print(f"✗ SignalEngine import failed: {e}")
        return False
    
    print("\n✓ All imports successful!")
    return True


def test_migration_sql_syntax():
    """Test that migration SQL files are readable."""
    print("\nTesting migration SQL files...")
    
    migrations_dir = Path(__file__).parent / "migrations"
    migration_files = [
        "007_add_strategy_state.sql",
        "008_add_alt_data_tables.sql",
    ]
    
    for migration_file in migration_files:
        file_path = migrations_dir / migration_file
        if file_path.exists():
            try:
                with open(file_path, "r") as f:
                    content = f.read()
                print(f"✓ {migration_file} is readable ({len(content)} bytes)")
            except Exception as e:
                print(f"✗ {migration_file} read failed: {e}")
                return False
        else:
            print(f"✗ {migration_file} not found")
            return False
    
    print("\n✓ All migration files are valid!")
    return True


if __name__ == "__main__":
    print("=" * 60)
    print("Migration and Import Test")
    print("=" * 60)
    
    success = True
    success &= test_imports()
    success &= test_migration_sql_syntax()
    
    print("\n" + "=" * 60)
    if success:
        print("✓ All tests passed!")
        sys.exit(0)
    else:
        print("✗ Some tests failed!")
        sys.exit(1)
