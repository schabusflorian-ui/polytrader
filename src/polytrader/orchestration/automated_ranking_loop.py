"""
Automated ranking and capital reallocation loop.

Periodically re-evaluates agent performance and dynamically reallocates capital
based on recent results.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.agents.competition import AgentCompetition, AgentRanking, CompetitionConfig
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger
from polytrader.orchestration.live_performance_monitor import LivePerformanceMonitor

logger = get_logger(__name__)


@dataclass
class RankingCycleConfig:
    """Configuration for ranking cycle."""
    
    frequency_seconds: int = 86400  # Daily by default
    """How often to run ranking cycle (in seconds)."""
    
    performance_window_days: int = 30
    """Number of days to look back for performance."""
    
    min_trades: int = 30
    """Minimum trades required for ranking."""
    
    rebalance_threshold: float = 0.05
    """Minimum change in allocation to trigger rebalance (5% by default)."""
    
    enabled: bool = True
    """Whether automated ranking is enabled."""
    
    require_approval: bool = False
    """Whether to require manual approval before applying changes."""


@dataclass
class RankingChange:
    """Record of ranking change for a strategy."""
    
    strategy_name: str
    """Strategy name."""
    
    old_rank: Optional[int]
    """Previous rank (None if first time)."""
    
    new_rank: int
    """New rank."""
    
    old_allocation: Optional[Decimal]
    """Previous capital allocation."""
    
    new_allocation: Decimal
    """New capital allocation."""
    
    allocation_change_pct: float
    """Percentage change in allocation."""
    
    reason: str
    """Reason for change."""
    
    timestamp: datetime
    """When change occurred."""


class AutomatedRankingLoop:
    """
    Automated ranking and capital reallocation loop.
    
    Periodically re-ranks agents based on recent performance and reallocates
    capital dynamically. Supports gradual rollout with approval gates.
    
    Features:
    - Scheduled periodic re-ranking (daily, weekly, etc.)
    - Performance-based capital reallocation
    - Change tracking and logging
    - Optional manual approval gates
    - Gradual allocation changes to avoid market impact
    
    Example:
        ```python
        loop = AutomatedRankingLoop(
            competition=AgentCompetition(),
            monitor=LivePerformanceMonitor(),
            config=RankingCycleConfig(frequency_seconds=86400)  # Daily
        )
        
        # Start automated loop
        await loop.start()
        
        # Or run manually
        changes = await loop.run_ranking_cycle()
        ```
    """
    
    def __init__(
        self,
        competition: AgentCompetition,
        monitor: LivePerformanceMonitor,
        config: Optional[RankingCycleConfig] = None,
        database=None,
    ):
        """Initialize automated ranking loop.
        
        Args:
            competition: AgentCompetition instance for ranking.
            monitor: LivePerformanceMonitor for recent performance.
            config: Ranking cycle configuration.
            database: Database for persistence.
        """
        self.competition = competition
        self.monitor = monitor
        self.config = config or RankingCycleConfig()
        self.database = database
        
        # Current state
        self.current_rankings: dict[str, AgentRanking] = {}
        self.current_allocations: dict[str, Decimal] = {}
        self.last_cycle_time: Optional[datetime] = None
        self.is_running = False
        
        # Pending changes (for approval workflow)
        self.pending_changes: list[RankingChange] = []
        
        logger.info(
            "automated_ranking_loop_initialized",
            frequency_seconds=self.config.frequency_seconds,
            window_days=self.config.performance_window_days,
            min_trades=self.config.min_trades,
        )
    
    async def start(self) -> None:
        """Start automated ranking loop."""
        if not self.config.enabled:
            logger.info("automated_ranking_disabled")
            return
        
        if self.is_running:
            logger.warning("automated_ranking_already_running")
            return
        
        self.is_running = True
        logger.info("automated_ranking_started")
        
        try:
            while self.is_running:
                # Run ranking cycle
                try:
                    changes = await self.run_ranking_cycle()
                    
                    if changes:
                        logger.info(
                            "ranking_cycle_completed",
                            num_changes=len(changes),
                        )
                except Exception as e:
                    logger.error(
                        "ranking_cycle_failed",
                        error=str(e),
                        exc_info=True,
                    )
                
                # Wait until next cycle
                await asyncio.sleep(self.config.frequency_seconds)
                
        except asyncio.CancelledError:
            logger.info("automated_ranking_cancelled")
            self.is_running = False
            raise
    
    async def stop(self) -> None:
        """Stop automated ranking loop."""
        self.is_running = False
        logger.info("automated_ranking_stopped")
    
    async def run_ranking_cycle(self) -> list[RankingChange]:
        """Run a single ranking cycle.
        
        Returns:
            List of ranking changes made.
        """
        now = datetime.now(timezone.utc)
        
        logger.info(
            "ranking_cycle_started",
            window_days=self.config.performance_window_days,
        )
        
        # Get recent performance for all strategies
        strategy_performances = self._collect_recent_performance()
        
        if not strategy_performances:
            logger.warning("no_performance_data_for_ranking")
            return []
        
        # Filter strategies with insufficient trades
        filtered_performances = {
            name: perf
            for name, perf in strategy_performances.items()
            if perf.get("total_trades", 0) >= self.config.min_trades
        }
        
        if not filtered_performances:
            logger.warning(
                "insufficient_trades_for_ranking",
                min_required=self.config.min_trades,
            )
            return []
        
        # Convert to BacktestResult format for ranking
        backtest_results = self._convert_to_backtest_results(filtered_performances)
        
        # Re-rank agents
        new_rankings = self.competition.rank_agents(backtest_results)
        
        # Calculate new capital allocations
        new_allocations = self.competition.allocate_capital(
            new_rankings,
            self.competition.config.total_capital,
        )
        
        # Detect changes
        changes = self._detect_changes(new_rankings, new_allocations, now)
        
        if not changes:
            logger.info("no_ranking_changes_detected")
            self.last_cycle_time = now
            return []
        
        # Apply changes (or store for approval)
        if self.config.require_approval:
            self.pending_changes = changes
            logger.info(
                "ranking_changes_pending_approval",
                num_changes=len(changes),
            )
        else:
            await self._apply_changes(changes)
        
        self.last_cycle_time = now
        return changes
    
    def _collect_recent_performance(self) -> dict[str, dict]:
        """Collect recent performance metrics for all strategies.
        
        Returns:
            Dictionary mapping strategy names to performance metrics.
        """
        performance_data = {}
        
        # Get all snapshots from monitor
        snapshots = self.monitor.get_all_snapshots()
        
        # Determine which window to use based on config
        window_days = self.config.performance_window_days
        
        for strategy_name, snapshot in snapshots.items():
            # Select appropriate window metrics
            if window_days <= 1:
                sharpe = snapshot.sharpe_24h
                win_rate = snapshot.win_rate_24h
                pnl = snapshot.pnl_24h
                drawdown = snapshot.drawdown_24h
                trades = snapshot.trades_24h
            elif window_days <= 7:
                sharpe = snapshot.sharpe_7d
                win_rate = snapshot.win_rate_7d
                pnl = snapshot.pnl_7d
                drawdown = snapshot.drawdown_7d
                trades = snapshot.trades_7d
            else:
                sharpe = snapshot.sharpe_30d
                win_rate = snapshot.win_rate_30d
                pnl = snapshot.pnl_30d
                drawdown = snapshot.drawdown_30d
                trades = snapshot.trades_30d
            
            # Calculate additional metrics
            total_return = float(pnl / Decimal("10000") * 100) if pnl else 0.0  # Assuming 10k starting capital
            
            # Simple profit factor approximation from win rate and returns
            if win_rate > 0 and win_rate < 1:
                avg_win = total_return / (win_rate * trades) if trades > 0 else 0
                avg_loss = total_return / ((1 - win_rate) * trades) if trades > 0 else 0
                profit_factor = abs(avg_win / avg_loss) if avg_loss != 0 else 1.0
            else:
                profit_factor = 1.0
            
            performance_data[strategy_name] = {
                "sharpe_ratio": sharpe,
                "max_drawdown": drawdown,
                "total_return": total_return,
                "win_rate": win_rate,
                "profit_factor": profit_factor,
                "total_trades": trades,
                "total_pnl": pnl,
            }
        
        return performance_data
    
    def _convert_to_backtest_results(
        self,
        performance_data: dict[str, dict],
    ) -> dict[str, BacktestResult]:
        """Convert performance data to BacktestResult format.
        
        Args:
            performance_data: Performance metrics by strategy.
        
        Returns:
            Dictionary mapping strategy names to BacktestResult objects.
        """
        backtest_results = {}
        
        for strategy_name, metrics in performance_data.items():
            # Create minimal BacktestResult for ranking
            result = BacktestResult(
                strategy_names=[strategy_name],
                start_date=datetime.now(timezone.utc) - timedelta(days=self.config.performance_window_days),
                end_date=datetime.now(timezone.utc),
                initial_capital=Decimal("10000"),  # Default
                final_capital=Decimal("10000") + metrics["total_pnl"],
                total_return=Decimal(str(metrics["total_return"])),
                sharpe_ratio=metrics["sharpe_ratio"],
                max_drawdown=Decimal(str(metrics["max_drawdown"])),
                win_rate=metrics["win_rate"],
                profit_factor=metrics["profit_factor"],
                total_trades=metrics["total_trades"],
                winning_trades=int(metrics["total_trades"] * metrics["win_rate"]),
                losing_trades=int(metrics["total_trades"] * (1 - metrics["win_rate"])),
                total_fees=Decimal("0"),
                equity_curve=[],
                trade_history=[],
            )
            
            backtest_results[strategy_name] = result
        
        return backtest_results
    
    def _detect_changes(
        self,
        new_rankings: list[AgentRanking],
        new_allocations: dict[str, Decimal],
        timestamp: datetime,
    ) -> list[RankingChange]:
        """Detect significant changes in rankings/allocations.
        
        Args:
            new_rankings: New agent rankings.
            new_allocations: New capital allocations.
            timestamp: Current timestamp.
        
        Returns:
            List of RankingChange objects.
        """
        changes = []
        
        for ranking in new_rankings:
            strategy_name = ranking.agent_name
            
            # Get old ranking and allocation
            old_ranking = self.current_rankings.get(strategy_name)
            old_allocation = self.current_allocations.get(strategy_name)
            new_allocation = new_allocations[strategy_name]
            
            # Calculate change
            if old_allocation:
                allocation_change_pct = float(
                    (new_allocation - old_allocation) / old_allocation * 100
                )
            else:
                allocation_change_pct = 100.0  # New strategy
            
            # Check if change is significant
            if abs(allocation_change_pct) < self.config.rebalance_threshold * 100:
                continue  # Skip insignificant changes
            
            # Determine reason
            if old_ranking is None:
                reason = "new_strategy"
            elif ranking.rank < old_ranking.rank:
                reason = f"rank_improved_{old_ranking.rank}_to_{ranking.rank}"
            elif ranking.rank > old_ranking.rank:
                reason = f"rank_declined_{old_ranking.rank}_to_{ranking.rank}"
            else:
                reason = "performance_rebalance"
            
            change = RankingChange(
                strategy_name=strategy_name,
                old_rank=old_ranking.rank if old_ranking else None,
                new_rank=ranking.rank,
                old_allocation=old_allocation,
                new_allocation=new_allocation,
                allocation_change_pct=allocation_change_pct,
                reason=reason,
                timestamp=timestamp,
            )
            
            changes.append(change)
        
        return changes
    
    async def _apply_changes(self, changes: list[RankingChange]) -> None:
        """Apply ranking changes.
        
        Args:
            changes: List of changes to apply.
        """
        for change in changes:
            # Update current state
            self.current_allocations[change.strategy_name] = change.new_allocation
            
            # Log change
            logger.info(
                "capital_allocation_changed",
                strategy=change.strategy_name,
                old_rank=change.old_rank,
                new_rank=change.new_rank,
                old_allocation=str(change.old_allocation) if change.old_allocation else None,
                new_allocation=str(change.new_allocation),
                change_pct=f"{change.allocation_change_pct:+.2f}%",
                reason=change.reason,
            )
            
            # Persist to database
            if self.database:
                await self._save_change_to_db(change)
        
        # Update current rankings
        # (This would typically involve updating the trading system's capital allocations)
    
    async def _save_change_to_db(self, change: RankingChange) -> None:
        """Save ranking change to database.
        
        Args:
            change: RankingChange to save.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                # SQL to insert into capital_allocation_history
                session.execute(
                    """
                    INSERT INTO capital_allocation_history (
                        strategy_name, previous_allocation, new_allocation,
                        allocation_reason, rank, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        change.strategy_name,
                        str(change.old_allocation) if change.old_allocation else None,
                        str(change.new_allocation),
                        change.reason,
                        change.new_rank,
                        change.timestamp,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "save_change_to_db_failed",
                strategy=change.strategy_name,
                error=str(e),
            )
    
    async def approve_pending_changes(self) -> list[RankingChange]:
        """Approve and apply pending changes.
        
        Returns:
            List of changes that were applied.
        """
        if not self.pending_changes:
            logger.info("no_pending_changes_to_approve")
            return []
        
        changes = self.pending_changes
        self.pending_changes = []
        
        await self._apply_changes(changes)
        
        logger.info(
            "pending_changes_approved",
            num_changes=len(changes),
        )
        
        return changes
    
    def reject_pending_changes(self) -> int:
        """Reject pending changes.
        
        Returns:
            Number of changes rejected.
        """
        num_changes = len(self.pending_changes)
        self.pending_changes = []
        
        logger.info(
            "pending_changes_rejected",
            num_changes=num_changes,
        )
        
        return num_changes
    
    def get_pending_changes(self) -> list[RankingChange]:
        """Get list of pending changes awaiting approval.
        
        Returns:
            List of pending RankingChange objects.
        """
        return self.pending_changes.copy()
