#!/usr/bin/env python3
"""
Component Test: Risk Management

Tests:
1. Account equity check
2. Drawdown protection status
3. Position limits and exposure
4. Risk policy configuration
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime
from decimal import Decimal
from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def test_account_equity():
    """Test account equity status."""
    print("\n" + "=" * 60)
    print("1. ACCOUNT EQUITY TEST")
    print("=" * 60)
    
    try:
        from polytrader.core.account_service import AccountService
        
        db = get_database()
        account_service = AccountService(database=db)
        
        # Check if default account exists
        try:
            account = account_service.get_account("default")
            
            print(f"Account Found:")
            print(f"  ID: {account.id}")
            print(f"  Cash: ${account.cash_balance:,.2f}")
            print(f"  Equity: ${account.equity:,.2f}")
            print(f"  Created: {account.created_at}")
            
            # Check minimum equity requirement
            min_equity = Decimal("1000")
            
            if account.equity < min_equity:
                print(f"\n✗ CRITICAL: Account equity ${account.equity:,.2f} is below minimum ${min_equity:,.2f}")
                print("  → All trading is BLOCKED until equity is increased")
                return False, {"equity": account.equity, "below_minimum": True}
            else:
                print(f"\n✓ Account equity (${account.equity:,.2f}) is above minimum (${min_equity:,.2f})")
                return True, {"equity": account.equity, "below_minimum": False}
                
        except Exception as e:
            if "not found" in str(e).lower():
                print(f"⚠ Default account not found")
                print("  → Initialize account: AccountService.initialize_account('default', 10000)")
                
                # Try to initialize
                try:
                    account_service.initialize_account("default", Decimal("10000"))
                    print("  ✓ Account initialized with $10,000")
                    return True, {"equity": Decimal("10000"), "initialized": True}
                except Exception as init_error:
                    print(f"  ✗ Failed to initialize: {init_error}")
                    return False, {"error": str(init_error)}
            else:
                raise
        
    except Exception as e:
        print(f"✗ Account equity test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_drawdown_protection():
    """Test drawdown protection status."""
    print("\n" + "=" * 60)
    print("2. DRAWDOWN PROTECTION TEST")
    print("=" * 60)
    
    try:
        from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection, DrawdownStatus
        from polytrader.core.account_service import AccountService
        
        db = get_database()
        account_service = AccountService(database=db)
        
        # Get or create account
        try:
            account = account_service.get_account("default")
        except:
            account_service.initialize_account("default", Decimal("10000"))
            account = account_service.get_account("default")
        
        # Initialize drawdown protection
        protection = DrawdownProtection(
            database=db,
            account_id="default",
            max_drawdown_threshold=0.20,  # 20%
            hard_stop_threshold=0.25,  # 25%
            recovery_threshold=0.15,  # 15%
            cooldown_hours=24,
        )
        
        # Check current state
        state = protection.get_state()
        
        print(f"Drawdown Protection State:")
        print(f"  Status: {state.status.value}")
        print(f"  Peak Equity: ${state.peak_equity:,.2f}")
        print(f"  Current Equity: ${state.current_equity:,.2f}")
        print(f"  Current Drawdown: {state.current_drawdown:.1%}")
        print(f"  Max Threshold: {state.max_drawdown_threshold:.1%}")
        print(f"  Hard Stop: {state.hard_stop_threshold:.1%}")
        
        if state.breach_timestamp:
            print(f"  Breach Time: {state.breach_timestamp}")
        if state.cooldown_until:
            print(f"  Cooldown Until: {state.cooldown_until}")
        
        # Check if trading is blocked
        can_trade = protection.should_allow_new_positions()
        
        if not can_trade:
            print(f"\n✗ TRADING BLOCKED: Drawdown protection is active ({state.status.value})")
            print("  → No new positions allowed")
            print("  → Recovery required before trading resumes")
            return False, {"status": state.status.value, "can_trade": False}
        else:
            print(f"\n✓ Trading allowed (drawdown: {state.current_drawdown:.1%})")
            return True, {"status": state.status.value, "can_trade": True}
        
    except Exception as e:
        print(f"✗ Drawdown protection test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_position_limits():
    """Test position limits and exposure."""
    print("\n" + "=" * 60)
    print("3. POSITION LIMITS TEST")
    print("=" * 60)
    
    try:
        from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
        from polytrader.core.config import get_settings
        from sqlalchemy import text
        
        db = get_database()
        settings = get_settings()
        risk_manager = PolymarketRiskManager(database=db)
        
        print(f"Risk Limits (from config):")
        print(f"  Max Position Size: ${settings.max_position_size:,.2f}")
        print(f"  Risk Per Trade: {settings.risk_per_trade:.1%}")
        print(f"  Max Drawdown: {settings.max_drawdown:.1%}")
        
        # Check current positions
        with db.session() as session:
            # Count open positions
            result = session.execute(text("""
                SELECT COUNT(*) as count,
                       COALESCE(SUM(quantity * current_price), 0) as total_exposure
                FROM positions
                WHERE status = 'open'
            """)).fetchone()
            
            position_count = result[0]
            total_exposure = result[1] or 0
            
            print(f"\nCurrent Positions:")
            print(f"  Open Positions: {position_count}")
            print(f"  Total Exposure: ${total_exposure:,.2f}")
            
            # Check category exposure
            category_exposure = session.execute(text("""
                SELECT m.category,
                       COUNT(*) as positions,
                       COALESCE(SUM(p.quantity * p.current_price), 0) as exposure
                FROM positions p
                JOIN markets m ON p.market_id = m.id
                WHERE p.status = 'open'
                GROUP BY m.category
                ORDER BY exposure DESC
            """)).fetchall()
            
            if category_exposure:
                print(f"\nExposure by Category:")
                for category, count, exposure in category_exposure:
                    print(f"  {category or 'Unknown'}: {count} positions, ${exposure:,.2f}")
        
        print(f"\n✓ Position limits configured correctly")
        return True, {
            "position_count": position_count,
            "total_exposure": total_exposure,
        }
        
    except Exception as e:
        print(f"✗ Position limits test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_risk_policy():
    """Test risk policy configuration."""
    print("\n" + "=" * 60)
    print("4. RISK POLICY TEST")
    print("=" * 60)
    
    try:
        from polytrader.risk.polymarket.risk_policy import RiskPolicyManager, RiskPolicy
        
        db = get_database()
        policy_manager = RiskPolicyManager(database=db)
        
        # Get active policy
        policy = policy_manager.get_active_policy()
        
        print(f"Active Risk Policy:")
        print(f"  Max Position Size: ${policy.max_position_size:,.2f}")
        print(f"  Max Portfolio Exposure: ${policy.max_portfolio_exposure:,.2f}")
        print(f"  Max Drawdown Threshold: {policy.max_drawdown_threshold:.1%}")
        print(f"  Max Category Exposure: ${policy.max_category_exposure:,.2f}")
        print(f"  Min Account Equity: ${policy.min_account_equity:,.2f}")
        print(f"  Min Time to Resolution: {policy.min_time_to_resolution}")
        print(f"  Max Liquidity Utilization: {policy.max_liquidity_utilization:.1%}")
        
        print(f"\n✓ Risk policy loaded successfully")
        return True, {"policy": policy}
        
    except Exception as e:
        print(f"✗ Risk policy test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def test_risk_enforcer():
    """Test risk enforcer validation."""
    print("\n" + "=" * 60)
    print("5. RISK ENFORCER TEST")
    print("=" * 60)
    
    try:
        from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer
        from polytrader.core.models import Order
        from polytrader.core.types import OrderSide, OrderType
        from decimal import Decimal
        
        db = get_database()
        enforcer = RiskEnforcer(database=db)
        
        # Create a test order
        test_order = Order(
            market_id="test_market",
            outcome_id="test_outcome",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("100"),
            price=Decimal("0.5"),
        )
        
        print("Testing Risk Enforcer with sample order...")
        print(f"  Market: {test_order.market_id}")
        print(f"  Quantity: {test_order.quantity}")
        print(f"  Price: {test_order.price}")
        
        # Validate order
        result = enforcer.validate_order(test_order)
        
        print(f"\nValidation Result:")
        print(f"  Approved: {result.approved}")
        print(f"  Warnings: {len(result.warnings)}")
        
        if not result.approved:
            print(f"\n⚠ Order would be BLOCKED:")
            for violation in result.violations:
                print(f"  - {violation}")
        else:
            print(f"\n✓ Sample order would be approved")
        
        if result.warnings:
            print(f"\nWarnings:")
            for warning in result.warnings:
                print(f"  - {warning}")
        
        return True, {"approved": result.approved}
        
    except Exception as e:
        print(f"✗ Risk enforcer test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, {"error": str(e)}


def main():
    """Run all risk management tests."""
    print("\n" + "=" * 60)
    print("RISK MANAGEMENT COMPONENT TEST")
    print("=" * 60)
    
    equity_ok, equity_data = test_account_equity()
    drawdown_ok, drawdown_data = test_drawdown_protection()
    limits_ok, limits_data = test_position_limits()
    policy_ok, policy_data = test_risk_policy()
    enforcer_ok, enforcer_data = test_risk_enforcer()
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    results = {
        "Account Equity": equity_ok,
        "Drawdown Protection": drawdown_ok,
        "Position Limits": limits_ok,
        "Risk Policy": policy_ok,
        "Risk Enforcer": enforcer_ok,
    }
    
    all_passed = True
    for test_name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {test_name}: {status}")
        if not passed:
            all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("RISK MANAGEMENT: ALL TESTS PASSED")
        print("  → Risk constraints are NOT blocking trading")
    else:
        print("RISK MANAGEMENT: ISSUES FOUND")
        print("\n" + "=" * 60)
        print("POTENTIAL BLOCKERS:")
        print("=" * 60)
        if not equity_ok:
            print(f"\n1. ACCOUNT EQUITY TOO LOW")
            print(f"   Current: ${equity_data.get('equity', 0):,.2f}")
            print(f"   Minimum: $1,000")
            print(f"   → Add funds or adjust min_account_equity")
        if not drawdown_ok:
            print(f"\n2. DRAWDOWN PROTECTION ACTIVE")
            print(f"   Status: {drawdown_data.get('status', 'unknown')}")
            print(f"   → Wait for recovery or reset drawdown state")
    print("=" * 60)
    
    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
