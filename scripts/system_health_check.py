#!/usr/bin/env python3
"""
System Health Check for Polytrader

Validates all components are working correctly before deployment.
"""

import sys
from decimal import Decimal
from datetime import datetime

# Colors
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
RED = '\033[0;31m'
NC = '\033[0m'  # No Color


def print_check(name: str, passed: bool, details: str = ""):
    """Print check result."""
    status = f"{GREEN}✅{NC}" if passed else f"{RED}❌{NC}"
    print(f"{status} {name}")
    if details:
        print(f"   {details}")


def main():
    """Run all health checks."""
    print("🏥 Polytrader System Health Check")
    print("=" * 50)
    print("")
    
    all_passed = True
    
    # Check 1: Imports
    print("1. Testing Imports...")
    print("-" * 50)
    try:
        from polytrader.orchestration.trading_loop import TradingOrchestrator
        from polytrader.core.account_service import AccountService
        from polytrader.execution.risk_monitoring import PositionMonitoringService
        from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
        from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
        print_check("Core imports", True)
    except Exception as e:
        print_check("Core imports", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 2: Configuration
    print("2. Validating Configuration...")
    print("-" * 50)
    try:
        from polytrader.core.config import get_settings
        settings = get_settings()
        
        # Check execution mode
        is_paper = settings.execution_mode == "paper"
        print_check("Paper trading mode", is_paper, f"Mode: {settings.execution_mode}")
        
        # Check risk monitoring
        print_check("Risk monitoring enabled", settings.risk_monitoring_enabled)
        
        # Check database URL
        has_db = bool(settings.database_url)
        print_check("Database URL configured", has_db)
        
        if not is_paper:
            all_passed = False
            
    except Exception as e:
        print_check("Configuration", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 3: Database Connection
    print("3. Testing Database...")
    print("-" * 50)
    try:
        from polytrader.data.storage import get_database
        db = get_database()
        
        with db.session() as session:
            result = session.execute("SELECT 1").scalar()
            print_check("Database connection", result == 1)
            
        # Check tables exist
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        required_tables = [
            "markets", "outcomes", "positions", "orders", "trades",
            "accounts", "account_transactions", "risk_controls"
        ]
        
        existing_tables = inspector.get_table_names()
        for table in required_tables:
            exists = table in existing_tables
            print_check(f"Table: {table}", exists)
            if not exists:
                all_passed = False
                
    except Exception as e:
        print_check("Database", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 4: Account System
    print("4. Testing Account System...")
    print("-" * 50)
    try:
        from polytrader.core.account_service import AccountService
        from polytrader.data.storage import get_database
        
        db = get_database()
        service = AccountService(database=db)
        
        with db.session() as session:
            account = service.get_account(session)
            if account:
                print_check("Account exists", True, 
                          f"Cash: ${account.cash_balance}, Equity: ${account.equity}")
            else:
                print_check("Account exists", False, "Run initialize_account first")
                all_passed = False
                
    except Exception as e:
        print_check("Account system", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 5: Risk Monitoring
    print("5. Testing Risk Monitoring...")
    print("-" * 50)
    try:
        from polytrader.execution.risk_monitoring import PositionMonitoringService
        from polytrader.data.storage import get_database
        
        db = get_database()
        service = PositionMonitoringService(database=db)
        print_check("Risk monitoring service", True)
        
        # Check if monitoring is enabled in config
        from polytrader.core.config import get_settings
        settings = get_settings()
        print_check("Risk monitoring enabled in config", settings.risk_monitoring_enabled)
        
    except Exception as e:
        print_check("Risk monitoring", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 6: Trading Loop
    print("6. Testing Trading Loop...")
    print("-" * 50)
    try:
        from polytrader.orchestration.trading_loop import TradingOrchestrator
        from polytrader.core.config import get_settings
        from polytrader.data.storage import get_database
        
        settings = get_settings()
        db = get_database()
        
        # Don't actually start it, just verify it can be created
        orchestrator = TradingOrchestrator(settings=settings, database=db)
        print_check("Trading orchestrator", True)
        
    except Exception as e:
        print_check("Trading loop", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 7: Strategy Registry
    print("7. Testing Strategy Registry...")
    print("-" * 50)
    try:
        from polytrader.signals.polymarket.strategies.strategy_registry import get_registry
        
        registry = get_registry()
        strategies = registry.list_strategies()
        
        print_check("Strategy registry", len(strategies) > 0, 
                   f"{len(strategies)} strategies registered")
        
        if len(strategies) == 0:
            all_passed = False
            
    except Exception as e:
        print_check("Strategy registry", False, str(e))
        all_passed = False
    
    print("")
    
    # Check 8: Logging
    print("8. Testing Logging...")
    print("-" * 50)
    try:
        from polytrader.core.logging import get_logger
        import os
        
        logger = get_logger("health_check")
        logger.info("health_check_test")
        print_check("Logging system", True)
        
        # Check logs directory
        logs_exist = os.path.exists("logs")
        print_check("Logs directory", logs_exist)
        if not logs_exist:
            all_passed = False
            
    except Exception as e:
        print_check("Logging", False, str(e))
        all_passed = False
    
    print("")
    print("=" * 50)
    
    if all_passed:
        print(f"{GREEN}✅ All checks passed! System is ready for deployment.{NC}")
        return 0
    else:
        print(f"{RED}❌ Some checks failed. Please fix issues before deploying.{NC}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
