#!/usr/bin/env python3
"""
Full System Diagnostic

Runs a comprehensive diagnostic of the trading stack to identify
why signals are not being generated.

This script checks all components in the correct order and provides
a summary with recommended actions.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class DiagnosticResult:
    def __init__(self, name, status, details=None, critical=False):
        self.name = name
        self.status = status  # 'pass', 'warn', 'fail'
        self.details = details or {}
        self.critical = critical  # If True, this blocks trading


def run_full_diagnostic():
    """Run comprehensive diagnostic of all trading components."""
    
    print("\n" + "=" * 70)
    print("   POLYTRADER FULL SYSTEM DIAGNOSTIC")
    print("=" * 70)
    print(f"   Time: {datetime.now(timezone.utc).isoformat()}Z")
    print("=" * 70)
    
    results = []
    db = get_database()
    
    # 1. Database Connection
    print("\n[1/8] Database Connection...")
    try:
        with db.session() as session:
            session.execute(text("SELECT 1"))
        results.append(DiagnosticResult("Database", "pass"))
        print("      ✓ Connected")
    except Exception as e:
        results.append(DiagnosticResult("Database", "fail", {"error": str(e)}, critical=True))
        print(f"      ✗ FAILED: {e}")
    
    # 2. Market Discovery
    print("\n[2/8] Market Discovery...")
    with db.session() as session:
        total_markets = session.query(MarketModel).count()
        open_markets = session.query(MarketModel).filter(MarketModel.status == 'open').count()
        latest_update = session.execute(text("SELECT MAX(updated_at) FROM markets")).scalar()
        
        market_age_hours = None
        if latest_update:
            market_age_hours = (datetime.now(timezone.utc) - latest_update).total_seconds() / 3600
        
        if open_markets == 0:
            results.append(DiagnosticResult("Markets", "fail", 
                {"total": total_markets, "open": open_markets}, critical=True))
            print(f"      ✗ CRITICAL: No open markets!")
        elif market_age_hours and market_age_hours > 24:
            results.append(DiagnosticResult("Markets", "warn", 
                {"total": total_markets, "open": open_markets, "age_hours": market_age_hours}))
            print(f"      ⚠ {open_markets:,} open markets (data {market_age_hours:.0f}h old)")
        else:
            results.append(DiagnosticResult("Markets", "pass", 
                {"total": total_markets, "open": open_markets}))
            print(f"      ✓ {open_markets:,} open markets")
    
    # 3. OHLCV Data (CRITICAL)
    print("\n[3/8] OHLCV Data...")
    with db.session() as session:
        ohlcv_stats = session.execute(text("""
            SELECT COUNT(*) as total,
                   MAX(timestamp) as latest,
                   COUNT(DISTINCT market_id) as markets
            FROM ohlcv_bars
        """)).fetchone()
        
        total_bars = ohlcv_stats[0]
        latest_bar = ohlcv_stats[1]
        markets_with_data = ohlcv_stats[2]
        
        data_age_hours = None
        if latest_bar:
            data_age_hours = (datetime.now(timezone.utc) - latest_bar).total_seconds() / 3600
        
        # Count recent bars
        recent_bars = session.execute(text("""
            SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp >= :since
        """), {"since": datetime.now(timezone.utc) - timedelta(hours=24)}).scalar()
        
        if total_bars == 0:
            results.append(DiagnosticResult("OHLCV Data", "fail", 
                {"total": 0}, critical=True))
            print("      ✗ CRITICAL: No OHLCV data!")
        elif data_age_hours and data_age_hours > 24:
            results.append(DiagnosticResult("OHLCV Data", "fail", 
                {"total": total_bars, "age_hours": data_age_hours, "recent_24h": recent_bars}, critical=True))
            print(f"      ✗ CRITICAL: OHLCV data is {data_age_hours:.0f}h old!")
            print(f"        → {recent_bars} bars in last 24h (need fresh data)")
        elif data_age_hours and data_age_hours > 1:
            results.append(DiagnosticResult("OHLCV Data", "warn", 
                {"total": total_bars, "age_hours": data_age_hours, "markets": markets_with_data}))
            print(f"      ⚠ {total_bars:,} bars ({data_age_hours:.1f}h old)")
        else:
            results.append(DiagnosticResult("OHLCV Data", "pass", 
                {"total": total_bars, "markets": markets_with_data}))
            print(f"      ✓ {total_bars:,} bars for {markets_with_data} markets")
    
    # 4. Account Equity
    print("\n[4/8] Account Equity...")
    with db.session() as session:
        account = session.execute(text("""
            SELECT account_id, cash, equity FROM accounts WHERE account_id = 'default'
        """)).fetchone()
        
        if not account:
            results.append(DiagnosticResult("Account", "fail", 
                {"exists": False}, critical=True))
            print("      ✗ CRITICAL: No default account!")
        else:
            equity = account[2]
            min_equity = Decimal("1000")
            if equity < min_equity:
                results.append(DiagnosticResult("Account", "fail", 
                    {"equity": float(equity), "minimum": float(min_equity)}, critical=True))
                print(f"      ✗ CRITICAL: Equity ${equity:,.2f} < minimum ${min_equity:,.2f}")
            else:
                results.append(DiagnosticResult("Account", "pass", 
                    {"equity": float(equity)}))
                print(f"      ✓ Equity: ${equity:,.2f}")
    
    # 5. Market Liquidity Distribution
    print("\n[5/8] Market Liquidity...")
    with db.session() as session:
        high_liq = session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status = 'open' AND liquidity >= 50000
        """)).scalar()
        med_liq = session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status = 'open' AND liquidity >= 5000 AND liquidity < 50000
        """)).scalar()
        low_liq = session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE status = 'open' AND liquidity >= 1000 AND liquidity < 5000
        """)).scalar()
        tradeable = high_liq + med_liq + low_liq
        
        if tradeable == 0:
            results.append(DiagnosticResult("Liquidity", "fail", 
                {"tradeable": 0}, critical=True))
            print("      ✗ CRITICAL: No tradeable markets (>$1k liquidity)!")
        else:
            results.append(DiagnosticResult("Liquidity", "pass", 
                {"high": high_liq, "medium": med_liq, "low": low_liq, "tradeable": tradeable}))
            print(f"      ✓ {tradeable:,} tradeable markets (H:{high_liq}, M:{med_liq}, L:{low_liq})")
    
    # 6. Strategy Registration
    print("\n[6/8] Strategy Registration...")
    try:
        from polytrader.signals.polymarket.trade_planner import TradePlanner
        planner = TradePlanner(database=db, enable_factor_analysis=False)
        
        if hasattr(planner, 'strategy_registry'):
            strategy_count = len(planner.strategy_registry._strategies)
            strategy_names = list(planner.strategy_registry._strategies.keys())[:5]
            results.append(DiagnosticResult("Strategies", "pass", 
                {"count": strategy_count}))
            print(f"      ✓ {strategy_count} strategies registered")
        else:
            results.append(DiagnosticResult("Strategies", "warn", 
                {"using_legacy": True}))
            print("      ⚠ Using legacy strategy framework")
    except Exception as e:
        results.append(DiagnosticResult("Strategies", "fail", 
            {"error": str(e)}))
        print(f"      ✗ Failed: {e}")
    
    # 7. Data Coverage Check
    print("\n[7/8] Data Coverage...")
    with db.session() as session:
        since = datetime.now(timezone.utc) - timedelta(days=7)
        coverage = session.execute(text("""
            SELECT 
                (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars WHERE timestamp >= :since) as markets_with_ohlcv,
                (SELECT COUNT(*) FROM markets WHERE status = 'open') as open_markets
        """), {"since": since}).fetchone()
        
        markets_with_data = coverage[0]
        open_markets = coverage[1]
        coverage_pct = (markets_with_data / open_markets * 100) if open_markets > 0 else 0
        
        if coverage_pct < 1:
            results.append(DiagnosticResult("Coverage", "fail", 
                {"coverage_pct": coverage_pct, "markets_with_data": markets_with_data}, critical=True))
            print(f"      ✗ CRITICAL: Only {coverage_pct:.1f}% of markets have OHLCV data!")
        elif coverage_pct < 10:
            results.append(DiagnosticResult("Coverage", "warn", 
                {"coverage_pct": coverage_pct, "markets_with_data": markets_with_data}))
            print(f"      ⚠ {coverage_pct:.1f}% coverage ({markets_with_data} markets)")
        else:
            results.append(DiagnosticResult("Coverage", "pass", 
                {"coverage_pct": coverage_pct, "markets_with_data": markets_with_data}))
            print(f"      ✓ {coverage_pct:.1f}% coverage ({markets_with_data} markets)")
    
    # 8. Collection Scripts Status
    print("\n[8/8] Collection Scripts...")
    # This is inferred from data freshness
    with db.session() as session:
        recent_ohlcv = session.execute(text("""
            SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp >= :since
        """), {"since": datetime.now(timezone.utc) - timedelta(hours=1)}).scalar()
        
        if recent_ohlcv == 0:
            results.append(DiagnosticResult("Collection", "fail", 
                {"recent_bars": 0}, critical=True))
            print("      ✗ CRITICAL: No data collection in last hour!")
            print("        → start_realtime_collection.py NOT running")
        else:
            results.append(DiagnosticResult("Collection", "pass", 
                {"recent_bars": recent_ohlcv}))
            print(f"      ✓ {recent_ohlcv} bars collected in last hour")
    
    # Summary
    print("\n" + "=" * 70)
    print("   DIAGNOSTIC SUMMARY")
    print("=" * 70)
    
    critical_failures = [r for r in results if r.status == "fail" and r.critical]
    warnings = [r for r in results if r.status == "warn"]
    passes = [r for r in results if r.status == "pass"]
    
    print(f"\n   Passed:   {len(passes)}")
    print(f"   Warnings: {len(warnings)}")
    print(f"   Failed:   {len(critical_failures)}")
    
    if critical_failures:
        print("\n" + "=" * 70)
        print("   🚨 CRITICAL ISSUES BLOCKING SIGNAL GENERATION")
        print("=" * 70)
        
        for r in critical_failures:
            print(f"\n   [{r.name}] {r.status.upper()}")
            for k, v in r.details.items():
                print(f"      {k}: {v}")
        
        print("\n" + "=" * 70)
        print("   RECOMMENDED ACTIONS")
        print("=" * 70)
        
        # Data collection issue
        if any(r.name in ["OHLCV Data", "Collection", "Coverage"] for r in critical_failures):
            print("""
   1. START DATA COLLECTION (most important):
      
      # Terminal 1: Start real-time OHLCV collection
      cd /Users/florianschabus/polytrader
      source .venv/bin/activate
      python scripts/core/start/start_realtime_collection.py --all --ohlcv-interval 5
      
      # Terminal 2 (optional): Start orderbook collection
      python scripts/core/start/start_orderbook_collection.py --mode snapshot --interval 300
""")
        
        # Market discovery issue
        if any(r.name == "Markets" for r in critical_failures):
            print("""
   2. RUN MARKET DISCOVERY:
      
      python scripts/core/start/initialize_database.py
      # or
      python -c "from polytrader.data.ingestion.market_discovery import MarketDiscoveryService; \
                 from polytrader.data.storage import get_database; \
                 svc = MarketDiscoveryService(get_database()); \
                 svc.discover_markets(status='open', limit=500)"
""")
        
        # Account issue
        if any(r.name == "Account" for r in critical_failures):
            print("""
   3. INITIALIZE ACCOUNT:
      
      python -c "from polytrader.core.account_service import AccountService; \
                 from polytrader.data.storage import get_database; \
                 from decimal import Decimal; \
                 svc = AccountService(get_database()); \
                 svc.initialize_account('default', Decimal('10000'))"
""")
    
    else:
        print("\n   ✓ No critical issues found blocking signal generation")
        
        if warnings:
            print("\n   Warnings to address:")
            for r in warnings:
                print(f"   - {r.name}: {r.details}")
    
    print("\n" + "=" * 70)
    
    return len(critical_failures) == 0


if __name__ == "__main__":
    success = run_full_diagnostic()
    sys.exit(0 if success else 1)
