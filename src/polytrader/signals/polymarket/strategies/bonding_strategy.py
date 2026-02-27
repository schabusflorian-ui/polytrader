"""
Bonding Strategy - High-probability trades near market resolution.

Captures small but reliable profits from near-certain outcomes close to settlement.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class BondingStrategy(BaseStrategy):
    """
    High-probability trades near market resolution.
    
    Entry:
    - Markets within 6-24 hours of close
    - High-probability outcome (>90% or <10%)
    - Small edge available (0.5-2%)
    
    Exit:
    - Market resolves
    - Probability reverses (stop-loss)
    - Time: Hold to resolution
    
    Risk Controls:
    - Conservative sizing (high confidence needed)
    - Stop-loss: -2%
    - Take-profit: +1% (small but reliable)
    - Time constraint: 6-24 hours to close
    """

    # Thresholds
    MIN_PROBABILITY = 0.90  # 90% certainty required
    MAX_PROBABILITY = 0.10  # Or 10% (inverse)
    MIN_EDGE = 0.005  # 0.5% minimum edge
    MAX_EDGE = 0.02  # 2% maximum edge
    MIN_HOURS_TO_CLOSE = 6  # At least 6 hours
    MAX_HOURS_TO_CLOSE = 24  # At most 24 hours

    def __init__(
        self,
        min_probability: float = 0.90,
        max_probability: float = 0.10,
        min_edge: float = 0.005,
        max_edge: float = 0.02,
        min_hours_to_close: float = 6.0,
        max_hours_to_close: float = 24.0,
    ):
        """Initialize strategy.

        Args:
            min_probability: Minimum probability for "yes" outcome (default: 0.90).
            max_probability: Maximum probability for "no" outcome / inverse (default: 0.10).
            min_edge: Minimum edge required (default: 0.5%).
            max_edge: Maximum edge to accept (default: 2%).
            min_hours_to_close: Minimum hours to resolution (default: 6).
            max_hours_to_close: Maximum hours to resolution (default: 24).
        """
        self.min_probability = min_probability
        self.max_probability = max_probability
        self.min_edge = min_edge
        self.max_edge = max_edge
        self.min_hours_to_close = min_hours_to_close
        self.max_hours_to_close = max_hours_to_close

    @property
    def name(self) -> str:
        """Strategy name."""
        return "bonding_strategy"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    @property
    def description(self) -> str:
        """Strategy description."""
        return "Bonding strategy - high-probability near-settlement plays for consistent small returns"

    # Note: Strategy preferences removed - not required by base class

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for bonding opportunities (near-certain outcomes).

        Args:
            market: Market to analyze.
            market_data: Market data bundle.
            context: Strategy context.

        Returns:
            Strategy result with signals and metadata.
        """
        signals = []
        metadata = {}

        try:
            # Check time to close (bonding strategy requires end_date to work)
            if not market.end_date:
                # Skip gracefully - no signal without end_date (this strategy requires it)
                logger.debug("no_end_date_skipping", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"skipped": True, "reason": "no_end_date"},
                    metadata={"note": "bonding_strategy_requires_end_date"},
                    timestamp=datetime.now(timezone.utc),
                )

            reference_time = context.current_time or market_data.timestamp or datetime.now(timezone.utc)
            hours_to_close = (market.end_date - reference_time).total_seconds() / 3600
            metadata["hours_to_close"] = hours_to_close

            # Must be within time window
            if hours_to_close < self.min_hours_to_close or hours_to_close > self.max_hours_to_close:
                logger.debug(
                    "outside_time_window",
                    market_id=market.id,
                    hours_to_close=hours_to_close,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"outside_time_window": True, "hours_to_close": hours_to_close},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Get current price (from OHLCV or orderbook)
            current_price = None
            if market_data.orderbook and market_data.orderbook.midpoint:
                current_price = float(market_data.orderbook.midpoint)
            elif market_data.ohlcv_data is not None and len(market_data.ohlcv_data) > 0:
                current_price = float(market_data.ohlcv_data["close"].iloc[-1])

            if current_price is None:
                logger.debug("no_current_price", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_current_price"},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            metadata["current_price"] = current_price

            # Check if probability is extreme (near certain)
            is_high_prob = current_price >= self.min_probability
            is_low_prob = current_price <= (1.0 - self.min_probability)

            if not (is_high_prob or is_low_prob):
                logger.debug(
                    "probability_not_extreme",
                    market_id=market.id,
                    current_price=current_price,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"probability_not_extreme": True, "current_price": current_price},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate edge (simplified - in reality would need fundamental analysis)
            # For now, assume edge exists if price hasn't converged to 0.99/0.01
            if is_high_prob:
                edge = 0.99 - current_price  # How far from maximum
                direction = SignalDirection.LONG
            else:
                edge = current_price - 0.01  # How far from minimum
                direction = SignalDirection.SHORT

            metadata["edge"] = edge
            metadata["direction"] = direction.value

            # Check minimum edge
            if edge < self.min_edge:
                logger.debug(
                    "edge_too_small",
                    market_id=market.id,
                    edge=edge,
                    min_edge=self.min_edge,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"edge_too_small": True, "edge": edge},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Check maximum edge (too much edge = suspicious, might reverse)
            if edge > self.max_edge:
                logger.debug(
                    "edge_too_large",
                    market_id=market.id,
                    edge=edge,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"edge_suspicious": True, "edge": edge},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate confidence based on:
            # 1. How close to settlement (closer = higher confidence)
            # 2. How extreme the probability (more extreme = higher confidence)
            # 3. Edge size (moderate edge = higher confidence)
            time_score = 1.0 - (hours_to_close - self.MIN_HOURS_TO_CLOSE) / (
                self.MAX_HOURS_TO_CLOSE - self.MIN_HOURS_TO_CLOSE
            )
            prob_score = max(current_price, 1.0 - current_price)  # 0.9 to 1.0 range
            edge_score = min(1.0, edge / self.max_edge)  # Normalized edge

            confidence = (time_score * 0.4 + prob_score * 0.4 + edge_score * 0.2)

            # Generate signal for primary outcome
            outcome = market_data.all_outcomes[0] if market_data.all_outcomes else None
            if not outcome:
                logger.warning("no_outcome", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_outcome"},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=direction,
                strength=confidence,
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "current_price": current_price,
                    "edge": edge,
                    "hours_to_close": hours_to_close,
                    "strategy_type": "bonding",
                    "target_profit_pct": 0.01,  # 1% target
                    "fair_value": str(self.estimate_fair_value(current_price, direction, confidence)),
                },
            )

            signals.append(signal)

            logger.info(
                "bonding_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                current_price=current_price,
                edge=edge,
                hours_to_close=hours_to_close,
                confidence=confidence,
            )

        except Exception as e:
            logger.error("bonding_strategy_failed", market_id=market.id, error=str(e), exc_info=True)

        # Calculate overall confidence
        confidence = max([s.strength for s in signals]) if signals else 0.0

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "bonding_opportunity": len(signals) > 0,
                "hours_to_close": metadata.get("hours_to_close", 0),
                "edge": metadata.get("edge", 0.0),
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for bonding strategy.

        Conservative controls for high-probability plays.

        Args:
            signal: Trading signal.
            position_id: Position ID.
            entry_price: Entry price.

        Returns:
            List of risk controls.
        """
        return [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.02,  # -2% stop (conservative)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.01,  # +1% target (small but reliable)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            # No time-based exit - hold to resolution
        ]
