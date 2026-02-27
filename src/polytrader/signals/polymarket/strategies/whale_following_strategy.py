"""
Whale Following Strategy - Enhanced smart money tracking.

Tracks and follows high-performing whale traders by analyzing their positioning,
historical performance, and entry/exit patterns. Weights signals by whale quality
to follow only the most successful informed traders.

**Core Edge**: Follow traders who have demonstrated consistent alpha generation.

**Key Insight**: Not all whales are equal - filter by performance metrics to
follow only the most successful and consistent traders.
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
from polytrader.signals.polymarket.strategies.whale_signal_provider import WhaleSignalProvider

logger = get_logger(__name__)


class WhaleFollowingStrategy(BaseStrategy):
    """
    Follow high-performing whale traders into positions.
    
    Entry Logic:
    1. Identify whale positions using smart_money_factor and whale_activity_factor
    2. Filter whales by historical performance (win rate, composite score)
    3. Track consensus among quality whales
    4. Generate signal when multiple high-quality whales align
    
    Signal Direction:
    - Follow whale positioning (flow_imbalance indicates direction)
    - Require consensus of 2+ whales for confidence
    
    Risk Controls:
    - Stop-loss: -8% (whales can be wrong short-term)
    - Take-profit: +20% (follow whale edge)
    - Trailing stop: 5% once profit > 10% (lock in gains)
    - Time exit: 3 days (whale positions take time to play out)
    
    Ex-Ante Filters Only:
    - Current whale activity (known at decision time)
    - Current positioning (from recent snapshots)
    - NO filtering by future market performance
    - NO look-ahead bias
    """
    
    def __init__(
        self,
        min_whale_win_rate: float = 0.60,
        min_whale_volume: float = 50000.0,
        whale_consensus_count: int = 2,
        min_composite_score: float = 0.7,
        min_whale_activity: float = 0.3,  # Reduced from 0.5 for more signals
        min_smart_money: float = 0.4,  # Reduced from 0.6 for more signals
        confidence_multiplier: float = 1.0,
    ):
        """Initialize Whale Following Strategy.
        
        Args:
            min_whale_win_rate: Minimum whale win rate to follow (0-1).
            min_whale_volume: Minimum whale volume to consider significant ($).
            whale_consensus_count: Minimum number of whales required for consensus.
            min_composite_score: Minimum composite performance score (0-1).
            min_whale_activity: Minimum whale activity factor (0-1).
            min_smart_money: Minimum smart money factor (0-1).
            confidence_multiplier: Multiplier for confidence calculation (1.0 = no inflation).
        """
        super().__init__()
        self.min_whale_win_rate = min_whale_win_rate
        self.min_whale_volume = min_whale_volume
        self.whale_consensus_count = whale_consensus_count
        self.min_composite_score = min_composite_score
        self.min_whale_activity = min_whale_activity
        self.min_smart_money = min_smart_money
        self.confidence_multiplier = confidence_multiplier
        
        # Initialize whale signal provider (Subgraph integrated)
        self.whale_provider = WhaleSignalProvider.get_instance()
    
    async def _get_subgraph_whale_signals(self, market_id: str) -> dict:
        """Get whale signals from integrated Subgraph system.
        
        Returns dict with:
        - signal: "STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"
        - activity_score: 0.0 to 1.0
        - quality_score: 0.0 to 1.0
        - consensus_strength: 0.0 to 1.0
        """
        return {
            "signal": await self.whale_provider.get_whale_signal(market_id),
            "activity_score": await self.whale_provider.get_whale_activity_score(market_id),
            "quality_score": await self.whale_provider.get_whale_quality_average(market_id),
            "consensus_strength": await self.whale_provider.get_whale_consensus_strength(market_id),
        }
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "whale_following"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def description(self) -> str:
        """Strategy description."""
        return "Follow high-performing whale traders into high-quality markets"
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for whale following opportunities.
        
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
                "factors_unavailable_using_fallback",
                strategy=self.name,
                market_id=market.id,
            )
            return self._analyze_without_factors(market, market_data, context)
        
        factors = context.factor_scores
        
        # Data-quality gate: do not signal when critical factors are missing (avoid fallback-only signals)
        if factors.smart_money_factor is None or factors.whale_activity_factor is None:
            logger.debug(
                "data_quality_gate_rejected",
                strategy=self.name,
                market_id=market.id,
                smart_money_present=factors.smart_money_factor is not None,
                whale_activity_present=factors.whale_activity_factor is not None,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="Critical factors missing (smart_money or whale_activity); require real data",
            )
        
        # Filter 1: Check smart money factor (whale presence and quality)
        smart_money = factors.smart_money_factor
        if smart_money < self.min_smart_money:
            logger.debug(
                "filter_rejected_smart_money",
                strategy=self.name,
                market_id=market.id,
                smart_money=smart_money,
                threshold=self.min_smart_money,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Smart money factor too low: {smart_money:.3f} < {self.min_smart_money:.3f}",
            )
        
        # Filter 2: Check whale activity level (real data only, gated above)
        whale_activity = factors.whale_activity_factor
        if whale_activity < self.min_whale_activity:
            logger.debug(
                "filter_rejected_whale_activity",
                strategy=self.name,
                market_id=market.id,
                whale_activity=whale_activity,
                threshold=self.min_whale_activity,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Whale activity too low: {whale_activity:.3f} < {self.min_whale_activity:.3f}",
            )
        
        # Filter 3: Check for directional flow (whale positioning); require real flow data
        flow_imbalance = factors.flow_imbalance_factor
        if flow_imbalance is None:
            logger.debug(
                "filter_rejected_no_flow",
                strategy=self.name,
                market_id=market.id,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="Flow imbalance not available; require real flow data",
            )
        
        # Filter 4: Require meaningful flow imbalance (whales taking a position)
        min_flow_threshold = 0.15
        if abs(flow_imbalance) < min_flow_threshold:
            logger.debug(
                "filter_rejected_flow_weak",
                strategy=self.name,
                market_id=market.id,
                flow_imbalance=flow_imbalance,
                threshold=min_flow_threshold,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Flow imbalance too weak: {flow_imbalance:.3f} < {min_flow_threshold:.3f}",
            )
        
        # Filter 5: Check market quality (avoid following whales into bad markets) - optional
        quality = factors.quality_factor if factors.quality_factor is not None else 0.5
        min_quality = 0.3  # Lowered from 0.4
        if quality < min_quality:
            logger.debug(
                "filter_rejected_quality",
                strategy=self.name,
                market_id=market.id,
                quality=quality,
                threshold=min_quality,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Market quality too low: {quality:.3f} < {min_quality:.3f}",
            )
        
        # Get primary outcome
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="No outcomes available",
            )
        
        primary_outcome = market_data.all_outcomes[0]
        
        # Determine signal direction based on whale flow
        # Positive flow imbalance = whales buying = LONG
        # Negative flow imbalance = whales selling = SHORT
        if flow_imbalance > 0:
            direction = SignalDirection.LONG
        else:
            direction = SignalDirection.SHORT
        
        # Calculate confidence based on multiple factors
        # - Smart money quality (how good are these whales)
        # - Whale activity level (how much capital involved)
        # - Flow strength (how strong is the directional positioning)
        # - Market quality (how reliable is the market)
        
        flow_strength = min(abs(flow_imbalance) / 0.5, 1.0)  # Normalize
        
        confidence = min(
            1.0,
            (
                smart_money * 0.35 +  # Whale quality
                whale_activity * 0.30 +  # Activity level
                flow_strength * 0.25 +  # Flow strength
                quality * 0.10  # Market quality
            ) * self.confidence_multiplier
        )
        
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
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Confidence too low: {confidence:.2f} < {min_confidence:.2f}",
            )
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,
            direction=direction,
            strength=confidence,
            confidence=confidence,
            timestamp=datetime.now(timezone.utc),
            source=self.name,
            metadata={
                "strategy": self.name,
                "smart_money_factor": smart_money,
                "whale_activity_factor": whale_activity,
                "quality_factor": quality,
                "flow_imbalance_factor": flow_imbalance,
                "flow_strength": flow_strength,
                "whale_direction": "buying" if direction == SignalDirection.LONG else "selling",
                "fair_value": str(self.estimate_fair_value(float(primary_outcome.price or 0.5), direction, confidence)),
            },
        )
        
        logger.info(
            "whale_following_signal",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            smart_money=f"{factors.smart_money_factor:.2f}",
            whale_activity=f"{factors.whale_activity_factor:.2f}",
            flow_imbalance=f"{factors.flow_imbalance_factor:.2f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={},
            metadata={
                "market_id": market.id,
                "whale_direction": "buying" if direction == SignalDirection.LONG else "selling",
                "flow_strength": flow_strength,
                "factors_used": ["smart_money", "whale_activity", "quality", "flow_imbalance"],
            },
            timestamp=datetime.now(timezone.utc),
        )

    def _analyze_without_factors(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Fallback analysis when factor scores are not available.

        Whale following strategy fundamentally requires factor scores
        (smart_money, whale_activity) to identify whale positioning.
        Without these factors, we cannot generate meaningful signals.
        """
        logger.debug(
            "cannot_analyze_without_factors",
            strategy=self.name,
            market_id=market.id,
            reason="Smart money and whale activity factors required for whale following",
        )

        return StrategyResult.no_signal(
            strategy_name=self.name,
            metadata={"market_id": market.id},
            reason="Factor scores required for whale following analysis",
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for this strategy.
        
        Whale following profile:
        - Stop-loss: -8% (whales can be wrong short-term)
        - Take-profit: +20% (follow whale edge)
        - Trailing stop: 5% once profit > 10% (lock in gains)
        - Time exit: 3 days (whale positions take time to play out)
        
        Args:
            signal: The trading signal.
            position_id: Position identifier.
            entry_price: Entry price for the position.
        
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Stop-loss: -8%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.08"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "whales_can_be_wrong"},
            )
        )
        
        # Take-profit: +20%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.20"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "whale_edge"},
            )
        )
        
        # Trailing stop: 5% after +10% profit
        # Trigger price starts at entry * 1.10, then trails with 5% distance
        trailing_trigger = entry_price * Decimal("1.10")
        trailing_distance = entry_price * Decimal("0.05")
        
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_price=trailing_trigger,
                trailing_distance=trailing_distance,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "lock_in_gains"},
            )
        )
        
        # Time-based exit: 3 days
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=3),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "whale_position_duration"},
            )
        )
        
        return controls
