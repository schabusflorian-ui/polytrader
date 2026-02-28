#!/usr/bin/env python3
"""
Backtest microstructure strategies using OHLCV data.

Tests Imbalance Reversion and Informed Flow Following strategies
with the OHLCV proxy against historical data.
"""

import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar, Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.data.storage.repositories.market_repository import MarketRepository, OutcomeRepository
from polytrader.signals.polymarket.strategies.microstructure_strategies import (
    ImbalanceReversionStrategy,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

logger = get_logger(__name__)


class MicrostructureBacktest:
    """Backtest microstructure strategies with OHLCV data."""
    
    def __init__(self, database: Database):
        """Initialize backtest.
        
        Args:
            database: Database instance.
        """
        self.database = database
        self.strategy = ImbalanceReversionStrategy(use_ohlcv_proxy=True)
        
        # Track results
        self.trades: List[Dict] = []
        self.equity_curve: List[tuple[datetime, Decimal]] = []
        self.initial_capital = Decimal("10000")
        self.current_capital = self.initial_capital
        self.positions: Dict[str, Dict] = {}
    
    def run(
        self,
        start_date: datetime,
        end_date: datetime,
        min_bars: int = 50,
        max_markets: int = 10,
    ) -> Dict:
        """Run backtest.
        
        Args:
            start_date: Start date.
            end_date: End date.
            min_bars: Minimum bars required per market.
            max_markets: Maximum markets to test.
            
        Returns:
            Backtest results dictionary.
        """
        print("=" * 70)
        print("Microstructure Strategy Backtest")
        print("=" * 70)
        print(f"\nStrategy: {self.strategy.name} v{self.strategy.version}")
        print(f"Period: {start_date.date()} to {end_date.date()}")
        print(f"Initial Capital: ${self.initial_capital:,.2f}")
        print()
        
        # Find markets with sufficient data
        print("1. Finding markets with sufficient OHLCV data...")
        markets_to_test = self._find_suitable_markets(start_date, end_date, min_bars, max_markets)
        
        if not markets_to_test:
            print("❌ No markets found with sufficient data!")
            return {}
        
        print(f"✅ Found {len(markets_to_test)} markets to backtest")
        print()
        
        # Run backtest for each market
        print("2. Running backtest...")
        for i, (market_id, outcome_id, bar_count) in enumerate(markets_to_test, 1):
            print(f"\n   [{i}/{len(markets_to_test)}] Testing market {market_id[:20]}...")
            print(f"       Outcome: {outcome_id[:20]}... ({bar_count} bars)")
            
            try:
                self._backtest_market(market_id, outcome_id, start_date, end_date)
            except Exception as e:
                logger.error("backtest_market_failed", market_id=market_id[:16], error=str(e))
                print(f"       ❌ Error: {str(e)}")
        
        # Calculate results
        print("\n3. Calculating results...")
        results = self._calculate_results()
        
        # Display results
        self._display_results(results)
        
        return results
    
    def _find_suitable_markets(
        self,
        start_date: datetime,
        end_date: datetime,
        min_bars: int,
        max_markets: int,
    ) -> List[tuple[str, str, int]]:
        """Find markets with sufficient OHLCV data.
        
        Returns:
            List of (market_id, outcome_id, bar_count) tuples.
        """
        with self.database.session() as session:
            from sqlalchemy import text
            
            result = session.execute(
                text("""
                    SELECT market_id, outcome_id, COUNT(*) as bar_count
                    FROM ohlcv_bars
                    WHERE timestamp >= :start_date
                      AND timestamp <= :end_date
                    GROUP BY market_id, outcome_id
                    HAVING COUNT(*) >= :min_bars
                    ORDER BY bar_count DESC
                    LIMIT :max_markets
                """),
                {
                    "start_date": start_date,
                    "end_date": end_date,
                    "min_bars": min_bars,
                    "max_markets": max_markets,
                }
            )
            
            return [(row[0], row[1], row[2]) for row in result]
    
    def _backtest_market(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
    ):
        """Backtest a single market.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start date.
            end_date: End date.
        """
        # Get OHLCV bars
        with self.database.session() as session:
            ohlcv_repo = OHLCVBarRepository(session)
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            # Fetch market and outcome
            market = market_repo.get(market_id)
            outcome = outcome_repo.get(outcome_id)
            
            if not market or not outcome:
                return
            
            # Fetch bars
            bar_models = ohlcv_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=1000,  # Get up to 1000 bars
            )
            
            if not bar_models:
                return
            
            # Convert to domain models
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
        
        # Sort bars by timestamp
        bars.sort(key=lambda b: b.timestamp)
        
        # Simulate trading through time
        for i in range(50, len(bars)):  # Need 50 bars for strategy
            current_bars = bars[:i+1]
            current_bar = bars[i]
            
            # Create market data
            import pandas as pd
            
            # Convert bars to DataFrame for MarketData
            ohlcv_df = pd.DataFrame([
                {
                    'timestamp': bar.timestamp,
                    'open': float(bar.open),
                    'high': float(bar.high),
                    'low': float(bar.low),
                    'close': float(bar.close),
                    'volume': float(bar.volume),
                }
                for bar in current_bars[-100:]  # Last 100 bars
            ])
            
            market_data = MarketData(
                market=market,
                ohlcv=ohlcv_df,
                all_outcomes=[outcome],
            )
            # Add OHLCV bars as attribute for proxy
            market_data.ohlcv_data = current_bars
            market_data.current_price = float(current_bar.close)
            
            # Create context
            context = StrategyContext(
                timestamp=current_bar.timestamp,
                market_state="open",
            )
            
            # Generate signals
            try:
                result = self.strategy.analyze(market, market_data, context)
                
                # Process signals
                for signal in result.signals:
                    self._process_signal(
                        market_id,
                        outcome_id,
                        signal,
                        current_bar,
                        result.confidence,
                    )
            except Exception as e:
                logger.debug("signal_generation_failed", error=str(e))
        
        # Close any open positions
        self._close_open_positions(market_id, outcome_id, bars[-1])
    
    def _process_signal(
        self,
        market_id: str,
        outcome_id: str,
        signal,
        current_bar: OHLCVBar,
        confidence: float,
    ):
        """Process a trading signal.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal: Trading signal.
            current_bar: Current OHLCV bar.
            confidence: Signal confidence.
        """
        key = f"{market_id}_{outcome_id}"
        
        # Check if we have an open position
        if key in self.positions:
            # Exit signal
            if signal.direction.value != self.positions[key]['direction']:
                self._close_position(key, current_bar, "signal_exit")
        else:
            # Entry signal
            if confidence > 0.4:  # Minimum confidence threshold
                self._open_position(key, market_id, outcome_id, signal, current_bar, confidence)
    
    def _open_position(
        self,
        key: str,
        market_id: str,
        outcome_id: str,
        signal,
        current_bar: OHLCVBar,
        confidence: float,
    ):
        """Open a new position.
        
        Args:
            key: Position key.
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal: Trading signal.
            current_bar: Current OHLCV bar.
            confidence: Signal confidence.
        """
        # Position sizing based on confidence
        position_size = self.current_capital * Decimal(str(confidence * 0.1))  # Max 10% per trade
        entry_price = current_bar.close
        
        self.positions[key] = {
            'market_id': market_id,
            'outcome_id': outcome_id,
            'direction': signal.direction.value,
            'entry_price': entry_price,
            'entry_time': current_bar.timestamp,
            'size': position_size,
            'confidence': confidence,
        }
        
        logger.info(
            "position_opened",
            market_id=market_id[:16],
            direction=signal.direction.name,
            price=float(entry_price),
            size=float(position_size),
            confidence=f"{confidence:.0%}"
        )
    
    def _close_position(
        self,
        key: str,
        current_bar: OHLCVBar,
        reason: str,
    ):
        """Close an open position.
        
        Args:
            key: Position key.
            current_bar: Current OHLCV bar.
            reason: Close reason.
        """
        if key not in self.positions:
            return
        
        position = self.positions[key]
        exit_price = current_bar.close
        entry_price = position['entry_price']
        
        # Calculate P&L
        if position['direction'] > 0:  # Long
            pnl = (exit_price - entry_price) / entry_price * position['size']
        else:  # Short
            pnl = (entry_price - exit_price) / entry_price * position['size']
        
        self.current_capital += pnl
        
        # Record trade
        trade = {
            'market_id': position['market_id'],
            'outcome_id': position['outcome_id'],
            'direction': 'LONG' if position['direction'] > 0 else 'SHORT',
            'entry_price': float(entry_price),
            'exit_price': float(exit_price),
            'entry_time': position['entry_time'],
            'exit_time': current_bar.timestamp,
            'size': float(position['size']),
            'pnl': float(pnl),
            'pnl_pct': float(pnl / position['size'] * 100),
            'confidence': position['confidence'],
            'reason': reason,
        }
        self.trades.append(trade)
        
        # Update equity curve
        self.equity_curve.append((current_bar.timestamp, self.current_capital))
        
        logger.info(
            "position_closed",
            market_id=position['market_id'][:16],
            pnl=f"${float(pnl):.2f}",
            pnl_pct=f"{trade['pnl_pct']:.2f}%",
            reason=reason
        )
        
        del self.positions[key]
    
    def _close_open_positions(
        self,
        market_id: str,
        outcome_id: str,
        final_bar: OHLCVBar,
    ):
        """Close any open positions for a market.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            final_bar: Final OHLCV bar.
        """
        key = f"{market_id}_{outcome_id}"
        if key in self.positions:
            self._close_position(key, final_bar, "end_of_backtest")
    
    def _calculate_results(self) -> Dict:
        """Calculate backtest results.
        
        Returns:
            Results dictionary.
        """
        if not self.trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0.0,
                'total_pnl': 0.0,
                'total_return_pct': 0.0,
                'avg_win': 0.0,
                'avg_loss': 0.0,
                'profit_factor': 0.0,
                'max_drawdown_pct': 0.0,
                'final_capital': float(self.current_capital),
            }
        
        winning_trades = [t for t in self.trades if t['pnl'] > 0]
        losing_trades = [t for t in self.trades if t['pnl'] <= 0]
        
        total_pnl = sum(t['pnl'] for t in self.trades)
        total_return_pct = (self.current_capital / self.initial_capital - 1) * 100
        
        avg_win = sum(t['pnl'] for t in winning_trades) / len(winning_trades) if winning_trades else 0
        avg_loss = sum(t['pnl'] for t in losing_trades) / len(losing_trades) if losing_trades else 0
        
        gross_profit = sum(t['pnl'] for t in winning_trades)
        gross_loss = abs(sum(t['pnl'] for t in losing_trades))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0
        
        # Calculate max drawdown
        max_drawdown_pct = self._calculate_max_drawdown()
        
        return {
            'total_trades': len(self.trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': len(winning_trades) / len(self.trades) * 100 if self.trades else 0,
            'total_pnl': total_pnl,
            'total_return_pct': float(total_return_pct),
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'profit_factor': profit_factor,
            'max_drawdown_pct': max_drawdown_pct,
            'final_capital': float(self.current_capital),
        }
    
    def _calculate_max_drawdown(self) -> float:
        """Calculate maximum drawdown percentage.
        
        Returns:
            Max drawdown as percentage.
        """
        if not self.equity_curve:
            return 0.0
        
        peak = self.initial_capital
        max_dd = Decimal("0")
        
        for _, equity in self.equity_curve:
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak * 100
            if dd > max_dd:
                max_dd = dd
        
        return float(max_dd)
    
    def _display_results(self, results: Dict):
        """Display backtest results.
        
        Args:
            results: Results dictionary.
        """
        print("\n" + "=" * 70)
        print("BACKTEST RESULTS")
        print("=" * 70)
        print()
        print(f"📊 Trading Statistics:")
        print(f"   Total Trades: {results['total_trades']}")
        print(f"   Winning Trades: {results['winning_trades']}")
        print(f"   Losing Trades: {results['losing_trades']}")
        print(f"   Win Rate: {results['win_rate']:.1f}%")
        print()
        print(f"💰 Performance:")
        print(f"   Initial Capital: ${self.initial_capital:,.2f}")
        print(f"   Final Capital: ${results['final_capital']:,.2f}")
        print(f"   Total P&L: ${results['total_pnl']:,.2f}")
        print(f"   Total Return: {results['total_return_pct']:.2f}%")
        print()
        print(f"📈 Trade Analysis:")
        print(f"   Average Win: ${results['avg_win']:.2f}")
        print(f"   Average Loss: ${results['avg_loss']:.2f}")
        print(f"   Profit Factor: {results['profit_factor']:.2f}")
        print()
        print(f"⚠️  Risk:")
        print(f"   Max Drawdown: {results['max_drawdown_pct']:.2f}%")
        print()
        
        if results['total_trades'] > 0:
            if results['total_return_pct'] > 0:
                print("✅ Strategy is PROFITABLE")
            else:
                print("❌ Strategy is UNPROFITABLE")
            
            if results['profit_factor'] > 1.5:
                print("✅ Good profit factor (>1.5)")
            elif results['profit_factor'] > 1.0:
                print("⚠️  Marginal profit factor (>1.0)")
            else:
                print("❌ Poor profit factor (<1.0)")
            
            if results['max_drawdown_pct'] < 10:
                print("✅ Low drawdown (<10%)")
            elif results['max_drawdown_pct'] < 20:
                print("⚠️  Moderate drawdown (<20%)")
            else:
                print("❌ High drawdown (>20%)")
        else:
            print("⚠️  No trades executed")
        print()


def main():
    """Main entry point."""
    print("Microstructure Strategy Backtest with OHLCV Proxy")
    print()
    
    # Initialize
    settings = get_settings()
    database = Database(database_url=settings.database_url)
    
    # Configure backtest period
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=3)  # Last 3 days
    
    # Run backtest
    backtest = MicrostructureBacktest(database)
    results = backtest.run(
        start_date=start_date,
        end_date=end_date,
        min_bars=50,
        max_markets=10,
    )
    
    return 0 if results.get('total_trades', 0) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
