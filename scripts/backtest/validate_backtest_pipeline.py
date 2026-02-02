#!/usr/bin/env python3
"""
Backtest Pipeline Validation.

Validates that the entire backtest pipeline works end-to-end:
1. Data is accessible
2. Strategies can be instantiated
3. Backtests run without errors
4. Results are generated correctly

Run this before starting a tournament to ensure everything is working.

Usage:
    python scripts/backtest/validate_backtest_pipeline.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def validate_database_connection() -> bool:
    """Validate database connection."""
    print("\n1️⃣  Validating database connection...", end=" ")
    try:
        from polytrader.data.storage import get_database
        db = get_database()
        with db.session() as session:
            from sqlalchemy import text
            result = session.execute(text("SELECT 1"))
            result.fetchone()
        print("✅ Connected")
        return True
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False


def validate_data_availability() -> tuple[bool, dict]:
    """Validate historical data is available."""
    print("2️⃣  Validating data availability...", end=" ")
    try:
        from polytrader.data.storage import get_database
        from sqlalchemy import text
        
        db = get_database()
        with db.session() as session:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_bars,
                    COUNT(DISTINCT market_id) as markets,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest
                FROM ohlcv_bars
            """))
            row = result.fetchone()
            
            stats = {
                "total_bars": row[0],
                "markets": row[1],
                "earliest": row[2],
                "latest": row[3],
            }
            
            if row[0] > 0:
                print(f"✅ {row[0]:,} bars, {row[1]:,} markets")
                return True, stats
            else:
                print("❌ No data found")
                return False, stats
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False, {}


def validate_strategy_registration() -> tuple[bool, list[str]]:
    """Validate strategies can be registered."""
    print("3️⃣  Validating strategy registration...", end=" ")
    try:
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        
        registry = get_default_registry()
        strategies = registry.list_all()
        
        if len(strategies) > 0:
            print(f"✅ {len(strategies)} strategies registered")
            return True, strategies
        else:
            print("❌ No strategies registered")
            return False, []
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False, []


def validate_strategy_instantiation(strategies: list[str]) -> tuple[bool, list[str]]:
    """Validate strategies can be instantiated."""
    print("4️⃣  Validating strategy instantiation...", end=" ")
    try:
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        
        registry = get_default_registry()
        working = []
        failed = []
        
        for name in strategies[:10]:  # Test first 10
            try:
                strategy = registry.create_instance(name)
                working.append(name)
            except Exception:
                failed.append(name)
        
        if working:
            print(f"✅ {len(working)}/{len(strategies[:10])} instantiated")
            return True, working
        else:
            print("❌ All strategies failed")
            return False, []
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False, []


def validate_backtest_engine() -> bool:
    """Validate backtest engine can run."""
    print("5️⃣  Validating backtest engine...", end=" ")
    try:
        from polytrader.backtest.engine import BacktestEngine, BacktestConfig
        
        config = BacktestConfig()
        engine = BacktestEngine(config=config)
        print("✅ Engine initialized")
        return True
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False


def validate_simple_backtest(strategy_name: str, data_stats: dict) -> bool:
    """Run a simple backtest to validate the full pipeline."""
    print(f"6️⃣  Running test backtest ({strategy_name})...", end=" ")
    try:
        from polytrader.backtest.engine import BacktestEngine, BacktestConfig
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        
        registry = get_default_registry()
        strategy = registry.create_instance(strategy_name)
        
        # Use date range from available data
        if data_stats.get("latest"):
            end_date = data_stats["latest"]
            start_date = end_date - timedelta(days=3)
        else:
            end_date = datetime(2026, 1, 29)
            start_date = end_date - timedelta(days=3)
        
        config = BacktestConfig()
        engine = BacktestEngine(config=config)
        
        result = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=Decimal("10000"),
        )
        
        print(f"✅ Completed (Sharpe: {result.sharpe_ratio:+.2f}, Return: {result.total_return_pct:+.1f}%)")
        return True
    except Exception as e:
        print(f"❌ Failed: {e}")
        logger.exception("backtest_validation_failed")
        return False


def validate_results_persistence() -> bool:
    """Validate results can be persisted."""
    print("7️⃣  Validating results persistence...", end=" ")
    try:
        import sqlite3
        from pathlib import Path
        
        db_path = Path.home() / ".polytrader" / "backtest_results.db"
        
        # Just check we can create/access the directory
        db_path.parent.mkdir(parents=True, exist_ok=True)
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        conn.close()
        
        print(f"✅ SQLite accessible at {db_path}")
        return True
    except Exception as e:
        print(f"❌ Failed: {e}")
        return False


def run_validation():
    """Run full validation suite."""
    print("\n" + "=" * 60)
    print("🔍 BACKTEST PIPELINE VALIDATION")
    print("=" * 60)
    
    results = {}
    
    # Step 1: Database
    results["database"] = validate_database_connection()
    if not results["database"]:
        print("\n⚠️  Database connection failed. Check PostgreSQL is running.")
        return results
    
    # Step 2: Data
    results["data"], data_stats = validate_data_availability()
    if not results["data"]:
        print("\n⚠️  No historical data. Run data collection first.")
        return results
    
    # Step 3: Strategy registration
    results["registration"], strategies = validate_strategy_registration()
    if not results["registration"]:
        print("\n⚠️  Strategy registration failed. Check strategy modules.")
        return results
    
    # Step 4: Strategy instantiation
    results["instantiation"], working_strategies = validate_strategy_instantiation(strategies)
    
    # Step 5: Engine
    results["engine"] = validate_backtest_engine()
    
    # Step 6: Run backtest
    if working_strategies and results["engine"]:
        results["backtest"] = validate_simple_backtest(working_strategies[0], data_stats)
    else:
        results["backtest"] = False
    
    # Step 7: Persistence
    results["persistence"] = validate_results_persistence()
    
    # Summary
    print("\n" + "=" * 60)
    print("📋 VALIDATION SUMMARY")
    print("=" * 60)
    
    all_passed = all(results.values())
    
    for name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {name:<20} {status}")
    
    print("\n" + "-" * 60)
    
    if all_passed:
        print("✅ ALL VALIDATIONS PASSED - Ready for backtesting!")
        print("\nNext steps:")
        print("  1. Run tournament: python scripts/backtest/strategy_tournament.py")
        print("  2. View results:   python scripts/backtest/continuous_optimizer.py leaderboard")
    else:
        print("⚠️  SOME VALIDATIONS FAILED - Fix issues before running backtests")
        
        if not results.get("database"):
            print("  → Start PostgreSQL: brew services start postgresql@14")
        if not results.get("data"):
            print("  → Run data collection (handled by data agent)")
    
    print("=" * 60 + "\n")
    
    return results


def main():
    run_validation()


if __name__ == "__main__":
    main()
