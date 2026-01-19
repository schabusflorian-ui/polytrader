#!/usr/bin/env python3
"""
Paper Trading Simulator for Value Hunter Strategies.

Simulates trading with virtual capital to:
1. Test strategies in real market conditions
2. Track performance without risk
3. Collect learnings for strategy improvement
4. Validate edge calculations

Usage:
    python3 scripts/paper_trading_simulator.py --capital 10000 --interval 300
"""

import sys
import json
import time
import argparse
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd
from sqlalchemy import func, desc

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel, OutcomeModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

setup_logging()
logger = get_logger(__name__)


class PaperTrade:
    """Represents a simulated trade."""
    
    def __init__(
        self,
        trade_id: str,
        strategy: str,
        market_id: str,
        outcome_id: str,
        direction: str,
        entry_price: Decimal,
        size: Decimal,
        entry_time: datetime,
        market_question: str = "",
    ):
        self.trade_id = trade_id
        self.strategy = strategy
        self.market_id = market_id
        self.outcome_id = outcome_id
        self.direction = direction
        self.entry_price = entry_price
        self.size = size
        self.entry_time = entry_time
        self.market_question = market_question
        
        self.exit_price: Optional[Decimal] = None
        self.exit_time: Optional[datetime] = None
        self.pnl: Optional[Decimal] = None
        self.status = "open"  # open, closed, expired
    
    def close(self, exit_price: Decimal, exit_time: datetime) -> Decimal:
        """Close the trade and calculate PnL."""
        self.exit_price = exit_price
        self.exit_time = exit_time
        
        # Simple PnL calculation for prediction market
        # Long: profit if price increases, Short: profit if price decreases
        if self.direction == "LONG":
            self.pnl = self.size * (exit_price - self.entry_price)
        else:  # SHORT
            self.pnl = self.size * (self.entry_price - exit_price)
        
        self.status = "closed"
        return self.pnl
    
    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "trade_id": self.trade_id,
            "strategy": self.strategy,
            "market_id": self.market_id,
            "outcome_id": self.outcome_id,
            "direction": self.direction,
            "entry_price": float(self.entry_price),
            "size": float(self.size),
            "entry_time": self.entry_time.isoformat(),
            "exit_price": float(self.exit_price) if self.exit_price else None,
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
            "pnl": float(self.pnl) if self.pnl else None,
            "status": self.status,
            "market_question": self.market_question,
        }


class PaperTradingSimulator:
    """Paper trading simulator for Value Hunter strategies."""
    
    def __init__(
        self,
        initial_capital: Decimal = Decimal("10000"),
        position_size_pct: Decimal = Decimal("0.02"),  # 2% per trade
        max_positions: int = 10,
        check_interval: int = 300,
        min_bars: int = 30,
    ):
        """Initialize simulator.
        
        Args:
            initial_capital: Starting capital
            position_size_pct: Position size as % of capital
            max_positions: Maximum concurrent positions
            check_interval: Seconds between scans
            min_bars: Minimum bars for analysis
        """
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.position_size_pct = position_size_pct
        self.max_positions = max_positions
        self.check_interval = check_interval
        self.min_bars = min_bars
        
        # Strategies
        self.strategies = {
            "value_based_market_selection": ValueBasedMarketSelection(
                margin_of_safety=0.2,
                min_edge_threshold=0.05,
                min_confidence=0.70,
            ),
            "clear_win_detection": ClearWinDetection(
                max_margin=0.15,
                min_probability=0.75,
            ),
        }
        
        # Trading state
        self.open_trades: dict[str, PaperTrade] = {}
        self.closed_trades: list[PaperTrade] = []
        self.trade_counter = 0
        
        # Statistics
        self.stats = {
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
            "total_pnl": Decimal("0"),
            "start_time": datetime.now(timezone.utc),
        }
        
        self.db = get_database()
        self.trades_file = Path("paper_trades.jsonl")
    
    def get_current_price(self, market_id: str, outcome_id: str) -> Optional[Decimal]:
        """Get current price for an outcome.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Current price or None
        """
        with self.db.session() as session:
            outcome = session.query(OutcomeModel).filter(
                OutcomeModel.market_id == market_id,
                OutcomeModel.id == outcome_id,
            ).first()
            
            return outcome.price if outcome else None
    
    def analyze_market(self, market_id: str) -> Optional[dict]:
        """Analyze market for trading signals.
        
        Args:
            market_id: Market ID
            
        Returns:
            Analysis results or None
        """
        try:
            with self.db.session() as session:
                # Load market
                market = session.query(MarketModel).filter(MarketModel.id == market_id).first()
                if not market or market.status != "open":
                    return None
                
                # Load outcomes
                outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id == market_id).all()
                if not outcomes:
                    return None
                
                # Load OHLCV bars
                bars = (
                    session.query(OHLCVBarModel)
                    .filter(OHLCVBarModel.market_id == market_id)
                    .order_by(OHLCVBarModel.timestamp)
                    .all()
                )
                
                if len(bars) < self.min_bars:
                    return None
                
                # Convert to DataFrame
                ohlcv_data = [{
                    "timestamp": bar.timestamp,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume),
                } for bar in bars]
                
                ohlcv_df = pd.DataFrame(ohlcv_data)
                
                # Convert to core models
                core_market = Market(
                    id=market.id,
                    slug=market.slug,
                    question=market.question,
                    description=market.description,
                    category=market.category,
                    status=MarketStatus(market.status),
                    market_type=MarketType(market.market_type),
                    end_date=market.end_date,
                    volume_total=market.volume_total,
                    volume_24h=market.volume_24h,
                    liquidity=market.liquidity,
                )
                
                core_outcomes = [
                    Outcome(
                        id=o.id,
                        market_id=o.market_id,
                        name=o.name,
                        clob_token_id=o.clob_token_id,
                        price=o.price,
                    )
                    for o in outcomes
                ]
                
                # Create market data and context
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                )
                
                context = StrategyContext(
                    account_equity=self.capital,
                    current_positions={},
                    risk_limits={},
                    market_conditions={},
                )
                
                # Run strategies
                signals = []
                for strategy_name, strategy in self.strategies.items():
                    result = strategy.analyze(core_market, market_data, context)
                    
                    for signal in result.signals:
                        signals.append({
                            "strategy": strategy_name,
                            "signal": signal,
                            "confidence": result.confidence,
                            "market_question": market.question,
                        })
                
                return {
                    "market": core_market,
                    "outcomes": core_outcomes,
                    "signals": signals,
                }
                
        except Exception as e:
            logger.error("market_analysis_failed", market_id=market_id[:16], error=str(e))
            return None
    
    def open_trade(self, signal_data: dict) -> Optional[PaperTrade]:
        """Open a new paper trade.
        
        Args:
            signal_data: Signal data from analysis
            
        Returns:
            PaperTrade object or None
        """
        # Check if we can open more positions
        if len(self.open_trades) >= self.max_positions:
            logger.debug("max_positions_reached", max=self.max_positions)
            return None
        
        signal = signal_data["signal"]
        strategy = signal_data["strategy"]
        
        # Get current price
        current_price = self.get_current_price(signal.market_id, signal.outcome_id)
        if not current_price:
            return None
        
        # Calculate position size
        position_size = self.capital * self.position_size_pct
        
        # Create trade
        self.trade_counter += 1
        trade = PaperTrade(
            trade_id=f"trade_{self.trade_counter:04d}",
            strategy=strategy,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=signal.direction.value,
            entry_price=current_price,
            size=position_size,
            entry_time=datetime.now(timezone.utc),
            market_question=signal_data.get("market_question", ""),
        )
        
        self.open_trades[trade.trade_id] = trade
        self.stats["total_trades"] += 1
        
        logger.info(
            "trade_opened",
            trade_id=trade.trade_id,
            strategy=strategy,
            direction=signal.direction.value,
            entry_price=float(current_price),
            size=float(position_size),
        )
        
        return trade
    
    def check_open_trades(self) -> None:
        """Check and potentially close open trades."""
        for trade_id, trade in list(self.open_trades.items()):
            # Get current price
            current_price = self.get_current_price(trade.market_id, trade.outcome_id)
            if not current_price:
                continue
            
            # Simple exit logic: close if 10% profit or 5% loss
            price_change = (current_price - trade.entry_price) / trade.entry_price
            
            should_close = False
            reason = ""
            
            if trade.direction == "LONG":
                if price_change >= Decimal("0.10"):
                    should_close = True
                    reason = "take_profit"
                elif price_change <= Decimal("-0.05"):
                    should_close = True
                    reason = "stop_loss"
            else:  # SHORT
                if price_change <= Decimal("-0.10"):
                    should_close = True
                    reason = "take_profit"
                elif price_change >= Decimal("0.05"):
                    should_close = True
                    reason = "stop_loss"
            
            if should_close:
                pnl = trade.close(current_price, datetime.now(timezone.utc))
                self.capital += pnl
                self.stats["total_pnl"] += pnl
                
                if pnl > 0:
                    self.stats["winning_trades"] += 1
                else:
                    self.stats["losing_trades"] += 1
                
                self.closed_trades.append(trade)
                del self.open_trades[trade_id]
                
                # Save trade
                with open(self.trades_file, "a") as f:
                    f.write(json.dumps(trade.to_dict()) + "\n")
                
                logger.info(
                    "trade_closed",
                    trade_id=trade.trade_id,
                    reason=reason,
                    pnl=float(pnl),
                    capital=float(self.capital),
                )
    
    def scan_and_trade(self) -> dict:
        """Scan markets and execute paper trades."""
        scan_start = datetime.now(timezone.utc)
        
        # Check existing trades first
        self.check_open_trades()
        
        # Get markets with data
        with self.db.session() as session:
            market_bar_counts = (
                session.query(
                    OHLCVBarModel.market_id,
                    func.count(OHLCVBarModel.id).label('bar_count')
                )
                .group_by(OHLCVBarModel.market_id)
                .having(func.count(OHLCVBarModel.id) >= self.min_bars)
                .order_by(desc('bar_count'))
                .all()
            )
        
        # Analyze markets
        trades_opened = 0
        
        for market_id, _ in market_bar_counts:
            # Don't analyze if we already have a position in this market
            if any(t.market_id == market_id for t in self.open_trades.values()):
                continue
            
            analysis = self.analyze_market(market_id)
            if not analysis or not analysis["signals"]:
                continue
            
            # Try to open trades for signals
            for signal_data in analysis["signals"]:
                if len(self.open_trades) >= self.max_positions:
                    break
                
                trade = self.open_trade(signal_data)
                if trade:
                    trades_opened += 1
        
        scan_duration = (datetime.now(timezone.utc) - scan_start).total_seconds()
        
        return {
            "timestamp": scan_start.isoformat(),
            "duration": scan_duration,
            "trades_opened": trades_opened,
            "open_positions": len(self.open_trades),
            "capital": float(self.capital),
            "pnl": float(self.stats["total_pnl"]),
        }
    
    def print_status(self) -> None:
        """Print current status."""
        uptime = datetime.now(timezone.utc) - self.stats["start_time"]
        uptime_hours = uptime.total_seconds() / 3600
        
        print(f"\n{'='*70}")
        print(f"PAPER TRADING STATUS - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*70}")
        
        print(f"\n📊 Capital & Performance:")
        print(f"  Initial Capital: ${float(self.initial_capital):,.2f}")
        print(f"  Current Capital: ${float(self.capital):,.2f}")
        print(f"  Total PnL: ${float(self.stats['total_pnl']):,.2f} ({(self.stats['total_pnl']/self.initial_capital*100):+.2f}%)")
        
        print(f"\n📈 Trading Statistics:")
        print(f"  Total Trades: {self.stats['total_trades']}")
        print(f"  Open Positions: {len(self.open_trades)}/{self.max_positions}")
        print(f"  Winning Trades: {self.stats['winning_trades']}")
        print(f"  Losing Trades: {self.stats['losing_trades']}")
        
        if self.stats['total_trades'] > 0:
            win_rate = self.stats['winning_trades'] / self.stats['total_trades'] * 100
            print(f"  Win Rate: {win_rate:.1f}%")
        
        print(f"\n⏰ Runtime: {uptime_hours:.1f} hours")
        
        if self.open_trades:
            print(f"\n🔓 Open Positions:")
            for trade in self.open_trades.values():
                current_price = self.get_current_price(trade.market_id, trade.outcome_id)
                if current_price:
                    unrealized_pnl = trade.size * (current_price - trade.entry_price) if trade.direction == "LONG" else trade.size * (trade.entry_price - current_price)
                    print(f"  - {trade.trade_id}: {trade.direction} @ ${float(trade.entry_price):.3f}, PnL: ${float(unrealized_pnl):+.2f}")
    
    def run(self) -> None:
        """Run paper trading simulator."""
        print("\n" + "=" * 70)
        print("PAPER TRADING SIMULATOR - VALUE HUNTER")
        print("=" * 70)
        print(f"\nConfiguration:")
        print(f"  Initial Capital: ${float(self.initial_capital):,.2f}")
        print(f"  Position Size: {float(self.position_size_pct)*100:.1f}% per trade")
        print(f"  Max Positions: {self.max_positions}")
        print(f"  Check Interval: {self.check_interval}s")
        print(f"\nStrategies:")
        for name in self.strategies:
            print(f"  - {name}")
        print(f"\nTrades saved to: {self.trades_file}")
        print("\nPress Ctrl+C to stop\n")
        print("=" * 70)
        
        try:
            while True:
                summary = self.scan_and_trade()
                
                print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Scan: {summary['trades_opened']} new, {summary['open_positions']} open, ${summary['capital']:.2f} capital")
                
                time.sleep(self.check_interval)
                
        except KeyboardInterrupt:
            self.print_status()
            print(f"\n{' SIMULATION ENDED '}")
            print(f"\nTrades saved to: {self.trades_file}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Paper trading simulator")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital")
    parser.add_argument("--interval", type=int, default=300, help="Check interval (seconds)")
    parser.add_argument("--position-size", type=float, default=0.02, help="Position size (% of capital)")
    parser.add_argument("--max-positions", type=int, default=10, help="Max concurrent positions")
    parser.add_argument("--min-bars", type=int, default=30, help="Min bars for analysis")
    
    args = parser.parse_args()
    
    simulator = PaperTradingSimulator(
        initial_capital=Decimal(str(args.capital)),
        position_size_pct=Decimal(str(args.position_size)),
        max_positions=args.max_positions,
        check_interval=args.interval,
        min_bars=args.min_bars,
    )
    
    simulator.run()


if __name__ == "__main__":
    main()
