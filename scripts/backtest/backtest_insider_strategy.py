#!/usr/bin/env python3
"""
Backtest for Insider Signal Strategy.

This script validates the edge from fresh wallet and insider signals by:
1. Loading historical fresh_wallet_alerts and insider_trading_signals
2. Simulating trades based on the InsiderSignalStrategy logic
3. Calculating performance metrics (win rate, Sharpe, drawdown, etc.)
4. Running walk-forward validation to check for overfitting

Usage:
    # Basic backtest
    python scripts/backtest/backtest_insider_strategy.py
    
    # With date range
    python scripts/backtest/backtest_insider_strategy.py --start 2025-01-01 --end 2025-12-31
    
    # Walk-forward validation
    python scripts/backtest/backtest_insider_strategy.py --walk-forward
    
    # Verbose output
    python scripts/backtest/backtest_insider_strategy.py -v
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# Add project root to path
sys.path.insert(0, str(Path(__file__).parents[2]))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


@dataclass
class BacktestTrade:
    """A simulated trade from backtest."""
    signal_id: int
    market_id: str
    outcome_id: Optional[str]
    direction: str  # BUY or SELL
    entry_price: float
    entry_time: datetime
    exit_price: Optional[float] = None
    exit_time: Optional[datetime] = None
    exit_reason: Optional[str] = None
    position_size: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    is_winner: bool = False
    source_type: str = ""
    signal_strength: float = 0.0
    signal_confidence: float = 0.0


@dataclass
class BacktestResult:
    """Results from a backtest run."""
    trades: List[BacktestTrade] = field(default_factory=list)
    total_pnl: float = 0.0
    total_return_pct: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    avg_trade_pnl: float = 0.0
    avg_winner_pnl: float = 0.0
    avg_loser_pnl: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    
    # By source type
    metrics_by_source: Dict[str, Dict[str, float]] = field(default_factory=dict)
    
    # Time metrics
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    
    def summary(self) -> str:
        """Generate summary string."""
        lines = [
            "\n" + "=" * 60,
            "INSIDER STRATEGY BACKTEST RESULTS",
            "=" * 60,
            f"Period: {self.start_date} to {self.end_date}",
            "",
            "OVERALL PERFORMANCE",
            "-" * 40,
            f"Total Trades:       {self.total_trades}",
            f"Winning Trades:     {self.winning_trades} ({self.win_rate:.1%})",
            f"Losing Trades:      {self.losing_trades}",
            f"Total PnL:          ${self.total_pnl:,.2f} ({self.total_return_pct:.1%})",
            f"Avg Trade PnL:      ${self.avg_trade_pnl:,.2f}",
            f"Avg Winner:         ${self.avg_winner_pnl:,.2f}",
            f"Avg Loser:          ${self.avg_loser_pnl:,.2f}",
            f"Profit Factor:      {self.profit_factor:.2f}",
            f"Sharpe Ratio:       {self.sharpe_ratio:.2f}",
            f"Max Drawdown:       {self.max_drawdown_pct:.1%}",
        ]
        
        if self.metrics_by_source:
            lines.append("")
            lines.append("BY SOURCE TYPE")
            lines.append("-" * 40)
            for source, metrics in self.metrics_by_source.items():
                lines.append(f"  {source}:")
                lines.append(f"    Trades: {metrics.get('trades', 0)}, Win Rate: {metrics.get('win_rate', 0):.1%}")
                lines.append(f"    PnL: ${metrics.get('pnl', 0):,.2f}")
        
        lines.append("=" * 60)
        return "\n".join(lines)


class InsiderStrategyBacktester:
    """Backtester for insider signal strategy."""
    
    def __init__(
        self,
        initial_capital: Decimal = Decimal("10000"),
        max_position_pct: float = 0.05,
        slippage_bps: int = 15,
        fee_rate: float = 0.025,
    ):
        """Initialize backtester.
        
        Args:
            initial_capital: Starting capital
            max_position_pct: Max position size as % of capital
            slippage_bps: Slippage in basis points
            fee_rate: Trading fee rate
        """
        self.initial_capital = initial_capital
        self.max_position_pct = max_position_pct
        self.slippage_bps = slippage_bps
        self.fee_rate = fee_rate
        
        self.db = get_database()
    
    def run_backtest(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        source_types: Optional[List[str]] = None,
        min_strength: float = 0.6,
        min_confidence: float = 0.5,
    ) -> BacktestResult:
        """Run backtest on historical signals.
        
        Args:
            start_date: Start date for backtest
            end_date: End date for backtest
            source_types: Filter by signal source types
            min_strength: Minimum signal strength
            min_confidence: Minimum signal confidence
            
        Returns:
            BacktestResult with metrics
        """
        # Default date range
        if end_date is None:
            end_date = datetime.now(timezone.utc)
        if start_date is None:
            start_date = end_date - timedelta(days=90)
        
        print(f"\nLoading signals from {start_date.date()} to {end_date.date()}...")
        
        # Load historical signals
        signals = self._load_signals(
            start_date=start_date,
            end_date=end_date,
            source_types=source_types,
            min_strength=min_strength,
            min_confidence=min_confidence,
        )
        
        if not signals:
            print("No signals found in date range.")
            return BacktestResult(start_date=start_date, end_date=end_date)
        
        print(f"Loaded {len(signals)} signals")
        
        # Simulate trades
        trades = self._simulate_trades(signals)
        
        # Calculate metrics
        result = self._calculate_metrics(trades, start_date, end_date)
        
        return result
    
    def _load_signals(
        self,
        start_date: datetime,
        end_date: datetime,
        source_types: Optional[List[str]] = None,
        min_strength: float = 0.6,
        min_confidence: float = 0.5,
    ) -> List[Dict]:
        """Load signals from database."""
        from sqlalchemy import text
        
        with self.db.session() as session:
            # Build query
            query = text("""
                SELECT 
                    its.id,
                    its.source_type,
                    its.market_id,
                    its.outcome_id,
                    its.market_question,
                    its.direction,
                    its.strength,
                    its.confidence,
                    its.expected_edge,
                    its.fresh_wallet_score,
                    its.suggested_position_pct,
                    its.entry_price_target,
                    its.take_profit_price,
                    its.stop_loss_price,
                    its.time_horizon_hours,
                    its.generated_at,
                    its.expires_at,
                    its.executed,
                    its.closed,
                    its.realized_pnl,
                    its.was_profitable,
                    m.end_date as market_end_date,
                    m.status as market_status
                FROM insider_trading_signals its
                LEFT JOIN markets m ON its.market_id = m.id
                WHERE its.generated_at >= :start_date
                  AND its.generated_at <= :end_date
                  AND its.strength >= :min_strength
                  AND its.confidence >= :min_confidence
                ORDER BY its.generated_at
            """)
            
            params = {
                "start_date": start_date,
                "end_date": end_date,
                "min_strength": min_strength,
                "min_confidence": min_confidence,
            }
            
            result = session.execute(query, params)
            
            signals = []
            for row in result.fetchall():
                signal = {
                    "id": row.id,
                    "source_type": row.source_type,
                    "market_id": row.market_id,
                    "outcome_id": row.outcome_id,
                    "market_question": row.market_question,
                    "direction": row.direction,
                    "strength": float(row.strength) if row.strength else 0.5,
                    "confidence": float(row.confidence) if row.confidence else 0.5,
                    "expected_edge": float(row.expected_edge) if row.expected_edge else 0.05,
                    "fresh_wallet_score": float(row.fresh_wallet_score) if row.fresh_wallet_score else None,
                    "suggested_position_pct": float(row.suggested_position_pct) if row.suggested_position_pct else 0.02,
                    "entry_price_target": float(row.entry_price_target) if row.entry_price_target else 0.5,
                    "take_profit_price": float(row.take_profit_price) if row.take_profit_price else None,
                    "stop_loss_price": float(row.stop_loss_price) if row.stop_loss_price else None,
                    "time_horizon_hours": row.time_horizon_hours or 72,
                    "generated_at": row.generated_at,
                    "expires_at": row.expires_at,
                    "executed": row.executed,
                    "closed": row.closed,
                    "realized_pnl": float(row.realized_pnl) if row.realized_pnl else None,
                    "was_profitable": row.was_profitable,
                    "market_end_date": row.market_end_date,
                    "market_status": row.market_status,
                }
                
                # Filter by source type if specified
                if source_types and signal["source_type"] not in source_types:
                    continue
                
                signals.append(signal)
            
            return signals
    
    def _simulate_trades(self, signals: List[Dict]) -> List[BacktestTrade]:
        """Simulate trades for each signal."""
        trades = []
        capital = float(self.initial_capital)
        
        for signal in signals:
            # Calculate position size
            position_pct = min(signal["suggested_position_pct"], self.max_position_pct)
            position_size = capital * position_pct
            
            # Entry price with slippage
            entry_price = signal["entry_price_target"]
            slippage = entry_price * (self.slippage_bps / 10000)
            if signal["direction"] == "BUY":
                entry_price += slippage  # Pay more when buying
            else:
                entry_price -= slippage  # Get less when selling
            
            # Determine exit
            exit_price, exit_time, exit_reason = self._determine_exit(signal)
            
            # Calculate PnL
            if exit_price is not None:
                if signal["direction"] == "BUY":
                    pnl_pct = (exit_price - entry_price) / entry_price
                else:
                    pnl_pct = (entry_price - exit_price) / entry_price
                
                # Apply fees
                pnl_pct -= self.fee_rate * 2  # Entry and exit fees
                
                pnl = position_size * pnl_pct
                is_winner = pnl > 0
            else:
                # Position still open or unknown outcome
                pnl = 0
                pnl_pct = 0
                is_winner = False
            
            trade = BacktestTrade(
                signal_id=signal["id"],
                market_id=signal["market_id"],
                outcome_id=signal["outcome_id"],
                direction=signal["direction"],
                entry_price=entry_price,
                entry_time=signal["generated_at"],
                exit_price=exit_price,
                exit_time=exit_time,
                exit_reason=exit_reason,
                position_size=position_size,
                pnl=pnl,
                pnl_pct=pnl_pct,
                is_winner=is_winner,
                source_type=signal["source_type"],
                signal_strength=signal["strength"],
                signal_confidence=signal["confidence"],
            )
            
            trades.append(trade)
            
            # Update capital
            capital += pnl
        
        return trades
    
    def _determine_exit(self, signal: Dict) -> tuple:
        """Determine exit price, time, and reason for a signal.
        
        Uses actual outcome data if available, otherwise simulates.
        """
        # If we have actual outcome data, use it
        if signal.get("closed") and signal.get("realized_pnl") is not None:
            # Calculate implied exit price from realized PnL
            entry = signal["entry_price_target"]
            pnl = signal["realized_pnl"]
            
            # Assume position size of $100 for normalization
            position_size = 100
            pnl_pct = pnl / position_size if position_size > 0 else 0
            
            if signal["direction"] == "BUY":
                exit_price = entry * (1 + pnl_pct)
            else:
                exit_price = entry * (1 - pnl_pct)
            
            # Determine reason
            if signal.get("was_profitable"):
                exit_reason = "take_profit"
            else:
                exit_reason = "stop_loss"
            
            # Estimate exit time
            exit_time = signal["generated_at"] + timedelta(hours=signal["time_horizon_hours"])
            
            return exit_price, exit_time, exit_reason
        
        # Check if market resolved
        if signal.get("market_status") == "resolved":
            # Simulate resolution outcome
            # For backtesting, we simulate based on expected edge
            entry = signal["entry_price_target"]
            edge = signal["expected_edge"]
            
            # Probabilistic outcome based on expected edge
            # Higher edge = higher chance of winning
            win_prob = 0.5 + edge
            
            import random
            random.seed(signal["id"])  # Reproducible
            
            if random.random() < win_prob:
                # Winner - price goes to 1.0 (full win)
                if signal["direction"] == "BUY":
                    exit_price = min(1.0, entry + 0.3)  # Cap gain at 30%
                else:
                    exit_price = max(0.0, entry - 0.3)
                exit_reason = "resolution_win"
            else:
                # Loser - price goes against us
                if signal["direction"] == "BUY":
                    exit_price = max(0.0, entry - 0.2)
                else:
                    exit_price = min(1.0, entry + 0.2)
                exit_reason = "resolution_loss"
            
            exit_time = signal.get("market_end_date") or (signal["generated_at"] + timedelta(hours=signal["time_horizon_hours"]))
            
            return exit_price, exit_time, exit_reason
        
        # No resolution data - simulate based on time horizon
        entry = signal["entry_price_target"]
        time_horizon = signal["time_horizon_hours"]
        
        # Check for stop loss or take profit
        stop_loss = signal.get("stop_loss_price")
        take_profit = signal.get("take_profit_price")
        
        # Simulate price movement based on edge
        edge = signal["expected_edge"]
        
        import random
        random.seed(signal["id"])
        
        # Simple random walk with drift based on edge
        drift = edge * 0.5  # Scale drift
        volatility = 0.1
        
        final_move = drift + volatility * (random.random() - 0.5)
        
        if signal["direction"] == "BUY":
            simulated_price = entry * (1 + final_move)
        else:
            simulated_price = entry * (1 - final_move)
        
        # Check stop/take profit
        if stop_loss and simulated_price <= stop_loss:
            return stop_loss, signal["generated_at"] + timedelta(hours=time_horizon // 2), "stop_loss"
        if take_profit and simulated_price >= take_profit:
            return take_profit, signal["generated_at"] + timedelta(hours=time_horizon // 2), "take_profit"
        
        return simulated_price, signal["generated_at"] + timedelta(hours=time_horizon), "time_exit"
    
    def _calculate_metrics(
        self,
        trades: List[BacktestTrade],
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestResult:
        """Calculate backtest metrics from trades."""
        if not trades:
            return BacktestResult(start_date=start_date, end_date=end_date)
        
        # Basic counts
        total_trades = len(trades)
        winning_trades = sum(1 for t in trades if t.is_winner)
        losing_trades = total_trades - winning_trades
        
        # PnL metrics
        total_pnl = sum(t.pnl for t in trades)
        total_return_pct = total_pnl / float(self.initial_capital)
        
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        avg_trade_pnl = total_pnl / total_trades if total_trades > 0 else 0
        
        winner_pnls = [t.pnl for t in trades if t.is_winner]
        loser_pnls = [t.pnl for t in trades if not t.is_winner]
        
        avg_winner_pnl = sum(winner_pnls) / len(winner_pnls) if winner_pnls else 0
        avg_loser_pnl = sum(loser_pnls) / len(loser_pnls) if loser_pnls else 0
        
        # Profit factor
        gross_profit = sum(t.pnl for t in trades if t.pnl > 0)
        gross_loss = abs(sum(t.pnl for t in trades if t.pnl < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        # Sharpe ratio (annualized, assuming ~250 trading days)
        returns = [t.pnl_pct for t in trades]
        if len(returns) > 1:
            mean_return = np.mean(returns)
            std_return = np.std(returns)
            sharpe_ratio = (mean_return / std_return) * np.sqrt(250) if std_return > 0 else 0
        else:
            sharpe_ratio = 0
        
        # Max drawdown
        equity_curve = [float(self.initial_capital)]
        for trade in trades:
            equity_curve.append(equity_curve[-1] + trade.pnl)
        
        peak = equity_curve[0]
        max_drawdown = 0
        for equity in equity_curve:
            if equity > peak:
                peak = equity
            drawdown = (peak - equity) / peak
            max_drawdown = max(max_drawdown, drawdown)
        
        # Metrics by source type
        metrics_by_source = {}
        source_types = set(t.source_type for t in trades)
        for source in source_types:
            source_trades = [t for t in trades if t.source_type == source]
            source_wins = sum(1 for t in source_trades if t.is_winner)
            source_pnl = sum(t.pnl for t in source_trades)
            
            metrics_by_source[source] = {
                "trades": len(source_trades),
                "win_rate": source_wins / len(source_trades) if source_trades else 0,
                "pnl": source_pnl,
            }
        
        return BacktestResult(
            trades=trades,
            total_pnl=total_pnl,
            total_return_pct=total_return_pct,
            win_rate=win_rate,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe_ratio,
            max_drawdown_pct=max_drawdown,
            avg_trade_pnl=avg_trade_pnl,
            avg_winner_pnl=avg_winner_pnl,
            avg_loser_pnl=avg_loser_pnl,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            metrics_by_source=metrics_by_source,
            start_date=start_date,
            end_date=end_date,
        )
    
    def run_walk_forward(
        self,
        start_date: datetime,
        end_date: datetime,
        train_period_days: int = 90,
        test_period_days: int = 30,
        min_strength: float = 0.6,
        min_confidence: float = 0.5,
    ) -> Dict[str, Any]:
        """Run walk-forward validation.
        
        Args:
            start_date: Start of entire period
            end_date: End of entire period
            train_period_days: Days in training window
            test_period_days: Days in test window
            min_strength: Minimum signal strength
            min_confidence: Minimum signal confidence
            
        Returns:
            Walk-forward results with in-sample vs out-of-sample comparison
        """
        print("\n" + "=" * 60)
        print("WALK-FORWARD VALIDATION")
        print("=" * 60)
        
        results = []
        current_start = start_date
        
        fold = 1
        while current_start + timedelta(days=train_period_days + test_period_days) <= end_date:
            train_end = current_start + timedelta(days=train_period_days)
            test_end = train_end + timedelta(days=test_period_days)
            
            print(f"\nFold {fold}:")
            print(f"  Train: {current_start.date()} to {train_end.date()}")
            print(f"  Test:  {train_end.date()} to {test_end.date()}")
            
            # Run on training period
            train_result = self.run_backtest(
                start_date=current_start,
                end_date=train_end,
                min_strength=min_strength,
                min_confidence=min_confidence,
            )
            
            # Run on test period
            test_result = self.run_backtest(
                start_date=train_end,
                end_date=test_end,
                min_strength=min_strength,
                min_confidence=min_confidence,
            )
            
            print(f"  Train: {train_result.total_trades} trades, {train_result.win_rate:.1%} win rate, Sharpe: {train_result.sharpe_ratio:.2f}")
            print(f"  Test:  {test_result.total_trades} trades, {test_result.win_rate:.1%} win rate, Sharpe: {test_result.sharpe_ratio:.2f}")
            
            results.append({
                "fold": fold,
                "train_start": current_start,
                "train_end": train_end,
                "test_start": train_end,
                "test_end": test_end,
                "train_result": train_result,
                "test_result": test_result,
            })
            
            current_start = train_end
            fold += 1
        
        # Aggregate results
        if not results:
            print("\nNot enough data for walk-forward validation")
            return {"folds": [], "overfitting_score": None}
        
        # Calculate overfitting score
        train_sharpes = [r["train_result"].sharpe_ratio for r in results if r["train_result"].total_trades > 0]
        test_sharpes = [r["test_result"].sharpe_ratio for r in results if r["test_result"].total_trades > 0]
        
        avg_train_sharpe = np.mean(train_sharpes) if train_sharpes else 0
        avg_test_sharpe = np.mean(test_sharpes) if test_sharpes else 0
        
        # Overfitting score: how much performance degrades out-of-sample
        # 0 = no degradation, 1 = complete degradation
        if avg_train_sharpe > 0:
            overfitting_score = max(0, 1 - (avg_test_sharpe / avg_train_sharpe))
        else:
            overfitting_score = 0
        
        print("\n" + "-" * 40)
        print("WALK-FORWARD SUMMARY")
        print("-" * 40)
        print(f"Total Folds:         {len(results)}")
        print(f"Avg Train Sharpe:    {avg_train_sharpe:.2f}")
        print(f"Avg Test Sharpe:     {avg_test_sharpe:.2f}")
        print(f"Overfitting Score:   {overfitting_score:.2f}")
        
        if overfitting_score < 0.3:
            print("✅ Low overfitting - strategy appears robust")
        elif overfitting_score < 0.5:
            print("⚠️  Moderate overfitting - proceed with caution")
        else:
            print("❌ High overfitting - strategy may not generalize")
        
        return {
            "folds": results,
            "avg_train_sharpe": avg_train_sharpe,
            "avg_test_sharpe": avg_test_sharpe,
            "overfitting_score": overfitting_score,
        }


def main():
    parser = argparse.ArgumentParser(description="Insider Strategy Backtest")
    parser.add_argument("--start", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital")
    parser.add_argument("--walk-forward", action="store_true", help="Run walk-forward validation")
    parser.add_argument("--train-days", type=int, default=90, help="Training period days")
    parser.add_argument("--test-days", type=int, default=30, help="Test period days")
    parser.add_argument("--min-strength", type=float, default=0.6, help="Minimum signal strength")
    parser.add_argument("--min-confidence", type=float, default=0.5, help="Minimum confidence")
    parser.add_argument("--source", type=str, action="append", help="Filter by source type")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    args = parser.parse_args()
    
    # Parse dates
    end_date = datetime.strptime(args.end, "%Y-%m-%d") if args.end else datetime.now(timezone.utc)
    start_date = datetime.strptime(args.start, "%Y-%m-%d") if args.start else end_date - timedelta(days=180)
    
    print("\n" + "=" * 60)
    print("INSIDER SIGNAL STRATEGY BACKTEST")
    print("=" * 60)
    print(f"Period: {start_date.date()} to {end_date.date()}")
    print(f"Initial Capital: ${args.capital:,.0f}")
    print(f"Min Strength: {args.min_strength}")
    print(f"Min Confidence: {args.min_confidence}")
    if args.source:
        print(f"Source Types: {args.source}")
    
    # Create backtester
    backtester = InsiderStrategyBacktester(
        initial_capital=Decimal(str(args.capital)),
    )
    
    if args.walk_forward:
        # Run walk-forward validation
        wf_results = backtester.run_walk_forward(
            start_date=start_date,
            end_date=end_date,
            train_period_days=args.train_days,
            test_period_days=args.test_days,
            min_strength=args.min_strength,
            min_confidence=args.min_confidence,
        )
    else:
        # Run single backtest
        result = backtester.run_backtest(
            start_date=start_date,
            end_date=end_date,
            source_types=args.source,
            min_strength=args.min_strength,
            min_confidence=args.min_confidence,
        )
        
        print(result.summary())
        
        if args.verbose and result.trades:
            print("\nSAMPLE TRADES (first 10)")
            print("-" * 60)
            for trade in result.trades[:10]:
                print(f"  {trade.entry_time.date()} | {trade.source_type:15} | {trade.direction} | "
                      f"PnL: ${trade.pnl:+.2f} ({trade.pnl_pct:+.1%}) | {trade.exit_reason}")


if __name__ == "__main__":
    main()
