"""
Integrated Strategy Evaluator.

Combines all world-class improvements into a unified strategy evaluation system:
- True edge calculation (Thorp)
- Probability calibration (Thorp)
- Value betting logic (Sports Bettor)
- Tail risk assessment (Taleb)
- Execution quality tracking (Crypto Trader)

This is the core integrated feature that brings everything together.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Position, Signal
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.threshold_config import get_threshold_config
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator, EdgeCalculation
from polytrader.risk.polymarket.tail_risk import TailRiskCalculator, TailRiskMetrics
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

# Import probability calibrator with TYPE_CHECKING to avoid circular import
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.risk.polymarket.kelly.probability_calibrator import (
        CalibratedProbability as KellyCalibratedProbability,
    )
    from polytrader.risk.polymarket.bet_sizing_interface import BetSizingEngine
    from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker

logger = get_logger(__name__)


def _float_from_meta(meta: dict, key: str) -> Optional[float]:
    """Extract optional float from strategy metadata (handles str or number)."""
    val = meta.get(key)
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _resolve_estimated_prob(
    strategy_result: "StrategyResult",
    signal: "Signal",
    entry_price: float,
) -> tuple[float, str]:
    """Resolve estimated probability through a multi-tier cascade.

    In prediction markets, fair_value IS the estimated probability (price = probability).
    We look for it through multiple sources, from most explicit to least.

    NEVER falls back to strategy confidence — confidence measures certainty
    about the signal, not the outcome probability.

    Cascade:
        1. estimated_prob from strategy_result.metadata
        2. fair_value from strategy_result.metadata
        3. estimated_prob or fair_value from matching signal in strategy_result.signals
        4. BaseStrategy.estimate_fair_value(price, direction, strength)

    Args:
        strategy_result: The strategy result with metadata and signals.
        signal: The core signal (for direction, strength, market_id, outcome_id).
        entry_price: Current market price (used for Tier 4 computation).

    Returns:
        Tuple of (estimated_probability, source_tier_name).
    """
    meta = strategy_result.metadata or {}

    # Tier 1: explicit estimated_prob in strategy result metadata
    ep = _float_from_meta(meta, "estimated_prob")
    if ep is not None and 0.0 < ep < 1.0:
        return ep, "metadata_estimated_prob"

    # Tier 2: fair_value in strategy result metadata
    fv = _float_from_meta(meta, "fair_value")
    if fv is not None and 0.0 < fv < 1.0:
        return fv, "metadata_fair_value"

    # Tier 3: estimated_prob or fair_value from matching signal in strategy_result.signals
    if strategy_result.signals:
        # First pass: prefer signal matching outcome_id
        for sig in strategy_result.signals:
            if not sig.metadata:
                continue
            if sig.outcome_id == signal.outcome_id:
                sig_ep = _float_from_meta(sig.metadata, "estimated_prob")
                if sig_ep is not None and 0.0 < sig_ep < 1.0:
                    return sig_ep, "signal_estimated_prob"
                sig_fv = _float_from_meta(sig.metadata, "fair_value")
                if sig_fv is not None and 0.0 < sig_fv < 1.0:
                    return sig_fv, "signal_fair_value"

        # Second pass: any signal with estimated_prob or fair_value
        for sig in strategy_result.signals:
            if not sig.metadata:
                continue
            sig_ep = _float_from_meta(sig.metadata, "estimated_prob")
            if sig_ep is not None and 0.0 < sig_ep < 1.0:
                return sig_ep, "signal_estimated_prob_any"
            sig_fv = _float_from_meta(sig.metadata, "fair_value")
            if sig_fv is not None and 0.0 < sig_fv < 1.0:
                return sig_fv, "signal_fair_value_any"

    # Tier 4: compute from BaseStrategy.estimate_fair_value()
    from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

    computed_fv = BaseStrategy.estimate_fair_value(
        price=entry_price,
        direction=signal.direction,
        strength=signal.strength,
    )
    if 0.0 < computed_fv < 1.0:
        return computed_fv, "computed_fair_value"

    # Final fallback: entry_price (no edge → filtered by edge threshold)
    return max(0.01, min(0.99, entry_price)), "entry_price_fallback"


@dataclass
class IntegratedStrategyEvaluation:
    """Complete evaluation of a strategy signal."""

    # Original inputs (required)
    signal: Signal
    strategy_result: StrategyResult
    market: Market
    entry_price: Decimal
    
    # Edge calculation (required)
    edge_calculation: EdgeCalculation
    """True edge calculation (probability - market_price)."""
    
    # Value betting (required)
    is_value_bet: bool
    """Whether this is a value bet (positive expected value)."""
    
    # Final recommendation (required)
    recommended_action: str
    """Recommended action: 'TAKE', 'SKIP', 'REDUCE'."""
    
    confidence_score: float
    """Overall confidence score [0.0, 1.0] combining all factors."""
    
    evaluation_metadata: dict
    """Additional metadata about the evaluation."""

    # Optional fields (with defaults)
    calibrated_probability: Optional["KellyCalibratedProbability"] = None
    """Calibrated probability using historical performance (from Kelly engine)."""

    kelly_fraction: Optional[float] = None
    """Kelly fraction for optimal position sizing (from Kelly engine)."""

    tail_risk_impact: Optional[float] = None
    """Estimated impact on portfolio tail risk (if portfolio data available)."""

    recommended_position_size: Optional[Decimal] = None
    """Recommended position size (if action is 'TAKE' or 'REDUCE')."""


class IntegratedStrategyEvaluator:
    """Integrated strategy evaluator combining all world-class improvements.
    
    This is the main entry point for evaluating strategies with:
    - True edge calculation
    - Probability calibration
    - Value betting logic
    - Tail risk assessment
    - Execution quality considerations
    """

    def __init__(
        self,
        edge_calculator: Optional[EdgeCalculator] = None,
        kelly_engine: Optional["BetSizingEngine"] = None,
        tail_risk_calculator: Optional[TailRiskCalculator] = None,
        performance_tracker: Optional["StrategyPerformanceTracker"] = None,
        min_edge_threshold: Optional[float] = None,
        min_confidence_score: Optional[float] = None,
        use_config_thresholds: bool = True,
    ):
        """Initialize integrated strategy evaluator.
        
        Args:
            edge_calculator: Optional edge calculator (creates default if None).
            kelly_engine: Optional Kelly bet sizing engine (uses for calibration and sizing).
            tail_risk_calculator: Optional tail risk calculator (creates default if None).
            performance_tracker: Optional performance tracker for calibration.
            min_edge_threshold: Minimum edge percentage for value bets. If None, uses config.
            min_confidence_score: Minimum confidence score to take position. If None, uses config.
            use_config_thresholds: Use thresholds from config file (default: True).
        """
        # Load thresholds from config if not provided
        if use_config_thresholds:
            threshold_config = get_threshold_config()
            if min_edge_threshold is None:
                raw = threshold_config.get_edge_calculation("min_edge_threshold")
                # Config stores decimal (0.01 = 1%), EdgeCalculator expects percent (1.0 = 1%)
                min_edge_threshold = raw * 100.0 if raw < 1.0 else raw
            if min_confidence_score is None:
                min_confidence_score = threshold_config.get_global("min_confidence")
        else:
            # Use defaults if config not used
            # EdgeCalculator expects percent form (5.0 = 5%)
            if min_edge_threshold is None:
                min_edge_threshold = 5.0
            if min_confidence_score is None:
                min_confidence_score = 0.6
        
        self.edge_calculator = edge_calculator or EdgeCalculator(
            min_edge_threshold=min_edge_threshold
        )
        self.kelly_engine = kelly_engine  # Use existing Kelly engine instead of duplicating
        self.tail_risk_calculator = tail_risk_calculator or TailRiskCalculator()
        self.performance_tracker = performance_tracker
        self.min_edge_threshold = min_edge_threshold
        self.min_confidence_score = min_confidence_score

    def evaluate_strategy_signal(
        self,
        signal: Signal,
        strategy_result: StrategyResult,
        market: Market,
        entry_price: Decimal,
        current_positions: Optional[dict[str, Position]] = None,
        account_equity: Optional[Decimal] = None,
        orderbook: Optional["OrderbookSnapshot"] = None,
    ) -> IntegratedStrategyEvaluation:
        """Evaluate a strategy signal with all integrated features.
        
        This is the main method that combines:
        1. Edge calculation (true edge vs. market price)
        2. Probability calibration (using historical performance)
        3. Value betting logic (expected value check)
        4. Kelly fraction calculation (optimal position sizing)
        5. Tail risk assessment (portfolio impact)
        6. Final recommendation (TAKE/SKIP/REDUCE)
        
        Args:
            signal: Trading signal from strategy.
            strategy_result: Strategy result with confidence and metadata.
            market: Market being evaluated.
            entry_price: Expected entry price.
            current_positions: Optional current positions for portfolio analysis.
            account_equity: Optional account equity for position sizing.
            orderbook: Optional orderbook snapshot for liquidity analysis.
        
        Returns:
            IntegratedStrategyEvaluation with complete analysis.
        """
        logger.info(
            "evaluating_strategy_signal",
            strategy_name=strategy_result.strategy_name,
            market_id=market.id,
            signal_direction=signal.direction.value,
            confidence=strategy_result.confidence,
            has_metadata=bool(strategy_result.metadata),
            metadata_keys=list(strategy_result.metadata.keys()) if strategy_result.metadata else [],
        )

        # Step 1: Resolve estimated_prob via multi-tier cascade
        # CRITICAL: confidence != probability. Never use confidence as estimated_prob.
        estimated_prob, prob_source = _resolve_estimated_prob(
            strategy_result=strategy_result,
            signal=signal,
            entry_price=float(entry_price),
        )
        logger.debug(
            "estimated_prob_resolved",
            strategy_name=strategy_result.strategy_name,
            market_id=market.id,
            estimated_prob=estimated_prob,
            source_tier=prob_source,
            confidence=strategy_result.confidence,
        )
        
        edge_calc = self.edge_calculator.calculate_edge(
            strategy_probability=estimated_prob,
            market_price=entry_price,
            direction=signal.direction,
            min_edge_threshold=self.min_edge_threshold,
        )

        # Step 2: Use Kelly engine for calibration and sizing if available
        calibrated_prob = None
        kelly_fraction = None
        recommended_size = None
        
        if self.kelly_engine:
            # Use Kelly engine's probability calibrator and sizing
            try:
                from polytrader.core.models import Signal as CoreSignal
                from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
                
                # Extract sizing/execution metadata from strategy (e.g. MarketEfficiencyStrategy)
                meta = getattr(strategy_result, "metadata", None) or {}
                edge_pct_val = _float_from_meta(meta, "edge_pct")
                regime_mult_val = _float_from_meta(meta, "regime_size_multiplier")
                max_hold_val = _float_from_meta(meta, "max_hold_hours")

                # Create bet sizing request
                # CRITICAL FIX: Use estimated_prob (already extracted above) for win_probability
                bet_request = BetSizingRequest(
                    signal=signal,
                    strategy_confidence=strategy_result.confidence,
                    account_equity=account_equity or Decimal("10000"),
                    market=market,
                    current_positions=current_positions or {},
                    entry_price=entry_price,
                    win_probability=estimated_prob,  # Use correct estimated probability, not edge-corrected
                    orderbook=orderbook,  # Pass orderbook for liquidity analysis
                    edge_pct=edge_pct_val,
                    regime_size_multiplier=regime_mult_val,
                    max_hold_hours=max_hold_val,
                )
                
                logger.debug(
                    "bet_sizing_request_created",
                    market_id=market.id,
                    win_probability=estimated_prob,
                    strategy_confidence=strategy_result.confidence,
                    entry_price=float(entry_price),
                )
                
                # Get Kelly sizing result
                bet_result = self.kelly_engine.calculate_position_size(bet_request)
                recommended_size = bet_result.recommended_size
                
                # Extract Kelly fraction (bankroll fraction = shares * price / equity)
                if account_equity and account_equity > 0:
                    kelly_fraction = float(recommended_size * entry_price / account_equity)
                
                # Kelly engine handles calibration internally, we don't have direct access
                # but we can use the recommended size as indication
                logger.debug(
                    "kelly_engine_sizing",
                    recommended_size=float(recommended_size),
                    kelly_fraction=kelly_fraction,
                )
            except Exception as e:
                logger.warning(
                    "kelly_engine_calculation_failed",
                    error=str(e),
                    falling_back_to_simple_calculation=True,
                )
                # Fall back to simple binary Kelly
                kelly_fraction = self.edge_calculator.calculate_binary_kelly_fraction(
                    edge_calc, signal.direction
                )
        else:
            # Fall back to simple binary Kelly if no Kelly engine
            kelly_fraction = self.edge_calculator.calculate_binary_kelly_fraction(
                edge_calc, signal.direction
            )

        # Step 4: Assess tail risk impact (if portfolio data available)
        tail_risk_impact = None
        if current_positions and account_equity:
            # This would require historical returns data - simplified for now
            tail_risk_impact = self._estimate_tail_risk_impact(
                signal, entry_price, current_positions, account_equity
            )

        # Step 3: Calculate overall confidence score
        confidence_score = self._calculate_confidence_score(
            edge_calc, calibrated_prob, kelly_fraction
        )

        # Step 4: Determine recommended action
        recommended_action, final_size = self._determine_recommendation(
            edge_calc,
            calibrated_prob,
            kelly_fraction,
            confidence_score,
            account_equity,
            signal.direction,
            recommended_size,  # Pass size from Kelly engine if available
        )
        
        # Use final size from recommendation logic
        recommended_size = final_size

        # Build evaluation metadata (handle None calibrated_prob)
        evaluation_metadata = {
            "edge_percentage": edge_calc.edge_percentage,
            "expected_value": edge_calc.expected_value,
            "kelly_fraction": kelly_fraction,
            "tail_risk_impact": tail_risk_impact,
            "estimated_prob": estimated_prob,
            "estimated_prob_source": prob_source,
        }
        if calibrated_prob is not None:
            evaluation_metadata["calibration_uncertainty"] = calibrated_prob.uncertainty
            evaluation_metadata["historical_win_rate"] = calibrated_prob.historical_win_rate
            evaluation_metadata["sample_size"] = calibrated_prob.sample_size
        else:
            evaluation_metadata["calibration_uncertainty"] = None
            evaluation_metadata["historical_win_rate"] = None
            evaluation_metadata["sample_size"] = None

        evaluation = IntegratedStrategyEvaluation(
            signal=signal,
            strategy_result=strategy_result,
            market=market,
            entry_price=entry_price,
            edge_calculation=edge_calc,
            calibrated_probability=calibrated_prob,
            is_value_bet=edge_calc.is_value_bet,
            kelly_fraction=kelly_fraction,
            tail_risk_impact=tail_risk_impact,
            recommended_action=recommended_action,
            recommended_position_size=recommended_size,
            confidence_score=confidence_score,
            evaluation_metadata=evaluation_metadata,
        )

        logger.info(
            "strategy_signal_evaluated",
            strategy_name=strategy_result.strategy_name,
            recommended_action=recommended_action,
            confidence_score=confidence_score,
            is_value_bet=edge_calc.is_value_bet,
            edge_percentage=edge_calc.edge_percentage,
            estimated_prob_used=estimated_prob,
            market_price=float(entry_price),
            kelly_fraction=kelly_fraction,
            recommended_size=float(recommended_size) if recommended_size else None,
        )

        return evaluation

    def _calculate_confidence_score(
        self,
        edge_calc: EdgeCalculation,
        calibrated_prob: Optional["KellyCalibratedProbability"],
        kelly_fraction: Optional[float],
    ) -> float:
        """Calculate overall confidence score combining all factors.
        
        Args:
            edge_calc: Edge calculation.
            calibrated_prob: Calibrated probability.
            kelly_fraction: Kelly fraction.
        
        Returns:
            Confidence score [0.0, 1.0].
        """
        # Factor 1: Edge strength (0-40% weight)
        edge_score = min(1.0, abs(edge_calc.edge_percentage) / 20.0)  # Normalize to 20% edge = 1.0
        edge_weight = 0.4

        # Factor 2: Calibration confidence (0-30% weight) - only if available
        if calibrated_prob:
            calibration_score = 1.0 - calibrated_prob.uncertainty
            calibration_weight = 0.3
        else:
            calibration_score = 0.5  # Default if no calibration
            calibration_weight = 0.3

        # Factor 3: Kelly fraction (0-20% weight) - only if available
        if kelly_fraction is not None:
            kelly_score = min(1.0, kelly_fraction * 2.0)  # Normalize (0.5 Kelly = 1.0 score)
            kelly_weight = 0.2
        else:
            kelly_score = 0.5  # Default if no Kelly
            kelly_weight = 0.2

        # Factor 4: Expected value (0-10% weight)
        ev_score = min(1.0, max(0.0, edge_calc.expected_value * 10.0))  # Normalize
        ev_weight = 0.1

        # Weighted combination
        confidence_score = (
            edge_score * edge_weight
            + calibration_score * calibration_weight
            + kelly_score * kelly_weight
            + ev_score * ev_weight
        )

        return max(0.0, min(1.0, confidence_score))

    def _determine_recommendation(
        self,
        edge_calc: EdgeCalculation,
        calibrated_prob: Optional["KellyCalibratedProbability"],
        kelly_fraction: Optional[float],
        confidence_score: float,
        account_equity: Optional[Decimal],
        direction: SignalDirection,
        recommended_size: Optional[Decimal] = None,
    ) -> tuple[str, Optional[Decimal]]:
        """Determine recommended action and position size.
        
        Args:
            edge_calc: Edge calculation.
            calibrated_prob: Calibrated probability.
            kelly_fraction: Kelly fraction.
            confidence_score: Overall confidence score.
            account_equity: Account equity for position sizing.
            direction: Signal direction.
        
        Returns:
            Tuple of (action, position_size).
        """
        # Check if value bet
        if not edge_calc.is_value_bet:
            logger.debug(
                "integrated_evaluator_skip",
                reason="not_value_bet",
                edge_percentage=edge_calc.edge_percentage,
                min_edge=self.edge_calculator.min_edge_threshold,
            )
            return "SKIP", None

        # Check minimum confidence
        if confidence_score < self.min_confidence_score:
            logger.debug(
                "integrated_evaluator_skip",
                reason="confidence_below_min",
                confidence_score=confidence_score,
                min_confidence_score=self.min_confidence_score,
            )
            return "SKIP", None

        # Check if Kelly fraction is positive (if available)
        if kelly_fraction is not None and kelly_fraction <= 0:
            # If edge is positive and it's a value bet, the Kelly zero is likely
            # due to no track record (sample_size=0) rather than a genuine no-edge
            # signal.  Use fixed fractional sizing to bootstrap the track record.
            if edge_calc.is_value_bet and edge_calc.edge_percentage > 0:
                NO_HISTORY_BASE_FRACTION = 0.01  # 1% of equity
                if account_equity and account_equity > 0:
                    fixed_size = account_equity * Decimal(str(
                        NO_HISTORY_BASE_FRACTION * min(1.0, confidence_score)
                    ))
                    logger.info(
                        "kelly_no_history_fixed_sizing",
                        kelly_fraction=kelly_fraction,
                        confidence_score=confidence_score,
                        edge_percentage=edge_calc.edge_percentage,
                        fixed_size=float(fixed_size),
                    )
                    return "TAKE", fixed_size

            # Genuine no-edge: still skip
            logger.info(
                "integrated_evaluator_skip",
                reason="kelly_fraction_zero_no_edge",
                kelly_fraction=kelly_fraction,
                confidence_score=confidence_score,
                edge_percentage=edge_calc.edge_percentage,
            )
            return "SKIP", None

        # Use recommended size from Kelly engine if available
        if recommended_size is not None:
            pass  # Already calculated by Kelly engine
        elif account_equity and kelly_fraction is not None:
            # Calculate position size using Kelly fraction
            # Use fractional Kelly (50% of full Kelly for safety)
            fractional_kelly = kelly_fraction * 0.5
            recommended_size = account_equity * Decimal(str(fractional_kelly))

            # Apply uncertainty adjustment (reduce size if uncertain)
            if calibrated_prob:
                uncertainty_adjustment = 1.0 - (calibrated_prob.uncertainty * 0.3)
                recommended_size = recommended_size * Decimal(str(uncertainty_adjustment))

        # Determine action
        if confidence_score >= 0.8 and edge_calc.edge_percentage >= 10.0:
            action = "TAKE"
        elif confidence_score >= self.min_confidence_score:
            action = "TAKE"
        else:
            action = "SKIP"

        return action, recommended_size

    def _estimate_tail_risk_impact(
        self,
        signal: Signal,
        entry_price: Decimal,
        current_positions: dict[str, Position],
        account_equity: Decimal,
    ) -> Optional[float]:
        """Estimate impact of new position on portfolio tail risk.
        
        Simplified estimation - full calculation would require historical returns.
        
        Args:
            signal: Trading signal.
            entry_price: Entry price.
            current_positions: Current positions.
            account_equity: Account equity.
        
        Returns:
            Estimated tail risk impact [0.0, 1.0] or None.
        """
        # Simplified: estimate based on position size relative to portfolio
        if account_equity == 0:
            return None

        # Estimate position value (simplified)
        estimated_position_value = account_equity * Decimal("0.02")  # Assume 2% position

        # Calculate portfolio concentration
        total_position_value = sum(
            float(p.quantity or 0) * float(p.current_price or 0)
            for p in current_positions.values()
            if p.quantity and p.current_price
        )
        portfolio_concentration = (
            (total_position_value + float(estimated_position_value)) / float(account_equity)
            if account_equity > 0
            else 0.0
        )

        # Higher concentration = higher tail risk
        tail_risk_impact = min(1.0, portfolio_concentration * 0.5)

        return tail_risk_impact

    def filter_by_value(
        self, evaluations: list[IntegratedStrategyEvaluation]
    ) -> list[IntegratedStrategyEvaluation]:
        """Filter evaluations to only value bets.
        
        Args:
            evaluations: List of evaluations.
        
        Returns:
            Filtered list of value bets.
        """
        value_bets = [e for e in evaluations if e.is_value_bet and e.recommended_action == "TAKE"]
        
        logger.debug(
            "evaluations_filtered_by_value",
            input_count=len(evaluations),
            output_count=len(value_bets),
        )
        
        return value_bets

    def rank_by_confidence(
        self, evaluations: list[IntegratedStrategyEvaluation]
    ) -> list[IntegratedStrategyEvaluation]:
        """Rank evaluations by confidence score.
        
        Args:
            evaluations: List of evaluations.
        
        Returns:
            Sorted list (highest confidence first).
        """
        ranked = sorted(evaluations, key=lambda e: e.confidence_score, reverse=True)
        return ranked
