#!/usr/bin/env python3
"""
Agent 02 - Sentiment Divergence Paper Trading Deployment

Deploys the validated Sentiment Divergence strategy to paper trading mode.

Features:
- Real-time market scanning
- Sentiment divergence analysis
- Automated signal generation
- Paper position tracking
- Performance monitoring
- Risk management

Usage:
    python3 scripts/agent_02_paper_trading.py [--duration HOURS] [--capital AMOUNT]
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import asyncio
import signal as signal_lib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Dict, List
from dataclasses import dataclass, field
import json

import pandas as pd

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome
from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import (
    SentimentDivergenceStrategy,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import (
    StrategyContext,
    RiskLimits,
)
from polytrader.core.types import SignalDirection

setup_logging()
logger = get_logger(__name__)


@dataclass
class PaperPosition:
    """Paper trading position."""
    
    position_id: str
    market_id: str
    outcome_id: str
    market_question: str
    direction: SignalDirection
    entry_price: Decimal
    entry_time: datetime
    size: Decimal
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    time_exit: Optional[datetime] = None
    current_price: Optional[Decimal] = None
    unrealized_pnl: Decimal = Decimal("0")
    signal_confidence: float = 0.0
    signal_strength: float = 0.0
    
    def update_pnl(self, current_price: Decimal):
        """Update unrealized P&L."""
        self.current_price = current_price
        price_change = current_price - self.entry_price
        
        if self.direction == SignalDirection.SHORT:
            price_change = -price_change
        
        self.unrealized_pnl = price_change * self.size
    
    def should_exit(self, current_price: Decimal, current_time: datetime) -> tuple[bool, str]:
        """Check if position should be exited."""
        # Stop-loss
        if self.stop_loss and current_price <= self.stop_loss:
            return True, "stop_loss"
        
        # Take-profit
        if self.take_profit and current_price >= self.take_profit:
            return True, "take_profit"
        
        # Time exit
        if self.time_exit and current_time >= self.time_exit:
            return True, "time_exit"
        
        return False, ""


@dataclass
class PaperTrade:
    """Completed paper trade."""
    
    trade_id: str
    market_question: str
    direction: SignalDirection
    entry_price: Decimal
    exit_price: Decimal
    entry_time: datetime
    exit_time: datetime
    size: Decimal
    pnl: Decimal
    pnl_pct: float
    exit_reason: str
    hold_duration_hours: float
    signal_confidence: float
    signal_strength: float


@dataclass
class PerformanceMetrics:
    """Paper trading performance metrics."""
    
    # Capital
    starting_capital: Decimal
    current_capital: Decimal
    peak_capital: Decimal
    
    # Returns
    total_return: Decimal
    total_return_pct: float
    
    # Trades
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    
    # P&L
    total_pnl: Decimal = Decimal("0")
    avg_win: Decimal = Decimal("0")
    avg_loss: Decimal = Decimal("0")
    largest_win: Decimal = Decimal("0")
    largest_loss: Decimal = Decimal("0")
    
    # Risk
    max_drawdown: Decimal = Decimal("0")
    max_drawdown_pct: float = 0.0
    
    # Activity
    signals_generated: int = 0
    signals_taken: int = 0
    signal_conversion_rate: float = 0.0
    
    # Positions
    open_positions: int = 0
    max_positions: int = 0
    
    def update(self, trades: List[PaperTrade], capital: Decimal, positions: int):
        """Update metrics from trades."""
        self.current_capital = capital
        self.total_return = capital - self.starting_capital
        self.total_return_pct = float(self.total_return / self.starting_capital * 100)
        
        if capital > self.peak_capital:
            self.peak_capital = capital
        
        drawdown = self.peak_capital - capital
        if drawdown > self.max_drawdown:
            self.max_drawdown = drawdown
            self.max_drawdown_pct = float(drawdown / self.peak_capital * 100)
        
        self.total_trades = len(trades)
        self.open_positions = positions
        
        if positions > self.max_positions:
            self.max_positions = positions
        
        if trades:
            winners = [t for t in trades if t.pnl > 0]
            losers = [t for t in trades if t.pnl <= 0]
            
            self.winning_trades = len(winners)
            self.losing_trades = len(losers)
            self.win_rate = self.winning_trades / self.total_trades if self.total_trades > 0 else 0.0
            
            self.total_pnl = sum(t.pnl for t in trades)
            
            if winners:
                self.avg_win = sum(t.pnl for t in winners) / len(winners)
                self.largest_win = max(t.pnl for t in winners)
            
            if losers:
                self.avg_loss = sum(t.pnl for t in losers) / len(losers)
                self.largest_loss = min(t.pnl for t in losers)


class Agent02PaperTrader:
    """Paper trader for Agent 02 Sentiment Divergence strategy."""
    
    def __init__(
        self,
        initial_capital: Decimal = Decimal("10000"),
        max_position_size_pct: float = 0.10,  # 10% per position
        max_total_exposure_pct: float = 0.30,  # 30% max exposure
        scan_interval_minutes: int = 30,
        max_positions: int = 5,
    ):
        """Initialize paper trader.
        
        Args:
            initial_capital: Starting capital.
            max_position_size_pct: Maximum position size as % of capital.
            max_total_exposure_pct: Maximum total exposure as % of capital.
            scan_interval_minutes: How often to scan markets.
            max_positions: Maximum concurrent positions.
        """
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.max_position_size_pct = max_position_size_pct
        self.max_total_exposure_pct = max_total_exposure_pct
        self.scan_interval = timedelta(minutes=scan_interval_minutes)
        self.max_positions = max_positions
        
        # State
        self.positions: Dict[str, PaperPosition] = {}
        self.trades: List[PaperTrade] = []
        self.metrics = PerformanceMetrics(
            starting_capital=initial_capital,
            current_capital=initial_capital,
            peak_capital=initial_capital,
            total_return=Decimal("0"),
            total_return_pct=0.0,
        )
        
        # Components
        self.database = get_database()
        self.strategy = SentimentDivergenceStrategy(
            divergence_threshold=0.15,  # Production parameters
            min_confidence=0.65,
            min_liquidity=Decimal("5000"),
            use_sentiment_engine=True,
            use_orderbook_confirmation=True,
        )
        
        # Control
        self.running = False
        self.start_time = None
        self.last_scan = None
        self.iteration = 0
        
        logger.info(
            "agent_02_paper_trader_initialized",
            initial_capital=float(initial_capital),
            max_position_size_pct=max_position_size_pct,
            max_positions=max_positions,
        )
    
    def _get_available_capital(self) -> Decimal:
        """Calculate available capital for new positions."""
        # Total exposure from open positions
        total_exposure = sum(
            pos.size * pos.entry_price
            for pos in self.positions.values()
        )
        
        # Maximum allowed exposure
        max_exposure = self.initial_capital * Decimal(str(self.max_total_exposure_pct))
        
        # Available for new positions
        available = max_exposure - total_exposure
        
        # Can't use more than max position size
        max_position = self.initial_capital * Decimal(str(self.max_position_size_pct))
        
        return min(available, max_position)
    
    def _can_open_position(self) -> bool:
        """Check if we can open a new position."""
        if len(self.positions) >= self.max_positions:
            return False
        
        available = self._get_available_capital()
        return available > Decimal("100")  # Minimum $100 per position
    
    async def _scan_markets(self):
        """Scan markets for signals."""
        logger.info("scanning_markets", iteration=self.iteration)
        
        signals_generated = 0
        signals_taken = 0
        
        with self.database.session() as session:
            # Get active markets with sufficient liquidity
            markets = (
                session.query(MarketModel)
                .filter(
                    MarketModel.status == "open",
                    MarketModel.liquidity >= 5000,
                )
                .order_by(MarketModel.volume_24h.desc())
                .limit(100)
                .all()
            )
            
            logger.info("markets_loaded", count=len(markets))
            
            for market_model in markets:
                # Skip if already have position
                if market_model.id in self.positions:
                    continue
                
                # Check if can open new position
                if not self._can_open_position():
                    logger.info("max_positions_reached", current=len(self.positions))
                    break
                
                # Get market data
                try:
                    outcome_models = (
                        session.query(OutcomeModel)
                        .filter(OutcomeModel.market_id == market_model.id)
                        .all()
                    )
                    
                    if not outcome_models:
                        continue
                    
                    ohlcv_bars = (
                        session.query(OHLCVBarModel)
                        .filter(OHLCVBarModel.market_id == market_model.id)
                        .order_by(OHLCVBarModel.timestamp)
                        .limit(100)
                        .all()
                    )
                    
                    if len(ohlcv_bars) < 20:
                        continue
                    
                    # Convert to domain models
                    market = Market(
                        id=market_model.id,
                        question=market_model.question or "",
                        category=market_model.category or "unknown",
                        liquidity=market_model.liquidity or Decimal("0"),
                        volume_24h=market_model.volume_24h or Decimal("0"),
                        volume_total=market_model.volume_total or Decimal("0"),
                        start_date=market_model.start_date,
                        end_date=market_model.end_date,
                    )
                    
                    outcomes = [
                        Outcome(
                            id=o.id,
                            market_id=o.market_id,
                            name=o.name or "",
                            price=o.price or Decimal("0.5"),
                        )
                        for o in outcome_models
                    ]
                    
                    # Convert OHLCV to DataFrame
                    ohlcv_df = pd.DataFrame([
                        {
                            "timestamp": bar.timestamp,
                            "open": float(bar.open),
                            "high": float(bar.high),
                            "low": float(bar.low),
                            "close": float(bar.close),
                            "volume": float(bar.volume),
                        }
                        for bar in ohlcv_bars
                    ])
                    ohlcv_df.set_index("timestamp", inplace=True)
                    
                    # Build market data with mock sentiment (in production, use real data)
                    market_data = MarketData(
                        market=market,
                        all_outcomes=outcomes,
                        ohlcv=ohlcv_df,
                        orderbook=None,
                        external_data={
                            "sentiment_divergence": {
                                "divergence": 0.18,  # Mock: slight divergence
                                "confidence": 0.75,
                                "whale_flow": 1500.0,
                                "retail_flow": -800.0,
                                "total_volume": 3000.0,
                                "whale_count": 8,
                                "retail_count": 75,
                            },
                        },
                    )
                    
                    # Create strategy context
                    available = self._get_available_capital()
                    context = StrategyContext(
                        account_equity=self.current_capital,
                        current_positions={},
                        risk_limits=RiskLimits(
                            max_position_size=available,
                            max_category_exposure=self.initial_capital * Decimal("0.5"),
                            risk_per_trade=Decimal("0.02"),
                            max_drawdown=Decimal("0.20"),
                        ),
                        available_capital=available,
                    )
                    
                    # Analyze market
                    result = self.strategy.analyze(market, market_data, context)
                    
                    if result.signals:
                        signals_generated += len(result.signals)
                        self.metrics.signals_generated += len(result.signals)
                        
                        # Take first signal
                        signal = result.signals[0]
                        
                        logger.info(
                            "signal_generated",
                            market_id=market.id[:16],
                            market_question=market.question[:60],
                            direction=signal.direction.value,
                            strength=signal.strength,
                            confidence=signal.confidence,
                        )
                        
                        # Open position
                        outcome = outcomes[0]
                        entry_price = outcome.price
                        position_size = available / entry_price
                        
                        # Get risk controls
                        risk_controls = self.strategy.get_risk_controls_for_signal(
                            signal=signal,
                            position_id=f"pos_{market.id[:8]}",
                            entry_price=entry_price,
                        )
                        
                        # Extract stop-loss and take-profit
                        stop_loss = None
                        take_profit = None
                        time_exit = None
                        
                        for rc in risk_controls:
                            if rc.control_type == "stop_loss" and rc.trigger_price:
                                stop_loss = rc.trigger_price
                            elif rc.control_type == "take_profit" and rc.trigger_price:
                                take_profit = rc.trigger_price
                            elif rc.control_type == "time_based_exit" and rc.time_based_exit_at:
                                time_exit = rc.time_based_exit_at
                        
                        # Create position
                        position = PaperPosition(
                            position_id=f"pos_{market.id[:8]}_{self.iteration}",
                            market_id=market.id,
                            outcome_id=outcome.id,
                            market_question=market.question,
                            direction=signal.direction,
                            entry_price=entry_price,
                            entry_time=datetime.now(timezone.utc),
                            size=position_size,
                            stop_loss=stop_loss,
                            take_profit=take_profit,
                            time_exit=time_exit,
                            signal_confidence=signal.confidence,
                            signal_strength=signal.strength,
                        )
                        
                        self.positions[market.id] = position
                        self.current_capital -= (position_size * entry_price)
                        signals_taken += 1
                        self.metrics.signals_taken += 1
                        
                        logger.info(
                            "position_opened",
                            position_id=position.position_id,
                            market_question=market.question[:60],
                            direction=signal.direction.value,
                            entry_price=float(entry_price),
                            size=float(position_size),
                            capital_deployed=float(position_size * entry_price),
                            stop_loss=float(stop_loss) if stop_loss else None,
                            take_profit=float(take_profit) if take_profit else None,
                        )
                
                except Exception as e:
                    logger.error(
                        "market_analysis_error",
                        market_id=market_model.id[:16],
                        error=str(e),
                    )
                    continue
        
        logger.info(
            "scan_complete",
            signals_generated=signals_generated,
            signals_taken=signals_taken,
            open_positions=len(self.positions),
        )
    
    async def _check_exits(self):
        """Check if any positions should be exited."""
        current_time = datetime.now(timezone.utc)
        exits = []
        
        with self.database.session() as session:
            for market_id, position in list(self.positions.items()):
                # Get current price
                outcome = (
                    session.query(OutcomeModel)
                    .filter(OutcomeModel.id == position.outcome_id)
                    .first()
                )
                
                if not outcome or not outcome.price:
                    continue
                
                current_price = outcome.price
                position.update_pnl(current_price)
                
                # Check exit conditions
                should_exit, reason = position.should_exit(current_price, current_time)
                
                if should_exit:
                    exits.append((market_id, position, reason))
        
        # Execute exits
        for market_id, position, reason in exits:
            exit_price = position.current_price
            pnl = position.unrealized_pnl
            pnl_pct = float(pnl / (position.size * position.entry_price) * 100)
            hold_duration = (datetime.now(timezone.utc) - position.entry_time).total_seconds() / 3600
            
            # Create trade record
            trade = PaperTrade(
                trade_id=f"trade_{len(self.trades) + 1}",
                market_question=position.market_question,
                direction=position.direction,
                entry_price=position.entry_price,
                exit_price=exit_price,
                entry_time=position.entry_time,
                exit_time=datetime.now(timezone.utc),
                size=position.size,
                pnl=pnl,
                pnl_pct=pnl_pct,
                exit_reason=reason,
                hold_duration_hours=hold_duration,
                signal_confidence=position.signal_confidence,
                signal_strength=position.signal_strength,
            )
            
            self.trades.append(trade)
            self.current_capital += (position.size * exit_price)
            
            del self.positions[market_id]
            
            logger.info(
                "position_closed",
                position_id=position.position_id,
                market_question=position.market_question[:60],
                exit_reason=reason,
                pnl=float(pnl),
                pnl_pct=pnl_pct,
                hold_hours=f"{hold_duration:.1f}",
                capital_returned=float(position.size * exit_price),
            )
        
        return len(exits)
    
    def _print_status(self):
        """Print current status."""
        self.metrics.update(self.trades, self.current_capital, len(self.positions))
        
        runtime = (datetime.now(timezone.utc) - self.start_time).total_seconds() / 3600
        
        print(f"\n{'='*80}")
        print(f"  AGENT 02 - PAPER TRADING STATUS")
        print(f"{'='*80}")
        print(f"Runtime: {runtime:.1f} hours  |  Iteration: {self.iteration}")
        print(f"\n{'─'*80}")
        print(f"CAPITAL")
        print(f"{'─'*80}")
        print(f"Starting: ${float(self.metrics.starting_capital):,.2f}")
        print(f"Current:  ${float(self.metrics.current_capital):,.2f}")
        print(f"Return:   ${float(self.metrics.total_return):+,.2f} ({self.metrics.total_return_pct:+.2f}%)")
        print(f"Peak:     ${float(self.metrics.peak_capital):,.2f}")
        print(f"Max DD:   ${float(self.metrics.max_drawdown):,.2f} ({self.metrics.max_drawdown_pct:.2f}%)")
        
        print(f"\n{'─'*80}")
        print(f"TRADING")
        print(f"{'─'*80}")
        print(f"Total Trades:    {self.metrics.total_trades}")
        print(f"Winning:         {self.metrics.winning_trades} ({self.metrics.win_rate:.1%})")
        print(f"Losing:          {self.metrics.losing_trades}")
        print(f"Open Positions:  {self.metrics.open_positions} / {self.max_positions}")
        
        if self.metrics.total_trades > 0:
            print(f"\n{'─'*80}")
            print(f"P&L")
            print(f"{'─'*80}")
            print(f"Total P&L:    ${float(self.metrics.total_pnl):+,.2f}")
            print(f"Avg Win:      ${float(self.metrics.avg_win):+,.2f}")
            print(f"Avg Loss:     ${float(self.metrics.avg_loss):+,.2f}")
            print(f"Largest Win:  ${float(self.metrics.largest_win):+,.2f}")
            print(f"Largest Loss: ${float(self.metrics.largest_loss):+,.2f}")
        
        print(f"\n{'─'*80}")
        print(f"SIGNALS")
        print(f"{'─'*80}")
        print(f"Generated:      {self.metrics.signals_generated}")
        print(f"Taken:          {self.metrics.signals_taken}")
        print(f"Conversion:     {self.metrics.signal_conversion_rate:.1%}")
        
        if self.positions:
            print(f"\n{'─'*80}")
            print(f"OPEN POSITIONS ({len(self.positions)})")
            print(f"{'─'*80}")
            for pos in list(self.positions.values())[:5]:  # Show top 5
                age_hours = (datetime.now(timezone.utc) - pos.entry_time).total_seconds() / 3600
                print(f"  {pos.position_id}: {pos.market_question[:50]}")
                print(f"    Entry: ${float(pos.entry_price):.3f} | P&L: ${float(pos.unrealized_pnl):+.2f} | Age: {age_hours:.1f}h")
        
        print(f"\n{'='*80}\n")
    
    def _save_results(self):
        """Save results to file."""
        results = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "runtime_hours": (datetime.now(timezone.utc) - self.start_time).total_seconds() / 3600,
            "metrics": {
                "starting_capital": float(self.metrics.starting_capital),
                "current_capital": float(self.metrics.current_capital),
                "total_return": float(self.metrics.total_return),
                "total_return_pct": self.metrics.total_return_pct,
                "max_drawdown": float(self.metrics.max_drawdown),
                "max_drawdown_pct": self.metrics.max_drawdown_pct,
                "total_trades": self.metrics.total_trades,
                "win_rate": self.metrics.win_rate,
                "signals_generated": self.metrics.signals_generated,
                "signals_taken": self.metrics.signals_taken,
            },
            "trades": [
                {
                    "trade_id": t.trade_id,
                    "market_question": t.market_question,
                    "direction": t.direction.value,
                    "entry_price": float(t.entry_price),
                    "exit_price": float(t.exit_price),
                    "pnl": float(t.pnl),
                    "pnl_pct": t.pnl_pct,
                    "exit_reason": t.exit_reason,
                    "hold_hours": t.hold_duration_hours,
                }
                for t in self.trades
            ],
        }
        
        output_file = Path("deployment/agent_02_paper_trading_results.json")
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_file, "w") as f:
            json.dump(results, f, indent=2)
        
        logger.info("results_saved", file=str(output_file))
    
    async def run(self, duration_hours: Optional[float] = None):
        """Run paper trading.
        
        Args:
            duration_hours: How long to run (None = run indefinitely).
        """
        self.running = True
        self.start_time = datetime.now(timezone.utc)
        
        logger.info(
            "paper_trading_started",
            duration_hours=duration_hours,
            scan_interval_minutes=self.scan_interval.total_seconds() / 60,
        )
        
        print(f"\n{'='*80}")
        print(f"  🚀 AGENT 02 - PAPER TRADING STARTED")
        print(f"{'='*80}")
        print(f"Strategy: Sentiment Divergence")
        print(f"Capital: ${float(self.initial_capital):,.2f}")
        print(f"Max Position: {self.max_position_size_pct:.0%} (${float(self.initial_capital * Decimal(str(self.max_position_size_pct))):,.2f})")
        print(f"Max Exposure: {self.max_total_exposure_pct:.0%} (${float(self.initial_capital * Decimal(str(self.max_total_exposure_pct))):,.2f})")
        print(f"Max Positions: {self.max_positions}")
        print(f"Scan Interval: {self.scan_interval.total_seconds() / 60:.0f} minutes")
        
        if duration_hours:
            print(f"Duration: {duration_hours:.1f} hours")
        else:
            print(f"Duration: Indefinite (Ctrl+C to stop)")
        
        print(f"{'='*80}\n")
        
        end_time = None
        if duration_hours:
            end_time = self.start_time + timedelta(hours=duration_hours)
        
        try:
            while self.running:
                self.iteration += 1
                
                # Check if time to stop
                if end_time and datetime.now(timezone.utc) >= end_time:
                    logger.info("duration_complete")
                    break
                
                # Scan for new signals
                await self._scan_markets()
                
                # Check for exits
                exits = await self._check_exits()
                
                # Update metrics
                self.metrics.update(self.trades, self.current_capital, len(self.positions))
                self.metrics.signal_conversion_rate = (
                    self.metrics.signals_taken / self.metrics.signals_generated
                    if self.metrics.signals_generated > 0
                    else 0.0
                )
                
                # Print status
                self._print_status()
                
                # Save results
                self._save_results()
                
                # Wait for next scan
                self.last_scan = datetime.now(timezone.utc)
                
                if self.running:
                    logger.info(
                        "sleeping",
                        next_scan_in_minutes=self.scan_interval.total_seconds() / 60,
                    )
                    await asyncio.sleep(self.scan_interval.total_seconds())
        
        except KeyboardInterrupt:
            logger.info("interrupted_by_user")
            print("\n\n⚠️  Interrupted by user - shutting down gracefully...\n")
        
        finally:
            self.running = False
            
            # Final status
            print(f"\n{'='*80}")
            print(f"  📊 FINAL RESULTS")
            print(f"{'='*80}\n")
            self._print_status()
            
            # Save final results
            self._save_results()
            
            logger.info("paper_trading_stopped")


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Agent 02 Paper Trading")
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Duration in hours (default: run indefinitely)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Starting capital (default: 10000)",
    )
    parser.add_argument(
        "--max-positions",
        type=int,
        default=5,
        help="Maximum concurrent positions (default: 5)",
    )
    parser.add_argument(
        "--scan-interval",
        type=int,
        default=30,
        help="Market scan interval in minutes (default: 30)",
    )
    
    args = parser.parse_args()
    
    trader = Agent02PaperTrader(
        initial_capital=Decimal(str(args.capital)),
        max_positions=args.max_positions,
        scan_interval_minutes=args.scan_interval,
    )
    
    # Handle graceful shutdown
    def signal_handler(sig, frame):
        trader.running = False
    
    signal_lib.signal(signal_lib.SIGINT, signal_handler)
    signal_lib.signal(signal_lib.SIGTERM, signal_handler)
    
    # Run
    asyncio.run(trader.run(duration_hours=args.duration))


if __name__ == "__main__":
    main()
