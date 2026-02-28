#!/usr/bin/env python3
"""
Paper Trading Monitor

Real-time monitoring dashboard for paper trading status.
"""

import time
from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.account_service import AccountService
from polytrader.data.storage import get_database, PositionRepository, RiskControlRepository
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def clear_screen():
    """Clear terminal screen."""
    print("\033[2J\033[H", end="")


def format_currency(value: Decimal) -> str:
    """Format decimal as currency."""
    return f"${value:.2f}"


def format_percent(value: Decimal) -> str:
    """Format decimal as percentage."""
    return f"{value * 100:.2f}%"


def get_system_status(db):
    """Get current system status."""
    status = {
        "timestamp": datetime.now(timezone.utc),
        "account": None,
        "positions": [],
        "risk_controls": [],
        "recent_trades": [],
    }
    
    try:
        with db.session() as session:
            # Get account
            account_service = AccountService(database=db)
            status["account"] = account_service.get_account(session)
            
            # Get positions
            position_repo = PositionRepository(session)
            from polytrader.data.storage.models import PositionModel
            active_positions = session.query(PositionModel).filter(
                PositionModel.quantity > 0
            ).all()
            status["positions"] = active_positions
            
            # Get risk controls
            risk_repo = RiskControlRepository(session)
            status["risk_controls"] = risk_repo.get_active_controls()
            
    except Exception as e:
        logger.error("status_fetch_failed", error=str(e))
    
    return status


def render_dashboard(status: dict):
    """Render monitoring dashboard."""
    clear_screen()
    
    print("=" * 80)
    print("🎯 POLYTRADER PAPER TRADING MONITOR")
    print("=" * 80)
    print(f"Last Updated: {status['timestamp'].strftime('%Y-%m-%d %H:%M:%S')}")
    print("")
    
    # Account Status
    print("💰 ACCOUNT STATUS")
    print("-" * 80)
    if status["account"]:
        account = status["account"]
        print(f"Cash Balance:    {format_currency(account.cash_balance)}")
        print(f"Total Equity:    {format_currency(account.equity)}")
        print(f"Realized P&L:    {format_currency(account.realized_pnl)}")
        print(f"Unrealized P&L:  {format_currency(account.unrealized_pnl)}")
        
        # Calculate returns
        initial_balance = Decimal("1000.00")  # From config
        returns = (account.equity - initial_balance) / initial_balance
        color = "\033[0;32m" if returns >= 0 else "\033[0;31m"
        print(f"Total Return:    {color}{format_percent(returns)}\033[0m")
    else:
        print("No account found")
    print("")
    
    # Positions
    print(f"📊 ACTIVE POSITIONS ({len(status['positions'])})")
    print("-" * 80)
    if status["positions"]:
        for pos in status["positions"]:
            pnl = (pos.current_price - pos.entry_price) * pos.quantity
            pnl_pct = (pos.current_price - pos.entry_price) / pos.entry_price if pos.entry_price else 0
            
            color = "\033[0;32m" if pnl >= 0 else "\033[0;31m"
            
            print(f"Market: {pos.market_id[:20]}...")
            print(f"  Quantity:      {pos.quantity}")
            print(f"  Entry Price:   {format_currency(pos.entry_price)}")
            print(f"  Current Price: {format_currency(pos.current_price)}")
            print(f"  P&L:           {color}{format_currency(pnl)} ({format_percent(pnl_pct)})\033[0m")
            print("")
    else:
        print("No active positions")
    print("")
    
    # Risk Controls
    print(f"🛡️  RISK CONTROLS ({len(status['risk_controls'])})")
    print("-" * 80)
    if status["risk_controls"]:
        for control in status["risk_controls"]:
            print(f"Type: {control.control_type}")
            print(f"  Market: {control.market_id[:20]}...")
            if control.trigger_price:
                print(f"  Trigger Price: {format_currency(control.trigger_price)}")
            if control.trigger_pnl_pct:
                print(f"  Trigger P&L:   {format_percent(control.trigger_pnl_pct)}")
            print(f"  Status: {control.status}")
            print("")
    else:
        print("No active risk controls")
    print("")
    
    # Instructions
    print("=" * 80)
    print("Press Ctrl+C to exit monitoring")
    print("=" * 80)


def main():
    """Run monitoring loop."""
    db = get_database()
    
    try:
        while True:
            status = get_system_status(db)
            render_dashboard(status)
            time.sleep(5)  # Update every 5 seconds
            
    except KeyboardInterrupt:
        print("\n\nMonitoring stopped.")
        return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
