"""
Performance Attribution.

Analyzes performance by strategy, market, and risk factors with risk-adjusted metrics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, func, select

from polytrader.data.storage import Database
from polytrader.data.storage.models import TradeModel, PositionModel
from polytrader.core.logging import get_logger
from polytrader.core.models import Position, Trade

logger = get_logger(__name__)


@dataclass
class PerformanceMetrics:
    """Performance metrics for a strategy or portfolio."""

    total_pnl: Decimal
    """Total P&L."""

    realized_pnl: Decimal
    """Realized P&L from closed positions."""

    unrealized_pnl: Decimal
    """Unrealized P&L from open positions."""

    total_return: float
    """Total return (%)."""

    sharpe_ratio: float
    """Sharpe ratio (risk-adjusted return)."""

    sortino_ratio: float
    """Sortino ratio (downside risk-adjusted return)."""

    calmar_ratio: float
    """Calmar ratio (return / max drawdown)."""

    max_drawdown: float
    """Maximum drawdown (%)."""

    win_rate: float
    """Win rate (% of profitable trades)."""

    profit_factor: float
    """Profit factor (gross profit / gross loss)."""

    num_trades: int
    """Number of trades."""

    avg_trade_pnl: Decimal
    """Average P&L per trade."""

    volatility: float
    """Return volatility (annualized)."""


@dataclass
class StrategyAttribution:
    """P&L attribution for a strategy."""

    strategy_id: str
    """Strategy identifier."""

    metrics: PerformanceMetrics
    """Performance metrics."""

    market_contributions: dict[str, Decimal] = field(default_factory=dict)
    """P&L contribution by market."""

    category_contributions: dict[str, Decimal] = field(default_factory=dict)
    """P&L contribution by category."""


class PerformanceAttributor:
    """Attribute performance to strategies, markets, and risk factors.

    Calculates risk-adjusted metrics like Sharpe, Sortino, and Calmar ratios.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        risk_free_rate: float = 0.0,  # Risk-free rate for Sharpe calculation
    ):
        """Initialize performance attributor.

        Args:
            database: Database instance (creates default if None).
            risk_free_rate: Risk-free rate for Sharpe ratio calculation.
        """
        self.database = database or get_database()
        self.risk_free_rate = risk_free_rate

    def calculate_strategy_performance(
        self,
        strategy_id: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> StrategyAttribution:
        """Calculate performance attribution for a strategy.

        Args:
            strategy_id: Strategy identifier.
            start_date: Start date for analysis (defaults to 30 days ago).
            end_date: End date for analysis (defaults to now).

        Returns:
            StrategyAttribution with metrics and contributions.
        """
        if start_date is None:
            start_date = datetime.now(timezone.utc) - timedelta(days=30)
        if end_date is None:
            end_date = datetime.now(timezone.utc)

        with self.database.session() as session:
            # Get all trades for strategy in date range
            stmt = select(TradeModel).where(
                and_(
                    TradeModel.strategy_id == strategy_id,
                    TradeModel.timestamp >= start_date,
                    TradeModel.timestamp <= end_date,
                )
            )
            trades = list(session.execute(stmt).scalars())

            # Get all positions for strategy
            position_stmt = select(PositionModel).where(PositionModel.strategy_id == strategy_id)
            positions = list(session.execute(position_stmt).scalars())

            # Calculate P&L
            # Calculate P&L
            # Realized P&L: Sum fees paid (negative impact)
            realized_pnl = -sum((t.fee for t in trades), Decimal("0"))
            
            # Unrealized P&L from positions
            unrealized_pnl = Decimal("0")
            for position in positions:
                if position.current_price and position.entry_price and position.quantity:
                    pnl = (position.current_price - position.entry_price) * position.quantity
                    unrealized_pnl += pnl
            
            total_pnl = realized_pnl + unrealized_pnl

            # Calculate returns (simplified - assumes starting capital)
            starting_capital = Decimal("10000")  # Default starting capital
            total_return = float(total_pnl / starting_capital) if starting_capital > 0 else 0.0

            # Calculate win rate (simplified - would need proper tracking)
            winning_trades = len([p for p in positions if position.current_price and position.entry_price and position.current_price > position.entry_price])
            win_rate = winning_trades / len(positions) if positions else 0.0

            # Calculate profit factor (simplified)
            gross_profit = sum((pnl for p in positions if (pnl := (p.current_price - p.entry_price) * p.quantity if p.current_price and p.entry_price else Decimal("0")) > 0), Decimal("0"))
            gross_loss = abs(sum((pnl for p in positions if (pnl := (p.current_price - p.entry_price) * p.quantity if p.current_price and p.entry_price else Decimal("0")) < 0), Decimal("0")))
            profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else float("inf")

            # Calculate average trade P&L
            avg_trade_pnl = realized_pnl / len(trades) if trades else Decimal("0")

            # Calculate volatility (simplified - using daily returns)
            daily_returns = [float(-t.fee / starting_capital) for t in trades if t.fee]
            if len(daily_returns) > 1:
                mean_return = sum(daily_returns) / len(daily_returns)
                variance = sum((r - mean_return) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
                daily_volatility = variance**0.5
                volatility = daily_volatility * (252**0.5)  # Annualize
            else:
                volatility = 0.0

            # Calculate Sharpe ratio
            if volatility > 0:
                sharpe_ratio = (total_return - self.risk_free_rate) / volatility
            else:
                sharpe_ratio = 0.0

            # Calculate Sortino ratio (downside deviation)
            downside_returns = [r for r in daily_returns if r < 0]
            if len(downside_returns) > 1:
                downside_variance = sum(r**2 for r in downside_returns) / len(downside_returns)
                downside_deviation = (downside_variance**0.5) * (252**0.5)
                sortino_ratio = (total_return - self.risk_free_rate) / downside_deviation if downside_deviation > 0 else 0.0
            else:
                sortino_ratio = 0.0

            # Calculate max drawdown
            cumulative_returns = [0.0]
            for r in daily_returns:
                cumulative_returns.append(cumulative_returns[-1] + r)

            running_max = cumulative_returns[0]
            max_drawdown = 0.0
            for ret in cumulative_returns:
                if ret > running_max:
                    running_max = ret
                drawdown = (running_max - ret) / max(running_max, 0.01)
                if drawdown > max_drawdown:
                    max_drawdown = drawdown

            # Calculate Calmar ratio
            calmar_ratio = total_return / max_drawdown if max_drawdown > 0 else 0.0

            # Calculate market contributions
            market_contributions: dict[str, Decimal] = {}
            for trade in trades:
                if trade.market_id and trade.market_id not in market_contributions:
                    market_contributions[trade.market_id] = Decimal("0")
                if trade.market_id:
                    market_contributions[trade.market_id] -= trade.fee  # Fees as cost

            for position in positions:
                if position.market_id and position.market_id not in market_contributions:
                    market_contributions[position.market_id] = Decimal("0")
                if position.market_id and position.current_price and position.entry_price:
                    pnl = (position.current_price - position.entry_price) * position.quantity
                    market_contributions[position.market_id] += pnl

            # Calculate category contributions (simplified - would need market metadata)
            category_contributions: dict[str, Decimal] = {}

            metrics = PerformanceMetrics(
                total_pnl=total_pnl,
                realized_pnl=realized_pnl,
                unrealized_pnl=unrealized_pnl,
                total_return=total_return,
                sharpe_ratio=sharpe_ratio,
                sortino_ratio=sortino_ratio,
                calmar_ratio=calmar_ratio,
                max_drawdown=max_drawdown,
                win_rate=win_rate,
                profit_factor=profit_factor,
                num_trades=len(trades),
                avg_trade_pnl=avg_trade_pnl,
                volatility=volatility,
            )

            logger.debug(
                "strategy_performance_calculated",
                strategy_id=strategy_id,
                total_pnl=str(total_pnl),
                sharpe_ratio=sharpe_ratio,
                num_trades=len(trades),
            )

            return StrategyAttribution(
                strategy_id=strategy_id,
                metrics=metrics,
                market_contributions=market_contributions,
                category_contributions=category_contributions,
            )

    def calculate_portfolio_performance(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> PerformanceMetrics:
        """Calculate overall portfolio performance.

        Args:
            start_date: Start date for analysis.
            end_date: End date for analysis.

        Returns:
            PerformanceMetrics for entire portfolio.
        """
        if start_date is None:
            start_date = datetime.now(timezone.utc) - timedelta(days=30)
        if end_date is None:
            end_date = datetime.now(timezone.utc)

        with self.database.session() as session:
            # Get all trades in date range
            stmt = select(TradeModel).where(
                and_(
                    TradeModel.timestamp >= start_date,
                    TradeModel.timestamp <= end_date,
                )
            )
            trades = list(session.execute(stmt).scalars())

            # Get all positions
            position_stmt = select(PositionModel)
            positions = list(session.execute(position_stmt).scalars())

            # Compute per-position PnL (positions track entry vs current price)
            total_fees = sum((t.fee for t in trades), Decimal("0"))
            position_pnls: list[Decimal] = []
            unrealized_pnl = Decimal("0")
            for position in positions:
                if position.current_price and position.entry_price and position.quantity:
                    pnl = (position.current_price - position.entry_price) * position.quantity
                    position_pnls.append(pnl)
                    unrealized_pnl += pnl

            realized_pnl = -total_fees
            total_pnl = realized_pnl + unrealized_pnl

            starting_capital = Decimal("10000")
            total_return = float(total_pnl / starting_capital) if starting_capital > 0 else 0.0

            # Win/loss from positions (trades are fills, not round-trips)
            winning_positions = sum(1 for pnl in position_pnls if pnl > 0)
            win_rate = winning_positions / len(position_pnls) if position_pnls else 0.0

            gross_profit = sum((pnl for pnl in position_pnls if pnl > 0), Decimal("0"))
            gross_loss = abs(sum((pnl for pnl in position_pnls if pnl < 0), Decimal("0")))
            profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else float("inf")

            avg_trade_pnl = total_pnl / len(trades) if trades else Decimal("0")

            # Calculate volatility and risk-adjusted metrics
            daily_returns = [float(pnl / starting_capital) for pnl in position_pnls] if position_pnls else []
            if len(daily_returns) > 1:
                mean_return = sum(daily_returns) / len(daily_returns)
                variance = sum((r - mean_return) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
                daily_volatility = variance**0.5
                volatility = daily_volatility * (252**0.5)
            else:
                volatility = 0.0

            sharpe_ratio = (total_return - self.risk_free_rate) / volatility if volatility > 0 else 0.0

            downside_returns = [r for r in daily_returns if r < 0]
            if len(downside_returns) > 1:
                downside_variance = sum(r**2 for r in downside_returns) / len(downside_returns)
                downside_deviation = (downside_variance**0.5) * (252**0.5)
                sortino_ratio = (total_return - self.risk_free_rate) / downside_deviation if downside_deviation > 0 else 0.0
            else:
                sortino_ratio = 0.0

            cumulative_returns = [0.0]
            for r in daily_returns:
                cumulative_returns.append(cumulative_returns[-1] + r)

            running_max = cumulative_returns[0]
            max_drawdown = 0.0
            for ret in cumulative_returns:
                if ret > running_max:
                    running_max = ret
                drawdown = (running_max - ret) / max(running_max, 0.01)
                if drawdown > max_drawdown:
                    max_drawdown = drawdown

            calmar_ratio = total_return / max_drawdown if max_drawdown > 0 else 0.0

            return PerformanceMetrics(
                total_pnl=total_pnl,
                realized_pnl=realized_pnl,
                unrealized_pnl=unrealized_pnl,
                total_return=total_return,
                sharpe_ratio=sharpe_ratio,
                sortino_ratio=sortino_ratio,
                calmar_ratio=calmar_ratio,
                max_drawdown=max_drawdown,
                win_rate=win_rate,
                profit_factor=profit_factor,
                num_trades=len(trades),
                avg_trade_pnl=avg_trade_pnl,
                volatility=volatility,
            )
