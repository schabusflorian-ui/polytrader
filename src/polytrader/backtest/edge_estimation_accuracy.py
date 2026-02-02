"""
Edge estimation accuracy tracking for Kelly bet sizing.

Tracks how well estimated edge matches realized edge and identifies
systematic biases by strategy, category, liquidity, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, list

import numpy as np

from polytrader.analytics.ic_calculator import TradeOutcome
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class BiasAnalysis:
    """Bias analysis for a group of bets."""

    mean_error: float
    """Mean edge estimation error (should be ~0 if unbiased)."""
    
    std_error: float
    """Standard deviation of errors."""
    
    mean_absolute_error: float
    """Mean absolute error."""
    
    bias: str
    """Bias type: 'overestimate', 'underestimate', or 'unbiased'."""
    
    sample_size: int
    """Number of bets in this group."""
    
    error_distribution: list[float] = field(default_factory=list)
    """Distribution of errors for analysis."""


@dataclass
class EdgeAccuracyReport:
    """Complete edge estimation accuracy report."""

    overall: BiasAnalysis
    """Overall bias analysis."""
    
    by_strategy: dict[str, BiasAnalysis]
    """Bias analysis by strategy."""
    
    by_category: dict[str, BiasAnalysis]
    """Bias analysis by market category."""
    
    by_liquidity_tier: dict[str, BiasAnalysis]
    """Bias analysis by liquidity tier."""
    
    by_time_to_resolution: dict[str, BiasAnalysis]
    """Bias analysis by time to resolution."""
    
    recommendations: list[str]
    """Recommendations for improving edge estimation."""


class EdgeEstimationAccuracyTracker:
    """Track edge estimation accuracy and identify biases."""

    def __init__(self):
        """Initialize edge accuracy tracker."""
        pass

    def track_edge_accuracy(
        self,
        bets: list[Union[TradeOutcome, HistoricalBet]],
    ) -> EdgeAccuracyReport:
        """Track edge estimation accuracy.
        
        Compares estimated edge vs realized edge for each bet and
        identifies systematic biases.
        
        Args:
            bets: List of historical bets with estimated and realized edge.
        
        Returns:
            EdgeAccuracyReport with bias analysis.
        """
        if not bets:
            logger.warning("no_bets_provided_for_edge_accuracy")
            return self._create_empty_report()
        
        # Extract edge estimation errors
        errors = []
        for bet in bets:
            estimated_edge = getattr(bet, 'estimated_edge', None)
            if estimated_edge is None:
                # Try to calculate from estimated_probability and market_price
                estimated_prob = getattr(bet, 'estimated_probability', None) or getattr(bet, 'predicted_probability', None)
                market_price = getattr(bet, 'market_price', None)
                if estimated_prob is not None and market_price is not None:
                    estimated_edge = estimated_prob - market_price
                elif hasattr(bet, 'entry_price') and estimated_prob is not None:
                    # Use entry price as market price
                    estimated_edge = estimated_prob - bet.entry_price
                else:
                    continue
            
            # Calculate realized edge from return
            # For prediction markets: realized edge = return_pct (simplified)
            # More accurately: if we bet LONG at price P and outcome occurred,
            # realized return = (1 - P) / P, so realized edge ≈ return_pct
            realized_edge = bet.return_pct  # Simplified: return_pct approximates realized edge
            
            error = estimated_edge - realized_edge
            errors.append((bet, error))
        
        if not errors:
            logger.warning("no_edge_estimates_found")
            return self._create_empty_report()
        
        # Overall analysis
        error_values = [e for _, e in errors]
        overall = self._analyze_bias(error_values, "overall")
        
        # Analyze by strategy
        by_strategy = self.analyze_bias_by_strategy(errors)
        
        # Analyze by category
        by_category = self.analyze_bias_by_category(errors)
        
        # Analyze by liquidity tier
        by_liquidity = self.analyze_bias_by_liquidity_tier(errors)
        
        # Analyze by time to resolution
        by_time_to_resolution = self.analyze_bias_by_time_to_resolution(errors)
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            overall, by_strategy, by_category, by_liquidity
        )
        
        return EdgeAccuracyReport(
            overall=overall,
            by_strategy=by_strategy,
            by_category=by_category,
            by_liquidity_tier=by_liquidity,
            by_time_to_resolution=by_time_to_resolution,
            recommendations=recommendations,
        )

    def analyze_bias_by_strategy(
        self,
        errors: list[tuple[TradeOutcome, float]],
    ) -> dict[str, BiasAnalysis]:
        """Analyze bias by strategy.
        
        Args:
            errors: List of (bet, error) tuples.
        
        Returns:
            Dictionary mapping strategy name to BiasAnalysis.
        """
        by_strategy = {}
        
        # Group by strategy
        strategy_errors = {}
        for bet, error in errors:
            strategy = bet.strategy_name
            if strategy not in strategy_errors:
                strategy_errors[strategy] = []
            strategy_errors[strategy].append(error)
        
        # Analyze each strategy
        for strategy, error_list in strategy_errors.items():
            by_strategy[strategy] = self._analyze_bias(error_list, strategy)
        
        return by_strategy

    def analyze_bias_by_category(
        self,
        errors: list[tuple[Union[TradeOutcome, HistoricalBet], float]],
    ) -> dict[str, BiasAnalysis]:
        """Analyze bias by market category.
        
        Args:
            errors: List of (bet, error) tuples.
        
        Returns:
            Dictionary mapping category to BiasAnalysis.
        """
        by_category = {}
        
        # Group by category
        category_errors = {}
        for bet, error in errors:
            category = getattr(bet, 'category', 'unknown')
            if category not in category_errors:
                category_errors[category] = []
            category_errors[category].append(error)
        
        # Analyze each category
        for category, error_list in category_errors.items():
            by_category[category] = self._analyze_bias(error_list, category)
        
        return by_category

    def analyze_bias_by_liquidity_tier(
        self,
        errors: list[tuple[Union[TradeOutcome, HistoricalBet], float]],
    ) -> dict[str, BiasAnalysis]:
        """Analyze bias by liquidity tier.
        
        Args:
            errors: List of (bet, error) tuples.
        
        Returns:
            Dictionary mapping liquidity tier to BiasAnalysis.
        """
        by_liquidity = {}
        
        # Group by liquidity tier
        liquidity_errors = {"high": [], "medium": [], "low": []}
        for bet, error in errors:
            liquidity = getattr(bet, 'liquidity_tier', 'medium')
            if liquidity in liquidity_errors:
                liquidity_errors[liquidity].append(error)
        
        # Analyze each tier
        for tier, error_list in liquidity_errors.items():
            if error_list:
                by_liquidity[tier] = self._analyze_bias(error_list, tier)
        
        return by_liquidity

    def analyze_bias_by_time_to_resolution(
        self,
        errors: list[tuple[Union[TradeOutcome, HistoricalBet], float]],
    ) -> dict[str, BiasAnalysis]:
        """Analyze bias by time to resolution.
        
        Args:
            errors: List of (bet, error) tuples.
        
        Returns:
            Dictionary mapping time bucket to BiasAnalysis.
        """
        by_time = {}
        
        # Group by time to resolution
        time_buckets = {
            "short": [],  # < 1 day
            "medium": [],  # 1-7 days
            "long": [],  # > 7 days
        }
        
        for bet, error in errors:
            time_to_resolution = getattr(bet, 'time_to_resolution_hours', None)
            if time_to_resolution is None:
                continue
            
            if time_to_resolution < 24:
                time_buckets["short"].append(error)
            elif time_to_resolution < 168:  # 7 days
                time_buckets["medium"].append(error)
            else:
                time_buckets["long"].append(error)
        
        # Analyze each bucket
        for bucket, error_list in time_buckets.items():
            if error_list:
                by_time[bucket] = self._analyze_bias(error_list, bucket)
        
        return by_time

    def _analyze_bias(
        self,
        errors: list[float],
        group_name: str,
    ) -> BiasAnalysis:
        """Analyze bias for a group of errors.
        
        Args:
            errors: List of edge estimation errors.
            group_name: Name of the group (for logging).
        
        Returns:
            BiasAnalysis for this group.
        """
        if not errors:
            return BiasAnalysis(
                mean_error=0.0,
                std_error=0.0,
                mean_absolute_error=0.0,
                bias="unbiased",
                sample_size=0,
            )
        
        errors_array = np.array(errors)
        
        mean_error = float(np.mean(errors_array))
        std_error = float(np.std(errors_array))
        mae = float(np.mean(np.abs(errors_array)))
        
        # Determine bias type
        # If mean_error > 0.05 (5%), we're overestimating
        # If mean_error < -0.05, we're underestimating
        if mean_error > 0.05:
            bias = "overestimate"
        elif mean_error < -0.05:
            bias = "underestimate"
        else:
            bias = "unbiased"
        
        return BiasAnalysis(
            mean_error=mean_error,
            std_error=std_error,
            mean_absolute_error=mae,
            bias=bias,
            sample_size=len(errors),
            error_distribution=errors,
        )

    def _generate_recommendations(
        self,
        overall: BiasAnalysis,
        by_strategy: dict[str, BiasAnalysis],
        by_category: dict[str, BiasAnalysis],
        by_liquidity: dict[str, BiasAnalysis],
    ) -> list[str]:
        """Generate recommendations for improving edge estimation.
        
        Args:
            overall: Overall bias analysis.
            by_strategy: Bias by strategy.
            by_category: Bias by category.
            by_liquidity: Bias by liquidity.
        
        Returns:
            List of recommendation strings.
        """
        recommendations = []
        
        # Check overall bias
        if overall.bias == "overestimate" and overall.mean_error > 0.30:
            recommendations.append(
                f"CRITICAL: Overall edge overestimation of {overall.mean_error*100:.1f}%. "
                "Recommend reducing edge estimates by this amount or using fractional Kelly = 0.3."
            )
        elif overall.bias == "underestimate" and overall.mean_error < -0.30:
            recommendations.append(
                f"Overall edge underestimation of {abs(overall.mean_error)*100:.1f}%. "
                "May be missing opportunities."
            )
        
        # Check strategy-specific biases
        for strategy, analysis in by_strategy.items():
            if analysis.bias == "overestimate" and analysis.mean_error > 0.20:
                recommendations.append(
                    f"Strategy '{strategy}' consistently overestimates edge by "
                    f"{analysis.mean_error*100:.1f}%. Recommend reducing calibration_alpha "
                    f"or using fractional Kelly = 0.3 for this strategy."
                )
        
        # Check category-specific biases
        for category, analysis in by_category.items():
            if analysis.sample_size > 10 and abs(analysis.mean_error) > 0.15:
                recommendations.append(
                    f"Category '{category}' has edge estimation bias of "
                    f"{analysis.mean_error*100:.1f}%. Consider category-specific adjustments."
                )
        
        # Check liquidity-specific biases
        for tier, analysis in by_liquidity.items():
            if analysis.sample_size > 10 and abs(analysis.mean_error) > 0.15:
                recommendations.append(
                    f"{tier.capitalize()} liquidity markets have edge estimation bias of "
                    f"{analysis.mean_error*100:.1f}%. Consider liquidity-specific adjustments."
                )
        
        if not recommendations:
            recommendations.append("Edge estimation looks unbiased. No major adjustments needed.")
        
        return recommendations

    def _create_empty_report(self) -> EdgeAccuracyReport:
        """Create empty edge accuracy report.
        
        Returns:
            Empty EdgeAccuracyReport.
        """
        empty_bias = BiasAnalysis(
            mean_error=0.0,
            std_error=0.0,
            mean_absolute_error=0.0,
            bias="unbiased",
            sample_size=0,
        )
        
        return EdgeAccuracyReport(
            overall=empty_bias,
            by_strategy={},
            by_category={},
            by_liquidity_tier={},
            by_time_to_resolution={},
            recommendations=["No data available for edge accuracy analysis."],
        )
