"""
Data models for edge estimation system.

These models support robust edge estimation with uncertainty quantification,
cost modeling, and regime-dependent adjustments.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.models_polymarket import Market
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier

if TYPE_CHECKING:
    from polytrader.signals.polymarket.strategy_performance import StrategyPerformance


@dataclass
class EdgeEstimate:
    """Edge estimate with uncertainty quantification.
    
    Provides conservative, mean, and optimistic estimates of edge
    to support robust Kelly bet sizing.
    """
    
    # Point estimates
    raw_edge: float
    """Edge before any adjustments (strategy_probability - market_price)."""
    
    adjusted_edge: float
    """Edge after all adjustments (costs, regime, sample size)."""
    
    # Uncertainty bounds (95% confidence interval)
    lower_bound_95pct: float
    """Conservative estimate (5th percentile)."""
    
    mean: float
    """Mean edge estimate."""
    
    upper_bound_95pct: float
    """Optimistic estimate (95th percentile)."""
    
    confidence_width: float
    """Width of confidence interval (upper - lower)."""
    
    # Adjustment components
    cost_adjustment: Decimal
    """How much costs reduce edge (in absolute terms)."""
    
    regime_adjustment: float
    """Regime adjustment factor (multiplier, typically 0.5-1.0)."""
    
    sample_adjustment: float
    """Bayesian shrinkage factor (0.0-1.0, 1.0 = no shrinkage)."""
    
    # Metadata
    sample_size: int
    """Number of historical trades for this strategy."""
    
    confidence_score: float
    """Overall confidence in estimate (0.0-1.0)."""
    
    warnings: list[str] = field(default_factory=list)
    """Warnings about edge reliability."""
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When estimate was calculated."""
    
    def is_reliable(self, min_confidence: float = 0.5) -> bool:
        """Check if edge estimate is reliable enough for trading.
        
        Args:
            min_confidence: Minimum confidence threshold.
        
        Returns:
            True if confidence_score >= min_confidence.
        """
        return self.confidence_score >= min_confidence
    
    def should_trade(self, min_edge: float = 0.02) -> bool:
        """Check if lower bound edge exceeds minimum threshold.
        
        Args:
            min_edge: Minimum edge threshold (e.g., 0.02 = 2%).
        
        Returns:
            True if conservative estimate exceeds threshold.
        """
        return self.lower_bound_95pct > min_edge


@dataclass
class CostBreakdown:
    """Breakdown of all execution costs that reduce realized edge."""
    
    spread_cost: Decimal
    """Bid-ask spread cost as decimal (e.g., 0.01 = 1%)."""
    
    slippage_cost: Decimal
    """Expected price impact from order size."""
    
    fee_cost: Decimal
    """Platform fees (Polymarket: ~2% on profits)."""
    
    opportunity_cost: Decimal
    """Time cost of capital (typically negligible for short holds)."""
    
    total_cost: Decimal
    """Sum of all costs."""
    
    cost_as_pct_of_edge: Optional[float] = None
    """Costs as percentage of raw edge (warning if >50%)."""
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When costs were estimated."""
    
    def is_viable(self, raw_edge: float, max_cost_ratio: float = 0.5) -> bool:
        """Check if costs don't eliminate too much edge.
        
        Args:
            raw_edge: Raw edge before costs.
            max_cost_ratio: Maximum acceptable cost/edge ratio.
        
        Returns:
            True if costs are acceptable.
        """
        if raw_edge <= 0:
            return False
        
        cost_ratio = float(self.total_cost) / raw_edge
        return cost_ratio < max_cost_ratio


@dataclass
class CostEstimate:
    """Cost estimate for a specific order."""
    
    order_size: Decimal
    """Order size in units."""
    
    order_value: Decimal
    """Order value in dollars."""
    
    breakdown: CostBreakdown
    """Detailed cost breakdown."""
    
    effective_price: Decimal
    """Price after adjusting for costs."""
    
    base_price: Decimal
    """Original price before costs."""
    
    warnings: list[str] = field(default_factory=list)
    """Cost-related warnings."""


@dataclass
class EdgeContext:
    """Context information for edge estimation."""
    
    market: Market
    """The market being analyzed."""
    
    liquidity_tier: LiquidityTier
    """Liquidity tier classification."""
    
    historical_performance: Optional[StrategyPerformance]
    """Historical performance of strategy (if available)."""
    
    regime: str
    """Current market regime (normal, volatile, etc)."""
    
    recent_bot_activity: float = 0.0
    """Bot activity score (0.0 = no bots, 1.0 = dominated)."""
    
    time_to_close_hours: Optional[float] = None
    """Hours until market closes."""
    
    orderbook_depth: Optional[Decimal] = None
    """Total orderbook depth (liquidity)."""
    
    bid_price: Optional[Decimal] = None
    """Current bid price."""
    
    ask_price: Optional[Decimal] = None
    """Current ask price."""
    
    volatility: float = 0.0
    """Recent price volatility (std dev of returns)."""

    efficiency_score: Optional[float] = None
    """Agent 07 market efficiency score (0.0 = inefficient, 1.0 = efficient)."""

    market_regime: Optional[str] = None
    """Agent 07 MarketRegime (e.g. inefficient, efficient, bot_dominated)."""

    def get_time_to_close_hours(self) -> float:
        """Get time to close in hours, computing from market if needed.
        
        Returns:
            Hours until close, or 24.0 if unknown.
        """
        if self.time_to_close_hours is not None:
            return self.time_to_close_hours
        
        if self.market.end_date:
            seconds = (self.market.end_date - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, seconds / 3600)
        
        return 24.0  # Default assumption


@dataclass
class CalibratedEdge:
    """Bayesian-calibrated edge estimate."""
    
    observed_edge: float
    """Observed edge from strategy."""
    
    calibrated_edge: float
    """Edge after Bayesian shrinkage toward prior."""
    
    prior_edge: float
    """Prior belief about edge (typically 0.0)."""
    
    sample_size: int
    """Number of observations."""
    
    prior_strength: float
    """Strength of prior (equivalent sample size)."""
    
    shrinkage_factor: float
    """How much we shrunk toward prior (0.0-1.0)."""
    
    uncertainty: float
    """Estimated uncertainty (standard error)."""
    
    confidence_intervals: tuple[float, float]
    """95% confidence interval (lower, upper)."""
    
    def effective_edge(self) -> float:
        """Return calibrated edge (conservative estimate).
        
        Returns:
            Calibrated edge value.
        """
        return self.calibrated_edge
    
    def min_edge(self) -> float:
        """Return lower confidence bound (most conservative).
        
        Returns:
            Lower 95% confidence bound.
        """
        return self.confidence_intervals[0]


@dataclass
class RegimeAdjustment:
    """Regime-based edge adjustment."""
    
    regime: str
    """Regime identifier."""
    
    adjustment_factor: float
    """Multiplier for edge (typically 0.5-1.0)."""
    
    reasoning: str
    """Why this adjustment was applied."""
    
    confidence: float = 1.0
    """Confidence in regime classification (0.0-1.0)."""


@dataclass
class HistoricalEdgeMetrics:
    """Historical edge realization metrics for a strategy."""
    
    strategy_name: str
    """Strategy identifier."""
    
    num_trades: int
    """Total number of historical trades."""
    
    mean_realized_edge: float
    """Average realized edge."""
    
    std_realized_edge: float
    """Standard deviation of realized edge."""
    
    mean_estimated_edge: float
    """Average estimated edge (before trade)."""
    
    calibration_error: float
    """Mean difference between estimated and realized."""
    
    win_rate: float
    """Fraction of winning trades."""
    
    edge_by_regime: dict[str, float] = field(default_factory=dict)
    """Realized edge by market regime."""
    
    sample_by_regime: dict[str, int] = field(default_factory=dict)
    """Sample size by regime."""
    
    def get_regime_edge(self, regime: str, default: float = 0.0) -> float:
        """Get realized edge for a specific regime.
        
        Args:
            regime: Regime identifier.
            default: Default value if regime not found.
        
        Returns:
            Realized edge for regime, or default.
        """
        return self.edge_by_regime.get(regime, default)
    
    def get_regime_sample_size(self, regime: str) -> int:
        """Get sample size for a specific regime.
        
        Args:
            regime: Regime identifier.
        
        Returns:
            Number of trades in this regime.
        """
        return self.sample_by_regime.get(regime, 0)
