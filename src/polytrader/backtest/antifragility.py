"""
Anti-Fragility Testing for Backtesting.

Tests whether strategies benefit from volatility (anti-fragile),
are harmed by it (fragile), or are unaffected (robust).
Based on Nassim Taleb's concepts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AntifragilityMetrics:
    """Anti-fragility assessment metrics."""

    antifragility_score: float
    """Score from -1 (fragile) to +1 (anti-fragile). 0 = robust."""
    
    classification: str
    """Classification: 'fragile', 'robust', 'anti-fragile'."""
    
    convexity: float
    """Payoff convexity. Positive = benefits from volatility."""
    
    tail_ratio: float
    """Ratio of right tail to left tail."""
    
    volatility_correlation: float
    """Correlation between returns and volatility."""
    
    skewness: float
    """Return distribution skewness."""
    
    kurtosis: float
    """Return distribution kurtosis."""
    
    stress_performance_ratio: float
    """Performance in stress vs normal conditions."""


@dataclass
class PayoffAsymmetry:
    """Payoff asymmetry analysis."""

    avg_gain: float
    """Average gain when winning."""
    
    avg_loss: float
    """Average loss when losing."""
    
    gain_loss_ratio: float
    """Ratio of avg gain to avg loss."""
    
    max_gain: float
    """Maximum single gain."""
    
    max_loss: float
    """Maximum single loss."""
    
    upside_downside_ratio: float
    """Max gain / max loss ratio."""
    
    is_asymmetric_favorable: bool
    """Whether asymmetry favors the strategy."""


@dataclass
class StressTestResult:
    """Result of stress condition analysis."""

    condition_name: str
    n_observations: int
    avg_return: float
    std_return: float
    sharpe_in_condition: float
    relative_performance: float  # vs normal conditions
    survival_rate: float  # % of observations with return > -20%


class AntifragilityTester:
    """Test strategy anti-fragility properties.
    
    Anti-fragile strategies:
    - Benefit from volatility/disorder
    - Have convex payoffs (large upside, bounded downside)
    - Perform well under stress
    
    Fragile strategies:
    - Harmed by volatility/disorder
    - Have concave payoffs (bounded upside, large downside)
    - Fail under stress
    """
    
    def __init__(
        self,
        volatility_threshold: float = 0.03,
        stress_threshold: float = 0.05,
    ):
        """Initialize anti-fragility tester.
        
        Args:
            volatility_threshold: Threshold for high volatility (daily std).
            stress_threshold: Threshold for stress conditions (daily move).
        """
        self.volatility_threshold = volatility_threshold
        self.stress_threshold = stress_threshold
    
    def calculate_antifragility(
        self,
        returns: Sequence[float],
        volatilities: Sequence[float],
    ) -> AntifragilityMetrics:
        """Calculate anti-fragility score.
        
        Args:
            returns: Strategy returns.
            volatilities: Market volatility at each period.
        
        Returns:
            Anti-fragility metrics.
        """
        returns = np.array(returns)
        volatilities = np.array(volatilities)
        
        if len(returns) < 30:
            return self._default_metrics()
        
        # Calculate convexity (second derivative of payoff)
        convexity = self._calculate_convexity(returns, volatilities)
        
        # Volatility correlation
        vol_corr, _ = stats.spearmanr(volatilities, returns)
        if np.isnan(vol_corr):
            vol_corr = 0.0
        
        # Tail analysis
        tail_ratio = self._calculate_tail_ratio(returns)
        
        # Distribution metrics
        skewness = float(stats.skew(returns))
        kurtosis = float(stats.kurtosis(returns))
        
        # Stress performance
        stress_ratio = self._calculate_stress_performance(returns, volatilities)
        
        # Composite anti-fragility score
        # Weights: convexity (40%), vol_corr (20%), tail_ratio (20%), stress (20%)
        normalized_convexity = np.clip(convexity * 10, -1, 1)
        normalized_vol_corr = np.clip(vol_corr, -1, 1)
        normalized_tail = np.clip((tail_ratio - 1) / 2, -1, 1)
        normalized_stress = np.clip((stress_ratio - 1), -1, 1)
        
        antifragility_score = (
            0.4 * normalized_convexity +
            0.2 * normalized_vol_corr +
            0.2 * normalized_tail +
            0.2 * normalized_stress
        )
        
        # Classification
        if antifragility_score > 0.2:
            classification = "anti-fragile"
        elif antifragility_score < -0.2:
            classification = "fragile"
        else:
            classification = "robust"
        
        return AntifragilityMetrics(
            antifragility_score=float(antifragility_score),
            classification=classification,
            convexity=float(convexity),
            tail_ratio=float(tail_ratio),
            volatility_correlation=float(vol_corr),
            skewness=float(skewness),
            kurtosis=float(kurtosis),
            stress_performance_ratio=float(stress_ratio),
        )
    
    def analyze_payoff_asymmetry(
        self,
        returns: Sequence[float],
    ) -> PayoffAsymmetry:
        """Analyze payoff asymmetry.
        
        Good strategies have asymmetric payoffs:
        - Large potential gains
        - Bounded losses
        
        Args:
            returns: Strategy returns.
        
        Returns:
            Payoff asymmetry analysis.
        """
        returns = np.array(returns)
        
        if len(returns) == 0:
            return PayoffAsymmetry(
                avg_gain=0.0, avg_loss=0.0, gain_loss_ratio=0.0,
                max_gain=0.0, max_loss=0.0, upside_downside_ratio=0.0,
                is_asymmetric_favorable=False,
            )
        
        # Separate gains and losses
        gains = returns[returns > 0]
        losses = returns[returns < 0]
        
        avg_gain = float(np.mean(gains)) if len(gains) > 0 else 0.0
        avg_loss = float(np.mean(np.abs(losses))) if len(losses) > 0 else 0.0
        
        gain_loss_ratio = avg_gain / avg_loss if avg_loss > 0 else float("inf")
        
        max_gain = float(np.max(returns)) if len(returns) > 0 else 0.0
        max_loss = float(np.abs(np.min(returns))) if len(returns) > 0 else 0.0
        
        upside_downside = max_gain / max_loss if max_loss > 0 else float("inf")
        
        # Favorable asymmetry: larger gains than losses
        is_favorable = gain_loss_ratio > 1.2 and upside_downside > 1.0
        
        return PayoffAsymmetry(
            avg_gain=avg_gain,
            avg_loss=avg_loss,
            gain_loss_ratio=float(gain_loss_ratio),
            max_gain=max_gain,
            max_loss=max_loss,
            upside_downside_ratio=float(upside_downside),
            is_asymmetric_favorable=is_favorable,
        )
    
    def test_under_stress_conditions(
        self,
        returns: Sequence[float],
        market_returns: Sequence[float],
        condition_type: str = "market_stress",
    ) -> StressTestResult:
        """Test strategy performance under stress conditions.
        
        Args:
            returns: Strategy returns.
            market_returns: Market returns (for identifying stress).
            condition_type: Type of stress condition.
        
        Returns:
            Stress test result.
        """
        returns = np.array(returns)
        market_returns = np.array(market_returns)
        
        # Align lengths
        min_len = min(len(returns), len(market_returns))
        returns = returns[:min_len]
        market_returns = market_returns[:min_len]
        
        # Identify stress conditions
        if condition_type == "market_stress":
            # Stress = market down > threshold
            stress_mask = market_returns < -self.stress_threshold
        elif condition_type == "high_volatility":
            # Rolling volatility
            vol = np.array([
                np.std(market_returns[max(0, i-20):i])
                for i in range(1, len(market_returns) + 1)
            ])
            stress_mask = vol > self.volatility_threshold
        elif condition_type == "extreme_moves":
            # Either direction
            stress_mask = np.abs(market_returns) > self.stress_threshold
        else:
            stress_mask = np.zeros(len(returns), dtype=bool)
        
        # Calculate metrics under stress
        stress_returns = returns[stress_mask]
        normal_returns = returns[~stress_mask]
        
        n_stress = len(stress_returns)
        if n_stress == 0:
            return StressTestResult(
                condition_name=condition_type,
                n_observations=0,
                avg_return=0.0,
                std_return=0.0,
                sharpe_in_condition=0.0,
                relative_performance=1.0,
                survival_rate=1.0,
            )
        
        avg_stress = float(np.mean(stress_returns))
        std_stress = float(np.std(stress_returns)) if len(stress_returns) > 1 else 0.0
        
        # Sharpe in stress (annualized)
        sharpe_stress = (avg_stress / std_stress * np.sqrt(252)) if std_stress > 0 else 0.0
        
        # Relative performance (vs normal)
        avg_normal = float(np.mean(normal_returns)) if len(normal_returns) > 0 else 0.0
        relative = avg_stress / avg_normal if avg_normal != 0 else 0.0
        
        # Survival rate (returns > -20%)
        survival = float(np.mean(stress_returns > -0.20))
        
        return StressTestResult(
            condition_name=condition_type,
            n_observations=n_stress,
            avg_return=avg_stress,
            std_return=std_stress,
            sharpe_in_condition=float(sharpe_stress),
            relative_performance=float(relative),
            survival_rate=survival,
        )
    
    def calculate_tail_exposure(
        self,
        returns: Sequence[float],
        percentile: float = 0.05,
    ) -> dict[str, float]:
        """Calculate tail exposure metrics.
        
        Args:
            returns: Strategy returns.
            percentile: Tail percentile (e.g., 0.05 for 5%).
        
        Returns:
            Tail exposure metrics.
        """
        returns = np.array(returns)
        
        if len(returns) < 20:
            return {
                "var": 0.0,
                "cvar": 0.0,
                "right_tail_expectation": 0.0,
                "tail_ratio": 1.0,
            }
        
        # VaR (Value at Risk)
        var = float(np.percentile(returns, percentile * 100))
        
        # CVaR (Conditional VaR / Expected Shortfall)
        tail_returns = returns[returns <= var]
        cvar = float(np.mean(tail_returns)) if len(tail_returns) > 0 else var
        
        # Right tail expectation (upside)
        right_var = float(np.percentile(returns, (1 - percentile) * 100))
        right_tail = returns[returns >= right_var]
        right_tail_exp = float(np.mean(right_tail)) if len(right_tail) > 0 else right_var
        
        # Tail ratio
        tail_ratio = abs(right_tail_exp / cvar) if cvar != 0 else 1.0
        
        return {
            "var": var,
            "cvar": cvar,
            "right_tail_expectation": right_tail_exp,
            "tail_ratio": float(tail_ratio),
        }
    
    def _calculate_convexity(
        self,
        returns: np.ndarray,
        volatilities: np.ndarray,
    ) -> float:
        """Calculate payoff convexity (second derivative)."""
        if len(returns) < 10:
            return 0.0
        
        # Sort by volatility
        sorted_indices = np.argsort(volatilities)
        sorted_returns = returns[sorted_indices]
        sorted_vol = volatilities[sorted_indices]
        
        # Bin by volatility
        n_bins = min(5, len(returns) // 10)
        if n_bins < 3:
            return 0.0
        
        bin_size = len(returns) // n_bins
        bin_returns = []
        bin_vols = []
        
        for i in range(n_bins):
            start = i * bin_size
            end = start + bin_size if i < n_bins - 1 else len(returns)
            bin_returns.append(np.mean(sorted_returns[start:end]))
            bin_vols.append(np.mean(sorted_vol[start:end]))
        
        # Fit quadratic to returns vs volatility
        # y = a*x^2 + b*x + c
        # Convexity = 2*a
        try:
            coeffs = np.polyfit(bin_vols, bin_returns, 2)
            convexity = 2 * coeffs[0]  # Second derivative of quadratic
        except (ValueError, TypeError, np.linalg.LinAlgError):
            convexity = 0.0
        
        return float(convexity)
    
    def _calculate_tail_ratio(self, returns: np.ndarray) -> float:
        """Calculate ratio of right tail to left tail."""
        if len(returns) < 20:
            return 1.0
        
        # 5th and 95th percentiles
        left_tail = np.percentile(returns, 5)
        right_tail = np.percentile(returns, 95)
        
        if left_tail == 0:
            return float("inf") if right_tail > 0 else 1.0
        
        return float(abs(right_tail / left_tail))
    
    def _calculate_stress_performance(
        self,
        returns: np.ndarray,
        volatilities: np.ndarray,
    ) -> float:
        """Calculate performance ratio in stress vs normal conditions."""
        if len(returns) < 20:
            return 1.0
        
        # Stress = high volatility
        vol_threshold = np.percentile(volatilities, 75)
        stress_mask = volatilities > vol_threshold
        
        stress_returns = returns[stress_mask]
        normal_returns = returns[~stress_mask]
        
        if len(stress_returns) == 0 or len(normal_returns) == 0:
            return 1.0
        
        avg_stress = np.mean(stress_returns)
        avg_normal = np.mean(normal_returns)
        
        if avg_normal == 0:
            return 1.0
        
        return float(avg_stress / avg_normal)
    
    def _default_metrics(self) -> AntifragilityMetrics:
        """Return default metrics when insufficient data."""
        return AntifragilityMetrics(
            antifragility_score=0.0,
            classification="unknown",
            convexity=0.0,
            tail_ratio=1.0,
            volatility_correlation=0.0,
            skewness=0.0,
            kurtosis=0.0,
            stress_performance_ratio=1.0,
        )
