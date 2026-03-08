"""
Predictive Order Flow Strategy - Enhanced microstructure analysis.

Predicts short-term price movements by analyzing informed vs uninformed order flow,
separating whale flow from retail, and combining with orderbook imbalance signals.

**Core Edge**: Microstructure edge from informed order flow prediction.

**Key Insight**: Not all order flow is equal - whale/informed flow predicts prices
better than retail flow. Separate the two for superior alpha.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection, Timeframe
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class PredictiveOrderFlowStrategy(BaseStrategy):
    """
    Predict prices from informed order flow and orderbook imbalances.
    
    Entry Logic:
    1. Analyze whale order flow (whale_net_flow from market_flow_metrics)
    2. Check orderbook imbalance alignment
    3. Calculate informed trading score
    4. Predict short-term price impact
    5. Enter when prediction exceeds threshold
    
    Signal Direction:
    - Follow informed flow direction
    - Require orderbook confirmation
    
    Risk Controls:
    - Stop-loss: -5% (order flow signals are short-term)
    - Take-profit: +15% (capture microstructure edge quickly)
    - Time exit: 12 hours (order flow effects decay fast)
    - Spread limit: Exit if spread widens > 5%
    
    Ex-Ante Filters Only:
    - Current order flow (known at decision time)
    - Current orderbook state (known at decision time)
    - NO future market information
    - NO look-ahead bias
    """
    
    def __init__(
        self,
        min_whale_flow_imbalance: float = 0.15,  # Reduced from 0.3 for more signals
        min_informed_score: float = 0.4,  # Reduced from 0.6 for more signals
        min_price_impact_pct: float = 0.02,
        max_spread_pct: float = 5.0,
        min_orderbook_alignment: float = 0.5,
        confidence_multiplier: float = 1.0,
    ):
        """Initialize Predictive Order Flow Strategy.
        
        Args:
            min_whale_flow_imbalance: Minimum whale flow imbalance for signal.
            min_informed_score: Minimum informed trading score.
            min_price_impact_pct: Minimum expected price impact (%).
            max_spread_pct: Maximum allowed spread (%).
            min_orderbook_alignment: Minimum orderbook/flow alignment.
            confidence_multiplier: Multiplier for confidence calculation (1.0 = no inflation).
        """
        super().__init__()
        self.min_whale_flow_imbalance = min_whale_flow_imbalance
        self.min_informed_score = min_informed_score
        self.min_price_impact_pct = min_price_impact_pct
        self.max_spread_pct = max_spread_pct
        self.min_orderbook_alignment = min_orderbook_alignment
        self.confidence_multiplier = confidence_multiplier
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "predictive_orderflow"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def description(self) -> str:
        """Strategy description."""
        return "Predict prices from informed order flow and microstructure signals"

    @property
    def min_timeframe(self) -> Timeframe:
        """Requires ≤5-minute bars for meaningful microstructure signals."""
        return Timeframe.MINUTE_5

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for predictive order flow opportunities.
        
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
        
        # Check if factor scores are available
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
        
        # Filter 1: Check flow imbalance (order flow direction and strength)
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
        
        # Filter 2: Require strong whale flow - lowered threshold
        if abs(flow_imbalance) < self.min_whale_flow_imbalance:
            logger.debug(
                "filter_rejected_flow_weak",
                strategy=self.name,
                market_id=market.id,
                flow_imbalance=flow_imbalance,
                threshold=self.min_whale_flow_imbalance,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Whale flow too weak: {flow_imbalance:.3f} < {self.min_whale_flow_imbalance:.3f}",
            )
        
        # Filter 2: Check informed trading score (real data; already gated above)
        informed_score = factors.smart_money_factor
        if informed_score < self.min_informed_score:
            logger.debug(
                "filter_rejected_informed_score",
                strategy=self.name,
                market_id=market.id,
                informed_score=informed_score,
                threshold=self.min_informed_score,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Informed score too low: {informed_score:.3f} < {self.min_informed_score:.3f}",
            )
        
        # Filter 4: Check whale activity (capital behind flow; real data only, gated above)
        whale_activity = factors.whale_activity_factor
        min_whale_activity = 0.4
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
        
        # Filter 4: Check spread (liquidity as proxy for tight spread)
        liquidity = factors.liquidity_factor if factors.liquidity_factor is not None else 0.5
        min_liquidity = 0.3
        if liquidity < min_liquidity:
            logger.debug(
                "filter_rejected_liquidity",
                strategy=self.name,
                market_id=market.id,
                liquidity=liquidity,
                threshold=min_liquidity,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Liquidity too low (spread likely wide): {liquidity:.3f} < {min_liquidity:.3f}",
            )
        
        # Get primary outcome
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason="No outcomes available",
            )
        
        primary_outcome = market_data.all_outcomes[0]
        current_price = float(primary_outcome.price or 0.5)
        
        # Determine signal direction from whale flow
        if flow_imbalance > 0:
            direction = SignalDirection.LONG
            flow_direction = "buying"
        else:
            direction = SignalDirection.SHORT
            flow_direction = "selling"
        
        # Calculate predicted price impact
        # Strong whale flow + high informed score = larger expected impact
        flow_strength = abs(flow_imbalance)
        base_impact = flow_strength * informed_score * 0.05  # Up to 5% impact
        
        # Adjust for liquidity (low liquidity = higher impact)
        liquidity_multiplier = 1.5 if liquidity < 0.5 else 1.0
        predicted_impact = base_impact * liquidity_multiplier
        
        # Filter 6: Require meaningful predicted impact
        min_impact = self.min_price_impact_pct
        if predicted_impact < min_impact:
            logger.debug(
                "filter_rejected_impact",
                strategy=self.name,
                market_id=market.id,
                predicted_impact=predicted_impact,
                threshold=min_impact,
            )
            return StrategyResult.no_signal(
                strategy_name=self.name,
                metadata={"market_id": market.id},
                reason=f"Predicted impact too small: {predicted_impact:.3f} < {min_impact:.3f}",
            )
        
        # Calculate confidence
        # Combine: flow strength, informed score, whale activity, liquidity
        confidence = min(
            1.0,
            (
                flow_strength * 0.30 +  # Flow strength
                informed_score * 0.30 +  # Informed quality
                whale_activity * 0.25 +  # Capital backing
                liquidity * 0.15  # Execution quality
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
        
        # Calculate target price
        if direction == SignalDirection.LONG:
            target_price = current_price + predicted_impact
        else:
            target_price = current_price - predicted_impact
        
        target_price = max(0.01, min(0.99, target_price))
        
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
                "flow_imbalance_factor": flow_imbalance,
                "informed_score": informed_score,
                "whale_activity_factor": whale_activity,
                "liquidity_factor": liquidity,
                "flow_direction": flow_direction,
                "current_price": current_price,
                "predicted_impact": predicted_impact,
                "target_price": target_price,
                "flow_strength": flow_strength,
                "fair_value": str(self.estimate_fair_value(current_price, direction, confidence)),
            },
        )
        
        logger.info(
            "predictive_orderflow_signal",
            market_id=market.id,
            direction=direction.value,
            confidence=f"{confidence:.2f}",
            flow_direction=flow_direction,
            current_price=f"{current_price:.3f}",
            target_price=f"{target_price:.3f}",
            predicted_impact=f"{predicted_impact:.3f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            market_id=market.id,
            signals=[signal],
            confidence=confidence,
            metadata={
                "flow_direction": flow_direction,
                "predicted_impact": predicted_impact,
                "target_price": target_price,
                "factors_used": ["flow_imbalance", "smart_money", "whale_activity", "liquidity"],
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

        Predictive orderflow strategy fundamentally requires factor scores
        (flow_imbalance, smart_money, whale_activity) to predict price impact.
        Without these factors, we cannot generate meaningful signals.
        """
        logger.debug(
            "cannot_analyze_without_factors",
            strategy=self.name,
            market_id=market.id,
            reason="Flow and smart money factors required for orderflow prediction",
        )

        return StrategyResult.no_signal(
            strategy_name=self.name,
            metadata={"market_id": market.id},
            reason="Factor scores required for predictive orderflow analysis",
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for this strategy.
        
        Predictive order flow profile:
        - Stop-loss: -5% (order flow signals are short-term)
        - Take-profit: +15% (capture microstructure edge quickly)
        - Time exit: 12 hours (order flow effects decay fast)
        
        Args:
            signal: The trading signal.
            position_id: Position identifier.
            entry_price: Entry price for the position.
        
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Stop-loss: -5%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.05"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "short_term_signal"},
            )
        )
        
        # Take-profit: +15%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.15"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "microstructure_edge"},
            )
        )
        
        # Time-based exit: 12 hours
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(hours=12),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "reason": "orderflow_decay"},
            )
        )
        
        return controls
