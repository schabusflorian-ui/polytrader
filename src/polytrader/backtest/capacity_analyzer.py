"""
Capacity Analysis for Backtesting.

Estimates strategy capacity (maximum capital that can be deployed)
based on historical liquidity, market impact, and fill rates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Optional, Sequence

import numpy as np

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.backtest.results import TradeRecord

logger = get_logger(__name__)


@dataclass
class CapacityMetrics:
    """Strategy capacity metrics."""

    max_capital_usd: float
    """Hard capacity limit (performance degrades significantly beyond)."""
    
    optimal_capital_usd: float
    """Optimal capital before noticeable impact."""
    
    current_capital_utilization: float
    """Current capital as % of optimal."""
    
    impact_at_optimal: float
    """Expected market impact at optimal capital (%)."""
    
    impact_at_max: float
    """Expected market impact at max capital (%)."""
    
    avg_market_liquidity: float
    """Average liquidity in traded markets."""
    
    capacity_driver: str
    """Main driver of capacity constraint."""


@dataclass
class MarketImpactCurve:
    """Market impact curve for a strategy."""

    sizes_usd: list[float]
    """Trade sizes tested."""
    
    impact_pct: list[float]
    """Market impact at each size."""
    
    fill_rate: list[float]
    """Fill rate at each size."""
    
    net_return_decay: list[float]
    """Return decay as size increases."""
    
    optimal_size: float
    """Optimal trade size."""
    
    impact_model: str
    """Model used: 'linear', 'sqrt', 'cubic'."""
    
    model_r_squared: float
    """R-squared of impact model fit."""


@dataclass
class CapacityReport:
    """Comprehensive capacity analysis report."""

    strategy_name: str
    analysis_period: str
    
    overall_capacity: CapacityMetrics
    """Overall capacity metrics."""
    
    capacity_by_category: dict[str, CapacityMetrics]
    """Capacity broken down by market category."""
    
    impact_curve: MarketImpactCurve
    """Market impact curve."""
    
    limiting_factors: list[str]
    """Factors limiting capacity."""
    
    recommendations: list[str]
    """Recommendations for capacity management."""
    
    confidence: str
    """Confidence in estimates: 'high', 'medium', 'low'."""


class CapacityAnalyzer:
    """Analyze strategy capacity and market impact.
    
    Estimates how much capital a strategy can deploy before
    market impact significantly degrades returns.
    """
    
    # Impact model parameters
    IMPACT_MODELS = {
        "linear": lambda k, x: k * x,
        "sqrt": lambda k, x: k * np.sqrt(x),
        "cubic": lambda k, x: k * (x ** 0.333),
    }
    
    def __init__(
        self,
        target_impact_pct: float = 0.01,
        max_impact_pct: float = 0.03,
        min_fill_rate: float = 0.90,
    ):
        """Initialize capacity analyzer.
        
        Args:
            target_impact_pct: Target market impact (fraction).
            max_impact_pct: Maximum acceptable impact.
            min_fill_rate: Minimum acceptable fill rate.
        """
        self.target_impact_pct = target_impact_pct
        self.max_impact_pct = max_impact_pct
        self.min_fill_rate = min_fill_rate
    
    def estimate_capacity(
        self,
        trades: Sequence["TradeRecord"],
        market_liquidity: dict[str, float],
        avg_trade_size: Optional[float] = None,
    ) -> CapacityMetrics:
        """Estimate strategy capacity.
        
        Args:
            trades: Historical trades.
            market_liquidity: Market ID -> average liquidity.
            avg_trade_size: Average trade size (if different from history).
        
        Returns:
            Capacity metrics.
        """
        if not trades:
            return self._default_capacity_metrics()
        
        # Calculate average liquidity across traded markets
        traded_markets = set()
        trade_sizes = []
        
        for trade in trades:
            market_id = getattr(trade, "market_id", "")
            size = float(getattr(trade, "size_usd", getattr(trade, "size", 100)))
            traded_markets.add(market_id)
            trade_sizes.append(size)
        
        # Get liquidity for traded markets
        liquidities = [
            market_liquidity.get(m, 5000)  # Default 5k
            for m in traded_markets
            if m in market_liquidity
        ]
        
        if not liquidities:
            avg_liquidity = 10000  # Default assumption
        else:
            avg_liquidity = float(np.mean(liquidities))
        
        # Current average trade size
        if avg_trade_size is None:
            avg_trade_size = float(np.mean(trade_sizes)) if trade_sizes else 500
        
        # Estimate impact coefficient using sqrt model
        # impact = k * sqrt(size / liquidity)
        # Solve for k at target impact and optimal size
        # Assume optimal when impact = target
        
        # Optimal size: target_impact = k * sqrt(optimal_size / liquidity)
        # We want to find optimal_size such that impact = target_impact
        # Assuming k ~ 0.1 (common value)
        k = 0.1
        
        # optimal_size = liquidity * (target_impact / k)^2
        optimal_size = avg_liquidity * (self.target_impact_pct / k) ** 2
        
        # Max size (at max impact)
        max_size = avg_liquidity * (self.max_impact_pct / k) ** 2
        
        # Scale to daily capacity (assuming multiple trades per day)
        trades_per_day = len(trades) / max(1, 30)  # Assume 30 day period
        trades_per_day = max(1, trades_per_day)
        
        optimal_capital_daily = optimal_size * trades_per_day
        max_capital_daily = max_size * trades_per_day
        
        # Utilization
        current_daily = avg_trade_size * trades_per_day
        utilization = current_daily / optimal_capital_daily if optimal_capital_daily > 0 else 0
        
        # Calculate impact at optimal and max
        impact_at_optimal = k * np.sqrt(optimal_size / avg_liquidity)
        impact_at_max = k * np.sqrt(max_size / avg_liquidity)
        
        # Determine capacity driver
        if avg_liquidity < 5000:
            driver = "low_market_liquidity"
        elif trades_per_day > 10:
            driver = "high_trade_frequency"
        else:
            driver = "market_impact"
        
        return CapacityMetrics(
            max_capital_usd=float(max_capital_daily),
            optimal_capital_usd=float(optimal_capital_daily),
            current_capital_utilization=float(utilization),
            impact_at_optimal=float(impact_at_optimal),
            impact_at_max=float(impact_at_max),
            avg_market_liquidity=float(avg_liquidity),
            capacity_driver=driver,
        )
    
    def calculate_impact_curve(
        self,
        market_liquidity: dict[str, float],
        size_range: Optional[list[float]] = None,
    ) -> MarketImpactCurve:
        """Calculate market impact curve.
        
        Args:
            market_liquidity: Market ID -> liquidity.
            size_range: Sizes to test. If None, auto-generate.
        
        Returns:
            Impact curve.
        """
        # Calculate average liquidity
        liquidities = list(market_liquidity.values())
        avg_liquidity = float(np.mean(liquidities)) if liquidities else 10000
        
        # Generate size range if not provided
        if size_range is None:
            max_reasonable = avg_liquidity * 0.5  # Up to 50% of liquidity
            size_range = [
                100, 250, 500, 750, 1000, 1500, 2000, 3000, 5000,
                min(7500, max_reasonable),
                min(10000, max_reasonable),
                min(15000, max_reasonable),
                min(20000, max_reasonable),
            ]
            size_range = [s for s in size_range if s <= max_reasonable]
        
        # Calculate impact at each size using sqrt model
        k = 0.1  # Impact coefficient
        
        impacts = []
        fill_rates = []
        return_decay = []
        
        for size in size_range:
            # Sqrt impact model
            impact = k * np.sqrt(size / avg_liquidity)
            impacts.append(float(impact))
            
            # Fill rate decays with size
            # Assume 100% fill for small, drops with size
            fill_rate = max(0.5, 1.0 - (size / avg_liquidity))
            fill_rates.append(float(fill_rate))
            
            # Return decay (impact + fill rate effect)
            decay = impact + (1 - fill_rate) * 0.5  # Partial fill penalty
            return_decay.append(float(decay))
        
        # Find optimal size (where impact < target and fill rate > min)
        optimal_size = 0.0
        for i, (size, impact, fr) in enumerate(zip(size_range, impacts, fill_rates)):
            if impact <= self.target_impact_pct and fr >= self.min_fill_rate:
                optimal_size = size
            else:
                break
        
        if optimal_size == 0:
            optimal_size = size_range[0]
        
        # Fit impact model
        from scipy import stats
        log_sizes = np.log(size_range)
        log_impacts = np.log([max(i, 0.0001) for i in impacts])
        slope, intercept, r_value, _, _ = stats.linregress(log_sizes, log_impacts)
        
        # Determine model type based on slope
        if abs(slope - 1.0) < 0.2:
            model = "linear"
        elif abs(slope - 0.5) < 0.2:
            model = "sqrt"
        else:
            model = "cubic"
        
        return MarketImpactCurve(
            sizes_usd=size_range,
            impact_pct=impacts,
            fill_rate=fill_rates,
            net_return_decay=return_decay,
            optimal_size=optimal_size,
            impact_model=model,
            model_r_squared=float(r_value ** 2),
        )
    
    def analyze_capacity_by_category(
        self,
        trades: Sequence["TradeRecord"],
        market_liquidity: dict[str, float],
        market_categories: dict[str, str],
    ) -> dict[str, CapacityMetrics]:
        """Analyze capacity by market category.
        
        Args:
            trades: Historical trades.
            market_liquidity: Market ID -> liquidity.
            market_categories: Market ID -> category.
        
        Returns:
            Capacity metrics per category.
        """
        # Group trades by category
        trades_by_category: dict[str, list] = {}
        liquidity_by_category: dict[str, dict[str, float]] = {}
        
        for trade in trades:
            market_id = getattr(trade, "market_id", "")
            category = market_categories.get(market_id, "unknown")
            
            if category not in trades_by_category:
                trades_by_category[category] = []
                liquidity_by_category[category] = {}
            
            trades_by_category[category].append(trade)
            if market_id in market_liquidity:
                liquidity_by_category[category][market_id] = market_liquidity[market_id]
        
        # Analyze each category
        capacity_by_category = {}
        for category, cat_trades in trades_by_category.items():
            cat_liquidity = liquidity_by_category.get(category, {})
            capacity_by_category[category] = self.estimate_capacity(
                cat_trades, cat_liquidity
            )
        
        return capacity_by_category
    
    def generate_capacity_report(
        self,
        strategy_name: str,
        trades: Sequence["TradeRecord"],
        market_liquidity: dict[str, float],
        market_categories: Optional[dict[str, str]] = None,
    ) -> CapacityReport:
        """Generate comprehensive capacity report.
        
        Args:
            strategy_name: Name of strategy.
            trades: Historical trades.
            market_liquidity: Market ID -> liquidity.
            market_categories: Market ID -> category.
        
        Returns:
            Capacity report.
        """
        # Overall capacity
        overall = self.estimate_capacity(trades, market_liquidity)
        
        # By category
        if market_categories:
            by_category = self.analyze_capacity_by_category(
                trades, market_liquidity, market_categories
            )
        else:
            by_category = {}
        
        # Impact curve
        impact_curve = self.calculate_impact_curve(market_liquidity)
        
        # Identify limiting factors
        limiting_factors = []
        if overall.avg_market_liquidity < 5000:
            limiting_factors.append("Low average market liquidity")
        if overall.impact_at_optimal > 0.015:
            limiting_factors.append("High market impact even at optimal size")
        if overall.capacity_driver == "high_trade_frequency":
            limiting_factors.append("High trade frequency exhausts liquidity")
        
        if not limiting_factors:
            limiting_factors.append("No significant capacity constraints identified")
        
        # Generate recommendations
        recommendations = self._generate_recommendations(overall, impact_curve, by_category)
        
        # Confidence level
        n_trades = len(trades)
        n_markets = len(market_liquidity)
        if n_trades >= 100 and n_markets >= 20:
            confidence = "high"
        elif n_trades >= 30 and n_markets >= 10:
            confidence = "medium"
        else:
            confidence = "low"
        
        return CapacityReport(
            strategy_name=strategy_name,
            analysis_period=f"{n_trades} trades",
            overall_capacity=overall,
            capacity_by_category=by_category,
            impact_curve=impact_curve,
            limiting_factors=limiting_factors,
            recommendations=recommendations,
            confidence=confidence,
        )
    
    def _generate_recommendations(
        self,
        overall: CapacityMetrics,
        impact_curve: MarketImpactCurve,
        by_category: dict[str, CapacityMetrics],
    ) -> list[str]:
        """Generate capacity management recommendations."""
        recommendations = []
        
        # Overall capacity recommendation
        recommendations.append(
            f"Optimal daily capital: ${overall.optimal_capital_usd:,.0f}"
        )
        recommendations.append(
            f"Maximum daily capital: ${overall.max_capital_usd:,.0f}"
        )
        
        # Utilization
        if overall.current_capital_utilization > 0.8:
            recommendations.append(
                "Warning: Current utilization near optimal capacity. "
                "Performance may be degrading due to market impact."
            )
        elif overall.current_capital_utilization < 0.3:
            recommendations.append(
                "Opportunity: Can increase capital by "
                f"{(1/overall.current_capital_utilization - 1)*100:.0f}% before impact."
            )
        
        # Optimal trade size
        recommendations.append(
            f"Optimal single trade size: ${impact_curve.optimal_size:,.0f}"
        )
        
        # Category recommendations
        if by_category:
            max_capacity_cat = max(by_category.items(), key=lambda x: x[1].optimal_capital_usd)
            min_capacity_cat = min(by_category.items(), key=lambda x: x[1].optimal_capital_usd)
            
            recommendations.append(
                f"Highest capacity category: {max_capacity_cat[0]} "
                f"(${max_capacity_cat[1].optimal_capital_usd:,.0f})"
            )
            
            if min_capacity_cat[1].optimal_capital_usd < overall.optimal_capital_usd * 0.3:
                recommendations.append(
                    f"Consider reducing exposure to {min_capacity_cat[0]} "
                    f"(low capacity: ${min_capacity_cat[1].optimal_capital_usd:,.0f})"
                )
        
        # Order splitting
        if overall.avg_market_liquidity < 10000:
            recommendations.append(
                "Consider splitting large orders across multiple executions "
                "due to limited market liquidity."
            )
        
        return recommendations
    
    def _default_capacity_metrics(self) -> CapacityMetrics:
        """Return default capacity metrics when no data available."""
        return CapacityMetrics(
            max_capital_usd=10000,
            optimal_capital_usd=5000,
            current_capital_utilization=0.0,
            impact_at_optimal=0.01,
            impact_at_max=0.03,
            avg_market_liquidity=10000,
            capacity_driver="unknown",
        )
