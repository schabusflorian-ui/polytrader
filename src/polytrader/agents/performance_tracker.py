"""
Agent performance tracking for autonomous agents.

Queries orders and positions by agent_name to calculate performance metrics.
Enables agent-level governance and capital allocation decisions.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class AgentPerformanceMetrics:
    """Performance metrics for an agent bundle."""

    def __init__(
        self,
        agent_name: str,
        total_trades: int = 0,
        winning_trades: int = 0,
        losing_trades: int = 0,
        consecutive_wins: int = 0,
        consecutive_losses: int = 0,
        total_pnl: Decimal = Decimal("0"),
        sharpe_ratio: Optional[float] = None,
        win_rate: float = 0.0,
        avg_win: Decimal = Decimal("0"),
        avg_loss: Decimal = Decimal("0"),
        max_drawdown: Decimal = Decimal("0"),
        current_drawdown: Decimal = Decimal("0"),
    ):
        """Initialize agent performance metrics.

        Args:
            agent_name: Agent bundle name (e.g., "agent_01").
            total_trades: Total number of trades executed.
            winning_trades: Number of winning trades.
            losing_trades: Number of losing trades.
            consecutive_wins: Current streak of consecutive wins.
            consecutive_losses: Current streak of consecutive losses.
            total_pnl: Total profit/loss.
            sharpe_ratio: Sharpe ratio (annualized).
            win_rate: Win rate (0-100%).
            avg_win: Average winning trade size.
            avg_loss: Average losing trade size.
            max_drawdown: Maximum drawdown experienced.
            current_drawdown: Current drawdown from peak.
        """
        self.agent_name = agent_name
        self.total_trades = total_trades
        self.winning_trades = winning_trades
        self.losing_trades = losing_trades
        self.consecutive_wins = consecutive_wins
        self.consecutive_losses = consecutive_losses
        self.total_pnl = total_pnl
        self.sharpe_ratio = sharpe_ratio
        self.win_rate = win_rate
        self.avg_win = avg_win
        self.avg_loss = avg_loss
        self.max_drawdown = max_drawdown
        self.current_drawdown = current_drawdown

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "agent_name": self.agent_name,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "consecutive_wins": self.consecutive_wins,
            "consecutive_losses": self.consecutive_losses,
            "total_pnl": float(self.total_pnl),
            "sharpe_ratio": self.sharpe_ratio,
            "win_rate": self.win_rate,
            "avg_win": float(self.avg_win),
            "avg_loss": float(self.avg_loss),
            "max_drawdown": float(self.max_drawdown),
            "current_drawdown": float(self.current_drawdown),
        }


class AgentPerformanceTracker:
    """Track performance metrics per agent bundle.

    Queries orders and positions tables filtering by agent_name
    to calculate real-time performance metrics for governance.
    """

    def __init__(self, database: Optional[Database] = None):
        """Initialize performance tracker.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def get_agent_performance(
        self, agent_name: str, days: int = 7
    ) -> AgentPerformanceMetrics:
        """Get performance metrics for an agent over a time window.

        Queries closed positions to calculate realized performance.

        Args:
            agent_name: Agent bundle name (e.g., "agent_01").
            days: Number of days to look back (default: 7).

        Returns:
            AgentPerformanceMetrics with calculated metrics.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        with self.database.session() as session:
            from sqlalchemy import func

            from polytrader.data.storage.models import OrderModel, PositionModel

            # Query closed positions for this agent
            closed_positions = (
                session.query(PositionModel)
                .filter(
                    PositionModel.agent_name == agent_name,
                    PositionModel.status == "CLOSED",
                    PositionModel.closed_at >= cutoff,
                )
                .all()
            )

            # Calculate metrics from closed positions
            total_trades = len(closed_positions)
            winning_trades = sum(1 for p in closed_positions if p.realized_pnl and p.realized_pnl > 0)
            losing_trades = sum(1 for p in closed_positions if p.realized_pnl and p.realized_pnl < 0)

            total_pnl = sum(p.realized_pnl or Decimal("0") for p in closed_positions)

            # Calculate win rate
            win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0.0

            # Calculate average win/loss
            wins = [p.realized_pnl for p in closed_positions if p.realized_pnl and p.realized_pnl > 0]
            losses = [abs(p.realized_pnl) for p in closed_positions if p.realized_pnl and p.realized_pnl < 0]

            avg_win = sum(wins) / len(wins) if wins else Decimal("0")
            avg_loss = sum(losses) / len(losses) if losses else Decimal("0")

            # Calculate Sharpe ratio (simplified: daily returns / std dev)
            sharpe_ratio = None
            if total_trades >= 10:  # Need minimum sample
                returns = [float(p.realized_pnl or 0) for p in closed_positions]
                if returns:
                    import statistics

                    mean_return = statistics.mean(returns)
                    std_return = statistics.stdev(returns) if len(returns) > 1 else 0.0

                    if std_return > 0:
                        # Annualize: sqrt(365) for daily data
                        sharpe_ratio = (mean_return / std_return) * (365 ** 0.5)

            # Calculate drawdown (simplified: from peak equity)
            pnls = [float(p.realized_pnl or 0) for p in closed_positions]
            cumulative_pnl = []
            running_sum = 0.0
            for pnl in pnls:
                running_sum += pnl
                cumulative_pnl.append(running_sum)

            max_drawdown = Decimal("0")
            current_drawdown = Decimal("0")
            if cumulative_pnl:
                peak = cumulative_pnl[0]
                for pnl in cumulative_pnl:
                    if pnl > peak:
                        peak = pnl
                    drawdown = peak - pnl
                    if drawdown > float(max_drawdown):
                        max_drawdown = Decimal(str(drawdown))

                # Current drawdown
                if cumulative_pnl:
                    peak_pnl = max(cumulative_pnl)
                    current_pnl = cumulative_pnl[-1]
                    current_drawdown = Decimal(str(max(0.0, peak_pnl - current_pnl)))

            # Calculate consecutive wins/losses
            consecutive_wins = 0
            consecutive_losses = 0

            # Sort by closed_at descending to get most recent streak
            sorted_positions = sorted(
                closed_positions, key=lambda p: p.closed_at or datetime.min, reverse=True
            )

            for pos in sorted_positions:
                if pos.realized_pnl and pos.realized_pnl > 0:
                    consecutive_wins += 1
                    if consecutive_losses > 0:  # Streak broken
                        break
                elif pos.realized_pnl and pos.realized_pnl < 0:
                    consecutive_losses += 1
                    if consecutive_wins > 0:  # Streak broken
                        break

            logger.debug(
                "agent_performance_calculated",
                agent=agent_name,
                days=days,
                total_trades=total_trades,
                win_rate=win_rate,
                sharpe=sharpe_ratio,
            )

            return AgentPerformanceMetrics(
                agent_name=agent_name,
                total_trades=total_trades,
                winning_trades=winning_trades,
                losing_trades=losing_trades,
                consecutive_wins=consecutive_wins,
                consecutive_losses=consecutive_losses,
                total_pnl=total_pnl,
                sharpe_ratio=sharpe_ratio,
                win_rate=win_rate,
                avg_win=avg_win,
                avg_loss=avg_loss,
                max_drawdown=max_drawdown,
                current_drawdown=current_drawdown,
            )

    def get_all_agent_performance(self, days: int = 7) -> dict[str, AgentPerformanceMetrics]:
        """Get performance for all agents.

        Args:
            days: Number of days to look back.

        Returns:
            Dictionary mapping agent_name -> AgentPerformanceMetrics.
        """
        from polytrader.agents.strategy_agent_map import get_all_agents

        agents = get_all_agents()

        performance = {}
        for agent_name in agents:
            performance[agent_name] = self.get_agent_performance(agent_name, days)

        logger.info("all_agent_performance_calculated", agent_count=len(performance))

        return performance
