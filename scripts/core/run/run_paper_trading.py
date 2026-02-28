#!/usr/bin/env python3
"""
Paper Trading with Microstructure Signals

Runs microstructure signal generation across multiple markets with:
- Real-time signal generation
- Position tracking
- P&L monitoring
- Risk controls enforced
"""

import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar, Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.signals.polymarket.microstructure_signal_generator import (
    MicrostructureSignalGenerator,
    MicrostructureSignal,
)

logger = get_logger(__name__)


class PaperTradingEngine:
    """Paper trading engine for microstructure strategies."""
    
    def __init__(
        self,
        database: Database,
        initial_capital: Decimal = Decimal("10000"),
        max_markets: int = 50,
    ):
        """Initialize paper trading engine.
        
        Args:
            database: Database instance.
            initial_capital: Starting capital.
            max_markets: Maximum markets to monitor.
        """
        self.database = database
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.max_markets = max_markets
        
        # Initialize signal generator
        self.signal_generator = MicrostructureSignalGenerator(
            max_position_pct=0.10,  # 10% max per trade
            min_confidence=0.40,  # 40% minimum confidence
            max_spread_pct=5.0,  # 5% maximum spread
            min_volume=50.0,  # $50 minimum volume
        )
        
        # Track positions and performance
        self.active_positions: Dict[str, MicrostructureSignal] = {}
        self.closed_trades: List[Dict] = []
        self.signals_generated: List[MicrostructureSignal] = []
        
        # Performance tracking
        self.start_time = datetime.now(timezone.utc)
        self.last_update = self.start_time
    
    def run(
        self,
        duration_hours: int = 24,
        check_interval_minutes: int = 5,
    ):
        """Run paper trading.
        
        Args:
            duration_hours: How long to run (hours).
            check_interval_minutes: How often to check for signals (minutes).
        """
        print("=" * 70)
        print("MICROSTRUCTURE PAPER TRADING")
        print("=" * 70)
        print()
        print(f"Initial Capital: ${self.initial_capital:,.2f}")
        print(f"Max Markets: {self.max_markets}")
        print(f"Duration: {duration_hours} hours")
        print(f"Check Interval: {check_interval_minutes} minutes")
        print()
        print("Risk Controls:")
        print("  Reversion: 0.3% SL, 1.0% TP, $500 max")
        print("  Momentum: 0.5% SL, 2.0% TP, $300 max")
        print()
        print("Starting paper trading...")
        print()
        
        # Find markets to monitor
        markets = self._find_markets()
        if not markets:
            print("❌ No markets found with sufficient data!")
            return
        
        print(f"✅ Monitoring {len(markets)} markets")
        print()
        
        # Run trading loop
        end_time = datetime.now(timezone.utc) + timedelta(hours=duration_hours)
        iteration = 0
        
        while datetime.now(timezone.utc) < end_time:
            iteration += 1
            current_time = datetime.now(timezone.utc)
            
            print(f"[{current_time.strftime('%H:%M:%S')}] Iteration #{iteration}")
            print("-" * 70)
            
            # Generate signals for all markets
            new_signals = self._generate_signals_for_markets(markets)
            
            # Update existing positions
            self._update_positions(markets)
            
            # Display status
            self._display_status(new_signals)
            
            # Sleep until next check
            if datetime.now(timezone.utc) < end_time:
                print(f"\n⏳ Sleeping {check_interval_minutes} minutes until next check...")
                print()
                time.sleep(check_interval_minutes * 60)
        
        # Final summary
        self._display_final_summary()
    
    def _find_markets(self) -> List[tuple]:
        """Find markets with sufficient OHLCV data.
        
        Returns:
            List of (market_id, outcome_id) tuples.
        """
        with self.database.session() as session:
            from sqlalchemy import text
            
            result = session.execute(
                text("""
                    SELECT market_id, outcome_id, COUNT(*) as bar_count
                    FROM ohlcv_bars
                    WHERE timestamp >= NOW() - INTERVAL '24 hours'
                    GROUP BY market_id, outcome_id
                    HAVING COUNT(*) >= 50
                    ORDER BY bar_count DESC
                    LIMIT :max_markets
                """),
                {"max_markets": self.max_markets}
            )
            
            return [(row[0], row[1]) for row in result]
    
    def _generate_signals_for_markets(
        self,
        markets: List[tuple],
    ) -> List[MicrostructureSignal]:
        """Generate signals for all markets.
        
        Args:
            markets: List of (market_id, outcome_id) tuples.
            
        Returns:
            List of new signals.
        """
        new_signals = []
        
        for market_id, outcome_id in markets:
            # Get OHLCV bars
            bars = self._get_ohlcv_bars(market_id, outcome_id)
            if not bars:
                continue
            
            # Generate signals
            signals = self.signal_generator.generate_signals(
                market_id, outcome_id, bars, self.current_capital
            )
            
            # Process new signals
            for signal in signals:
                # Check if we already have a position
                key = f"{market_id}_{outcome_id}"
                if key in self.active_positions:
                    continue  # Skip if already in position
                
                # Add signal
                new_signals.append(signal)
                self.signals_generated.append(signal)
                
                # Enter position
                self.active_positions[key] = signal
                
                logger.info(
                    "position_opened",
                    market_id=market_id[:16],
                    direction=signal.direction.name,
                    type=signal.signal_type,
                    entry=f"${signal.entry_price:.4f}",
                    size=f"${signal.position_size:.2f}",
                    sl=f"${signal.stop_loss_price:.4f}",
                    tp=f"${signal.take_profit_price:.4f}",
                )
        
        return new_signals
    
    def _update_positions(self, markets: List[tuple]):
        """Update existing positions and check exit conditions.
        
        Args:
            markets: List of (market_id, outcome_id) tuples.
        """
        positions_to_close = []
        
        for key, signal in self.active_positions.items():
            market_id, outcome_id = key.split("_", 1)
            
            # Get current price
            bars = self._get_ohlcv_bars(market_id, outcome_id)
            if not bars:
                continue
            
            current_price = float(bars[-1].close)
            
            # Check exit conditions
            exit_reason = self._check_exit_conditions(signal, current_price)
            
            if exit_reason:
                positions_to_close.append((key, signal, current_price, exit_reason))
        
        # Close positions
        for key, signal, exit_price, reason in positions_to_close:
            self._close_position(key, signal, exit_price, reason)
    
    def _check_exit_conditions(
        self,
        signal: MicrostructureSignal,
        current_price: float,
    ) -> Optional[str]:
        """Check if position should be closed.
        
        Args:
            signal: Position signal.
            current_price: Current price.
            
        Returns:
            Exit reason if should close, None otherwise.
        """
        # Check stop loss
        if signal.direction.value > 0:  # LONG
            if current_price <= signal.stop_loss_price:
                return "stop_loss"
            if current_price >= signal.take_profit_price:
                return "take_profit"
        else:  # SHORT
            if current_price >= signal.stop_loss_price:
                return "stop_loss"
            if current_price <= signal.take_profit_price:
                return "take_profit"
        
        # Check time horizon
        time_held = (datetime.now(timezone.utc) - signal.timestamp).total_seconds() / 3600
        if time_held >= signal.time_horizon_hours:
            return "time_exit"
        
        return None
    
    def _close_position(
        self,
        key: str,
        signal: MicrostructureSignal,
        exit_price: float,
        reason: str,
    ):
        """Close a position.
        
        Args:
            key: Position key.
            signal: Position signal.
            exit_price: Exit price.
            reason: Exit reason.
        """
        # Calculate P&L (convert all to Decimal for consistency)
        exit_price_dec = Decimal(str(exit_price))
        entry_price_dec = Decimal(str(signal.entry_price))
        position_size_dec = Decimal(str(signal.position_size))
        
        if signal.direction.value > 0:  # LONG
            pnl = (exit_price_dec - entry_price_dec) / entry_price_dec * position_size_dec
        else:  # SHORT
            pnl = (entry_price_dec - exit_price_dec) / entry_price_dec * position_size_dec
        
        # Update capital
        self.current_capital += pnl
        
        # Record trade
        trade = {
            'market_id': signal.market_id,
            'outcome_id': signal.outcome_id,
            'direction': signal.direction.name,
            'signal_type': signal.signal_type,
            'entry_price': signal.entry_price,
            'exit_price': exit_price,
            'entry_time': signal.timestamp,
            'exit_time': datetime.now(timezone.utc),
            'size': float(signal.position_size),
            'pnl': float(pnl),
            'pnl_pct': float(pnl / signal.position_size * 100),
            'reason': reason,
            'confidence': signal.confidence,
        }
        self.closed_trades.append(trade)
        
        logger.info(
            "position_closed",
            market_id=signal.market_id[:16],
            direction=signal.direction.name,
            pnl=f"${float(pnl):.2f}",
            pnl_pct=f"{trade['pnl_pct']:.2f}%",
            reason=reason,
        )
        
        del self.active_positions[key]
    
    def _get_ohlcv_bars(
        self,
        market_id: str,
        outcome_id: str,
        limit: int = 100,
    ) -> List[OHLCVBar]:
        """Get OHLCV bars for a market.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            limit: Number of bars to fetch.
            
        Returns:
            List of OHLCV bars.
        """
        with self.database.session() as session:
            ohlcv_repo = OHLCVBarRepository(session)
            bar_models = ohlcv_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=limit,
            )
            
            bars = []
            for model in bar_models:
                bar = OHLCVBar(
                    market_id=model.market_id,
                    outcome_id=model.outcome_id,
                    timestamp=model.timestamp,
                    timeframe=Timeframe(model.timeframe) if model.timeframe else Timeframe.MINUTE_5,
                    open=model.open,
                    high=model.high,
                    low=model.low,
                    close=model.close,
                    volume=model.volume,
                )
                bars.append(bar)
            
            return bars
    
    def _display_status(self, new_signals: List[MicrostructureSignal]):
        """Display current status.
        
        Args:
            new_signals: New signals generated this iteration.
        """
        print(f"  New Signals: {len(new_signals)}")
        print(f"  Active Positions: {len(self.active_positions)}")
        print(f"  Closed Trades: {len(self.closed_trades)}")
        print(f"  Current Capital: ${self.current_capital:,.2f}")
        
        if self.closed_trades:
            total_pnl = sum(t['pnl'] for t in self.closed_trades)
            print(f"  Total P&L: ${total_pnl:,.2f}")
        
        # Show new signals
        if new_signals:
            print()
            print("  📊 New Signals:")
            for s in new_signals:
                print(f"     {s.direction.name} {s.signal_type} @ ${s.entry_price:.4f}")
                print(f"        Size: ${s.position_size:.2f} | SL: ${s.stop_loss_price:.4f} | TP: ${s.take_profit_price:.4f}")
                print(f"        Reason: {s.reasoning}")
    
    def _display_final_summary(self):
        """Display final summary."""
        print("\n" + "=" * 70)
        print("PAPER TRADING SUMMARY")
        print("=" * 70)
        print()
        
        # Overall stats
        runtime = (datetime.now(timezone.utc) - self.start_time).total_seconds() / 3600
        print(f"📊 Session Stats:")
        print(f"   Runtime: {runtime:.1f} hours")
        print(f"   Signals Generated: {len(self.signals_generated)}")
        print(f"   Trades Closed: {len(self.closed_trades)}")
        print(f"   Positions Open: {len(self.active_positions)}")
        print()
        
        # Capital and P&L
        total_pnl = sum(t['pnl'] for t in self.closed_trades)
        total_return = (self.current_capital / self.initial_capital - 1) * 100
        
        print(f"💰 Performance:")
        print(f"   Initial Capital: ${self.initial_capital:,.2f}")
        print(f"   Current Capital: ${self.current_capital:,.2f}")
        print(f"   Total P&L: ${total_pnl:,.2f}")
        print(f"   Total Return: {total_return:.2f}%")
        print()
        
        # Trade statistics
        if self.closed_trades:
            winning = [t for t in self.closed_trades if t['pnl'] > 0]
            losing = [t for t in self.closed_trades if t['pnl'] <= 0]
            
            print(f"📈 Trade Analysis:")
            print(f"   Win Rate: {len(winning) / len(self.closed_trades) * 100:.1f}%")
            print(f"   Winning Trades: {len(winning)}")
            print(f"   Losing Trades: {len(losing)}")
            
            if winning:
                avg_win = sum(t['pnl'] for t in winning) / len(winning)
                print(f"   Average Win: ${avg_win:.2f}")
            
            if losing:
                avg_loss = sum(t['pnl'] for t in losing) / len(losing)
                print(f"   Average Loss: ${avg_loss:.2f}")
            
            # Signal type breakdown
            reversion = [t for t in self.closed_trades if t['signal_type'] == 'reversion']
            momentum = [t for t in self.closed_trades if t['signal_type'] == 'momentum']
            
            print()
            print(f"🎯 By Signal Type:")
            if reversion:
                rev_pnl = sum(t['pnl'] for t in reversion)
                print(f"   Reversion: {len(reversion)} trades, ${rev_pnl:.2f} P&L")
            if momentum:
                mom_pnl = sum(t['pnl'] for t in momentum)
                print(f"   Momentum: {len(momentum)} trades, ${mom_pnl:.2f} P&L")
        
        print()
        
        # Assessment
        if total_return > 0:
            print("✅ Profitable session!")
        elif total_return == 0:
            print("⚠️  Break-even session")
        else:
            print("❌ Losing session - review parameters")
        
        print()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Run microstructure paper trading")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital")
    parser.add_argument("--markets", type=int, default=50, help="Max markets to monitor")
    parser.add_argument("--duration", type=int, default=24, help="Duration in hours")
    parser.add_argument("--interval", type=int, default=5, help="Check interval in minutes")
    
    args = parser.parse_args()
    
    # Initialize
    settings = get_settings()
    database = Database(database_url=settings.database_url)
    
    # Run paper trading
    engine = PaperTradingEngine(
        database=database,
        initial_capital=Decimal(str(args.capital)),
        max_markets=args.markets,
    )
    
    try:
        engine.run(
            duration_hours=args.duration,
            check_interval_minutes=args.interval,
        )
    except KeyboardInterrupt:
        print("\n\n⚠️  Paper trading stopped by user")
        engine._display_final_summary()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
