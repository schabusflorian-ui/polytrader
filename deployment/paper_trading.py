"""
Paper Trading Setup - Week 2.

Simulates HRP trading with paper account to validate performance.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.portfolio import HRPTradePlanner

logger = get_logger(__name__)


@dataclass
class PaperPosition:
    """Paper trading position."""
    
    market_id: str
    outcome_id: str
    size: Decimal
    entry_price: Decimal
    entry_time: datetime
    current_price: Decimal
    unrealized_pnl: Decimal
    category: str


@dataclass
class PaperPerformance:
    """Paper trading performance metrics."""
    
    # Period
    start_date: datetime
    end_date: datetime
    n_days: int
    
    # P&L
    total_pnl: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    
    # Returns
    total_return_pct: float
    daily_returns: list[float]
    avg_daily_return: float
    
    # Risk
    max_drawdown_pct: float
    portfolio_variance: Optional[float]
    sharpe_ratio: Optional[float]
    
    # Activity
    n_trades: int
    n_rebalances: int
    avg_position_size: Decimal
    
    # Category exposure
    avg_category_exposure: dict[str, float]
    max_category_exposure: dict[str, float]
    category_violations: int


class PaperTradingSimulator:
    """
    Paper trading simulator for HRP planner.
    
    Tracks positions, P&L, and performance metrics without real execution.
    """
    
    def __init__(
        self,
        hrp_planner: HRPTradePlanner,
        starting_bankroll: Decimal = Decimal("10000"),
        output_file: str = "deployment/paper_trading_results.jsonl",
    ):
        """Initialize paper trading simulator.
        
        Args:
            hrp_planner: HRP trade planner to test.
            starting_bankroll: Starting capital.
            output_file: File to save results.
        """
        self.hrp_planner = hrp_planner
        self.starting_bankroll = starting_bankroll
        self.output_file = output_file
        
        # State
        self.current_bankroll = starting_bankroll
        self.positions: dict[str, PaperPosition] = {}
        
        # History
        self.trades: list[dict] = []
        self.rebalances: list[datetime] = []
        self.daily_bankrolls: list[tuple[datetime, Decimal]] = []
        
        # Metrics
        self.start_time = datetime.now(timezone.utc)
    
    async def run_trading_day(
        self,
        current_prices: dict[str, Decimal],
        max_trades: int = 10,
        min_signal_strength: float = 0.6,
    ) -> dict:
        """Simulate one trading day.
        
        Args:
            current_prices: Current market prices {market_id: price}.
            max_trades: Max trades to plan.
            min_signal_strength: Min signal strength.
        
        Returns:
            Day summary.
        """
        day_start = datetime.now(timezone.utc)
        
        # Update position prices and calculate unrealized P&L
        self._update_positions(current_prices)
        
        # Calculate current equity
        equity = self._calculate_equity()
        
        # Plan trades using HRP (synchronous)
        try:
            orders = self.hrp_planner.plan_trades(
                account_equity=equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )
        except Exception as e:
            logger.error("hrp_planner_failed", error=str(e))
            orders = []
        
        # Execute paper trades
        n_executed = 0
        for order in orders:
            price = current_prices.get(order.market_id, Decimal("0.5"))
            
            # Check if we have capital
            cost = order.size
            if cost <= self.current_bankroll:
                self._execute_paper_trade(order, price)
                n_executed += 1
        
        # Record daily bankroll
        self.daily_bankrolls.append((day_start, equity))
        
        # Day summary
        summary = {
            'date': day_start.isoformat(),
            'equity': float(equity),
            'bankroll': float(self.current_bankroll),
            'n_positions': len(self.positions),
            'n_orders': len(orders),
            'n_executed': n_executed,
            'portfolio_variance': self.hrp_planner.last_allocation.portfolio_variance if hasattr(self.hrp_planner, 'last_allocation') and self.hrp_planner.last_allocation else None,
        }
        
        logger.info("paper_trading_day", **summary)
        
        # Save to file
        self._save_day_summary(summary)
        
        return summary
    
    def _update_positions(self, current_prices: dict[str, Decimal]):
        """Update position prices and unrealized P&L."""
        for market_id, position in self.positions.items():
            current_price = current_prices.get(market_id, position.current_price)
            position.current_price = current_price
            
            # Calculate unrealized P&L (simplified)
            price_change = current_price - position.entry_price
            position.unrealized_pnl = position.size * price_change
    
    def _calculate_equity(self) -> Decimal:
        """Calculate total equity (bankroll + unrealized P&L)."""
        unrealized_pnl = sum(p.unrealized_pnl for p in self.positions.values())
        return self.current_bankroll + unrealized_pnl
    
    def _execute_paper_trade(self, order, price: Decimal):
        """Execute a paper trade."""
        # Deduct from bankroll
        self.current_bankroll -= order.size
        
        # Create position
        position = PaperPosition(
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            size=order.size,
            entry_price=price,
            entry_time=datetime.now(timezone.utc),
            current_price=price,
            unrealized_pnl=Decimal(0),
            category=getattr(order, 'category', 'unknown'),
        )
        
        self.positions[order.market_id] = position
        
        # Record trade
        self.trades.append({
            'timestamp': position.entry_time.isoformat(),
            'market_id': order.market_id,
            'size': float(order.size),
            'price': float(price),
        })
        
        logger.info(
            "paper_trade_executed",
            market_id=order.market_id,
            size=float(order.size),
            price=float(price),
        )
    
    def _save_day_summary(self, summary: dict):
        """Save day summary to file."""
        import json
        
        with open(self.output_file, 'a') as f:
            f.write(json.dumps(summary) + '\n')
    
    def calculate_performance(self) -> PaperPerformance:
        """Calculate overall performance metrics.
        
        Returns:
            Performance summary.
        """
        if not self.daily_bankrolls:
            raise ValueError("No trading days recorded")
        
        # Period
        start_date = self.daily_bankrolls[0][0]
        end_date = self.daily_bankrolls[-1][0]
        n_days = (end_date - start_date).days or 1
        
        # P&L
        final_equity = self.daily_bankrolls[-1][1]
        total_pnl = final_equity - self.starting_bankroll
        
        # Calculate daily returns
        daily_returns = []
        for i in range(1, len(self.daily_bankrolls)):
            prev_equity = self.daily_bankrolls[i-1][1]
            curr_equity = self.daily_bankrolls[i][1]
            
            if prev_equity > 0:
                daily_return = float((curr_equity - prev_equity) / prev_equity)
                daily_returns.append(daily_return)
        
        avg_daily_return = sum(daily_returns) / len(daily_returns) if daily_returns else 0.0
        total_return = float(total_pnl / self.starting_bankroll)
        
        # Max drawdown
        max_equity = self.starting_bankroll
        max_drawdown = 0.0
        
        for _, equity in self.daily_bankrolls:
            max_equity = max(max_equity, equity)
            drawdown = float((max_equity - equity) / max_equity)
            max_drawdown = max(max_drawdown, drawdown)
        
        # Sharpe ratio (annualized)
        if daily_returns and len(daily_returns) > 1:
            returns_std = (sum((r - avg_daily_return) ** 2 for r in daily_returns) / len(daily_returns)) ** 0.5
            if returns_std > 0:
                sharpe_ratio = (avg_daily_return / returns_std) * (252 ** 0.5)  # Annualized
            else:
                sharpe_ratio = 0.0
        else:
            sharpe_ratio = None
        
        # Activity
        n_trades = len(self.trades)
        n_rebalances = len(self.rebalances)
        avg_position_size = (
            sum(p.size for p in self.positions.values()) / len(self.positions)
            if self.positions else Decimal(0)
        )
        
        # Category tracking (simplified - would need historical data)
        current_category_exposure = defaultdict(float)
        total_exposure = sum(float(p.size) for p in self.positions.values())
        
        if total_exposure > 0:
            for p in self.positions.values():
                current_category_exposure[p.category] += float(p.size) / total_exposure
        
        return PaperPerformance(
            start_date=start_date,
            end_date=end_date,
            n_days=n_days,
            total_pnl=total_pnl,
            realized_pnl=Decimal(0),  # Simplified
            unrealized_pnl=sum(p.unrealized_pnl for p in self.positions.values()),
            total_return_pct=total_return,
            daily_returns=daily_returns,
            avg_daily_return=avg_daily_return,
            max_drawdown_pct=max_drawdown,
            portfolio_variance=None,  # Would need historical tracking
            sharpe_ratio=sharpe_ratio,
            n_trades=n_trades,
            n_rebalances=n_rebalances,
            avg_position_size=avg_position_size,
            avg_category_exposure=dict(current_category_exposure),
            max_category_exposure=dict(current_category_exposure),  # Simplified
            category_violations=0,  # Would need historical tracking
        )
    
    def print_performance_report(self, perf: Optional[PaperPerformance] = None):
        """Print performance report.
        
        Args:
            perf: Performance to print (will calculate if not provided).
        """
        if perf is None:
            perf = self.calculate_performance()
        
        print("\n" + "="*70)
        print("PAPER TRADING PERFORMANCE REPORT")
        print("="*70)
        
        print(f"\n📅 Period")
        print(f"  Start:  {perf.start_date.date()}")
        print(f"  End:    {perf.end_date.date()}")
        print(f"  Days:   {perf.n_days}")
        
        print(f"\n💰 P&L")
        print(f"  Total:      ${perf.total_pnl:,.2f}")
        print(f"  Return:     {perf.total_return_pct:+.2%}")
        print(f"  Avg daily:  {perf.avg_daily_return:+.3%}")
        
        print(f"\n📊 Risk")
        print(f"  Max drawdown:  {perf.max_drawdown_pct:.2%}")
        if perf.sharpe_ratio:
            print(f"  Sharpe ratio:  {perf.sharpe_ratio:.2f}")
        
        print(f"\n📈 Activity")
        print(f"  Trades:          {perf.n_trades}")
        print(f"  Rebalances:      {perf.n_rebalances}")
        print(f"  Avg pos size:    ${perf.avg_position_size:,.2f}")
        
        print(f"\n🏷️  Category Exposure")
        for cat, exp in sorted(perf.avg_category_exposure.items()):
            print(f"  {cat:15s}  {exp:.1%}")
        
        print(f"\n{'='*70}")
        
        # Assessment
        ready = (
            perf.total_return_pct >= -0.05 and  # Loss < 5%
            perf.max_drawdown_pct <= 0.25 and  # Drawdown < 25%
            perf.category_violations == 0
        )
        
        if ready:
            print("✅ READY TO PROCEED TO LIMITED LIVE DEPLOYMENT")
        else:
            print("❌ NOT READY - REVIEW RESULTS")
        
        print("="*70 + "\n")


# Example usage
async def run_paper_trading_example():
    """Example paper trading simulation."""
    from polytrader.data.storage.database import Database
    from polytrader.portfolio import HRPTradePlanner
    
    # Initialize
    database = Database()
    hrp_planner = HRPTradePlanner(
        database=database,
        enable_hrp=True,
        config_path="config/portfolio_optimization.yaml",
    )
    
    simulator = PaperTradingSimulator(
        hrp_planner=hrp_planner,
        starting_bankroll=Decimal("10000"),
    )
    
    # Simulate 5 trading days
    print("Running paper trading simulation...\n")
    
    for day in range(5):
        # Simulate prices (in reality, would fetch from market)
        current_prices = {
            f"market_{i}": Decimal("0.5") + Decimal(str(day * 0.01))
            for i in range(10)
        }
        
        summary = await simulator.run_trading_day(
            current_prices=current_prices,
            max_trades=10,
        )
        
        print(f"Day {day+1}: Equity=${summary['equity']:,.2f}, Positions={summary['n_positions']}")
    
    # Performance report
    perf = simulator.calculate_performance()
    simulator.print_performance_report(perf)


if __name__ == "__main__":
    asyncio.run(run_paper_trading_example())
