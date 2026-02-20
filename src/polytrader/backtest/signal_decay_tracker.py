"""
Signal Decay Tracking for Backtesting.

Tracks how quickly trading signals lose their predictive power over time,
calculates decay half-life, and classifies signal health.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, Sequence

import numpy as np
from scipy import stats
from scipy.optimize import curve_fit

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DecayMetrics:
    """Metrics describing signal decay."""

    half_life_days: float
    """Days until signal strength drops to 50%."""
    
    decay_rate: float
    """Exponential decay rate (lambda)."""
    
    initial_ic: float
    """Initial Information Coefficient."""
    
    current_ic: float
    """Current Information Coefficient."""
    
    ic_decay_pct: float
    """Percentage decay in IC from initial."""
    
    estimated_death_date: Optional[datetime]
    """Estimated date when IC drops below threshold."""
    
    r_squared: float
    """R-squared of decay fit."""
    
    decay_status: str
    """Status: 'healthy', 'decaying', 'critical', 'dead'."""


@dataclass
class ICTimeSeries:
    """Time series of Information Coefficient."""

    timestamps: list[datetime]
    """Timestamps of IC measurements."""
    
    ic_values: list[float]
    """IC values at each timestamp."""
    
    sample_sizes: list[int]
    """Sample sizes for each IC calculation."""
    
    p_values: list[float]
    """P-values for IC significance."""


@dataclass
class SignalHealthReport:
    """Report on overall signal health."""

    strategy_name: str
    signal_count: int
    avg_ic: float
    current_ic: float
    decay_metrics: Optional[DecayMetrics]
    health_score: float  # 0-1
    recommendations: list[str]
    warning_level: str  # 'none', 'low', 'medium', 'high', 'critical'


class SignalDecayTracker:
    """Track and analyze signal decay over time.
    
    Monitors how quickly trading signals lose predictive power and
    provides early warning when signals are dying.
    """
    
    IC_THRESHOLD_HEALTHY = 0.10
    IC_THRESHOLD_WEAK = 0.05
    IC_THRESHOLD_DEAD = 0.02
    
    def __init__(
        self,
        min_samples_for_ic: int = 30,
        lookback_windows: Optional[list[int]] = None,
    ):
        """Initialize decay tracker.
        
        Args:
            min_samples_for_ic: Minimum samples to calculate IC.
            lookback_windows: Windows for IC calculation (days).
        """
        self.min_samples_for_ic = min_samples_for_ic
        self.lookback_windows = lookback_windows or [7, 14, 30, 60, 90, 180]
    
    def calculate_ic_timeseries(
        self,
        signal_scores: dict[str, dict[datetime, float]],
        forward_returns: dict[str, float],
        window_days: int = 30,
        step_days: int = 7,
    ) -> ICTimeSeries:
        """Calculate rolling IC time series.
        
        Args:
            signal_scores: market_id -> {timestamp -> score}
            forward_returns: market_id -> forward return
            window_days: Rolling window for IC calculation.
            step_days: Step size between calculations.
        
        Returns:
            IC time series.
        """
        # Get all timestamps
        all_timestamps = set()
        for market_scores in signal_scores.values():
            all_timestamps.update(market_scores.keys())
        
        if not all_timestamps:
            return ICTimeSeries([], [], [], [])
        
        sorted_timestamps = sorted(all_timestamps)
        min_ts, max_ts = sorted_timestamps[0], sorted_timestamps[-1]
        
        ic_timestamps = []
        ic_values = []
        sample_sizes = []
        p_values = []
        
        current_ts = min_ts + timedelta(days=window_days)
        while current_ts <= max_ts:
            window_start = current_ts - timedelta(days=window_days)
            
            # Collect scores and returns for this window
            scores = []
            returns = []
            
            for market_id, market_scores in signal_scores.items():
                if market_id not in forward_returns:
                    continue
                
                # Get score in window
                for ts, score in market_scores.items():
                    if window_start <= ts <= current_ts:
                        scores.append(score)
                        returns.append(forward_returns[market_id])
                        break  # One score per market
            
            # Calculate IC if enough samples
            if len(scores) >= self.min_samples_for_ic:
                ic, p_value = self._calculate_ic(scores, returns)
                ic_timestamps.append(current_ts)
                ic_values.append(ic)
                sample_sizes.append(len(scores))
                p_values.append(p_value)
            
            current_ts += timedelta(days=step_days)
        
        return ICTimeSeries(
            timestamps=ic_timestamps,
            ic_values=ic_values,
            sample_sizes=sample_sizes,
            p_values=p_values,
        )
    
    def calculate_decay_half_life(
        self,
        ic_timeseries: ICTimeSeries,
        min_points: int = 5,
    ) -> DecayMetrics:
        """Calculate signal decay half-life from IC time series.
        
        Fits exponential decay model: IC(t) = IC_0 * exp(-λt)
        Half-life = ln(2) / λ
        
        Args:
            ic_timeseries: IC time series data.
            min_points: Minimum data points for fit.
        
        Returns:
            Decay metrics.
        """
        if len(ic_timeseries.ic_values) < min_points:
            logger.warning("insufficient_data_for_decay", n_points=len(ic_timeseries.ic_values))
            return self._default_decay_metrics()
        
        # Convert timestamps to days from start
        t0 = ic_timeseries.timestamps[0]
        days = np.array([(t - t0).days for t in ic_timeseries.timestamps])
        ic_values = np.array(ic_timeseries.ic_values)
        
        # Only use positive IC values for exponential fit
        positive_mask = ic_values > 0
        if np.sum(positive_mask) < min_points:
            # Linear decay model as fallback
            return self._linear_decay_fit(days, ic_values)
        
        days_pos = days[positive_mask]
        ic_pos = ic_values[positive_mask]
        
        try:
            # Fit exponential decay: IC(t) = IC_0 * exp(-λt)
            def exp_decay(t, ic0, decay_rate):
                return ic0 * np.exp(-decay_rate * t)
            
            # Initial guesses
            ic0_guess = ic_pos[0] if ic_pos[0] > 0 else 0.1
            decay_guess = 0.01  # 1% per day
            
            popt, pcov = curve_fit(
                exp_decay,
                days_pos,
                ic_pos,
                p0=[ic0_guess, decay_guess],
                bounds=([0, 0], [1, 1]),
                maxfev=5000,
            )
            
            ic0, decay_rate = popt
            
            # Calculate R-squared
            predicted = exp_decay(days_pos, ic0, decay_rate)
            ss_res = np.sum((ic_pos - predicted) ** 2)
            ss_tot = np.sum((ic_pos - np.mean(ic_pos)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
            
            # Half-life
            if decay_rate > 0:
                half_life = np.log(2) / decay_rate
            else:
                half_life = float("inf")
            
            # Current IC and decay
            current_ic = ic_values[-1]
            ic_decay_pct = (ic0 - current_ic) / ic0 * 100 if ic0 > 0 else 0.0
            
            # Estimate death date (when IC drops below threshold)
            if decay_rate > 0 and ic0 > self.IC_THRESHOLD_DEAD:
                days_to_death = np.log(ic0 / self.IC_THRESHOLD_DEAD) / decay_rate
                death_date = ic_timeseries.timestamps[-1] + timedelta(days=days_to_death)
            else:
                death_date = None
            
            # Classify status
            status = self._classify_decay_status(current_ic, half_life, ic_decay_pct)
            
            return DecayMetrics(
                half_life_days=float(half_life),
                decay_rate=float(decay_rate),
                initial_ic=float(ic0),
                current_ic=float(current_ic),
                ic_decay_pct=float(ic_decay_pct),
                estimated_death_date=death_date,
                r_squared=float(max(0, r_squared)),
                decay_status=status,
            )
            
        except Exception as e:
            logger.warning("decay_fit_failed", error=str(e))
            return self._linear_decay_fit(days, ic_values)
    
    def _linear_decay_fit(
        self,
        days: np.ndarray,
        ic_values: np.ndarray,
    ) -> DecayMetrics:
        """Fallback linear decay model."""
        if len(days) < 2:
            return self._default_decay_metrics()
        
        # Linear regression
        slope, intercept, r_value, p_value, std_err = stats.linregress(days, ic_values)
        
        initial_ic = float(intercept)
        current_ic = float(ic_values[-1])
        
        # Approximate half-life from linear decay
        if slope < 0 and initial_ic > 0:
            half_life = -initial_ic / (2 * slope)
        else:
            half_life = float("inf")
        
        ic_decay_pct = (initial_ic - current_ic) / initial_ic * 100 if initial_ic > 0 else 0.0
        
        # Estimate death date
        if slope < 0:
            days_to_death = (self.IC_THRESHOLD_DEAD - current_ic) / slope
            death_date = datetime.now() + timedelta(days=max(0, days_to_death))
        else:
            death_date = None
        
        status = self._classify_decay_status(current_ic, half_life, ic_decay_pct)
        
        return DecayMetrics(
            half_life_days=float(half_life),
            decay_rate=float(-slope / initial_ic) if initial_ic > 0 else 0.0,
            initial_ic=float(initial_ic),
            current_ic=float(current_ic),
            ic_decay_pct=float(ic_decay_pct),
            estimated_death_date=death_date,
            r_squared=float(r_value ** 2),
            decay_status=status,
        )
    
    def _classify_decay_status(
        self,
        current_ic: float,
        half_life: float,
        decay_pct: float,
    ) -> str:
        """Classify signal decay status."""
        # Dead if IC below threshold
        if current_ic < self.IC_THRESHOLD_DEAD:
            return "dead"
        
        # Critical if IC weak and decaying fast
        if current_ic < self.IC_THRESHOLD_WEAK and half_life < 30:
            return "critical"
        
        # Decaying if significant decay detected
        if decay_pct > 30 or half_life < 60:
            return "decaying"
        
        # Healthy
        return "healthy"
    
    def _default_decay_metrics(self) -> DecayMetrics:
        """Return default decay metrics when calculation fails."""
        return DecayMetrics(
            half_life_days=float("inf"),
            decay_rate=0.0,
            initial_ic=0.0,
            current_ic=0.0,
            ic_decay_pct=0.0,
            estimated_death_date=None,
            r_squared=0.0,
            decay_status="unknown",
        )
    
    def _calculate_ic(
        self,
        scores: Sequence[float],
        returns: Sequence[float],
    ) -> tuple[float, float]:
        """Calculate Information Coefficient (Spearman correlation)."""
        if len(scores) < 2 or len(returns) < 2:
            return 0.0, 1.0
        
        try:
            ic, p_value = stats.spearmanr(scores, returns)
            if np.isnan(ic):
                return 0.0, 1.0
            return float(ic), float(p_value)
        except (ValueError, TypeError, FloatingPointError):
            return 0.0, 1.0
    
    def calculate_ic_by_horizon(
        self,
        signal_scores: dict[str, float],
        returns_by_horizon: dict[int, dict[str, float]],
    ) -> dict[int, float]:
        """Calculate IC at different forward return horizons.
        
        Args:
            signal_scores: market_id -> signal score
            returns_by_horizon: horizon_days -> {market_id -> return}
        
        Returns:
            Dict of horizon_days -> IC
        """
        ic_by_horizon = {}
        
        for horizon, returns in returns_by_horizon.items():
            # Match scores and returns
            scores = []
            rets = []
            for market_id, score in signal_scores.items():
                if market_id in returns:
                    scores.append(score)
                    rets.append(returns[market_id])
            
            if len(scores) >= self.min_samples_for_ic:
                ic, _ = self._calculate_ic(scores, rets)
                ic_by_horizon[horizon] = ic
        
        return ic_by_horizon
    
    def detect_decay_regime(
        self,
        ic_timeseries: ICTimeSeries,
        recent_window_days: int = 30,
    ) -> str:
        """Detect current decay regime.
        
        Args:
            ic_timeseries: IC time series.
            recent_window_days: Window for recent IC.
        
        Returns:
            Decay regime: 'healthy', 'decaying', 'critical', 'dead'.
        """
        if not ic_timeseries.ic_values:
            return "unknown"
        
        current_ic = ic_timeseries.ic_values[-1]
        
        # Compare recent IC to historical average
        recent_cutoff = ic_timeseries.timestamps[-1] - timedelta(days=recent_window_days)
        recent_ics = [
            ic for ts, ic in zip(ic_timeseries.timestamps, ic_timeseries.ic_values)
            if ts >= recent_cutoff
        ]
        
        if not recent_ics:
            recent_avg = current_ic
        else:
            recent_avg = np.mean(recent_ics)
        
        historical_avg = np.mean(ic_timeseries.ic_values)
        
        # Dead
        if current_ic < self.IC_THRESHOLD_DEAD:
            return "dead"
        
        # Critical: low IC and declining
        if current_ic < self.IC_THRESHOLD_WEAK and recent_avg < historical_avg * 0.7:
            return "critical"
        
        # Decaying: declining significantly
        if recent_avg < historical_avg * 0.8:
            return "decaying"
        
        return "healthy"
    
    def generate_health_report(
        self,
        strategy_name: str,
        ic_timeseries: ICTimeSeries,
    ) -> SignalHealthReport:
        """Generate signal health report.
        
        Args:
            strategy_name: Name of strategy.
            ic_timeseries: IC time series data.
        
        Returns:
            Signal health report.
        """
        if not ic_timeseries.ic_values:
            return SignalHealthReport(
                strategy_name=strategy_name,
                signal_count=0,
                avg_ic=0.0,
                current_ic=0.0,
                decay_metrics=None,
                health_score=0.0,
                recommendations=["Insufficient data for analysis"],
                warning_level="critical",
            )
        
        avg_ic = float(np.mean(ic_timeseries.ic_values))
        current_ic = float(ic_timeseries.ic_values[-1])
        
        # Calculate decay metrics
        decay_metrics = self.calculate_decay_half_life(ic_timeseries)
        
        # Calculate health score (0-1)
        ic_score = min(1.0, current_ic / self.IC_THRESHOLD_HEALTHY)
        decay_score = min(1.0, decay_metrics.half_life_days / 180) if decay_metrics.half_life_days < float("inf") else 1.0
        stability_score = 1 - min(1.0, decay_metrics.ic_decay_pct / 100)
        
        health_score = (ic_score * 0.4 + decay_score * 0.3 + stability_score * 0.3)
        
        # Generate recommendations
        recommendations = []
        warning_level = "none"
        
        if decay_metrics.decay_status == "dead":
            recommendations.append("Signal is dead (IC < 0.02). Consider retiring strategy.")
            warning_level = "critical"
        elif decay_metrics.decay_status == "critical":
            recommendations.append("Signal is critical. Reduce position size by 50%.")
            warning_level = "high"
        elif decay_metrics.decay_status == "decaying":
            recommendations.append(
                f"Signal is decaying. Half-life: {decay_metrics.half_life_days:.0f} days."
            )
            warning_level = "medium"
        
        if decay_metrics.ic_decay_pct > 50:
            recommendations.append(
                f"IC has dropped {decay_metrics.ic_decay_pct:.0f}% from initial."
            )
        
        if decay_metrics.estimated_death_date:
            days_to_death = (decay_metrics.estimated_death_date - datetime.now()).days
            if days_to_death < 30:
                recommendations.append(
                    f"Signal estimated to die in {days_to_death} days."
                )
                if warning_level in ["none", "low"]:
                    warning_level = "medium"
        
        if not recommendations:
            recommendations.append("Signal is healthy. Continue monitoring.")
        
        return SignalHealthReport(
            strategy_name=strategy_name,
            signal_count=len(ic_timeseries.ic_values),
            avg_ic=avg_ic,
            current_ic=current_ic,
            decay_metrics=decay_metrics,
            health_score=float(health_score),
            recommendations=recommendations,
            warning_level=warning_level,
        )
