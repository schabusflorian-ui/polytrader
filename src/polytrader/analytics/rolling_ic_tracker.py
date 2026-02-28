"""
Rolling IC Tracker for monitoring strategy performance over time.

Tracks IC over multiple time windows (30/90/180 days) to detect
regime changes and performance degradation.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.analytics.ic_calculator import ICCalculator, ICAnalysis, Signal, TradeOutcome
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


class RollingICTracker:
    """
    Tracks rolling IC for each strategy over multiple time windows.
    
    Useful for detecting:
    - IC decay (strategy losing edge over time)
    - Regime changes (recent IC differs from long-term IC)
    - Strategy deterioration
    """
    
    def __init__(
        self,
        ic_calculator: ICCalculator,
        windows: list[int] = None,
    ):
        """Initialize rolling IC tracker.
        
        Args:
            ic_calculator: IC calculator instance.
            windows: List of lookback windows in days (default: [30, 90, 180]).
        """
        self.ic_calc = ic_calculator
        self.windows = windows or [30, 90, 180]
    
    def calculate_rolling_ic(
        self,
        strategy_name: str,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
    ) -> dict[int, ICAnalysis]:
        """Calculate IC for multiple rolling windows.
        
        Args:
            strategy_name: Strategy name.
            signals: List of signals.
            outcomes: List of outcomes.
        
        Returns:
            Dictionary mapping window_days -> ICAnalysis.
        """
        results = {}
        
        for window_days in self.windows:
            ic_analysis = self.ic_calc.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=window_days,
            )
            results[window_days] = ic_analysis
        
        logger.debug(
            "rolling_ic_calculated",
            strategy=strategy_name,
            windows=self.windows,
            ic_30d=results.get(30, {}).ic if 30 in results else None,
            ic_90d=results.get(90, {}).ic if 90 in results else None,
            ic_180d=results.get(180, {}).ic if 180 in results else None,
        )
        
        return results
    
    def detect_regime_change(
        self,
        rolling_ic: dict[int, ICAnalysis],
        threshold: float = 0.10,
    ) -> tuple[bool, Optional[str]]:
        """Detect if strategy IC has changed significantly.
        
        Heuristic: If 30-day IC differs from 90-day IC by >threshold, flag it.
        
        Args:
            rolling_ic: Dictionary of IC analysis by window.
            threshold: Threshold for significant change (default 0.10).
        
        Returns:
            Tuple of (regime_changed, reason).
        """
        if 30 not in rolling_ic or 90 not in rolling_ic:
            return False, None
        
        ic_30d = rolling_ic[30].ic
        ic_90d = rolling_ic[90].ic
        
        diff = ic_30d - ic_90d
        
        if abs(diff) > threshold:
            if diff > 0:
                reason = f"IC improving: 30d={ic_30d:.3f} vs 90d={ic_90d:.3f}"
            else:
                reason = f"IC degrading: 30d={ic_30d:.3f} vs 90d={ic_90d:.3f}"
            return True, reason
        
        return False, None
    
    def detect_ic_decay(
        self,
        rolling_ic: dict[int, ICAnalysis],
    ) -> tuple[bool, Optional[str]]:
        """Detect if IC is consistently declining across windows.
        
        Args:
            rolling_ic: Dictionary of IC analysis by window.
        
        Returns:
            Tuple of (is_decaying, reason).
        """
        if len(rolling_ic) < 2:
            return False, None
        
        # Check if IC decreases with longer windows
        # (recent IC lower than long-term IC = decay)
        sorted_windows = sorted(rolling_ic.keys())
        
        ics = [rolling_ic[w].ic for w in sorted_windows]
        
        # Check if monotonically decreasing
        is_decaying = all(ics[i] >= ics[i+1] for i in range(len(ics)-1))
        
        if is_decaying:
            reason = f"IC decay detected: {' > '.join(f'{ic:.3f}' for ic in ics)}"
            return True, reason
        
        return False, None
    
    def calculate_icir(
        self,
        rolling_ic: dict[int, ICAnalysis],
    ) -> tuple[float, float]:
        """Calculate IC Information Ratio (ICIR) from rolling IC.
        
        ICIR = mean(IC) / std(IC)
        
        Like Sharpe ratio but for IC - measures IC stability.
        Higher ICIR = more consistent predictive power.
        
        Args:
            rolling_ic: Dictionary of IC analysis by window.
        
        Returns:
            Tuple of (mean_ic, icir).
        """
        if not rolling_ic:
            return 0.0, 0.0
        
        # Extract IC values (only from strategies with sufficient data)
        ic_values = [
            ic.ic for ic in rolling_ic.values()
            if ic.status != "INSUFFICIENT_DATA"
        ]
        
        if len(ic_values) < 2:
            # Need at least 2 data points for std
            if len(ic_values) == 1:
                return ic_values[0], 0.0
            return 0.0, 0.0
        
        mean_ic = float(np.mean(ic_values))
        std_ic = float(np.std(ic_values, ddof=1))  # Sample std
        
        if std_ic == 0:
            # Perfect stability (all ICs identical)
            return mean_ic, 100.0 if mean_ic > 0 else 0.0
        
        icir = mean_ic / std_ic
        
        logger.debug(
            "icir_calculated",
            mean_ic=f"{mean_ic:.4f}",
            std_ic=f"{std_ic:.4f}",
            icir=f"{icir:.2f}",
        )
        
        return mean_ic, icir


class ICMonitorService:
    """
    Background service that computes IC for all strategies periodically.
    
    Runs daily to track strategy performance and detect regime changes.
    """
    
    def __init__(
        self,
        ic_tracker: RollingICTracker,
        strategy_registry: StrategyRegistry,
    ):
        """Initialize IC monitor service.
        
        Args:
            ic_tracker: Rolling IC tracker.
            strategy_registry: Strategy registry.
        """
        self.ic_tracker = ic_tracker
        self.strategy_registry = strategy_registry
        
        # Store results
        self._latest_results: dict[str, dict[int, ICAnalysis]] = {}
        self._last_update: Optional[datetime] = None
    
    def run_ic_analysis(
        self,
        signals_by_strategy: dict[str, list[Signal]],
        outcomes_by_strategy: dict[str, list[TradeOutcome]],
    ) -> dict[str, dict[int, ICAnalysis]]:
        """Compute IC for all strategies.
        
        Args:
            signals_by_strategy: Signals grouped by strategy name.
            outcomes_by_strategy: Outcomes grouped by strategy name.
        
        Returns:
            Dictionary mapping strategy_name -> {window_days -> ICAnalysis}.
        """
        results = {}
        
        for strategy_name in signals_by_strategy.keys():
            signals = signals_by_strategy.get(strategy_name, [])
            outcomes = outcomes_by_strategy.get(strategy_name, [])
            
            if not signals:
                logger.debug(
                    "no_signals_for_strategy",
                    strategy=strategy_name,
                )
                continue
            
            # Calculate rolling IC
            rolling_ic = self.ic_tracker.calculate_rolling_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
            )
            
            results[strategy_name] = rolling_ic
            
            # Check for regime change
            regime_changed, reason = self.ic_tracker.detect_regime_change(rolling_ic)
            
            if regime_changed:
                logger.warning(
                    "strategy_regime_change_detected",
                    strategy_name=strategy_name,
                    reason=reason,
                )
            
            # Check for IC decay
            is_decaying, decay_reason = self.ic_tracker.detect_ic_decay(rolling_ic)
            
            if is_decaying:
                logger.warning(
                    "strategy_ic_decay_detected",
                    strategy_name=strategy_name,
                    reason=decay_reason,
                )
            
            # Log summary
            ic_30d = rolling_ic.get(30)
            ic_90d = rolling_ic.get(90)
            ic_180d = rolling_ic.get(180)
            
            logger.info(
                "strategy_ic_analysis",
                strategy_name=strategy_name,
                ic_30d=f"{ic_30d.ic:.4f}" if ic_30d else "N/A",
                ic_90d=f"{ic_90d.ic:.4f}" if ic_90d else "N/A",
                ic_180d=f"{ic_180d.ic:.4f}" if ic_180d else "N/A",
                status_30d=ic_30d.status if ic_30d else "N/A",
                num_signals_30d=ic_30d.num_signals if ic_30d else 0,
            )
        
        # Store results
        self._latest_results = results
        self._last_update = datetime.now(timezone.utc)
        
        return results
    
    def get_latest_results(self) -> dict[str, dict[int, ICAnalysis]]:
        """Get the most recent IC analysis results.
        
        Returns:
            Latest IC analysis results.
        """
        return self._latest_results
    
    def get_strategy_ic(
        self,
        strategy_name: str,
        window_days: int = 90,
    ) -> Optional[ICAnalysis]:
        """Get IC analysis for a specific strategy and window.
        
        Args:
            strategy_name: Strategy name.
            window_days: Window in days.
        
        Returns:
            ICAnalysis or None if not available.
        """
        if strategy_name not in self._latest_results:
            return None
        
        return self._latest_results[strategy_name].get(window_days)
    
    def generate_summary_report(self) -> str:
        """Generate human-readable summary of all strategies.
        
        Returns:
            Summary report string.
        """
        if not self._latest_results:
            return "No IC analysis results available."
        
        lines = ["=" * 80]
        lines.append("STRATEGY IC SUMMARY")
        lines.append(f"Last Updated: {self._last_update}")
        lines.append("=" * 80)
        lines.append("")
        
        # Sort by 90-day IC (descending)
        strategies_by_ic = []
        for strategy_name, rolling_ic in self._latest_results.items():
            ic_90d = rolling_ic.get(90)
            if ic_90d:
                strategies_by_ic.append((strategy_name, ic_90d.ic, rolling_ic))
        
        strategies_by_ic.sort(key=lambda x: x[1], reverse=True)
        
        for strategy_name, ic_90d_value, rolling_ic in strategies_by_ic:
            ic_30d = rolling_ic.get(30)
            ic_90d = rolling_ic.get(90)
            ic_180d = rolling_ic.get(180)
            
            lines.append(f"Strategy: {strategy_name}")
            
            if ic_30d:
                lines.append(f"  30-day:  IC={ic_30d.ic:6.3f} | Status={ic_30d.status:15} | N={ic_30d.num_signals:3d} | WR={ic_30d.win_rate:.1%}")
            
            if ic_90d:
                lines.append(f"  90-day:  IC={ic_90d.ic:6.3f} | Status={ic_90d.status:15} | N={ic_90d.num_signals:3d} | WR={ic_90d.win_rate:.1%}")
            
            if ic_180d:
                lines.append(f"  180-day: IC={ic_180d.ic:6.3f} | Status={ic_180d.status:15} | N={ic_180d.num_signals:3d} | WR={ic_180d.win_rate:.1%}")
            
            # Check for warnings
            regime_changed, reason = self.ic_tracker.detect_regime_change(rolling_ic)
            if regime_changed:
                lines.append(f"  ⚠️  {reason}")
            
            is_decaying, decay_reason = self.ic_tracker.detect_ic_decay(rolling_ic)
            if is_decaying:
                lines.append(f"  ⚠️  {decay_reason}")
            
            lines.append("")
        
        return "\n".join(lines)
