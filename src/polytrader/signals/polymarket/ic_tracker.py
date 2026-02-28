"""
Live Information Coefficient (IC) Tracker.

Measures the predictive power of trading strategies by calculating the
Spearman rank correlation between signal strength and realized returns.

Key metrics:
- IC (Information Coefficient): Correlation between predicted and realized
- IC_IR (IC Information Ratio): IC / std(IC) - risk-adjusted IC
- Hit Rate: Percentage of correct directional predictions
- Sharpe: Risk-adjusted returns

This is the foundation for dynamic strategy selection and allocation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from collections import defaultdict
import statistics

from scipy import stats
import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


@dataclass
class SignalRecord:
    """Record of a signal for IC calculation."""
    signal_id: str
    strategy_name: str
    market_id: str
    outcome_id: str
    direction: SignalDirection
    strength: float
    confidence: float
    timestamp: datetime
    price_at_signal: float
    metadata: dict = field(default_factory=dict)
    
    # Filled in when outcome is known
    realized_return: Optional[float] = None
    exit_price: Optional[float] = None
    exit_timestamp: Optional[datetime] = None
    was_correct: Optional[bool] = None


@dataclass
class StrategyMetrics:
    """Aggregate metrics for a strategy."""
    strategy_name: str
    
    # Core IC metrics
    ic: float = 0.0  # Spearman correlation
    ic_pvalue: float = 1.0  # Statistical significance
    ic_ir: float = 0.0  # IC / std(IC)
    
    # Performance metrics
    hit_rate: float = 0.0  # % of correct predictions
    avg_return: float = 0.0
    sharpe: float = 0.0
    win_rate: float = 0.0
    
    # Volume metrics
    signal_count: int = 0
    resolved_count: int = 0
    
    # Rolling metrics
    ic_30d: float = 0.0
    ic_90d: float = 0.0
    ic_180d: float = 0.0
    
    # Timestamps
    first_signal: Optional[datetime] = None
    last_signal: Optional[datetime] = None
    last_updated: Optional[datetime] = None
    
    # Validation
    is_valid: bool = False  # Has enough data for statistical significance
    should_enable: bool = True  # Recommendation to enable/disable


@dataclass
class ICThresholds:
    """Thresholds for strategy validation."""
    min_ic: float = 0.05  # Minimum IC to be considered predictive
    min_sharpe: float = 0.5  # Minimum Sharpe ratio
    min_hit_rate: float = 0.48  # Minimum hit rate (slightly below 50% due to costs)
    min_samples: int = 50  # Minimum signals for statistical validity
    min_days: int = 30  # Minimum days of data
    max_weight: float = 0.50  # Maximum allocation to single strategy
    min_weight: float = 0.05  # Minimum allocation


class ICTracker:
    """
    Live Information Coefficient tracker for strategy performance measurement.
    
    This class tracks signal predictions and their outcomes to calculate
    the Information Coefficient (IC) - the correlation between predicted
    signal strength and realized returns.
    
    IC is the gold standard for measuring strategy quality in quantitative trading:
    - IC > 0.05: Useful predictive power
    - IC > 0.10: Strong predictive power
    - IC > 0.15: Excellent (rare)
    
    Example:
        ```python
        tracker = ICTracker()
        
        # Record a signal
        tracker.record_signal(
            signal=signal,
            strategy_name="time_decay",
            price_at_signal=0.65,
        )
        
        # Later, when outcome is known
        tracker.record_outcome(
            signal_id=signal_id,
            exit_price=0.72,
            realized_return=0.107,
        )
        
        # Get strategy metrics
        metrics = tracker.get_strategy_metrics("time_decay")
        print(f"IC: {metrics.ic:.3f}, Hit Rate: {metrics.hit_rate:.1%}")
        ```
    """
    
    def __init__(
        self,
        thresholds: Optional[ICThresholds] = None,
        max_records_per_strategy: int = 10000,
    ):
        """
        Initialize IC tracker.
        
        Args:
            thresholds: Thresholds for validation. Uses defaults if None.
            max_records_per_strategy: Maximum signal records to keep per strategy.
        """
        self.thresholds = thresholds or ICThresholds()
        self.max_records_per_strategy = max_records_per_strategy
        
        # Signal storage
        self._signals: dict[str, SignalRecord] = {}  # signal_id -> record
        self._strategy_signals: dict[str, list[str]] = defaultdict(list)  # strategy -> [signal_ids]
        
        # Cached metrics
        self._cached_metrics: dict[str, StrategyMetrics] = {}
        self._cache_valid_until: dict[str, datetime] = {}
        self._cache_ttl = timedelta(minutes=5)
    
    def record_signal(
        self,
        signal: Signal,
        strategy_name: str,
        price_at_signal: float,
        confidence: float = 0.5,
        timestamp: Optional[datetime] = None,
    ) -> str:
        """
        Record a new signal for IC tracking.
        
        Args:
            signal: The signal to record.
            strategy_name: Name of the strategy that generated the signal.
            price_at_signal: Market price when signal was generated.
            confidence: Strategy's confidence in the signal.
            timestamp: Signal timestamp (defaults to now).
        
        Returns:
            Signal ID for later reference.
        """
        signal_id = f"{strategy_name}_{signal.market_id}_{signal.outcome_id}_{datetime.now(timezone.utc).timestamp()}"
        
        record = SignalRecord(
            signal_id=signal_id,
            strategy_name=strategy_name,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=signal.direction,
            strength=signal.strength,
            confidence=confidence,
            timestamp=timestamp or datetime.now(timezone.utc),
            price_at_signal=price_at_signal,
            metadata=signal.metadata or {},
        )
        
        self._signals[signal_id] = record
        self._strategy_signals[strategy_name].append(signal_id)
        
        # Prune old records if needed
        self._prune_old_records(strategy_name)
        
        # Invalidate cache
        if strategy_name in self._cached_metrics:
            del self._cached_metrics[strategy_name]
        
        logger.debug(
            "ic_signal_recorded",
            signal_id=signal_id,
            strategy=strategy_name,
            market_id=signal.market_id,
            direction=signal.direction.value,
            strength=signal.strength,
        )
        
        return signal_id
    
    def record_outcome(
        self,
        signal_id: str,
        exit_price: float,
        realized_return: Optional[float] = None,
        exit_timestamp: Optional[datetime] = None,
    ) -> bool:
        """
        Record the outcome of a signal.
        
        Args:
            signal_id: ID of the signal to update.
            exit_price: Final price when position was closed.
            realized_return: Actual return (calculated if not provided).
            exit_timestamp: When the position was closed.
        
        Returns:
            True if outcome was recorded, False if signal not found.
        """
        if signal_id not in self._signals:
            logger.warning("signal_not_found_for_outcome", signal_id=signal_id)
            return False
        
        record = self._signals[signal_id]
        
        # Calculate return if not provided
        if realized_return is None:
            if record.direction == SignalDirection.LONG:
                realized_return = (exit_price - record.price_at_signal) / record.price_at_signal
            else:  # SHORT
                realized_return = (record.price_at_signal - exit_price) / record.price_at_signal
        
        # Determine if prediction was correct
        if record.direction == SignalDirection.LONG:
            was_correct = exit_price > record.price_at_signal
        else:
            was_correct = exit_price < record.price_at_signal
        
        record.exit_price = exit_price
        record.realized_return = realized_return
        record.exit_timestamp = exit_timestamp or datetime.now(timezone.utc)
        record.was_correct = was_correct
        
        # Invalidate cache
        if record.strategy_name in self._cached_metrics:
            del self._cached_metrics[record.strategy_name]
        
        logger.debug(
            "ic_outcome_recorded",
            signal_id=signal_id,
            strategy=record.strategy_name,
            realized_return=realized_return,
            was_correct=was_correct,
        )
        
        return True
    
    def get_strategy_metrics(
        self,
        strategy_name: str,
        force_refresh: bool = False,
    ) -> StrategyMetrics:
        """
        Get performance metrics for a strategy.
        
        Args:
            strategy_name: Name of the strategy.
            force_refresh: Force recalculation even if cached.
        
        Returns:
            StrategyMetrics with IC, hit rate, Sharpe, etc.
        """
        # Check cache
        if not force_refresh and strategy_name in self._cached_metrics:
            if datetime.now(timezone.utc) < self._cache_valid_until.get(strategy_name, datetime.min):
                return self._cached_metrics[strategy_name]
        
        # Calculate metrics
        metrics = self._calculate_metrics(strategy_name)
        
        # Cache result
        self._cached_metrics[strategy_name] = metrics
        self._cache_valid_until[strategy_name] = datetime.now(timezone.utc) + self._cache_ttl
        
        return metrics
    
    def _calculate_metrics(self, strategy_name: str) -> StrategyMetrics:
        """Calculate all metrics for a strategy."""
        signal_ids = self._strategy_signals.get(strategy_name, [])
        records = [self._signals[sid] for sid in signal_ids if sid in self._signals]
        
        if not records:
            return StrategyMetrics(strategy_name=strategy_name)
        
        # Separate resolved and unresolved
        resolved = [r for r in records if r.realized_return is not None]
        
        metrics = StrategyMetrics(
            strategy_name=strategy_name,
            signal_count=len(records),
            resolved_count=len(resolved),
            first_signal=min(r.timestamp for r in records),
            last_signal=max(r.timestamp for r in records),
            last_updated=datetime.now(timezone.utc),
        )
        
        if len(resolved) < self.thresholds.min_samples:
            metrics.is_valid = False
            return metrics
        
        # Calculate IC (Spearman correlation between strength and returns)
        strengths = [r.strength for r in resolved]
        returns = [r.realized_return for r in resolved]
        
        try:
            ic, pvalue = stats.spearmanr(strengths, returns)
            if np.isnan(ic):
                ic = 0.0
                pvalue = 1.0
        except (ValueError, TypeError, ZeroDivisionError) as e:
            logger.debug(f"IC calculation skipped: {e}")
            ic = 0.0
            pvalue = 1.0
        
        metrics.ic = ic
        metrics.ic_pvalue = pvalue
        
        # Calculate IC_IR (IC / std of rolling IC)
        if len(resolved) >= 30:
            rolling_ics = self._calculate_rolling_ic(resolved, window=30)
            if rolling_ics and len(rolling_ics) > 1:
                ic_std = statistics.stdev(rolling_ics)
                metrics.ic_ir = ic / ic_std if ic_std > 0 else 0.0
        
        # Calculate rolling IC at different windows
        now = datetime.now(timezone.utc)
        
        resolved_30d = [r for r in resolved if (now - r.timestamp) <= timedelta(days=30)]
        if len(resolved_30d) >= 20:
            strengths_30d = [r.strength for r in resolved_30d]
            returns_30d = [r.realized_return for r in resolved_30d]
            try:
                metrics.ic_30d, _ = stats.spearmanr(strengths_30d, returns_30d)
                if np.isnan(metrics.ic_30d):
                    metrics.ic_30d = 0.0
            except (ValueError, TypeError, ZeroDivisionError) as e:
                logger.debug(f"IC 30d calculation skipped: {e}")
                metrics.ic_30d = 0.0
        
        resolved_90d = [r for r in resolved if (now - r.timestamp) <= timedelta(days=90)]
        if len(resolved_90d) >= 50:
            strengths_90d = [r.strength for r in resolved_90d]
            returns_90d = [r.realized_return for r in resolved_90d]
            try:
                metrics.ic_90d, _ = stats.spearmanr(strengths_90d, returns_90d)
                if np.isnan(metrics.ic_90d):
                    metrics.ic_90d = 0.0
            except (ValueError, TypeError, ZeroDivisionError) as e:
                logger.debug(f"IC 90d calculation skipped: {e}")
                metrics.ic_90d = 0.0
        
        # Hit rate
        correct = sum(1 for r in resolved if r.was_correct)
        metrics.hit_rate = correct / len(resolved) if resolved else 0.0
        metrics.win_rate = metrics.hit_rate
        
        # Average return
        metrics.avg_return = statistics.mean(returns) if returns else 0.0
        
        # Sharpe ratio (annualized, assuming daily returns)
        if len(returns) > 1:
            try:
                avg_ret = statistics.mean(returns)
                std_ret = statistics.stdev(returns)
                metrics.sharpe = (avg_ret / std_ret) * np.sqrt(252) if std_ret > 0 else 0.0
            except (ValueError, TypeError, ZeroDivisionError) as e:
                logger.debug(f"Sharpe calculation skipped: {e}")
                metrics.sharpe = 0.0
        
        # Determine validity
        days_of_data = (metrics.last_signal - metrics.first_signal).days if metrics.first_signal and metrics.last_signal else 0
        metrics.is_valid = (
            len(resolved) >= self.thresholds.min_samples and
            days_of_data >= self.thresholds.min_days
        )
        
        # Recommendation
        metrics.should_enable = (
            metrics.is_valid and
            metrics.ic >= self.thresholds.min_ic and
            metrics.sharpe >= self.thresholds.min_sharpe and
            metrics.hit_rate >= self.thresholds.min_hit_rate
        )
        
        return metrics
    
    def _calculate_rolling_ic(
        self,
        records: list[SignalRecord],
        window: int = 30,
    ) -> list[float]:
        """Calculate rolling IC values."""
        if len(records) < window:
            return []
        
        # Sort by timestamp
        sorted_records = sorted(records, key=lambda r: r.timestamp)
        
        rolling_ics = []
        for i in range(window, len(sorted_records) + 1):
            window_records = sorted_records[i - window:i]
            strengths = [r.strength for r in window_records]
            returns = [r.realized_return for r in window_records]
            
            try:
                ic, _ = stats.spearmanr(strengths, returns)
                if not np.isnan(ic):
                    rolling_ics.append(ic)
            except (ValueError, TypeError, ZeroDivisionError):
                pass
        
        return rolling_ics
    
    def _prune_old_records(self, strategy_name: str):
        """Remove old records if we exceed the limit."""
        signal_ids = self._strategy_signals.get(strategy_name, [])
        
        if len(signal_ids) > self.max_records_per_strategy:
            # Sort by timestamp and remove oldest
            records_with_time = [
                (sid, self._signals[sid].timestamp)
                for sid in signal_ids
                if sid in self._signals
            ]
            records_with_time.sort(key=lambda x: x[1])
            
            to_remove = len(signal_ids) - self.max_records_per_strategy
            for sid, _ in records_with_time[:to_remove]:
                del self._signals[sid]
                signal_ids.remove(sid)
    
    def get_all_strategy_metrics(self) -> dict[str, StrategyMetrics]:
        """
        Get metrics for all tracked strategies.
        
        Returns:
            Dictionary mapping strategy name to metrics.
        """
        return {
            name: self.get_strategy_metrics(name)
            for name in self._strategy_signals.keys()
        }
    
    def get_strategy_weights(self) -> dict[str, float]:
        """
        Calculate optimal allocation weights based on IC and Sharpe.
        
        Uses the formula: weight = (IC × Sharpe) / Σ(IC × Sharpe)
        with min/max constraints.
        
        Returns:
            Dictionary mapping strategy name to allocation weight (0-1).
        """
        all_metrics = self.get_all_strategy_metrics()
        
        # Filter to enabled strategies
        enabled = {
            name: m for name, m in all_metrics.items()
            if m.should_enable and m.ic > 0 and m.sharpe > 0
        }
        
        if not enabled:
            # No valid strategies - equal weight for all
            if all_metrics:
                weight = 1.0 / len(all_metrics)
                return {name: weight for name in all_metrics.keys()}
            return {}
        
        # Calculate raw scores
        scores = {
            name: m.ic * max(0.1, m.sharpe)  # IC × Sharpe, minimum Sharpe of 0.1
            for name, m in enabled.items()
        }
        
        total_score = sum(scores.values())
        
        # Calculate weights with constraints
        weights = {}
        for name in all_metrics.keys():
            if name in scores:
                raw_weight = scores[name] / total_score if total_score > 0 else 0
                # Apply min/max constraints
                weight = max(self.thresholds.min_weight, min(self.thresholds.max_weight, raw_weight))
            else:
                weight = 0.0  # Disabled strategies get 0 weight
            
            weights[name] = weight
        
        # Renormalize to sum to 1.0
        total_weight = sum(weights.values())
        if total_weight > 0:
            weights = {k: v / total_weight for k, v in weights.items()}
        
        return weights
    
    def detect_regime_change(
        self,
        strategy_name: str,
        ic_divergence_threshold: float = 0.05,
    ) -> bool:
        """
        Detect if a strategy's IC has significantly changed (regime change).
        
        Compares 30-day IC to 90-day IC. Large divergence suggests
        the strategy's edge may be changing.
        
        Args:
            strategy_name: Strategy to check.
            ic_divergence_threshold: Threshold for divergence detection.
        
        Returns:
            True if regime change detected.
        """
        metrics = self.get_strategy_metrics(strategy_name)
        
        if metrics.ic_30d == 0.0 or metrics.ic_90d == 0.0:
            return False
        
        divergence = abs(metrics.ic_30d - metrics.ic_90d)
        
        if divergence > ic_divergence_threshold:
            logger.warning(
                "regime_change_detected",
                strategy=strategy_name,
                ic_30d=metrics.ic_30d,
                ic_90d=metrics.ic_90d,
                divergence=divergence,
            )
            return True
        
        return False
    
    def get_summary_report(self) -> str:
        """
        Generate a human-readable summary report.
        
        Returns:
            Formatted report string.
        """
        all_metrics = self.get_all_strategy_metrics()
        weights = self.get_strategy_weights()
        
        lines = [
            "=" * 70,
            "STRATEGY IC PERFORMANCE REPORT",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            "=" * 70,
            "",
        ]
        
        # Sort by IC
        sorted_strategies = sorted(
            all_metrics.items(),
            key=lambda x: x[1].ic,
            reverse=True,
        )
        
        for name, m in sorted_strategies:
            status = "✅" if m.should_enable else "❌"
            weight = weights.get(name, 0.0)
            
            lines.append(f"{status} {name}")
            lines.append(f"   IC: {m.ic:.3f} (p={m.ic_pvalue:.3f})")
            lines.append(f"   Hit Rate: {m.hit_rate:.1%} | Sharpe: {m.sharpe:.2f}")
            lines.append(f"   Signals: {m.signal_count} | Resolved: {m.resolved_count}")
            lines.append(f"   Allocation: {weight:.1%}")
            
            if m.ic_30d != 0.0:
                lines.append(f"   IC 30d: {m.ic_30d:.3f} | IC 90d: {m.ic_90d:.3f}")
            
            lines.append("")
        
        lines.append("=" * 70)
        lines.append("THRESHOLDS")
        lines.append(f"  Min IC: {self.thresholds.min_ic}")
        lines.append(f"  Min Sharpe: {self.thresholds.min_sharpe}")
        lines.append(f"  Min Hit Rate: {self.thresholds.min_hit_rate:.0%}")
        lines.append(f"  Min Samples: {self.thresholds.min_samples}")
        lines.append("=" * 70)
        
        return "\n".join(lines)


# Singleton instance
_tracker: Optional[ICTracker] = None


def get_ic_tracker() -> ICTracker:
    """Get or create singleton IC tracker instance."""
    global _tracker
    if _tracker is None:
        _tracker = ICTracker()
    return _tracker
