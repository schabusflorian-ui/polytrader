#!/usr/bin/env python3
"""
Monitor Kelly Engine Paper Trading.

Real-time monitoring of Kelly engine performance during paper trading.
"""

import os
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import PositionRepository

logger = get_logger(__name__)


class KellyPaperTradingMonitor:
    """Monitor Kelly engine paper trading performance."""
    
    def __init__(self):
        self.database = get_database()
        self.start_time = datetime.now(timezone.utc)
    
    def get_current_positions(self):
        """Get current open positions."""
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            positions = position_repo.get_all()
            return [p for p in positions if p.quantity and p.quantity > 0]
    
    def calculate_metrics(self, positions):
        """Calculate current portfolio metrics."""
        if not positions:
            return {
                "position_count": 0,
                "total_exposure": Decimal("0"),
                "total_value": Decimal("0"),
                "unrealized_pnl": Decimal("0"),
            }
        
        total_exposure = sum(
            (p.quantity * p.entry_price) if p.entry_price else Decimal("0")
            for p in positions
        )
        
        total_value = sum(
            (p.quantity * p.current_price) if p.current_price else Decimal("0")
            for p in positions
        )
        
        unrealized_pnl = sum(
            ((p.current_price - p.entry_price) * p.quantity) 
            if (p.current_price and p.entry_price) else Decimal("0")
            for p in positions
        )
        
        return {
            "position_count": len(positions),
            "total_exposure": total_exposure,
            "total_value": total_value,
            "unrealized_pnl": unrealized_pnl,
        }
    
    def display_status(self):
        """Display current status."""
        os.system('clear' if os.name != 'nt' else 'cls')
        
        print("=" * 80)
        print("KELLY ENGINE PAPER TRADING MONITOR")
        print("=" * 80)
        print()
        
        # Runtime
        runtime = datetime.now(timezone.utc) - self.start_time
        print(f"Runtime: {runtime}")
        print(f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print()
        
        # Kelly Configuration
        print("Kelly Configuration:")
        print(f"  - Enabled: {os.getenv('USE_KELLY_BET_SIZING', 'false')}")
        print(f"  - Base Fraction: {os.getenv('KELLY_BASE_FRACTION', 'N/A')}")
        print(f"  - Max Bet: {os.getenv('KELLY_MAX_BET_FRACTION', 'N/A')}")
        print(f"  - Max Exposure: {os.getenv('KELLY_MAX_TOTAL_EXPOSURE', 'N/A')}")
        print()
        
        # Portfolio Status
        positions = self.get_current_positions()
        metrics = self.calculate_metrics(positions)
        
        print("Portfolio Status:")
        print(f"  - Open Positions: {metrics['position_count']}")
        print(f"  - Total Exposure: ${metrics['total_exposure']:,.2f}")
        print(f"  - Current Value: ${metrics['total_value']:,.2f}")
        print(f"  - Unrealized P&L: ${metrics['unrealized_pnl']:,.2f}")
        print()
        
        # Position Details
        if positions:
            print("Open Positions:")
            print("-" * 80)
            for i, pos in enumerate(positions[:10], 1):  # Show max 10
                pnl = ((pos.current_price - pos.entry_price) * pos.quantity) if (pos.current_price and pos.entry_price) else Decimal("0")
                pnl_pct = (pnl / (pos.entry_price * pos.quantity) * 100) if (pos.entry_price and pos.entry_price > 0) else 0
                
                print(f"{i}. Market: {pos.market_id[:30]}...")
                print(f"   Entry: ${pos.entry_price:.4f} | Current: ${pos.current_price:.4f}")
                print(f"   Quantity: {pos.quantity:.2f} | P&L: ${pnl:,.2f} ({pnl_pct:+.2f}%)")
                print()
            
            if len(positions) > 10:
                print(f"... and {len(positions) - 10} more positions")
                print()
        else:
            print("No open positions yet.")
            print()
        
        print("=" * 80)
        print("Press Ctrl+C to stop monitoring")
        print("=" * 80)
    
    def run(self, refresh_interval=10):
        """Run monitoring loop."""
        print("Starting Kelly Paper Trading Monitor...")
        print(f"Refresh interval: {refresh_interval} seconds")
        print()
        
        try:
            while True:
                self.display_status()
                time.sleep(refresh_interval)
        except KeyboardInterrupt:
            print("\n\nMonitoring stopped by user.")
            print("\nFinal Status:")
            self.display_status()


def main():
    """Run monitor."""
    monitor = KellyPaperTradingMonitor()
    
    # Check if Kelly is enabled
    if os.getenv("USE_KELLY_BET_SIZING", "false").lower() != "true":
        print("⚠️  WARNING: USE_KELLY_BET_SIZING is not set to 'true'")
        print()
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            print("Exiting...")
            return 1
    
    monitor.run(refresh_interval=10)
    return 0


if __name__ == "__main__":
    sys.exit(main())
