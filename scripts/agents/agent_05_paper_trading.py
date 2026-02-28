#!/usr/bin/env python3
"""
Agent 5 (Timing Master) - Paper Trading

Runs Agent 5's three timing-based strategies in paper trading mode:
1. TimeDecayStrategy - Event-driven timing with resolution proximity
2. TemporalPatternStrategy - Time-of-day and day-of-week patterns
3. OptimalTimingStrategy - Convergence model optimization

Features:
- Real-time signal generation
- Multi-strategy portfolio
- Position tracking with risk controls
- P&L monitoring
- Performance reporting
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
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
from polytrader.signals.polymarket.strategies.optimal_timing_strategy import OptimalTimingStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits

setup_logging()
logger = get_logger(__name__)


class Agent5PaperTrading:
    """Paper trading engine for Agent 5 (Timing Master)."""
    
    def __init__(
        self,
        initial_capital: Decimal = Decimal("10000"),
        max_position_size: Decimal = Decimal("500"),
        max_markets: int = 20,
    ):
        """Initialize Agent 5 paper trading.
        
        Args:
            initial_capital: Starting capital.
            max_position_size: Maximum size per position.
            max_markets: Maximum concurrent markets to monitor.
        """
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.max_position_size = max_position_size
        self.max_markets = max_markets
        
        # Initialize database and repositories
        self.database = get_database()
        self.market_repo = MarketRepository(self.database)
        self.ohlcv_repo = OHLCVBarRepository(self.database)
        
        # Initialize Agent 5 strategies
        self.strategies = {
            "time_decay": TimeDecayStrategy(
                min_signal_strength=0.6,
                early_entry_days=7.0,
                exit_before_hours=1.0,
            ),
            "temporal_pattern": TemporalPatternStrategy(
                min_signal_strength=0.65,
                min_pattern_confidence=0.60,
            ),
            "optimal_timing": OptimalTimingStrategy(
                min_signal_strength=0.65,
                min_timing_quality=0.60,
                min_expected_return=0.05,
                max_hold_days=5.0,
            ),
        }
        
        # Track positions and performance
        self.active_positions: Dict[str, Dict] = {}
        self.closed_trades: List[Dict] = []
        self.signals_by_strategy: Dict[str, int] = defaultdict(int)
        
        # Performance tracking
        self.start_time = datetime.now(timezone.utc)
        self.last_update = self.start_time
        
        # Risk limits
        self.risk_limits = RiskLimits(
            max_position_size=max_position_size,
            max_category_exposure=Decimal("2000"),
            risk_per_trade=Decimal("0.02"),  # 2% per trade
            max_drawdown=Decimal("0.15"),  # 15% max drawdown
        )
    
    def get_eligible_markets(self) -> List[Market]:
        """Get markets eligible for Agent 5 strategies.
        
        Returns:
            List of eligible markets.
        """
        # Get open markets with upcoming resolution
        markets = self.market_repo.get_active_markets(
            status=MarketStatus.OPEN,
            min_liquidity=1000.0,
            limit=self.max_markets * 2,  # Get extra to filter
        )
        
        # Filter for timing-appropriate markets
        eligible = []
        now = datetime.now(timezone.utc)
        
        for market in markets:
            # Skip if no end date
            if not market.end_date:
                continue
            
            # Calculate time to close
            time_to_close = market.end_date - now
            hours_to_close = time_to_close.total_seconds() / 3600
            
            # Agent 5 focuses on markets with 1 hour to 30 days until resolution
            if 1.0 <= hours_to_close <= 720:  # 1 hour to 30 days
                # Prefer categories Agent 5 excels in
                if market.category in ["sports", "crypto", "entertainment", "politics"]:
                    eligible.append(market)
                elif len(eligible) < self.max_markets:
                    eligible.append(market)
        
        return eligible[:self.max_markets]
    
    def generate_signals(self, markets: List[Market]) -> List[Dict]:
        """Generate signals from all Agent 5 strategies.
        
        Args:
            markets: List of markets to analyze.
            
        Returns:
            List of signal dictionaries.
        """
        all_signals = []
        
        # Create strategy context
        context = StrategyContext(
            account_equity=self.current_capital,
            current_positions={},
            risk_limits=self.risk_limits,
            available_capital=self.current_capital,
        )
        
        for market in markets:
            # Skip if already have position
            if market.id in self.active_positions:
                continue
            
            # Get market data (OHLCV + outcomes)
            try:
                # Get outcomes from database directly
                # Note: In production, this would use proper repository methods
                outcomes = []
                # Simplified: use mock outcome for paper trading
                from polytrader.core.models_polymarket import Outcome
                mock_outcome = Outcome(
                    id=f"{market.id}-1",
                    market_id=market.id,
                    name="Yes",
                    price=Decimal("0.50"),
                )
                outcomes = [mock_outcome]
                
                primary_outcome = outcomes[0]
                ohlcv_bars = self.ohlcv_repo.get_bars(
                    market_id=market.id,
                    outcome_id=primary_outcome.id,
                    timeframe="5m",
                    limit=100,
                )
                
                if not ohlcv_bars or len(ohlcv_bars) < 10:
                    continue
                
                # Create market data
                market_data = MarketData(
                    market=market,
                    ohlcv_bars=ohlcv_bars,
                    all_outcomes=outcomes,
                )
                
                # Try each strategy
                for strategy_name, strategy in self.strategies.items():
                    try:
                        result = strategy.analyze(market, market_data, context)
                        
                        # If signal generated
                        if result.signals and result.confidence > 0.0:
                            signal = result.signals[0]
                            all_signals.append({
                                "strategy": strategy_name,
                                "market": market,
                                "signal": signal,
                                "confidence": result.confidence,
                                "metadata": result.metadata,
                                "timestamp": datetime.now(timezone.utc),
                            })
                            self.signals_by_strategy[strategy_name] += 1
                            
                            logger.info(
                                "signal_generated",
                                strategy=strategy_name,
                                market_id=market.id[:8],
                                confidence=result.confidence,
                            )
                    except Exception as e:
                        logger.warning(
                            "strategy_analysis_failed",
                            strategy=strategy_name,
                            market_id=market.id[:8],
                            error=str(e),
                        )
            except Exception as e:
                logger.warning(
                    "market_data_error",
                    market_id=market.id[:8],
                    error=str(e),
                )
        
        return all_signals
    
    def execute_signals(self, signals: List[Dict]):
        """Execute signals (paper trading - simulated).
        
        Args:
            signals: List of signal dictionaries.
        """
        for sig_dict in signals:
            signal = sig_dict["signal"]
            market = sig_dict["market"]
            
            # Calculate position size (Kelly fraction * capital * confidence)
            position_size = min(
                self.max_position_size,
                self.current_capital * Decimal("0.02") * Decimal(str(sig_dict["confidence"])),
            )
            
            # Simulate entry
            self.active_positions[market.id] = {
                "market": market,
                "signal": signal,
                "strategy": sig_dict["strategy"],
                "entry_price": signal.metadata.get("current_price", "0.50"),
                "position_size": position_size,
                "entry_time": datetime.now(timezone.utc),
                "confidence": sig_dict["confidence"],
                "metadata": sig_dict["metadata"],
            }
            
            # Reduce available capital
            self.current_capital -= position_size
            
            logger.info(
                "position_opened",
                market_id=market.id[:8],
                strategy=sig_dict["strategy"],
                size=float(position_size),
                confidence=sig_dict["confidence"],
            )
    
    def check_positions(self):
        """Check and update active positions."""
        positions_to_close = []
        
        for market_id, position in self.active_positions.items():
            market = position["market"]
            entry_time = position["entry_time"]
            
            # Check if market resolved
            updated_market = self.market_repo.get_by_id(market_id)
            if updated_market and updated_market.status != MarketStatus.OPEN:
                positions_to_close.append(market_id)
                continue
            
            # Check time-based exit (if held > 5 days)
            hold_duration = datetime.now(timezone.utc) - entry_time
            if hold_duration > timedelta(days=5):
                positions_to_close.append(market_id)
        
        # Close positions
        for market_id in positions_to_close:
            self.close_position(market_id, "time_exit")
    
    def close_position(self, market_id: str, reason: str):
        """Close a position.
        
        Args:
            market_id: Market ID.
            reason: Reason for closing.
        """
        if market_id not in self.active_positions:
            return
        
        position = self.active_positions[market_id]
        
        # Simulate exit (assume flat P&L for paper trading)
        pnl = Decimal("0")  # Would calculate based on actual price movement
        
        # Return capital
        self.current_capital += position["position_size"] + pnl
        
        # Record trade
        self.closed_trades.append({
            "market_id": market_id,
            "strategy": position["strategy"],
            "entry_time": position["entry_time"],
            "exit_time": datetime.now(timezone.utc),
            "position_size": position["position_size"],
            "pnl": pnl,
            "reason": reason,
        })
        
        # Remove from active
        del self.active_positions[market_id]
        
        logger.info(
            "position_closed",
            market_id=market_id[:8],
            strategy=position["strategy"],
            reason=reason,
            pnl=float(pnl),
        )
    
    def print_status(self):
        """Print current trading status."""
        runtime = datetime.now(timezone.utc) - self.start_time
        total_signals = sum(self.signals_by_strategy.values())
        
        print("\n" + "=" * 70)
        print(f"AGENT 5 PAPER TRADING STATUS - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 70)
        print()
        print(f"Runtime: {runtime}")
        print(f"Capital: ${self.current_capital:,.2f} (Start: ${self.initial_capital:,.2f})")
        print()
        print("Positions:")
        print(f"  Active: {len(self.active_positions)}")
        print(f"  Closed: {len(self.closed_trades)}")
        print()
        print("Signals Generated:")
        for strategy, count in sorted(self.signals_by_strategy.items()):
            print(f"  {strategy}: {count}")
        print(f"  Total: {total_signals}")
        print()
        
        if self.active_positions:
            print("Active Positions:")
            for market_id, pos in list(self.active_positions.items())[:5]:
                hold_time = datetime.now(timezone.utc) - pos["entry_time"]
                print(f"  • {market_id[:8]} | {pos['strategy']} | ${pos['position_size']:.2f} | {hold_time}")
        print("=" * 70)
    
    def run(
        self,
        duration_hours: int = 24,
        check_interval_minutes: int = 15,
    ):
        """Run paper trading.
        
        Args:
            duration_hours: How long to run (hours).
            check_interval_minutes: How often to check (minutes).
        """
        print("\n" + "=" * 70)
        print("AGENT 5 (TIMING MASTER) - PAPER TRADING")
        print("=" * 70)
        print()
        print("Strategies:")
        print("  1. TimeDecayStrategy - Event-driven timing")
        print("  2. TemporalPatternStrategy - Time-of-day patterns")
        print("  3. OptimalTimingStrategy - Convergence optimization")
        print()
        print(f"Initial Capital: ${self.initial_capital:,.2f}")
        print(f"Max Position Size: ${self.max_position_size:,.2f}")
        print(f"Max Markets: {self.max_markets}")
        print(f"Duration: {duration_hours} hours")
        print(f"Check Interval: {check_interval_minutes} minutes")
        print()
        print("Starting paper trading...")
        print()
        
        end_time = datetime.now(timezone.utc) + timedelta(hours=duration_hours)
        iteration = 0
        
        try:
            while datetime.now(timezone.utc) < end_time:
                iteration += 1
                
                # Get eligible markets
                markets = self.get_eligible_markets()
                logger.info("market_scan", count=len(markets), iteration=iteration)
                
                # Generate signals
                signals = self.generate_signals(markets)
                
                # Execute signals
                if signals:
                    self.execute_signals(signals)
                
                # Check existing positions
                self.check_positions()
                
                # Print status
                self.print_status()
                
                # Wait for next check
                logger.info("sleeping", minutes=check_interval_minutes)
                time.sleep(check_interval_minutes * 60)
        
        except KeyboardInterrupt:
            print("\n\nStopping paper trading...")
        
        # Final report
        self.print_final_report()
    
    def print_final_report(self):
        """Print final trading report."""
        runtime = datetime.now(timezone.utc) - self.start_time
        total_pnl = self.current_capital - self.initial_capital
        return_pct = (total_pnl / self.initial_capital) * 100
        
        print("\n" + "=" * 70)
        print("AGENT 5 PAPER TRADING - FINAL REPORT")
        print("=" * 70)
        print()
        print(f"Total Runtime: {runtime}")
        print()
        print("Performance:")
        print(f"  Starting Capital: ${self.initial_capital:,.2f}")
        print(f"  Ending Capital: ${self.current_capital:,.2f}")
        print(f"  Total P&L: ${total_pnl:,.2f} ({return_pct:+.2f}%)")
        print()
        print("Trading Activity:")
        print(f"  Total Signals: {sum(self.signals_by_strategy.values())}")
        print(f"  Positions Opened: {len(self.closed_trades) + len(self.active_positions)}")
        print(f"  Positions Closed: {len(self.closed_trades)}")
        print(f"  Still Active: {len(self.active_positions)}")
        print()
        print("Signals by Strategy:")
        for strategy, count in sorted(self.signals_by_strategy.items()):
            pct = (count / sum(self.signals_by_strategy.values()) * 100) if sum(self.signals_by_strategy.values()) > 0 else 0
            print(f"  {strategy}: {count} ({pct:.1f}%)")
        print()
        print("=" * 70)


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Agent 5 Paper Trading")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital")
    parser.add_argument("--max-position", type=float, default=500, help="Max position size")
    parser.add_argument("--max-markets", type=int, default=20, help="Max markets to monitor")
    parser.add_argument("--duration", type=int, default=24, help="Duration in hours")
    parser.add_argument("--interval", type=int, default=15, help="Check interval in minutes")
    
    args = parser.parse_args()
    
    # Create and run paper trading engine
    engine = Agent5PaperTrading(
        initial_capital=Decimal(str(args.capital)),
        max_position_size=Decimal(str(args.max_position)),
        max_markets=args.max_markets,
    )
    
    engine.run(
        duration_hours=args.duration,
        check_interval_minutes=args.interval,
    )


if __name__ == "__main__":
    main()
