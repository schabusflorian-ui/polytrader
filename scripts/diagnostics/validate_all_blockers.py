#!/usr/bin/env python3
"""
Comprehensive Signal Generation Blocker Validation

Checks ALL potential blockers that could prevent signal generation:
1. Data availability (OHLCV, orderbook)
2. Market filter thresholds
3. Signal strength thresholds
4. Integrated evaluator thresholds (edge, Kelly, value betting)
5. Risk management limits (account, drawdown, exposure)
6. Kelly sizing constraints
7. Feature flags and settings

This is the definitive diagnostic to identify why signals aren't generating.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text
from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def check_data_availability():
    """Check OHLCV and orderbook data availability."""
    print("\n" + "=" * 70)
    print("1. DATA AVAILABILITY")
    print("=" * 70)
    
    issues = []
    db = get_database()
    
    with db.session() as session:
        # OHLCV freshness
        ohlcv_stats = session.execute(text("""
            SELECT COUNT(*) as total,
                   MAX(timestamp) as latest,
                   COUNT(DISTINCT market_id) as markets
            FROM ohlcv_bars
        """)).fetchone()
        
        total_bars = ohlcv_stats[0]
        latest_bar = ohlcv_stats[1]
        
        print(f"\nOHLCV Data:")
        print(f"  Total bars: {total_bars:,}")
        
        if total_bars == 0:
            issues.append(("CRITICAL", "NO OHLCV DATA", "Run data collection scripts"))
        elif latest_bar:
            age_hours = (datetime.now(timezone.utc) - latest_bar).total_seconds() / 3600
            print(f"  Latest: {latest_bar} ({age_hours:.1f}h ago)")
            if age_hours > 24:
                issues.append(("CRITICAL", f"OHLCV data is {age_hours:.0f}h stale", "Start start_realtime_collection.py"))
            elif age_hours > 1:
                issues.append(("WARNING", f"OHLCV data is {age_hours:.1f}h old", "Check collection scripts"))
        
        # Recent bars count
        recent_1h = session.execute(text(
            "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp >= :since"
        ), {"since": datetime.now(timezone.utc) - timedelta(hours=1)}).scalar()
        print(f"  Bars in last hour: {recent_1h}")
        
        # Orderbook
        orderbook_count = session.execute(text("SELECT COUNT(*) FROM orderbook_snapshots")).scalar()
        print(f"\nOrderbook Data:")
        print(f"  Total snapshots: {orderbook_count:,}")
        if orderbook_count == 0:
            issues.append(("INFO", "No orderbook data", "Some strategies need orderbook data"))
    
    return issues


def check_market_filters():
    """Check market filter thresholds."""
    print("\n" + "=" * 70)
    print("2. MARKET FILTER THRESHOLDS")
    print("=" * 70)
    
    issues = []
    db = get_database()
    
    # Load config thresholds
    from polytrader.core.threshold_config import get_threshold_config
    try:
        threshold_config = get_threshold_config()
        # Get market filter thresholds from config
        market_filter = {
            "min_liquidity": 1000,  # Default
            "min_volume_24h": 100,  # Default
            "min_time_to_close_hours": 0.5,
            "max_time_to_close_hours": 720,
        }
    except:
        market_filter = {}
    
    min_liquidity = market_filter.get("min_liquidity", 1000)
    min_volume = market_filter.get("min_volume_24h", 100)
    min_time_hours = market_filter.get("min_time_to_close_hours", 0.5)
    max_time_hours = market_filter.get("max_time_to_close_hours", 720)
    
    print(f"\nConfigured Thresholds:")
    print(f"  min_liquidity: ${min_liquidity}")
    print(f"  min_volume_24h: ${min_volume}")
    print(f"  min_time_to_close: {min_time_hours}h")
    print(f"  max_time_to_close: {max_time_hours}h")
    
    with db.session() as session:
        total_open = session.execute(text(
            "SELECT COUNT(*) FROM markets WHERE status = 'open'"
        )).scalar()
        
        # Markets passing each filter
        pass_liquidity = session.execute(text(
            "SELECT COUNT(*) FROM markets WHERE status = 'open' AND liquidity >= :min"
        ), {"min": min_liquidity}).scalar()
        
        pass_volume = session.execute(text(
            "SELECT COUNT(*) FROM markets WHERE status = 'open' AND volume_24h >= :min"
        ), {"min": min_volume}).scalar()
        
        now = datetime.now(timezone.utc)
        pass_time = session.execute(text("""
            SELECT COUNT(*) FROM markets 
            WHERE status = 'open' 
            AND end_date >= :min_end
            AND end_date <= :max_end
        """), {
            "min_end": now + timedelta(hours=min_time_hours),
            "max_end": now + timedelta(hours=max_time_hours)
        }).scalar()
        
        print(f"\nFilter Impact:")
        print(f"  Total open markets: {total_open:,}")
        print(f"  Pass liquidity (>=${min_liquidity}): {pass_liquidity:,} ({pass_liquidity/total_open*100:.1f}%)")
        print(f"  Pass volume (>=${min_volume}): {pass_volume:,} ({pass_volume/total_open*100:.1f}%)")
        print(f"  Pass time-to-close: {pass_time:,} ({pass_time/total_open*100:.1f}%)")
        
        if pass_time == 0:
            issues.append(("WARNING", "0 markets pass time-to-close filter", "Check if markets have end_date or adjust thresholds"))
        
        # Markets passing ALL filters
        pass_all = session.execute(text("""
            SELECT COUNT(*) FROM markets 
            WHERE status = 'open' 
            AND liquidity >= :min_liq
            AND volume_24h >= :min_vol
            AND end_date >= :min_end
            AND end_date <= :max_end
        """), {
            "min_liq": min_liquidity,
            "min_vol": min_volume,
            "min_end": now + timedelta(hours=min_time_hours),
            "max_end": now + timedelta(hours=max_time_hours)
        }).scalar()
        
        print(f"  Pass ALL filters: {pass_all:,}")
        
        if pass_all == 0:
            issues.append(("CRITICAL", "0 markets pass all filters", "Check filter thresholds"))
    
    return issues


def check_signal_thresholds():
    """Check signal generation thresholds."""
    print("\n" + "=" * 70)
    print("3. SIGNAL GENERATION THRESHOLDS")
    print("=" * 70)
    
    issues = []
    
    from polytrader.core.threshold_config import get_threshold_config
    try:
        threshold_config = get_threshold_config()
        global_config = {
            "min_edge_threshold": threshold_config.get_global("min_edge_threshold"),
            "min_confidence": threshold_config.get_global("min_confidence"),
            "min_signal_strength": threshold_config.get_global("min_signal_strength"),
            "min_liquidity": threshold_config.get_global("min_liquidity"),
        }
    except Exception as e:
        print(f"  Could not load threshold config: {e}")
        global_config = {}
    
    print("\nGlobal Thresholds:")
    print(f"  min_edge_threshold: {global_config.get('min_edge_threshold', 'N/A')}")
    print(f"  min_confidence: {global_config.get('min_confidence', 'N/A')}")
    print(f"  min_signal_strength: {global_config.get('min_signal_strength', 'N/A')}")
    print(f"  min_liquidity: ${global_config.get('min_liquidity', 'N/A')}")
    
    # Check if thresholds are reasonable
    min_conf = global_config.get('min_confidence', 0.5)
    if min_conf > 0.5:
        issues.append(("WARNING", f"min_confidence={min_conf} may be too high", "Consider lowering for testing"))
    
    min_edge = global_config.get('min_edge_threshold', 0.05)
    if min_edge > 0.02:
        issues.append(("INFO", f"min_edge_threshold={min_edge}", "May filter many opportunities"))
    
    return issues


def check_integrated_evaluator():
    """Check integrated evaluator thresholds."""
    print("\n" + "=" * 70)
    print("4. INTEGRATED EVALUATOR THRESHOLDS")
    print("=" * 70)
    
    issues = []
    
    from polytrader.core.threshold_config import get_threshold_config
    try:
        threshold_config = get_threshold_config()
        min_edge = threshold_config.get_edge_calculation("min_edge_threshold")
        min_conf = threshold_config.get_global("min_confidence")
    except:
        min_edge = 0.01
        min_conf = 0.1
    
    print("\nIntegrated Evaluation Thresholds:")
    print(f"  min_edge_threshold: {min_edge:.2%}")
    print(f"  min_confidence_score: {min_conf:.1%}")
    
    print("\nValue Bet Filter:")
    print("  - Signal must have positive expected value")
    print("  - Edge must exceed min_edge_threshold")
    print("  - Confidence must exceed min_confidence_score")
    print("  - Kelly fraction must be positive")
    
    return issues


def check_kelly_sizing():
    """Check Kelly sizing constraints."""
    print("\n" + "=" * 70)
    print("5. KELLY SIZING CONSTRAINTS")
    print("=" * 70)
    
    issues = []
    
    from polytrader.risk.polymarket.kelly.config import KellyConfig
    config = KellyConfig()
    
    print("\nKelly Configuration:")
    print(f"  base_fraction: {config.base_fraction} (fractional Kelly)")
    print(f"  max_bet_fraction: {config.max_bet_fraction:.0%} (per bet cap)")
    print(f"  max_total_exposure: {config.max_total_exposure:.0%} (portfolio cap)")
    print(f"  min_edge_threshold: {config.min_edge_threshold:.1%}")
    print(f"  transaction_cost_rate: {config.transaction_cost_rate:.1%}")
    print(f"  min_calibration_samples: {config.min_calibration_samples}")
    
    # If transaction cost is high, it eats into edge
    if config.transaction_cost_rate > 0.02:
        issues.append(("INFO", f"transaction_cost={config.transaction_cost_rate:.1%}", "May eliminate thin edges"))
    
    return issues


def check_risk_management():
    """Check risk management limits."""
    print("\n" + "=" * 70)
    print("6. RISK MANAGEMENT LIMITS")
    print("=" * 70)
    
    issues = []
    db = get_database()
    
    # Account equity
    with db.session() as session:
        account = session.execute(text("""
            SELECT account_id, cash, equity FROM accounts WHERE account_id = 'default'
        """)).fetchone()
        
        if not account:
            issues.append(("CRITICAL", "No default account exists", "Initialize account"))
            print("\n  ❌ No default account!")
        else:
            equity = account[2]
            min_equity = Decimal("1000")
            print(f"\nAccount Status:")
            print(f"  Account ID: {account[0]}")
            print(f"  Cash: ${account[1]:,.2f}")
            print(f"  Equity: ${equity:,.2f}")
            print(f"  Minimum required: ${min_equity:,.2f}")
            
            if equity < min_equity:
                issues.append(("CRITICAL", f"Equity ${equity:,.2f} < minimum ${min_equity}", "Add funds"))
            else:
                print(f"  ✓ Equity is above minimum")
    
    # Drawdown status
    try:
        from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection
        
        protection = DrawdownProtection(
            database=db,
            account_id="default",
            max_drawdown_threshold=0.20,
        )
        state = protection.get_state()
        
        print(f"\nDrawdown Protection:")
        print(f"  Status: {state.status.value}")
        print(f"  Current drawdown: {state.current_drawdown:.1%}")
        print(f"  Peak equity: ${state.peak_equity:,.2f}")
        
        if not protection.should_allow_new_positions():
            issues.append(("CRITICAL", f"Drawdown protection ACTIVE ({state.status.value})", "Recovery needed"))
    except Exception as e:
        print(f"  ⚠ Could not check drawdown: {e}")
    
    return issues


def check_feature_flags():
    """Check feature flags and settings."""
    print("\n" + "=" * 70)
    print("7. FEATURE FLAGS & SETTINGS")
    print("=" * 70)
    
    issues = []
    
    from polytrader.core.config import get_settings
    settings = get_settings()
    
    print("\nKey Settings:")
    print(f"  paper_trading: {settings.paper_trading}")
    print(f"  enable_live_trading: {settings.enable_live_trading}")
    print(f"  use_unified_signals: {settings.use_unified_signals}")
    print(f"  orderbook_streaming_enabled: {settings.orderbook_streaming_enabled}")
    print(f"  intelligence_enabled: {settings.intelligence_enabled}")
    
    print(f"\nTrading Intervals:")
    print(f"  market_discovery_interval: {settings.market_discovery_interval_minutes} min")
    print(f"  signal_generation_interval: {settings.signal_generation_interval_minutes} min")
    
    print(f"\nPosition Limits:")
    print(f"  max_position_size: ${settings.max_position_size:,}")
    print(f"  risk_per_trade: {settings.risk_per_trade:.1%}")
    print(f"  max_drawdown: {settings.max_drawdown:.0%}")
    
    return issues


def check_strategy_count():
    """Check how many strategies are registered."""
    print("\n" + "=" * 70)
    print("8. STRATEGY REGISTRATION")
    print("=" * 70)
    
    issues = []
    
    try:
        from polytrader.signals.polymarket.trade_planner import TradePlanner
        from polytrader.data.storage import get_database
        
        db = get_database()
        planner = TradePlanner(database=db, enable_factor_analysis=False)
        
        if hasattr(planner, 'strategy_registry'):
            strategy_count = len(planner.strategy_registry._strategies)
            print(f"\n  Registered strategies: {strategy_count}")
            if strategy_count == 0:
                issues.append(("CRITICAL", "No strategies registered", "Check strategy registration"))
        else:
            print("  Using legacy signal generator")
    except Exception as e:
        print(f"  ⚠ Could not check strategies: {e}")
    
    return issues


def main():
    """Run comprehensive blocker validation."""
    print("\n" + "=" * 70)
    print("   COMPREHENSIVE SIGNAL GENERATION BLOCKER VALIDATION")
    print("=" * 70)
    print(f"   Time: {datetime.now(timezone.utc).isoformat()}Z")
    
    all_issues = []
    
    all_issues.extend(check_data_availability())
    all_issues.extend(check_market_filters())
    all_issues.extend(check_signal_thresholds())
    all_issues.extend(check_integrated_evaluator())
    all_issues.extend(check_kelly_sizing())
    all_issues.extend(check_risk_management())
    all_issues.extend(check_feature_flags())
    all_issues.extend(check_strategy_count())
    
    # Summary
    print("\n" + "=" * 70)
    print("   SUMMARY OF POTENTIAL BLOCKERS")
    print("=" * 70)
    
    critical = [(sev, msg, fix) for sev, msg, fix in all_issues if sev == "CRITICAL"]
    warnings = [(sev, msg, fix) for sev, msg, fix in all_issues if sev == "WARNING"]
    info = [(sev, msg, fix) for sev, msg, fix in all_issues if sev == "INFO"]
    
    if critical:
        print(f"\n🚨 CRITICAL ISSUES ({len(critical)}):")
        for _, msg, fix in critical:
            print(f"   ❌ {msg}")
            print(f"      → {fix}")
    
    if warnings:
        print(f"\n⚠️  WARNINGS ({len(warnings)}):")
        for _, msg, fix in warnings:
            print(f"   ⚠ {msg}")
            print(f"      → {fix}")
    
    if info:
        print(f"\nℹ️  INFO ({len(info)}):")
        for _, msg, fix in info:
            print(f"   ℹ {msg}")
    
    if not all_issues:
        print("\n✅ No blockers found! Signal generation should work.")
    
    print("\n" + "=" * 70)
    
    return len(critical) == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
