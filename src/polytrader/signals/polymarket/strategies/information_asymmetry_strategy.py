"""
Information Asymmetry Detection Strategy.

Detects when informed traders (whales/profitable traders) take positions that
diverge from market consensus, indicating information asymmetry. Signals when
smart money positioning suggests the market has not yet priced in information.

**Core Edge**: Early information detection before market prices it in.

**Key Insight**: When whales accumulate positions AGAINST market consensus,
they likely have superior information or analysis.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class InformationAsymmetryStrategy(BaseStrategy):
    """
    Detect information asymmetry between smart money and market prices.
    
    Entry Logic:
    1. Identify whale positioning using factor scores
    2. Calculate weighted average of whale positions
    3. Compare to current market price
    4. Signal when divergence > threshold (information asymmetry exists)
    
    Signal Direction:
    - LONG if whales are more bullish than market price suggests
    - SHORT if whales are more bearish than market price suggests
    
    Risk Controls:
    - Stop-loss: -10% (information takes time to price in)
    - Take-profit: +25% (information asymmetry can be significant)
    - Time exit: 2 days (information gets reflected relatively quickly)
    
    Ex-Ante Filters Only:
    - Current liquidity (known at decision time)
    - Current volume (known at decision time)
    - Market quality factor (from current data)
    - NO historical performance filters
    - NO look-ahead bias
    """
    
    def __init__(
        self,
        min_whale_count: int = 3,
        min_whale_position: float = 10000.0,
        divergence_threshold: float = 0.05,
        min_quality_factor: float = 0.5,
        min_smart_money_factor: float = 0.6,
        confidence_multiplier: float = 1.3,
    ):
        """Initialize Information Asymmetry Strategy.
        
        Args:
            min_whale_count: Minimum number of whales required for signal.
            min_whale_position: Minimum whale position size ($).
            divergence_threshold: Minimum divergence between whale position and price.
            min_quality_factor: Minimum market quality to avoid manipulation.
            min_smart_money_factor: Minimum smart money factor score.
            confidence_multiplier: Multiplier for confidence calculation.
        """
        super().__init__()
        self.min_whale_count = min_whale_count
        self.min_whale_position = min_whale_position
        self.divergence_threshold = divergence_threshold
        self.min_quality_factor = min_quality_factor
        self.min_smart_money_factor = min_smart_money_factor
        self.confidence_multiplier = confidence_multiplier
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "information_asymmetry"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def description(self) -> str:
        """Strategy description."""
        return "Detect information before it's priced in by analyzing smart money positioning"
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for information asymmetry.
        
        Args:
            market: Market to analyze.
            market_data: Market data bundle.
            context: Strategy context (includes factor scores).
        
        Returns:
            Strategy result with signals and metadata.
        """
        # Enhanced logging for diagnostics
        logger.debug(
            "analyzing_market",
            strategy=self.name,
            market_id=market.id,
            has_factor_scores=context.factor_scores is not None,
        )
        
        # Data-quality gate: require factor scores; do not signal on missing data
        if not context.factor_scores:
            logger.debug(
                "no_factor_scores_available",
                strategy=self.name,
                market_id=market.id,
            )
            return self._analyze_without_factors(market, market_data, context)
        
        factors = context.factor_scores
        
        # Data-quality gate: do not signal when critical factors are missing (avoid fallback-only signals)
        if factors.smart_money_factor is None or factors.whale_activity_factor is None:
            logger.debug(
                "enhanced_factors_unavailable",
                strategy=self.name,
                market_id=market.id,
                smart_money_present=factors.smart_money_factor is not None,
                whale_activity_present=factors.whale_activity_factor is not None,
            )
            return StrategyResult.no_signal(
                reason="Enhanced factors unavailable (smart_money/whale_activity NULL — 0.03% data coverage)",
                strategy_name=self.name,
                metadata={"market_id": market.id, "gate": "enhanced_factors_unavailable"},
            )
        
        # Filter 1: Check smart money factor (whale presence)
        smart_money = factors.smart_money_factor
        if smart_money < self.min_smart_money_factor:
            logger.debug(
                "filter_rejected_smart_money",
                strategy=self.name,
                market_id=market.id,
                smart_money=smart_money,
                threshold=self.min_smart_money_factor,
            )
            return StrategyResult.no_signal(
                reason=f"Smart money factor too low: {smart_money:.3f} < {self.min_smart_money_factor:.3f}",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        # Filter 2: Check market quality (avoid manipulated markets) - optional
        quality = factors.quality_factor if factors.quality_factor is not None else 0.7
        if quality < self.min_quality_factor:
            logger.debug(
                "filter_rejected_quality",
                strategy=self.name,
                market_id=market.id,
                quality=quality,
                threshold=self.min_quality_factor,
            )
            return StrategyResult.no_signal(
                reason=f"Market quality too low: {quality:.3f} < {self.min_quality_factor:.3f}",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        # Filter 3: Check whale activity level (real data only; already gated above)
        whale_activity = factors.whale_activity_factor
        min_whale_activity = 0.5
        if whale_activity < min_whale_activity:
            logger.debug(
                "filter_rejected_whale_activity",
                strategy=self.name,
                market_id=market.id,
                whale_activity=whale_activity,
                threshold=min_whale_activity,
            )
            return StrategyResult.no_signal(
                reason=f"Whale activity too low: {whale_activity:.3f} < {min_whale_activity:.3f}",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        # Get primary outcome and current price
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                reason="No outcomes available",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        primary_outcome = market_data.all_outcomes[0]
        current_price = float(primary_outcome.price or 0.5)
        
        # Calculate whale positioning signal
        # Use flow_imbalance_factor as proxy for whale positioning direction
        if factors.flow_imbalance_factor is None:
            # If no flow data, use smart_money_factor to infer positioning
            # High smart_money_factor + low price = information asymmetry (bullish)
            # High smart_money_factor + high price = information asymmetry (bearish)
            whale_implied_probability = self._infer_whale_positioning(
                factors.smart_money_factor,
                factors.whale_activity_factor,
                current_price
            )
        else:
            # Use flow imbalance to determine whale positioning
            # Positive flow = whales buying = higher probability
            # Negative flow = whales selling = lower probability
            flow_adjustment = factors.flow_imbalance_factor * 0.15
            whale_implied_probability = current_price + flow_adjustment
            whale_implied_probability = max(0.05, min(0.95, whale_implied_probability))
        
        # Calculate divergence between whale positioning and market price
        divergence = whale_implied_probability - current_price
        abs_divergence = abs(divergence)
        
        # Filter 4: Check if divergence is significant enough
        if abs_divergence < self.divergence_threshold:
            return StrategyResult.no_signal(
                reason=f"Divergence too small: {abs_divergence:.3f}",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        # Determine signal direction
        if divergence > 0:
            # Whales more bullish than market price
            direction = SignalDirection.LONG
        else:
            # Whales more bearish than market price
            direction = SignalDirection.SHORT
        
        # Calculate confidence
        # Factors: divergence strength, smart money quality, whale activity
        confidence = min(
            1.0,
            (
                (abs_divergence / 0.15) * 0.4 +  # Divergence strength (normalized)
                smart_money * 0.35 +  # Smart money quality
                whale_activity * 0.25  # Whale activity level
            ) * self.confidence_multiplier
        )
        # Boost confidence when both factors are strong (real data) so aggregation weights this signal more
        if smart_money >= 0.7 and whale_activity >= 0.6:
            confidence = min(1.0, confidence * 1.1)
        
        min_confidence = 0.5
        if confidence < min_confidence:
            logger.debug(
                "filter_rejected_confidence",
                strategy=self.name,
                market_id=market.id,
                confidence=confidence,
                threshold=min_confidence,
            )
            return StrategyResult.no_signal(
                reason=f"Confidence too low: {confidence:.2f} < {min_confidence:.2f}",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,
            direction=direction,
            strength=confidence,
            timestamp=datetime.now(timezone.utc),
            source=self.name,
            metadata={
                "strategy": self.name,
                "smart_money_factor": factors.smart_money_factor,
                "whale_activity_factor": factors.whale_activity_factor,
                "quality_factor": factors.quality_factor,
                "flow_imbalance_factor": factors.flow_imbalance_factor,
                "current_price": current_price,
                "whale_implied_probability": whale_implied_probability,
                "divergence": divergence,
                "abs_divergence": abs_divergence,
                "fair_value": str(self.estimate_fair_value(current_price, direction, confidence)),
            },
        )
        
        logger.info(
            "information_asymmetry_signal",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            divergence=f"{divergence:.3f}",
            current_price=f"{current_price:.3f}",
            whale_probability=f"{whale_implied_probability:.3f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={},
            metadata={
                "market_id": market.id,
                "divergence": divergence,
                "whale_implied_probability": whale_implied_probability,
                "current_price": current_price,
                "factors_used": ["smart_money", "whale_activity", "quality", "flow_imbalance"],
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def _infer_whale_positioning(
        self,
        smart_money_factor: float,
        whale_activity_factor: float,
        current_price: float,
    ) -> float:
        """Infer whale positioning when flow data is not available.
        
        Args:
            smart_money_factor: Smart money factor score (0-1).
            whale_activity_factor: Whale activity factor score (0-1).
            current_price: Current market price.
        
        Returns:
            Inferred probability that whales believe in.
        """
        # If high smart money presence and price is low, whales likely bullish
        # If high smart money presence and price is high, whales likely bearish
        # Use activity level to determine how much to adjust
        
        # Base adjustment on smart money quality
        base_adjustment = (smart_money_factor - 0.5) * whale_activity_factor * 0.2
        
        # If price already extreme, assume whales are on the opposite side
        # (contrarian positioning)
        if current_price > 0.7:
            # Price high, whales likely think it's overpriced
            adjustment = -abs(base_adjustment)
        elif current_price < 0.3:
            # Price low, whales likely think it's underpriced
            adjustment = abs(base_adjustment)
        else:
            # Mid-range price, use momentum
            adjustment = base_adjustment
        
        whale_probability = current_price + adjustment
        return max(0.05, min(0.95, whale_probability))
    
    def _analyze_without_factors(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Fallback analysis when factor scores are not available.
        
        Uses price data and basic market metrics only.
        """
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                reason="No outcomes available",
                strategy_name=self.name,
                metadata={"market_id": market.id},
            )
        
        primary_outcome = market_data.all_outcomes[0]
        current_price = float(primary_outcome.price or 0.5)
        
        # Without factor scores, we can't detect information asymmetry
        # Return no signal but log that we tried
        logger.debug(
            "cannot_analyze_without_factors",
            strategy=self.name,
            market_id=market.id,
            current_price=current_price,
        )
        
        return StrategyResult.no_signal(
            reason="Factor scores required for information asymmetry detection",
            strategy_name=self.name,
            metadata={"market_id": market.id},
        )
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for this strategy.
        
        Information strategy profile:
        - Stop-loss: -10% (information takes time to price in)
        - Take-profit: +25% (information asymmetry can be significant)
        - Time exit: 2 days (information gets reflected relatively quickly)
        
        Args:
            signal: The trading signal.
            position_id: Position identifier.
            entry_price: Entry price for the position.
        
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Stop-loss: -10%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.10"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "information_takes_time"},
            )
        )
        
        # Take-profit: +25%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.25"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "information_asymmetry_significant"},
            )
        )
        
        # Time-based exit: 2 days
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=2),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "information_decay"},
            )
        )
        
        return controls
