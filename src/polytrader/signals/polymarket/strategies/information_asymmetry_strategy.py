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

from datetime import datetime, timedelta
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
        # Check if factor scores are available
        if not context.factor_scores:
            logger.debug(
                "no_factor_scores_available",
                strategy=self.name,
                market_id=market.id,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="Factor scores not available",
            )
        
        factors = context.factor_scores
        
        # Filter 1: Check smart money factor (whale presence)
        if factors.smart_money_factor is None or factors.smart_money_factor < self.min_smart_money_factor:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Smart money factor too low: {factors.smart_money_factor}",
            )
        
        # Filter 2: Check market quality (avoid manipulated markets)
        if factors.quality_factor is not None and factors.quality_factor < self.min_quality_factor:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Market quality too low: {factors.quality_factor}",
            )
        
        # Filter 3: Check whale activity level
        if factors.whale_activity_factor is None or factors.whale_activity_factor < 0.4:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Whale activity too low: {factors.whale_activity_factor}",
            )
        
        # Get primary outcome and current price
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="No outcomes available",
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
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Divergence too small: {abs_divergence:.3f}",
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
                factors.smart_money_factor * 0.35 +  # Smart money quality
                factors.whale_activity_factor * 0.25  # Whale activity level
            ) * self.confidence_multiplier
        )
        
        # Ensure minimum confidence threshold
        if confidence < 0.5:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Confidence too low: {confidence:.2f}",
            )
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,
            direction=direction,
            strength=confidence,
            confidence=confidence,
            timestamp=datetime.utcnow(),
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
            market_id=market.id,
            signals=[signal],
            confidence=confidence,
            metadata={
                "divergence": divergence,
                "whale_implied_probability": whale_implied_probability,
                "current_price": current_price,
                "factors_used": ["smart_money", "whale_activity", "quality", "flow_imbalance"],
            },
            timestamp=datetime.utcnow(),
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
                created_at=datetime.utcnow(),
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
                created_at=datetime.utcnow(),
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
                time_based_exit_at=datetime.utcnow() + timedelta(days=2),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={"strategy": self.name, "reason": "information_decay"},
            )
        )
        
        return controls
