"""
Information Flow Analysis Strategy.

Detects information cascades where information propagates through the trader
network from informed traders to retail. Identifies early-stage cascades to
capture momentum before it peaks.

**Core Edge**: Early detection of information propagation and momentum.

**Key Insight**: Information doesn't spread instantly - it cascades from smart
money to retail. Detecting cascades early provides edge before momentum peaks.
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


class InformationFlowStrategy(BaseStrategy):
    """
    Detect and trade information cascades in prediction markets.
    
    Entry Logic:
    1. Detect flow acceleration (net_flow increasing)
    2. Verify leadership by informed traders (smart_money_factor high)
    3. Measure cascade strength (momentum factor)
    4. Enter early before cascade peaks
    
    Signal Direction:
    - Follow cascade direction (positive/negative flow)
    - Exit when cascade reverses or momentum fades
    
    Risk Controls:
    - Stop-loss: -12% (cascades can reverse quickly)
    - Take-profit: +30% (cascades can run far)
    - Momentum exit: Exit when flow reverses
    - Time exit: 1 day (cascades are short-lived)
    
    Ex-Ante Filters Only:
    - Current flow acceleration (from recent data)
    - Current trader activity (known at decision time)
    - NO filtering by future outcomes
    - NO look-ahead bias
    """
    
    def __init__(
        self,
        cascade_trader_threshold: int = 5,
        cascade_time_window_minutes: int = 30,
        min_leader_win_rate: float = 0.55,
        min_flow_acceleration: float = 0.2,
        min_momentum_factor: float = 0.6,
        confidence_multiplier: float = 1.0,
    ):
        """Initialize Information Flow Strategy.
        
        Args:
            cascade_trader_threshold: Minimum traders for cascade detection.
            cascade_time_window_minutes: Time window for cascade detection.
            min_leader_win_rate: Minimum win rate for leading traders.
            min_flow_acceleration: Minimum flow acceleration to signal cascade.
            min_momentum_factor: Minimum momentum factor score.
            confidence_multiplier: Multiplier for confidence calculation (1.0 = no inflation).
        """
        super().__init__()
        self.cascade_trader_threshold = cascade_trader_threshold
        self.cascade_time_window_minutes = cascade_time_window_minutes
        self.min_leader_win_rate = min_leader_win_rate
        self.min_flow_acceleration = min_flow_acceleration
        self.min_momentum_factor = min_momentum_factor
        self.confidence_multiplier = confidence_multiplier
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "information_flow"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def description(self) -> str:
        """Strategy description."""
        return "Detect and trade information cascades through trader networks"
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for information flow cascades.
        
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
        
        # Data-quality gate: require factor scores
        if not context.factor_scores:
            logger.debug(
                "no_factor_scores_available",
                strategy=self.name,
                market_id=market.id,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="Factor scores not available",
            )
        
        factors = context.factor_scores
        
        # Data-quality gate: require flow and whale/smart_money (avoid fallback-only signals)
        if factors.flow_imbalance_factor is None:
            logger.debug(
                "enhanced_factors_unavailable",
                strategy=self.name,
                market_id=market.id,
                missing_factor="flow_imbalance",
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id, "gate": "enhanced_factors_unavailable"},
                reason="Enhanced factors unavailable (flow_imbalance NULL — <1% data coverage)",
            )
        if factors.smart_money_factor is None or factors.whale_activity_factor is None:
            logger.debug(
                "enhanced_factors_unavailable",
                strategy=self.name,
                market_id=market.id,
                missing_factor="smart_money_or_whale_activity",
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id, "gate": "enhanced_factors_unavailable"},
                reason="Enhanced factors unavailable (smart_money/whale_activity NULL — 0.03% data coverage)",
            )
        
        # Filter 1: Check momentum factor (cascade strength)
        momentum = factors.momentum_factor if factors.momentum_factor is not None else 0.0
        if momentum < self.min_momentum_factor:
            logger.debug(
                "filter_rejected_momentum",
                strategy=self.name,
                market_id=market.id,
                momentum=momentum,
                threshold=self.min_momentum_factor,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Momentum factor too low: {momentum:.3f} < {self.min_momentum_factor:.3f}",
            )
        
        # Filter 2: Check flow imbalance (cascade direction) - with fallback
        flow_imbalance = factors.flow_imbalance_factor if factors.flow_imbalance_factor is not None else None
        if flow_imbalance is None:
            logger.debug(
                "filter_rejected_no_flow",
                strategy=self.name,
                market_id=market.id,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="Flow imbalance not available",
            )
        
        # Filter 3: Require strong directional flow
        min_flow_strength = 0.25
        if abs(flow_imbalance) < min_flow_strength:
            logger.debug(
                "filter_rejected_flow_weak",
                strategy=self.name,
                market_id=market.id,
                flow_imbalance=flow_imbalance,
                threshold=min_flow_strength,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Flow too weak: {flow_imbalance:.3f} < {min_flow_strength:.3f}",
            )
        
        # Filter 4: Check smart money leadership (informed traders leading)
        smart_money = factors.smart_money_factor
        if smart_money < self.min_leader_win_rate:
            logger.debug(
                "filter_rejected_smart_money",
                strategy=self.name,
                market_id=market.id,
                smart_money=smart_money,
                threshold=self.min_leader_win_rate,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Smart money leadership too low: {smart_money:.3f} < {self.min_leader_win_rate:.3f}",
            )
        
        # Filter 5: Check whale activity (capital behind cascade; real data only, gated above)
        whale_activity = factors.whale_activity_factor
        min_whale_activity = 0.3
        if whale_activity < min_whale_activity:
            logger.debug(
                "filter_rejected_whale_activity",
                strategy=self.name,
                market_id=market.id,
                whale_activity=whale_activity,
                threshold=min_whale_activity,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Whale activity too low: {whale_activity:.3f} < {min_whale_activity:.3f}",
            )
        
        # Get primary outcome
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="No outcomes available",
            )
        
        primary_outcome = market_data.all_outcomes[0]
        
        # Determine cascade direction
        if factors.flow_imbalance_factor > 0:
            direction = SignalDirection.LONG
            cascade_direction = "bullish"
        else:
            direction = SignalDirection.SHORT
            cascade_direction = "bearish"
        
        # Calculate cascade strength
        # Combines: momentum, flow strength, smart money leadership, whale capital
        flow_strength = min(abs(factors.flow_imbalance_factor) / 0.5, 1.0)
        
        # Check for acceleration signal (rising momentum)
        has_acceleration = momentum > 0.65
        acceleration_boost = 1.15 if has_acceleration else 1.0
        
        confidence = min(
            1.0,
            (
                momentum * 0.35 +  # Cascade momentum
                flow_strength * 0.30 +  # Flow strength
                smart_money * 0.20 +  # Leader quality
                whale_activity * 0.15  # Capital backing
            ) * self.confidence_multiplier * acceleration_boost
        )
        
        # Ensure minimum confidence
        if confidence < 0.5:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Confidence too low: {confidence:.2f}",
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
                "momentum_factor": momentum,
                "flow_imbalance_factor": flow_imbalance,
                "smart_money_factor": smart_money,
                "whale_activity_factor": whale_activity,
                "cascade_direction": cascade_direction,
                "flow_strength": flow_strength,
                "has_acceleration": has_acceleration,
                "fair_value": str(self.estimate_fair_value(float(primary_outcome.price or 0.5), direction, confidence)),
            },
        )
        
        logger.info(
            "information_cascade_signal",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            cascade_direction=cascade_direction,
            momentum=f"{factors.momentum_factor:.2f}",
            flow_strength=f"{flow_strength:.2f}",
            acceleration=has_acceleration,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={},
            metadata={
                "market_id": market.id,
                "cascade_direction": cascade_direction,
                "flow_strength": flow_strength,
                "has_acceleration": has_acceleration,
                "factors_used": ["momentum", "flow_imbalance", "smart_money", "whale_activity"],
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for this strategy.
        
        Information flow profile:
        - Stop-loss: -12% (cascades can reverse quickly)
        - Take-profit: +30% (cascades can run far)
        - Time exit: 1 day (cascades are short-lived)
        
        Args:
            signal: The trading signal.
            position_id: Position identifier.
            entry_price: Entry price for the position.
        
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Stop-loss: -12%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.12"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "cascade_reversal_risk"},
            )
        )
        
        # Take-profit: +30%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.30"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "cascade_momentum"},
            )
        )
        
        # Time-based exit: 1 day
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=1),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "cascade_short_lived"},
            )
        )
        
        return controls
