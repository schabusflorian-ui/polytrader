"""
Enhanced edge estimation with uncertainty quantification.

Builds on the basic EdgeCalculator to add:
- Cost adjustments (spread, slippage, fees)
- Regime-dependent edge estimation
- Bayesian calibration for small samples
- Uncertainty quantification
- Conservative estimates suitable for Kelly sizing
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.risk.polymarket.bayesian_edge_calibration import BayesianEdgeCalibrator
from polytrader.risk.polymarket.cost_model import ExecutionCostModel
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.risk.polymarket.edge_estimation_models import (
    CostEstimate,
    EdgeContext,
    EdgeEstimate,
    HistoricalEdgeMetrics,
    RegimeAdjustment,
)
from polytrader.risk.polymarket.liquidity_tiers import LiquidityTier

if TYPE_CHECKING:
    from polytrader.signals.polymarket.strategy_performance import StrategyPerformance
    from polytrader.risk.polymarket.edge_calculator import EdgeCalculation
    from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


class EnhancedEdgeCalculator:
    """Practical edge estimation with uncertainty quantification.
    
    Philosophy: Conservative estimates > Optimistic estimates
    Better to undersize with real edge than oversize with imaginary edge.
    """
    
    def __init__(
        self,
        min_edge_threshold: float = 0.02,
        cost_model: Optional[ExecutionCostModel] = None,
        bayesian_calibrator: Optional[BayesianEdgeCalibrator] = None,
        base_calculator: Optional[EdgeCalculator] = None,
        enable_bayesian_shrinkage: Optional[bool] = None,
        efficient_regime_factor: float = 0.5,
        semi_efficient_regime_factor: float = 0.75,
    ):
        """Initialize enhanced edge calculator.

        Args:
            min_edge_threshold: Minimum edge to consider (default 2%).
            cost_model: Cost model (creates default if None).
            bayesian_calibrator: Bayesian calibrator (creates default if None).
            base_calculator: Base edge calculator (creates default if None).
            enable_bayesian_shrinkage: Enable Bayesian shrinkage (reads from KellyConfig if None).
            efficient_regime_factor: Multiplier for edge in efficient/bot-dominated markets (default 0.5).
            semi_efficient_regime_factor: Multiplier for edge in semi-efficient markets (default 0.75).
        """
        self.min_edge_threshold = min_edge_threshold
        self.cost_model = cost_model or ExecutionCostModel()
        self.bayesian_calibrator = bayesian_calibrator or BayesianEdgeCalibrator()
        self.base_calculator = base_calculator or EdgeCalculator(min_edge_threshold)

        # Read from KellyConfig if not explicitly passed (lazy import to avoid circular dep)
        if enable_bayesian_shrinkage is not None:
            self.enable_bayesian_shrinkage = enable_bayesian_shrinkage
        else:
            from polytrader.risk.polymarket.kelly.config import KellyConfig
            self.enable_bayesian_shrinkage = KellyConfig().enable_bayesian_shrinkage
        
        # Regime adjustment factors (for efficient/semi-efficient markets)
        self.efficient_regime_factor = efficient_regime_factor
        self.semi_efficient_regime_factor = semi_efficient_regime_factor
        
        # Historical edge tracking (for calibration)
        self._historical_edges: dict[str, HistoricalEdgeMetrics] = {}

    def calculate_edge(
        self,
        strategy_probability: float,
        market_price: Decimal,
        direction,  # SignalDirection
        min_edge_threshold: Optional[float] = None,
    ):
        """Calculate edge using base calculator (backward compatibility).

        Delegates to the underlying EdgeCalculator for basic edge calculation.
        For uncertainty-aware edge estimation, use estimate_edge_with_uncertainty().
        """
        return self.base_calculator.calculate_edge(
            strategy_probability=strategy_probability,
            market_price=market_price,
            direction=direction,
            min_edge_threshold=min_edge_threshold,
        )

    def calculate_binary_kelly_fraction(
        self,
        edge_calculation: "EdgeCalculation",
        direction: "SignalDirection",
    ) -> float:
        """Calculate Kelly fraction using base calculator (backward compatibility).

        Args:
            edge_calculation: Edge calculation result.
            direction: Signal direction.

        Returns:
            Kelly fraction [0.0, 1.0].
        """
        return self.base_calculator.calculate_binary_kelly_fraction(
            edge_calculation=edge_calculation,
            direction=direction,
        )

    def estimate_edge_with_uncertainty(
        self,
        strategy_name: str,
        strategy_probability: float,
        market_price: Decimal,
        context: EdgeContext,
        order_size: Optional[Decimal] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
    ) -> EdgeEstimate:
        """Estimate edge with confidence intervals and adjustments.
        
        Steps:
        1. Calculate raw edge (strategy_prob - market_price)
        2. Adjust for historical performance (Bayesian calibration)
        3. Adjust for costs (spread, fees, slippage)
        4. Adjust for regime (liquidity tier, volatility, time to close)
        5. Quantify uncertainty (confidence intervals)
        6. Apply safety haircut (conservative estimate)
        
        Args:
            strategy_name: Name of strategy generating signal.
            strategy_probability: Strategy's estimated probability [0.0, 1.0].
            market_price: Current market price [0.0, 1.0].
            context: Edge estimation context.
            order_size: Optional order size for cost estimation.
            orderbook: Optional orderbook snapshot.
        
        Returns:
            EdgeEstimate with lower bound, mean, upper bound.
        """
        warnings = []
        
        # Step 1: Calculate raw edge
        raw_edge = strategy_probability - float(market_price)
        
        logger.debug(
            "raw_edge_calculated",
            strategy=strategy_name,
            strategy_prob=f"{strategy_probability:.4f}",
            market_price=f"{float(market_price):.4f}",
            raw_edge=f"{raw_edge:.4f}",
        )
        
        # Step 2: Bayesian calibration (adjust for sample size)
        calibrated, sample_size = self._calibrate_for_sample_size(
            strategy_name=strategy_name,
            raw_edge=raw_edge,
            historical_performance=context.historical_performance,
            regime=context.regime,
        )
        
        if sample_size < 10:
            warnings.append("very_small_sample_size")
        elif sample_size < 50:
            warnings.append("small_sample_size")
        
        # Step 3: Estimate and adjust for costs
        cost_adjustment = Decimal("0")
        if order_size is not None and order_size > 0:
            cost_estimate = self.estimate_costs(
                market=context.market,
                order_size=order_size,
                entry_price=market_price,
                liquidity_tier=context.liquidity_tier,
                orderbook=orderbook,
            )
            
            # Convert cost to edge adjustment (cost per dollar invested)
            if order_size > 0:
                cost_adjustment = cost_estimate.breakdown.total_cost / order_size
            
            warnings.extend(cost_estimate.warnings)
            
            # Warning if costs eat too much edge
            if raw_edge > 0:
                cost_ratio = float(cost_adjustment) / raw_edge
                if cost_ratio > 0.5:
                    warnings.append("costs_exceed_50pct_of_edge")
        
        # Step 4: Regime-based adjustment
        regime_adj = self.adjust_for_regime(
            raw_edge=calibrated.calibrated_edge,
            market=context.market,
            context=context,
        )
        
        if regime_adj.adjustment_factor < 1.0:
            warnings.append(f"regime_adjustment: {regime_adj.reasoning}")
        
        # Calculate adjusted edge
        edge_after_calibration = calibrated.calibrated_edge
        edge_after_costs = edge_after_calibration - float(cost_adjustment)
        adjusted_edge = edge_after_costs * regime_adj.adjustment_factor
        
        # Step 5: Quantify uncertainty and calculate bounds
        # Use Bayesian uncertainty plus regime uncertainty
        base_uncertainty = calibrated.uncertainty
        
        # Add regime uncertainty if in uncertain regime
        regime_uncertainty = 0.0
        if context.volatility > 0.1:  # High volatility
            regime_uncertainty += 0.05
        if context.recent_bot_activity > 0.7:  # High bot activity
            regime_uncertainty += 0.1
        if context.liquidity_tier in [LiquidityTier.LOW, LiquidityTier.FILTER]:
            regime_uncertainty += 0.05
        
        total_uncertainty = (base_uncertainty ** 2 + regime_uncertainty ** 2) ** 0.5
        
        # Calculate confidence intervals (conservative)
        # Use adjusted edge as mean
        margin = 1.96 * total_uncertainty  # 95% CI
        lower_bound = adjusted_edge - margin
        upper_bound = adjusted_edge + margin
        confidence_width = upper_bound - lower_bound
        
        # Step 6: Calculate confidence score
        # Higher sample size, lower uncertainty, better liquidity = higher confidence
        confidence_score = self._calculate_confidence_score(
            sample_size=sample_size,
            uncertainty=total_uncertainty,
            context=context,
        )
        
        if confidence_score < 0.5:
            warnings.append("low_confidence_in_estimate")
        
        # Create result
        result = EdgeEstimate(
            raw_edge=raw_edge,
            adjusted_edge=adjusted_edge,
            lower_bound_95pct=lower_bound,
            mean=adjusted_edge,
            upper_bound_95pct=upper_bound,
            confidence_width=confidence_width,
            cost_adjustment=cost_adjustment,
            regime_adjustment=regime_adj.adjustment_factor,
            sample_adjustment=calibrated.shrinkage_factor,
            sample_size=sample_size,
            confidence_score=confidence_score,
            warnings=warnings,
        )
        
        logger.info(
            "edge_estimate_complete",
            strategy=strategy_name,
            raw_edge=f"{raw_edge:.4f}",
            adjusted_edge=f"{adjusted_edge:.4f}",
            lower_bound=f"{lower_bound:.4f}",
            upper_bound=f"{upper_bound:.4f}",
            confidence=f"{confidence_score:.2f}",
            sample_size=sample_size,
        )
        
        return result
    
    def estimate_costs(
        self,
        market: Market,
        order_size: Decimal,
        entry_price: Decimal,
        liquidity_tier: LiquidityTier,
        orderbook: Optional[OrderbookSnapshot] = None,
        holding_time: Optional[timedelta] = None,
    ) -> CostEstimate:
        """Estimate total execution costs.
        
        Components:
        - Bid-ask spread cost (based on current spread)
        - Slippage (based on order size vs liquidity)
        - Fees (Polymarket: ~2% on profits)
        - Opportunity cost (time to execution)
        
        Args:
            market: Market to trade.
            order_size: Order size in dollars.
            entry_price: Entry price.
            liquidity_tier: Liquidity tier.
            orderbook: Optional orderbook snapshot.
            holding_time: Expected holding period.
        
        Returns:
            Cost estimate with breakdown.
        """
        return self.cost_model.estimate_total_cost(
            market=market,
            order_size=order_size,
            entry_price=entry_price,
            holding_time=holding_time,
            orderbook=orderbook,
            liquidity_tier=liquidity_tier,
        )
    
    def adjust_for_regime(
        self,
        raw_edge: float,
        market: Market,
        context: EdgeContext,
    ) -> RegimeAdjustment:
        """Adjust edge based on market regime.
        
        Regimes matter:
        - HIGH liquidity + stable: edge is more reliable (1.0x)
        - LOW liquidity + volatile: edge is less reliable (0.5-0.7x)
        - Near expiry: edge can accelerate or collapse (0.7-1.2x)
        - High bot activity: edge likely overstated (0.5-0.8x)
        
        Args:
            raw_edge: Raw edge estimate.
            market: Market being analyzed.
            context: Edge context.
        
        Returns:
            RegimeAdjustment with factor and reasoning.
        """
        adjustment_factor = 1.0
        reasons = []
        
        # Liquidity tier adjustment
        if context.liquidity_tier == LiquidityTier.HIGH:
            adjustment_factor *= 1.0
        elif context.liquidity_tier == LiquidityTier.MEDIUM:
            adjustment_factor *= 0.9  # Single MEDIUM handling
            reasons.append("medium_liquidity")
        elif context.liquidity_tier == LiquidityTier.LOW:
            adjustment_factor *= 0.7
            reasons.append("low_liquidity")
        elif context.liquidity_tier == LiquidityTier.FILTER:
            adjustment_factor *= 0.5
            reasons.append("very_low_liquidity")
        
        # Bot activity adjustment
        if context.recent_bot_activity > 0.8:
            adjustment_factor *= 0.6
            reasons.append("very_high_bot_activity")
        elif context.recent_bot_activity > 0.6:
            adjustment_factor *= 0.75
            reasons.append("high_bot_activity")
        
        # Time to close adjustment
        hours_to_close = context.get_time_to_close_hours()
        if hours_to_close < 1:
            adjustment_factor *= 0.7
            reasons.append("closing_soon_(<1h)")
        elif hours_to_close < 6:
            adjustment_factor *= 0.85
            reasons.append("closing_today_(<6h)")
        elif hours_to_close > 168:  # > 1 week
            adjustment_factor *= 0.9
            reasons.append("long_time_to_close")
        
        # Volatility adjustment
        if context.volatility > 0.15:  # High volatility
            adjustment_factor *= 0.8
            reasons.append("high_volatility")
        elif context.volatility > 0.1:
            adjustment_factor *= 0.9
            reasons.append("elevated_volatility")

        # Agent 07 efficiency regime: reduce edge in efficient/bot-dominated markets
        if context.market_regime is not None:
            regime_lower = context.market_regime.lower()
            if regime_lower in ("efficient", "bot_dominated"):
                adjustment_factor *= self.efficient_regime_factor
                reasons.append(f"efficiency_regime_{regime_lower}")
            elif regime_lower == "semi_efficient":
                adjustment_factor *= self.semi_efficient_regime_factor
                reasons.append("efficiency_regime_semi_efficient")
        
        reasoning = ", ".join(reasons) if reasons else "normal_conditions"
        
        logger.debug(
            "regime_adjustment",
            market_id=market.id,
            adjustment_factor=f"{adjustment_factor:.2f}",
            reasoning=reasoning,
        )
        
        return RegimeAdjustment(
            regime=context.regime,
            adjustment_factor=adjustment_factor,
            reasoning=reasoning,
        )
    
    def _calibrate_for_sample_size(
        self,
        strategy_name: str,
        raw_edge: float,
        historical_performance: Optional[StrategyPerformance],
        regime: str,
    ) -> tuple:
        """Adjust edge based on sample size (Bayesian shrinkage).
        
        Args:
            strategy_name: Strategy name.
            raw_edge: Raw edge.
            historical_performance: Historical performance data.
            regime: Current regime.
        
        Returns:
            Tuple of (calibrated_edge, sample_size).
        """
        # Get sample size from performance data
        sample_size = 0
        if historical_performance:
            sample_size = historical_performance.total_trades

        # Skip Bayesian shrinkage if disabled (paper trading simplification)
        if not self.enable_bayesian_shrinkage:
            # Return raw edge without shrinkage
            from polytrader.risk.polymarket.edge_estimation_models import CalibratedEdge
            calibrated = CalibratedEdge(
                observed_edge=raw_edge,
                calibrated_edge=raw_edge,  # No shrinkage
                prior_edge=0.0,
                sample_size=sample_size,
                prior_strength=0.0,
                shrinkage_factor=0.0,  # No shrinkage applied
                uncertainty=0.1,  # Default low uncertainty
                confidence_intervals=(raw_edge - 0.1, raw_edge + 0.1),
            )
            logger.debug("bayesian_shrinkage_disabled", raw_edge=raw_edge)
            return calibrated, sample_size

        # Apply Bayesian calibration
        calibrated = self.bayesian_calibrator.calibrate_with_prior(
            observed_edge=raw_edge,
            sample_size=sample_size,
        )

        # Further adjust for regime-specific data if available
        if historical_performance and historical_performance.performance_by_condition:
            regime_data = historical_performance.performance_by_condition.get(regime)
            if regime_data:
                regime_sample = regime_data.get("trades", 0)
                regime_edge = None
                if regime_sample > 0:
                    regime_pnl = regime_data.get("pnl", 0.0)
                    # Rough edge estimate from PnL
                    regime_edge = regime_pnl / regime_sample if regime_sample > 0 else None

                if regime_edge is not None:
                    calibrated = self.bayesian_calibrator.adjust_for_regime_uncertainty(
                        calibrated=calibrated,
                        regime_sample_size=regime_sample,
                        regime_edge=regime_edge,
                    )

        return calibrated, sample_size
    
    def _calculate_confidence_score(
        self,
        sample_size: int,
        uncertainty: float,
        context: EdgeContext,
    ) -> float:
        """Calculate overall confidence score for edge estimate.
        
        Args:
            sample_size: Number of historical trades.
            uncertainty: Uncertainty estimate.
            context: Edge context.
        
        Returns:
            Confidence score (0.0-1.0).
        """
        # Component 1: Sample size confidence
        # Sigmoid function: approaches 1.0 as sample_size increases
        sample_confidence = min(1.0, sample_size / 100)
        
        # Component 2: Uncertainty confidence (inverse of uncertainty)
        uncertainty_confidence = max(0.0, 1.0 - uncertainty * 2)
        
        # Component 3: Liquidity confidence
        liquidity_scores = {
            LiquidityTier.HIGH: 1.0,
            LiquidityTier.MEDIUM: 0.9,
            LiquidityTier.LOW: 0.6,  # Single LOW entry
            LiquidityTier.FILTER: 0.2,
        }
        liquidity_confidence = liquidity_scores.get(context.liquidity_tier, 0.5)
        
        # Component 4: Bot activity confidence (inverse)
        bot_confidence = 1.0 - context.recent_bot_activity
        
        # Weighted average
        confidence = (
            0.4 * sample_confidence +
            0.3 * uncertainty_confidence +
            0.2 * liquidity_confidence +
            0.1 * bot_confidence
        )
        
        return max(0.0, min(1.0, confidence))
    
    def record_realized_edge(
        self,
        strategy_name: str,
        estimated_edge: float,
        realized_edge: float,
        regime: str,
    ) -> None:
        """Record realized edge for calibration tracking.
        
        This helps us track how well our edge estimates match reality.
        
        Args:
            strategy_name: Strategy name.
            estimated_edge: Edge we estimated before trade.
            realized_edge: Actual edge realized.
            regime: Market regime when trade occurred.
        """
        if strategy_name not in self._historical_edges:
            self._historical_edges[strategy_name] = HistoricalEdgeMetrics(
                strategy_name=strategy_name,
                num_trades=0,
                mean_realized_edge=0.0,
                std_realized_edge=0.0,
                mean_estimated_edge=0.0,
                calibration_error=0.0,
                win_rate=0.0,
            )
        
        metrics = self._historical_edges[strategy_name]
        
        # Update counts
        n = metrics.num_trades
        metrics.num_trades = n + 1
        
        # Update running statistics (Welford's online algorithm)
        delta = realized_edge - metrics.mean_realized_edge
        metrics.mean_realized_edge += delta / metrics.num_trades
        
        delta_est = estimated_edge - metrics.mean_estimated_edge
        metrics.mean_estimated_edge += delta_est / metrics.num_trades
        
        # Update calibration error
        error = estimated_edge - realized_edge
        delta_error = error - metrics.calibration_error
        metrics.calibration_error += delta_error / metrics.num_trades
        
        # Update regime-specific stats
        if regime not in metrics.edge_by_regime:
            metrics.edge_by_regime[regime] = realized_edge
            metrics.sample_by_regime[regime] = 1
        else:
            regime_n = metrics.sample_by_regime[regime]
            old_mean = metrics.edge_by_regime[regime]
            new_mean = old_mean + (realized_edge - old_mean) / (regime_n + 1)
            metrics.edge_by_regime[regime] = new_mean
            metrics.sample_by_regime[regime] = regime_n + 1
        
        logger.debug(
            "realized_edge_recorded",
            strategy=strategy_name,
            estimated=f"{estimated_edge:.4f}",
            realized=f"{realized_edge:.4f}",
            calibration_error=f"{metrics.calibration_error:.4f}",
            regime=regime,
        )
    
    def get_historical_metrics(
        self, strategy_name: str
    ) -> Optional[HistoricalEdgeMetrics]:
        """Get historical edge metrics for a strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Historical metrics or None if not found.
        """
        return self._historical_edges.get(strategy_name)

    def get_efficiency_regime_metrics(
        self, strategy_name: str
    ) -> dict[str, dict]:
        """Get realized edge and sample size by Agent 07 efficiency regime (eff_* keys).
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Dict mapping regime key (e.g. eff_inefficient) to {edge, sample_size}.
        """
        metrics = self._historical_edges.get(strategy_name)
        if not metrics:
            return {}
        result = {}
        for regime_key, edge in metrics.edge_by_regime.items():
            if regime_key.startswith("eff_"):
                result[regime_key] = {
                    "realized_edge": edge,
                    "sample_size": metrics.sample_by_regime.get(regime_key, 0),
                }
        return result
