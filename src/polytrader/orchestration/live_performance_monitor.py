"""
Live performance monitoring for real-time strategy tracking.

Monitors strategy performance during production trading, tracks rolling metrics,
and triggers alerts when performance degrades.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Optional, TYPE_CHECKING

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import TradeOutcome

if TYPE_CHECKING:
    from polytrader.analytics.ic_calculator import ICCalculator, ICAnalysis
    from polytrader.core.models import Signal

logger = get_logger(__name__)


@dataclass
class RollingMetrics:
    """Rolling performance metrics for a strategy."""
    
    window_seconds: int
    """Time window in seconds."""
    
    trades: deque = field(default_factory=deque)
    """Recent trades in this window."""
    
    total_pnl: Decimal = Decimal("0")
    """Total PnL in window."""
    
    win_count: int = 0
    """Number of winning trades."""
    
    loss_count: int = 0
    """Number of losing trades."""
    
    returns: list[float] = field(default_factory=list)
    """List of returns for Sharpe calculation."""
    
    equity_curve: list[Decimal] = field(default_factory=list)
    """Equity curve for drawdown calculation."""
    
    last_updated: Optional[datetime] = None
    """Last update timestamp."""
    
    @property
    def total_trades(self) -> int:
        """Total number of trades."""
        return self.win_count + self.loss_count
    
    @property
    def win_rate(self) -> float:
        """Win rate (0.0 to 1.0)."""
        if self.total_trades == 0:
            return 0.0
        return self.win_count / self.total_trades
    
    @property
    def sharpe_ratio(self) -> float:
        """Sharpe ratio."""
        if len(self.returns) < 2:
            return 0.0
        
        mean_return = np.mean(self.returns)
        std_return = np.std(self.returns, ddof=1)
        
        if std_return == 0:
            return 0.0
        
        # Annualize (assuming daily returns)
        return float(mean_return / std_return * np.sqrt(252))
    
    @property
    def max_drawdown(self) -> float:
        """Maximum drawdown as positive percentage."""
        if len(self.equity_curve) < 2:
            return 0.0
        
        peak = self.equity_curve[0]
        max_dd = Decimal("0")
        
        for equity in self.equity_curve:
            if equity > peak:
                peak = equity
            
            drawdown = (peak - equity) / peak if peak > 0 else Decimal("0")
            if drawdown > max_dd:
                max_dd = drawdown
        
        return float(max_dd)
    
    @property
    def profit_factor(self) -> float:
        """Profit factor (gross profit / gross loss)."""
        gross_profit = Decimal("0")
        gross_loss = Decimal("0")
        
        for trade in self.trades:
            if trade["pnl"] > 0:
                gross_profit += trade["pnl"]
            else:
                gross_loss += abs(trade["pnl"])
        
        if gross_loss == 0:
            return float("inf") if gross_profit > 0 else 1.0
        
        return float(gross_profit / gross_loss)


@dataclass
class PerformanceSnapshot:
    """Performance snapshot at a point in time."""
    
    strategy_name: str
    """Strategy name."""
    
    timestamp: datetime
    """Snapshot timestamp."""
    
    # 1-hour metrics
    sharpe_1h: float = 0.0
    win_rate_1h: float = 0.0
    pnl_1h: Decimal = Decimal("0")
    drawdown_1h: float = 0.0
    trades_1h: int = 0
    
    # 24-hour metrics
    sharpe_24h: float = 0.0
    win_rate_24h: float = 0.0
    pnl_24h: Decimal = Decimal("0")
    drawdown_24h: float = 0.0
    trades_24h: int = 0
    
    # 7-day metrics
    sharpe_7d: float = 0.0
    win_rate_7d: float = 0.0
    pnl_7d: Decimal = Decimal("0")
    drawdown_7d: float = 0.0
    trades_7d: int = 0
    
    # 30-day metrics
    sharpe_30d: float = 0.0
    win_rate_30d: float = 0.0
    pnl_30d: Decimal = Decimal("0")
    drawdown_30d: float = 0.0
    trades_30d: int = 0


@dataclass
class AlertThresholds:
    """Thresholds for performance alerts."""
    
    min_sharpe: float = 0.5
    """Minimum acceptable Sharpe ratio."""
    
    max_drawdown: float = 0.25
    """Maximum acceptable drawdown (as fraction)."""
    
    min_win_rate: float = 0.40
    """Minimum acceptable win rate."""
    
    max_loss_streak: int = 5
    """Maximum consecutive losses before alert."""
    
    min_trades_for_alert: int = 10
    """Minimum trades before triggering alerts."""


class LivePerformanceMonitor:
    """
    Monitors strategy performance in real-time during production trading.
    
    Features:
    - Tracks rolling metrics across multiple time windows
    - Calculates Sharpe ratio, win rate, PnL, drawdown
    - Triggers alerts on performance degradation
    - Persists metrics to database
    - Supports callback hooks for custom actions
    
    Example:
        ```python
        monitor = LivePerformanceMonitor(
            database=database,
            rolling_windows=[3600, 86400, 604800],  # 1h, 1d, 7d
            alert_thresholds=AlertThresholds(min_sharpe=0.5)
        )
        
        # Hook into trade completion
        def on_trade_completed(outcome):
            monitor.on_trade_completed("my_strategy", outcome)
        
        # Get current metrics
        snapshot = monitor.get_snapshot("my_strategy")
        print(f"24h Sharpe: {snapshot.sharpe_24h}")
        ```
    """
    
    def __init__(
        self,
        database=None,
        rolling_windows: Optional[list[int]] = None,
        alert_thresholds: Optional[AlertThresholds] = None,
        alert_callback: Optional[Callable] = None,
        enable_ic_tracking: bool = True,
        ic_lookback_days: int = 90,
        ic_min_samples: int = 50,
    ):
        """Initialize live performance monitor.
        
        Args:
            database: Database instance for persistence.
            rolling_windows: List of window sizes in seconds (default: [3600, 86400, 604800, 2592000]).
            alert_thresholds: Alert thresholds (uses defaults if None).
            alert_callback: Optional callback function(strategy_name, alert_type, details).
            enable_ic_tracking: Enable IC (Information Coefficient) tracking (default: True).
            ic_lookback_days: IC calculation lookback period in days (default: 90).
            ic_min_samples: Minimum trades for IC calculation (default: 50).
        """
        self.database = database
        self.rolling_windows = rolling_windows or [
            3600,      # 1 hour
            86400,     # 24 hours
            604800,    # 7 days
            2592000,   # 30 days
        ]
        self.alert_thresholds = alert_thresholds or AlertThresholds()
        self.alert_callback = alert_callback
        self.enable_ic_tracking = enable_ic_tracking
        self.ic_lookback_days = ic_lookback_days
        self.ic_min_samples = ic_min_samples
        
        # Strategy metrics: strategy_name -> {window_seconds -> RollingMetrics}
        self.metrics: dict[str, dict[int, RollingMetrics]] = defaultdict(
            lambda: {
                window: RollingMetrics(window_seconds=window)
                for window in self.rolling_windows
            }
        )
        
        # Loss streaks: strategy_name -> count
        self.loss_streaks: dict[str, int] = defaultdict(int)
        
        # Starting equity per strategy
        self.starting_equity: dict[str, Decimal] = {}
        
        # IC tracking: strategy_name -> {signals: [], outcomes: []}
        self.ic_data: dict[str, dict[str, list]] = defaultdict(
            lambda: {"signals": [], "outcomes": []}
        )
        
        # IC calculator
        self.ic_calculator = None
        if enable_ic_tracking:
            try:
                from polytrader.analytics.ic_calculator import ICCalculator
                self.ic_calculator = ICCalculator(
                    min_samples=ic_min_samples,
                    strong_ic_threshold=0.10,
                    weak_ic_threshold=0.05,
                )
                logger.info("ic_tracking_enabled", lookback_days=ic_lookback_days, min_samples=ic_min_samples)
            except Exception as e:
                logger.warning("ic_calculator_init_failed", error=str(e), continuing_without_ic=True)
        
        logger.info(
            "live_monitor_initialized",
            windows=self.rolling_windows,
            alert_thresholds=alert_thresholds,
            ic_tracking=enable_ic_tracking,
        )
    
    def on_trade_completed(
        self,
        strategy_name: str,
        trade_outcome: TradeOutcome,
    ) -> None:
        """Handle trade completion event.
        
        Args:
            strategy_name: Name of strategy.
            trade_outcome: Trade outcome with PnL and details.
        """
        now = datetime.utcnow()
        
        # Update all rolling windows for this strategy
        for window_seconds, rolling_metrics in self.metrics[strategy_name].items():
            self._update_rolling_metrics(
                rolling_metrics,
                trade_outcome,
                now,
                window_seconds,
            )
        
        # Update loss streak
        if trade_outcome.was_profitable:
            self.loss_streaks[strategy_name] = 0
        else:
            self.loss_streaks[strategy_name] += 1
        
        # Check for degradation
        if self._detect_degradation(strategy_name):
            self._trigger_alert(
                strategy_name,
                "performance_degradation",
                self.get_snapshot(strategy_name),
            )
        
        # Check loss streak
        if self.loss_streaks[strategy_name] >= self.alert_thresholds.max_loss_streak:
            self._trigger_alert(
                strategy_name,
                "loss_streak",
                {"consecutive_losses": self.loss_streaks[strategy_name]},
            )
        
        # Persist to database
        if self.database:
            self._save_metrics(strategy_name, now)
        
        logger.debug(
            "trade_processed",
            strategy=strategy_name,
            pnl=str(trade_outcome.pnl),
            was_profitable=trade_outcome.was_profitable,
        )
    
    def _update_rolling_metrics(
        self,
        metrics: RollingMetrics,
        trade_outcome: TradeOutcome,
        now: datetime,
        window_seconds: int,
    ) -> None:
        """Update rolling metrics with new trade.
        
        Args:
            metrics: Rolling metrics to update.
            trade_outcome: Trade outcome.
            now: Current timestamp.
            window_seconds: Window size in seconds.
        """
        # Remove old trades outside window
        cutoff_time = now - timedelta(seconds=window_seconds)
        while metrics.trades and metrics.trades[0]["timestamp"] < cutoff_time:
            old_trade = metrics.trades.popleft()
            metrics.total_pnl -= old_trade["pnl"]
            if old_trade["was_profitable"]:
                metrics.win_count -= 1
            else:
                metrics.loss_count -= 1
        
        # Add new trade
        trade_data = {
            "timestamp": now,
            "pnl": trade_outcome.pnl,
            "was_profitable": trade_outcome.was_profitable,
            "market_id": trade_outcome.market_id,
        }
        metrics.trades.append(trade_data)
        metrics.total_pnl += Decimal(str(trade_outcome.pnl))
        
        if trade_outcome.was_profitable:
            metrics.win_count += 1
        else:
            metrics.loss_count += 1
        
        # Update returns for Sharpe
        if len(metrics.equity_curve) > 0:
            prev_equity = metrics.equity_curve[-1]
            if prev_equity > 0:
                ret = float((prev_equity + Decimal(str(trade_outcome.pnl)) - prev_equity) / prev_equity)
                metrics.returns.append(ret)
                
                # Keep only recent returns (max 1000)
                if len(metrics.returns) > 1000:
                    metrics.returns.pop(0)
        
        # Update equity curve
        if len(metrics.equity_curve) == 0:
            # Initialize with total PnL
            metrics.equity_curve.append(metrics.total_pnl)
        else:
            metrics.equity_curve.append(metrics.equity_curve[-1] + Decimal(str(trade_outcome.pnl)))
        
        # Keep reasonable equity curve size
        if len(metrics.equity_curve) > 10000:
            metrics.equity_curve.pop(0)
        
        metrics.last_updated = now
    
    def _detect_degradation(self, strategy_name: str) -> bool:
        """Detect if strategy performance has degraded.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            True if degradation detected.
        """
        # Use 24h window for degradation detection
        metrics_24h = self.metrics[strategy_name].get(86400)
        if not metrics_24h or metrics_24h.total_trades < self.alert_thresholds.min_trades_for_alert:
            return False
        
        # Check Sharpe ratio
        if metrics_24h.sharpe_ratio < self.alert_thresholds.min_sharpe:
            return True
        
        # Check drawdown
        if metrics_24h.max_drawdown > self.alert_thresholds.max_drawdown:
            return True
        
        # Check win rate
        if metrics_24h.win_rate < self.alert_thresholds.min_win_rate:
            return True
        
        return False
    
    def _trigger_alert(
        self,
        strategy_name: str,
        alert_type: str,
        details: any,
    ) -> None:
        """Trigger performance alert.
        
        Args:
            strategy_name: Strategy name.
            alert_type: Type of alert.
            details: Alert details.
        """
        logger.warning(
            "performance_alert",
            strategy=strategy_name,
            alert_type=alert_type,
            details=details,
        )
        
        # Call custom callback if provided
        if self.alert_callback:
            try:
                self.alert_callback(strategy_name, alert_type, details)
            except Exception as e:
                logger.error(
                    "alert_callback_failed",
                    strategy=strategy_name,
                    error=str(e),
                )
    
    def get_snapshot(self, strategy_name: str) -> PerformanceSnapshot:
        """Get current performance snapshot for strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            PerformanceSnapshot with current metrics.
        """
        snapshot = PerformanceSnapshot(
            strategy_name=strategy_name,
            timestamp=datetime.utcnow(),
        )
        
        # Get metrics for each window
        metrics = self.metrics[strategy_name]
        
        # 1-hour
        if 3600 in metrics:
            m = metrics[3600]
            snapshot.sharpe_1h = m.sharpe_ratio
            snapshot.win_rate_1h = m.win_rate
            snapshot.pnl_1h = m.total_pnl
            snapshot.drawdown_1h = m.max_drawdown
            snapshot.trades_1h = m.total_trades
        
        # 24-hour
        if 86400 in metrics:
            m = metrics[86400]
            snapshot.sharpe_24h = m.sharpe_ratio
            snapshot.win_rate_24h = m.win_rate
            snapshot.pnl_24h = m.total_pnl
            snapshot.drawdown_24h = m.max_drawdown
            snapshot.trades_24h = m.total_trades
        
        # 7-day
        if 604800 in metrics:
            m = metrics[604800]
            snapshot.sharpe_7d = m.sharpe_ratio
            snapshot.win_rate_7d = m.win_rate
            snapshot.pnl_7d = m.total_pnl
            snapshot.drawdown_7d = m.max_drawdown
            snapshot.trades_7d = m.total_trades
        
        # 30-day
        if 2592000 in metrics:
            m = metrics[2592000]
            snapshot.sharpe_30d = m.sharpe_ratio
            snapshot.win_rate_30d = m.win_rate
            snapshot.pnl_30d = m.total_pnl
            snapshot.drawdown_30d = m.max_drawdown
            snapshot.trades_30d = m.total_trades
        
        return snapshot
    
    def get_performance_window(
        self,
        strategy_name: str,
        window_seconds: int,
    ) -> Optional[RollingMetrics]:
        """Get rolling metrics for specific window.
        
        Args:
            strategy_name: Strategy name.
            window_seconds: Window size in seconds.
        
        Returns:
            RollingMetrics for window, or None if not found.
        """
        return self.metrics[strategy_name].get(window_seconds)
    
    def get_all_snapshots(self) -> dict[str, PerformanceSnapshot]:
        """Get snapshots for all strategies.
        
        Returns:
            Dictionary mapping strategy names to snapshots.
        """
        return {
            strategy_name: self.get_snapshot(strategy_name)
            for strategy_name in self.metrics.keys()
        }
    
    def _save_metrics(self, strategy_name: str, timestamp: datetime) -> None:
        """Persist metrics to database.
        
        Args:
            strategy_name: Strategy name.
            timestamp: Current timestamp.
        """
        if not self.database:
            return
        
        try:
            # Get snapshot
            snapshot = self.get_snapshot(strategy_name)
            
            # Store in database
            with self.database.session() as session:
                from polytrader.data.storage.repositories import StrategyPerformanceRepository
                
                repo = StrategyPerformanceRepository(session)
                
                # Create performance record
                performance_data = {
                    "strategy_name": strategy_name,
                    "timestamp": timestamp,
                    "sharpe_1h": snapshot.sharpe_1h,
                    "win_rate_1h": snapshot.win_rate_1h,
                    "pnl_1h": snapshot.pnl_1h,
                    "drawdown_1h": snapshot.drawdown_1h,
                    "trades_1h": snapshot.trades_1h,
                    "sharpe_24h": snapshot.sharpe_24h,
                    "win_rate_24h": snapshot.win_rate_24h,
                    "pnl_24h": snapshot.pnl_24h,
                    "drawdown_24h": snapshot.drawdown_24h,
                    "trades_24h": snapshot.trades_24h,
                    "sharpe_7d": snapshot.sharpe_7d,
                    "win_rate_7d": snapshot.win_rate_7d,
                    "pnl_7d": snapshot.pnl_7d,
                    "drawdown_7d": snapshot.drawdown_7d,
                    "trades_7d": snapshot.trades_7d,
                    "sharpe_30d": snapshot.sharpe_30d,
                    "win_rate_30d": snapshot.win_rate_30d,
                    "pnl_30d": snapshot.pnl_30d,
                    "drawdown_30d": snapshot.drawdown_30d,
                    "trades_30d": snapshot.trades_30d,
                }
                
                # Save (implementation depends on your repository)
                # repo.save_live_metrics(performance_data)
                
        except Exception as e:
            logger.error(
                "save_metrics_failed",
                strategy=strategy_name,
                error=str(e),
            )
    
    def reset_strategy(self, strategy_name: str) -> None:
        """Reset metrics for a strategy.
        
        Args:
            strategy_name: Strategy name.
        """
        if strategy_name in self.metrics:
            del self.metrics[strategy_name]
        if strategy_name in self.loss_streaks:
            del self.loss_streaks[strategy_name]
        if strategy_name in self.starting_equity:
            del self.starting_equity[strategy_name]
        if strategy_name in self.ic_data:
            del self.ic_data[strategy_name]
        
        logger.info("strategy_metrics_reset", strategy=strategy_name)
    
    def on_signal_generated(
        self,
        strategy_name: str,
        signal: "Signal",
    ) -> None:
        """Track signal generation for IC calculation.
        
        Args:
            strategy_name: Name of strategy.
            signal: Signal generated.
        """
        if not self.enable_ic_tracking or not self.ic_calculator:
            return
        
        # Store signal for later IC calculation
        self.ic_data[strategy_name]["signals"].append(signal)
        
        logger.debug(
            "signal_tracked_for_ic",
            strategy=strategy_name,
            signal_strength=signal.strength,
            total_signals=len(self.ic_data[strategy_name]["signals"]),
        )
    
    def calculate_ic(
        self,
        strategy_name: str,
    ) -> Optional["ICAnalysis"]:
        """Calculate Information Coefficient for a strategy.
        
        Args:
            strategy_name: Name of strategy.
        
        Returns:
            ICAnalysis or None if insufficient data.
        """
        if not self.enable_ic_tracking or not self.ic_calculator:
            logger.warning("ic_calculation_skipped", reason="ic_tracking_disabled")
            return None
        
        # Get signals and outcomes
        signals = self.ic_data[strategy_name]["signals"]
        outcomes = self.ic_data[strategy_name]["outcomes"]
        
        if len(signals) < self.ic_min_samples:
            logger.debug(
                "ic_calculation_skipped",
                strategy=strategy_name,
                signals=len(signals),
                min_required=self.ic_min_samples,
            )
            return None
        
        try:
            # Calculate IC
            ic_analysis = self.ic_calculator.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=self.ic_lookback_days,
            )
            
            logger.info(
                "ic_calculated",
                strategy=strategy_name,
                ic=f"{ic_analysis.ic:.4f}",
                status=ic_analysis.status,
                pvalue=f"{ic_analysis.ic_pvalue:.4f}",
                num_signals=ic_analysis.num_signals,
            )
            
            # Persist to database if available
            if self.database:
                self._persist_ic_metrics(ic_analysis)
            
            return ic_analysis
        
        except Exception as e:
            logger.error(
                "ic_calculation_failed",
                strategy=strategy_name,
                error=str(e),
            )
            return None
    
    def _persist_ic_metrics(self, ic_analysis: "ICAnalysis") -> None:
        """Persist IC metrics to database.
        
        Args:
            ic_analysis: IC analysis results.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                from sqlalchemy import text
                
                query = text("""
                    INSERT INTO strategy_ic_metrics (
                        strategy_name, analysis_timestamp, lookback_days,
                        ic, ic_pvalue, ic_pvalue_adjusted, is_significant, is_significant_adjusted,
                        mutual_info, combined_score, ic_std, icir,
                        num_signals, mean_return, win_rate, sharpe_ratio, status
                    ) VALUES (
                        :strategy_name, :analysis_timestamp, :lookback_days,
                        :ic, :ic_pvalue, :ic_pvalue_adjusted, :is_significant, :is_significant_adjusted,
                        :mutual_info, :combined_score, :ic_std, :icir,
                        :num_signals, :mean_return, :win_rate, :sharpe_ratio, :status
                    )
                    ON CONFLICT (strategy_name, analysis_timestamp, lookback_days)
                    DO UPDATE SET
                        ic = EXCLUDED.ic,
                        ic_pvalue = EXCLUDED.ic_pvalue,
                        ic_pvalue_adjusted = EXCLUDED.ic_pvalue_adjusted,
                        is_significant = EXCLUDED.is_significant,
                        is_significant_adjusted = EXCLUDED.is_significant_adjusted,
                        mutual_info = EXCLUDED.mutual_info,
                        combined_score = EXCLUDED.combined_score,
                        ic_std = EXCLUDED.ic_std,
                        icir = EXCLUDED.icir,
                        num_signals = EXCLUDED.num_signals,
                        mean_return = EXCLUDED.mean_return,
                        win_rate = EXCLUDED.win_rate,
                        sharpe_ratio = EXCLUDED.sharpe_ratio,
                        status = EXCLUDED.status
                """)
                
                session.execute(query, {
                    "strategy_name": ic_analysis.strategy_name,
                    "analysis_timestamp": ic_analysis.timestamp,
                    "lookback_days": ic_analysis.time_period_days,
                    "ic": ic_analysis.ic,
                    "ic_pvalue": ic_analysis.ic_pvalue,
                    "ic_pvalue_adjusted": ic_analysis.ic_pvalue_adjusted,
                    "is_significant": ic_analysis.is_significant(),
                    "is_significant_adjusted": ic_analysis.is_significant_adjusted,
                    "mutual_info": ic_analysis.mutual_info,
                    "combined_score": ic_analysis.combined_score,
                    "ic_std": ic_analysis.ic_std,
                    "icir": ic_analysis.icir,
                    "num_signals": ic_analysis.num_signals,
                    "mean_return": ic_analysis.mean_return,
                    "win_rate": ic_analysis.win_rate,
                    "sharpe_ratio": ic_analysis.sharpe_ratio,
                    "status": ic_analysis.status,
                })
                
                session.commit()
                
                logger.debug(
                    "ic_metrics_persisted",
                    strategy=ic_analysis.strategy_name,
                    ic=ic_analysis.ic,
                )
        
        except Exception as e:
            logger.error(
                "ic_persistence_failed",
                strategy=ic_analysis.strategy_name,
                error=str(e),
            )
    
    def get_ic_metrics(self, strategy_name: str) -> Optional["ICAnalysis"]:
        """Get latest IC metrics for a strategy.
        
        Args:
            strategy_name: Name of strategy.
        
        Returns:
            ICAnalysis or None.
        """
        # Calculate fresh IC
        return self.calculate_ic(strategy_name)
