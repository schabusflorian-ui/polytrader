#!/usr/bin/env python3
"""Simple tests for new features that avoid pandas import issues."""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent / "src"))

def test_helpers_import():
    """Test helpers module imports."""
    print("Testing helpers module...")
    try:
        from polytrader.signals.polymarket.strategies.helpers import (
            calculate_margin,
            detect_arbitrage_opportunity,
            find_min_margin_pair,
        )
        print("✓ Helpers module imported successfully")
        return True
    except Exception as e:
        print(f"✗ Helpers import failed: {e}")
        return False

def test_helpers_functions():
    """Test helper functions work."""
    print("Testing helper functions...")
    try:
        from polytrader.signals.polymarket.strategies.helpers import (
            calculate_margin,
            detect_arbitrage_opportunity,
        )
        from polytrader.core.models_polymarket import Outcome
        
        # Create test outcomes
        outcome1 = Outcome(
            id="outcome1",
            market_id="market1",
            name="YES",
            price=Decimal("0.6"),
        )
        outcome2 = Outcome(
            id="outcome2",
            market_id="market1",
            name="NO",
            price=Decimal("0.4"),
        )
        
        # Test margin calculation
        margin = calculate_margin(outcome1, outcome2)
        assert margin == Decimal("0.2"), f"Expected 0.2, got {margin}"
        print("✓ Margin calculation works")
        
        # Test arbitrage detection
        outcomes = [outcome1, outcome2]
        has_arbitrage = detect_arbitrage_opportunity(outcomes, threshold=Decimal("0.01"))
        assert not has_arbitrage, "Should not detect arbitrage for prices summing to 1.0"
        print("✓ Arbitrage detection works")
        
        return True
    except Exception as e:
        print(f"✗ Helper functions test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_indicators_import():
    """Test indicators module imports."""
    print("Testing indicators module...")
    try:
        from polytrader.signals.polymarket.indicators import (
            calculate_rsi,
            calculate_bollinger_bands,
        )
        print("✓ Indicators module imported successfully")
        return True
    except Exception as e:
        print(f"✗ Indicators import failed: {e}")
        return False

def test_state_manager():
    """Test state manager."""
    print("Testing state manager...")
    try:
        from polytrader.signals.polymarket.strategies.state_manager import StrategyStateManager
        print("✓ State manager imported successfully")
        
        # Test instantiation (without database)
        manager = StrategyStateManager()
        print("✓ State manager instantiated successfully")
        return True
    except Exception as e:
        print(f"✗ State manager test failed: {e}")
        return False

def test_market_efficiency():
    """Test market efficiency analyzer."""
    print("Testing market efficiency analyzer...")
    try:
        from polytrader.signals.polymarket.market_efficiency import MarketEfficiencyAnalyzer
        print("✓ Market efficiency analyzer imported successfully")
        
        analyzer = MarketEfficiencyAnalyzer()
        print("✓ Market efficiency analyzer instantiated successfully")
        return True
    except Exception as e:
        print(f"✗ Market efficiency test failed: {e}")
        return False

def test_market_data_enhancements():
    """Test MarketData enhancements."""
    print("Testing MarketData enhancements...")
    try:
        from polytrader.signals.polymarket.strategies.market_data import MarketData, OHLCVConfig
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
        
        # Test OHLCVConfig
        config = OHLCVConfig(timeframe="1h", limit=500)
        assert config.timeframe == "1h"
        assert config.limit == 500
        print("✓ OHLCVConfig works")
        
        # Test MarketData with new fields
        market = Market(
            id="test_market",
            question="Test market?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        market_data = MarketData(market=market)
        assert market_data.all_outcomes is None  # Default
        assert market_data.orderbook_history is None  # Default
        print("✓ MarketData enhancements work")
        
        return True
    except Exception as e:
        print(f"✗ MarketData test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_database_models():
    """Test database models."""
    print("Testing database models...")
    try:
        from polytrader.data.storage import StrategyStateModel, StrategyStateRepository
        print("✓ Database models imported successfully")
        return True
    except Exception as e:
        print(f"✗ Database models test failed: {e}")
        return False

def test_migrations_sql():
    """Test that migration SQL files are valid."""
    print("Testing migration SQL files...")
    try:
        migrations_dir = Path(__file__).parent / "migrations"
        migration_files = [
            "007_add_strategy_state.sql",
            "008_add_alt_data_tables.sql",
        ]
        
        for migration_file in migration_files:
            file_path = migrations_dir / migration_file
            if not file_path.exists():
                print(f"✗ Migration file not found: {migration_file}")
                return False
            
            with open(file_path, "r") as f:
                content = f.read()
                # Basic validation
                assert "CREATE TABLE" in content.upper(), f"No CREATE TABLE in {migration_file}"
            
            print(f"✓ {migration_file} is valid")
        
        return True
    except Exception as e:
        print(f"✗ Migration SQL test failed: {e}")
        return False

def main():
    """Run all simple tests."""
    print("=" * 60)
    print("Simple Feature Tests (Avoiding Pandas Import Issues)")
    print("=" * 60)
    print()
    
    tests = [
        ("Helpers Import", test_helpers_import),
        ("Helpers Functions", test_helpers_functions),
        ("Indicators Import", test_indicators_import),
        ("State Manager", test_state_manager),
        ("Market Efficiency", test_market_efficiency),
        ("MarketData Enhancements", test_market_data_enhancements),
        ("Database Models", test_database_models),
        ("Migration SQL", test_migrations_sql),
    ]
    
    results = []
    for name, test_func in tests:
        print(f"\n[{name}]")
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"✗ {name} failed with exception: {e}")
            results.append((name, False))
    
    print("\n" + "=" * 60)
    print("Test Results Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}: {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n✓ All tests passed!")
        return 0
    else:
        print(f"\n✗ {total - passed} test(s) failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())
