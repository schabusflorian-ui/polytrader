"""
Integration layer between enhanced edge estimation and Kelly engine.

This module provides helper functions and adapters to integrate the new
edge estimation system with the existing Kelly bet sizing engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext, EdgeEstimate
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.liquidity_tiers import (
    LiquidityTier,
    LiquidityTierClassifier,
    LiquidityTierConfig,
)
from polytrader.signals.polymarket.strategy_performance import (
    StrategyPerformanceTracker,
)

logger = get_logger(__name__)


class EdgeEstimationIntegration:
    """Integration layer for edge estimation in Kelly engine.
    
    Provides convenience methods for the Kelly engine to use enhanced
    edge estimation with minimal code changes.
    """
    
    def __init__(
        self,
        edge_calculator: Optional[EnhancedEdgeCalculator] = None,
        performance_tracker: Optional[StrategyPerformanceTracker] = None,
    ):
        """Initialize integration layer.
        
        Args:
            edge_calculator: Enhanced edge calculator (creates default if None).
            performance_tracker: Performance tracker for historical data.
        """
        self.edge_calculator = edge_calculator or EnhancedEdgeCalculator()
        self.performance_tracker = performance_tracker
        self.liquidity_classifier = LiquidityTierClassifier(LiquidityTierConfig())
    
    def estimate_edge_for_bet(
        self,
        strategy_name: str,
        strategy_probability: float,
        market: Market,
        entry_price: Decimal,
        order_size: Optional[Decimal] = None,
        orderbook: Optional[OrderbookSnapshot] = None,
        regime: str = "normal",
        recent_bot_activity: float = 0.0,
        volatility: float = 0.0,
        efficiency_score: Optional[float] = None,
        market_regime: Optional[str] = None,
    ) -> EdgeEstimate:
        """Estimate edge for a bet with full uncertainty quantification.
        
        This is the main entry point for the Kelly engine to get edge estimates.
        
        Args:
            strategy_name: Strategy generating the signal.
            strategy_probability: Strategy's estimated win probability.
            market: Market to trade.
            entry_price: Entry price.
            order_size: Optional order size for cost estimation.
            orderbook: Optional orderbook snapshot.
            regime: Current market regime.
            recent_bot_activity: Bot activity score (0.0-1.0).
            volatility: Recent price volatility.
        
        Returns:
            EdgeEstimate with conservative, mean, and optimistic bounds.
        """
        # Build edge context
        context = self._build_edge_context(
            market=market,
            regime=regime,
            strategy_name=strategy_name,
            recent_bot_activity=recent_bot_activity,
            volatility=volatility,
            orderbook=orderbook,
            efficiency_score=efficiency_score,
            market_regime=market_regime,
        )
        
        # Get edge estimate
        edge_estimate = self.edge_calculator.estimate_edge_with_uncertainty(
            strategy_name=strategy_name,
            strategy_probability=strategy_probability,
            market_price=entry_price,
            context=context,
            order_size=order_size,
            orderbook=orderbook,
        )
        
        return edge_estimate
    
    def get_conservative_edge(
        self,
        strategy_name: str,
        strategy_probability: float,
        market: Market,
        entry_price: Decimal,
        **kwargs,
    ) -> float:
        """Get conservative edge estimate (lower bound) for Kelly sizing.
        
        This is the safest estimate to use for bet sizing.
        
        Args:
            strategy_name: Strategy name.
            strategy_probability: Strategy probability.
            market: Market.
            entry_price: Entry price.
            **kwargs: Additional arguments for estimate_edge_for_bet.
        
        Returns:
            Conservative edge (lower 95% bound).
        """
        edge_estimate = self.estimate_edge_for_bet(
            strategy_name=strategy_name,
            strategy_probability=strategy_probability,
            market=market,
            entry_price=entry_price,
            **kwargs,
        )
        
        return edge_estimate.lower_bound_95pct
    
    def should_trade_on_edge(
        self,
        edge_estimate: EdgeEstimate,
        min_edge: float = 0.02,
        min_confidence: float = 0.5,
    ) -> bool:
        """Determine if edge is reliable enough to trade on.
        
        Args:
            edge_estimate: Edge estimate.
            min_edge: Minimum edge threshold (default 2%).
            min_confidence: Minimum confidence score (default 0.5).
        
        Returns:
            True if edge is reliable enough for trading.
        """
        # Check conservative estimate
        if not edge_estimate.should_trade(min_edge):
            logger.debug(
                "edge_too_small",
                conservative_edge=f"{edge_estimate.lower_bound_95pct:.4f}",
                threshold=min_edge,
            )
            return False
        
        # Check confidence
        if not edge_estimate.is_reliable(min_confidence):
            logger.debug(
                "edge_not_reliable",
                confidence=f"{edge_estimate.confidence_score:.2f}",
                threshold=min_confidence,
            )
            return False
        
        return True
    
    def adjust_kelly_for_edge_uncertainty(
        self,
        kelly_fraction: float,
        edge_estimate: EdgeEstimate,
        max_adjustment: float = 0.5,
    ) -> float:
        """Adjust Kelly fraction based on edge uncertainty.
        
        Higher uncertainty = more aggressive reduction.
        
        Args:
            kelly_fraction: Original Kelly fraction.
            edge_estimate: Edge estimate with uncertainty.
            max_adjustment: Maximum reduction factor (default 0.5 = 50% reduction).
        
        Returns:
            Adjusted Kelly fraction.
        """
        if edge_estimate.confidence_width <= 0 or edge_estimate.mean <= 0:
            return kelly_fraction
        
        # Uncertainty penalty: reduce Kelly based on width of CI relative to mean
        uncertainty_ratio = edge_estimate.confidence_width / abs(edge_estimate.mean)
        uncertainty_penalty = min(max_adjustment, uncertainty_ratio * 0.5)
        
        adjusted_kelly = kelly_fraction * (1.0 - uncertainty_penalty)
        
        logger.debug(
            "kelly_adjusted_for_uncertainty",
            original_kelly=f"{kelly_fraction:.4f}",
            adjusted_kelly=f"{adjusted_kelly:.4f}",
            uncertainty_penalty=f"{uncertainty_penalty:.2%}",
        )
        
        return adjusted_kelly
    
    def record_bet_outcome(
        self,
        strategy_name: str,
        estimated_edge: float,
        realized_pnl: float,
        position_size: float,
        regime: str,
        market_regime: Optional[str] = None,
        efficiency_score: Optional[float] = None,
    ) -> None:
        """Record bet outcome for edge calibration tracking.
        
        This helps improve future edge estimates by tracking accuracy.
        When market_regime (Agent 07) is provided, outcomes are also recorded
        by efficiency regime for threshold/priority recalibration.
        
        Args:
            strategy_name: Strategy that generated the bet.
            estimated_edge: Edge we estimated before trade.
            realized_pnl: Actual P&L from trade.
            position_size: Size of position.
            regime: Market regime when trade occurred (e.g. normal, volatile).
            market_regime: Agent 07 MarketRegime (inefficient, efficient, bot_dominated).
            efficiency_score: Agent 07 efficiency score (0.0-1.0) for bucketing.
        """
        # Calculate realized edge from P&L
        if position_size > 0:
            realized_edge = realized_pnl / position_size
        else:
            realized_edge = 0.0
        
        # Record for calibration (existing regime)
        self.edge_calculator.record_realized_edge(
            strategy_name=strategy_name,
            estimated_edge=estimated_edge,
            realized_edge=realized_edge,
            regime=regime,
        )

        # Record by Agent 07 efficiency regime for threshold/priority learning
        if market_regime is not None:
            eff_regime_key = f"eff_{market_regime.lower()}"
            self.edge_calculator.record_realized_edge(
                strategy_name=strategy_name,
                estimated_edge=estimated_edge,
                realized_edge=realized_edge,
                regime=eff_regime_key,
            )
        
        logger.debug(
            "bet_outcome_recorded",
            strategy=strategy_name,
            estimated_edge=f"{estimated_edge:.4f}",
            realized_edge=f"{realized_edge:.4f}",
            regime=regime,
            market_regime=market_regime,
            efficiency_score=efficiency_score,
        )
    
    def _build_edge_context(
        self,
        market: Market,
        regime: str,
        strategy_name: str,
        recent_bot_activity: float,
        volatility: float,
        orderbook: Optional[OrderbookSnapshot],
        efficiency_score: Optional[float] = None,
        market_regime: Optional[str] = None,
    ) -> EdgeContext:
        """Build EdgeContext from available information.
        
        Args:
            market: Market.
            regime: Current regime.
            strategy_name: Strategy name.
            recent_bot_activity: Bot activity score.
            volatility: Volatility.
            orderbook: Optional orderbook.
        
        Returns:
            EdgeContext for edge estimation.
        """
        # Classify liquidity tier
        liquidity_tier = self.liquidity_classifier.classify_market(market)
        
        # Get historical performance
        historical_performance = None
        if self.performance_tracker:
            historical_performance = self.performance_tracker.get_performance(
                strategy_name
            )
        
        # Calculate time to close
        time_to_close_hours = None
        if market.end_date:
            from datetime import datetime, timezone
            seconds_to_close = (market.end_date - datetime.now(timezone.utc)).total_seconds()
            time_to_close_hours = max(0.0, seconds_to_close / 3600)
        
        # Extract bid/ask from orderbook if available
        bid_price = None
        ask_price = None
        orderbook_depth = None
        if orderbook:
            bid_price = orderbook.best_bid
            ask_price = orderbook.best_ask
            # Sum up orderbook depth
            if orderbook.bids:
                orderbook_depth = sum(Decimal(str(b.size)) for b in orderbook.bids)
        
        context = EdgeContext(
            market=market,
            liquidity_tier=liquidity_tier,
            historical_performance=historical_performance,
            regime=regime,
            recent_bot_activity=recent_bot_activity,
            time_to_close_hours=time_to_close_hours,
            orderbook_depth=orderbook_depth,
            bid_price=bid_price,
            ask_price=ask_price,
            volatility=volatility,
            efficiency_score=efficiency_score,
            market_regime=market_regime,
        )
        
        return context

    def suggest_efficiency_threshold_recalibration(
        self, strategy_name: str, min_sample_per_regime: int = 20
    ) -> dict:
        """Suggest efficiency threshold/priority recalibration from outcome-by-regime data.
        
        Uses realized edge and sample size in eff_inefficient, eff_efficient, eff_bot_dominated
        to suggest whether to tighten or loosen efficiency_threshold (e.g. 0.7) and
        bot thresholds (e.g. 0.6).
        
        Args:
            strategy_name: Strategy to analyze.
            min_sample_per_regime: Minimum samples before suggesting (default 20).
        
        Returns:
            Dict with by_regime stats, suggested_threshold_reasoning, suggested_priority_note.
        """
        metrics = self.edge_calculator.get_efficiency_regime_metrics(strategy_name)
        if not metrics:
            return {
                "by_regime": {},
                "suggested_threshold_reasoning": "No efficiency-regime outcomes recorded yet.",
                "suggested_priority_note": None,
            }
        # Build summary
        inefficient = metrics.get("eff_inefficient", {})
        efficient = metrics.get("eff_efficient", {})
        bot = metrics.get("eff_bot_dominated", {})
        semi = metrics.get("eff_semi_efficient", {})

        reasoning_parts = []
        if inefficient.get("sample_size", 0) >= min_sample_per_regime:
            reasoning_parts.append(
                f"INEFFICIENT: realized_edge={inefficient.get('realized_edge', 0):.4f} "
                f"(n={inefficient.get('sample_size', 0)})"
            )
        if efficient.get("sample_size", 0) >= min_sample_per_regime:
            reasoning_parts.append(
                f"EFFICIENT: realized_edge={efficient.get('realized_edge', 0):.4f} "
                f"(n={efficient.get('sample_size', 0)})"
            )
        if bot.get("sample_size", 0) >= min_sample_per_regime:
            reasoning_parts.append(
                f"BOT_DOMINATED: realized_edge={bot.get('realized_edge', 0):.4f} "
                f"(n={bot.get('sample_size', 0)})"
            )

        suggested = (
            "Consider keeping efficiency_threshold 0.6-0.7; lower if INEFFICIENT edge is strong "
            "and EFFICIENT edge is weak; raise if EFFICIENT outcomes are acceptable."
            if reasoning_parts
            else "Insufficient samples per regime for recalibration."
        )
        priority_note = (
            "Weight priority by realized edge in eff_inefficient vs eff_semi_efficient."
            if (inefficient.get("sample_size", 0) or semi.get("sample_size", 0)) >= min_sample_per_regime
            else None
        )

        return {
            "by_regime": metrics,
            "suggested_threshold_reasoning": suggested,
            "suggested_priority_note": priority_note,
        }


def create_edge_integration(
    performance_tracker: Optional[StrategyPerformanceTracker] = None,
) -> EdgeEstimationIntegration:
    """Factory function to create edge estimation integration.
    
    Args:
        performance_tracker: Optional performance tracker.
    
    Returns:
        EdgeEstimationIntegration instance.
    """
    return EdgeEstimationIntegration(performance_tracker=performance_tracker)
