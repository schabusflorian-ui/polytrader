#!/usr/bin/env python3
"""
Simple Factor Analysis Test

Quick validation that factor analysis is working.
"""

import sys
import os

# Set environment
os.environ.setdefault("DATABASE_URL", "postgresql://polytrader:password@localhost:5432/polytrader")

from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

def test_imports():
    """Test that all modules import successfully."""
    print("Testing imports...")
    try:
        from polytrader.analytics.factors import FactorCalculator, MarketFactors
        print("  ✅ FactorCalculator imported")
        
        from polytrader.analytics.factors.pca_discovery import PCAFactorDiscovery
        print("  ✅ PCAFactorDiscovery imported")
        
        from polytrader.analytics.factors.regression_engine import FactorRegressionEngine
        print("  ✅ FactorRegressionEngine imported")
        
        from polytrader.analytics.factors.strategy_selector import FactorBasedStrategySelector
        print("  ✅ FactorBasedStrategySelector imported")
        
        return True
    except Exception as e:
        print(f"  ❌ Import failed: {e}")
        return False


def test_database_tables():
    """Test that database tables exist."""
    print("\nTesting database tables...")
    import psycopg2
    
    try:
        conn = psycopg2.connect(
            "postgresql://polytrader:password@localhost:5432/polytrader"
        )
        cur = conn.cursor()
        
        tables = [
            'market_factor_scores',
            'daily_factor_returns',
            'portfolio_factor_exposures',
            'market_factor_exposures',
        ]
        
        all_exist = True
        for table in tables:
            cur.execute(f"""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = '{table}'
                )
            """)
            exists = cur.fetchone()[0]
            if exists:
                print(f"  ✅ Table {table} exists")
            else:
                print(f"  ❌ Table {table} missing")
                all_exist = False
        
        cur.close()
        conn.close()
        return all_exist
    except Exception as e:
        print(f"  ❌ Database connection failed: {e}")
        return False


def test_data_available():
    """Test that we have market data."""
    print("\nTesting data availability...")
    import psycopg2
    
    try:
        conn = psycopg2.connect(
            "postgresql://polytrader:password@localhost:5432/polytrader"
        )
        cur = conn.cursor()
        
        cur.execute("SELECT COUNT(*) FROM markets")
        market_count = cur.fetchone()[0]
        print(f"  📊 Markets: {market_count}")
        
        cur.execute("SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars")
        bars_market_count = cur.fetchone()[0]
        print(f"  📊 Markets with OHLCV: {bars_market_count}")
        
        cur.execute("SELECT COUNT(*) FROM ohlcv_bars")
        bar_count = cur.fetchone()[0]
        print(f"  📊 OHLCV bars: {bar_count}")
        
        cur.execute("SELECT COUNT(DISTINCT DATE(timestamp)) FROM ohlcv_bars")
        days = cur.fetchone()[0]
        print(f"  📊 Days of data: {days}")
        
        cur.close()
        conn.close()
        
        if market_count > 0:
            print(f"  ✅ Data available for testing")
            return True
        else:
            print(f"  ⚠️  No market data found")
            return False
    except Exception as e:
        print(f"  ❌ Query failed: {e}")
        return False


def test_api_routes():
    """Test that API routes are registered."""
    print("\nTesting API routes...")
    try:
        from polytrader.api.main import app
        
        routes = [route.path for route in app.routes]
        factor_routes = [r for r in routes if '/analytics/factors' in r]
        
        if factor_routes:
            print(f"  ✅ Found {len(factor_routes)} factor analysis routes:")
            for route in factor_routes[:5]:  # Show first 5
                print(f"     - {route}")
            return True
        else:
            print(f"  ❌ No factor analysis routes found")
            return False
    except Exception as e:
        print(f"  ❌ API test failed: {e}")
        return False


def main():
    print("="*60)
    print("  Factor Analysis - Quick Test")
    print("="*60)
    
    results = []
    
    results.append(("Imports", test_imports()))
    results.append(("Database Tables", test_database_tables()))
    results.append(("Data Availability", test_data_available()))
    results.append(("API Routes", test_api_routes()))
    
    print("\n" + "="*60)
    print("  Summary")
    print("="*60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status}  {name}")
    
    print(f"\n  Total: {passed}/{total} tests passed")
    
    if passed == total:
        print(f"\n  🎉 All tests passed! Factor analysis is ready to use.")
        return 0
    else:
        print(f"\n  ⚠️  Some tests failed. Review output above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
