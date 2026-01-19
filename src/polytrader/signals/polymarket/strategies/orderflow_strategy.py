"""
Order Flow Strategy - Trade based on orderbook microstructure.

Exploits orderbook imbalances, informed flow, and large order positioning.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import OrderSide, SignalDirection
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer, OrderbookSignals
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_preferences import StrategyPreferences
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class OrderFlowStrategy(BaseStrategy):
    """
    Trade based on order book imbalances and informed flow.

    Entry Signals:
    - Strong bid depth (3x+ ask depth) + positive flow = BUY
    - Strong ask depth (3x+ bid depth) + negative flow = SELL
    - Large informed orders accumulating = follow direction
    - Spread widening after move = fade (reversal)

    Edge Requirements:
    - Order book imbalance > 2:1
    - Informed trading score > 0.6
    - Adequate liquidity (HIGH tier only)
    - Time to close: 2-24 hours (not too short, not too long)

    Exit Signals:
    - Imbalance neutralizes
    - Large opposing flow detected
    - Target profit reached (1-3%)
    - Stop loss (0.5-1%)
    """

    # Thresholds
    MIN_IMBALANCE_RATIO = 2.0  # Minimum imbalance for entry
    STRONG_IMBALANCE_RATIO = 3.0  # Strong imbalance (higher confidence)
    MIN_INFORMED_SCORE = 0.6  # Minimum informed trading score
    MIN_SIGNAL_STRENGTH = 0.3  # Minimum combined signal strength
    MIN_CONFIDENCE = 0.5  # Minimum confidence
    MAX_SPREAD_PCT = 5.0  # Maximum spread (5%)

    # P&L targets
    TARGET_PROFIT_MIN = 0.01  # 1% profit target
    TARGET_PROFIT_MAX = 0.03  # 3% profit target
    STOP_LOSS = 0.01  # 1% stop loss

    def __init__(
        self,
        orderbook_analyzer: Optional[OrderbookAnalyzer] = None,
        streaming_service: Optional[OrderbookStreamingService] = None,
    ):
        """Initialize strategy.

        Args:
            orderbook_analyzer: Orderbook analyzer instance.
            streaming_service: Streaming service for real-time data.
        """
        self.orderbook_analyzer = orderbook_analyzer or OrderbookAnalyzer(streaming_service=streaming_service)
        self.streaming_service = streaming_service

        # Track active signals for exit logic
        self.active_signals: dict[tuple[str, str], Signal] = {}  # (market_id, outcome_id) -> Signal

    @property
    def name(self) -> str:
        """Strategy name."""
        return "orderflow_strategy"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    @property
    def description(self) -> str:
        """Strategy description."""
        return "Trade based on order book microstructure: imbalances, flow, and informed trading patterns"

    @property
    def preferences(self) -> StrategyPreferences:
        """Strategy preferences for market selection."""
        return StrategyPreferences(
            categories_preferred=["crypto", "sports"],  # High-frequency markets
            categories_avoided=["business", "world"],  # Slower-moving markets
            market_types_preferred=[MarketType.BINARY],
            min_liquidity=Decimal("50000"),  # HIGH tier only ($50k+)
            min_time_to_close_hours=2,  # At least 2 hours
            max_time_to_close_hours=24,  # Max 24 hours
            max_spread_pct=self.MAX_SPREAD_PCT,
        )

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate signals based on orderbook.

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
            # Analyze each outcome
            for outcome in market.outcomes:
                # Get orderbook signals
                ob_signals = self.orderbook_analyzer.analyze_order_book(market.id, outcome.id)

                if not ob_signals:
                    continue

                # Check if we already have an active signal (for exit logic)
                key = (market.id, outcome.id)
                existing_signal = self.active_signals.get(key)

                if existing_signal:
                    # Check exit conditions
                    exit_signal = self._check_exit_conditions(
                        market=market,
                        outcome=outcome,
                        ob_signals=ob_signals,
                        existing_signal=existing_signal,
                    )
                    if exit_signal:
                        signals.append(exit_signal)
                        # Remove from active signals
                        del self.active_signals[key]
                        continue

                # Generate entry signal
                entry_signal = self._generate_entry_signal(
                    market=market,
                    outcome=outcome,
                    ob_signals=ob_signals,
                    market_data=market_data,
                    context=context,
                )

                if entry_signal:
                    signals.append(entry_signal)
                    # Track as active signal
                    self.active_signals[key] = entry_signal

                # Store orderbook metrics in metadata
                metadata[f"{outcome.id}_orderbook"] = {
                    "imbalance_ratio": ob_signals.imbalance_ratio,
                    "net_flow": ob_signals.net_flow,
                    "informed_score": ob_signals.informed_score,
                    "signal_strength": ob_signals.signal_strength,
                    "confidence": ob_signals.confidence,
                }

        except Exception as e:
            logger.error("orderflow_strategy_failed", market_id=market.id, error=str(e), exc_info=True)

        # Calculate overall confidence
        confidence = max([s.strength for s in signals]) if signals else 0.0

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "orderflow_active": len(signals) > 0,
                "active_signals_count": len(self.active_signals),
            },
            metadata=metadata,
            timestamp=datetime.utcnow(),
        )

    def _generate_entry_signal(
        self,
        market: Market,
        outcome,
        ob_signals: OrderbookSignals,
        market_data: MarketData,
        context: StrategyContext,
    ) -> Optional[Signal]:
        """Generate entry signal based on orderbook conditions.

        Args:
            market: Market.
            outcome: Outcome.
            ob_signals: Orderbook signals.
            market_data: Market data.
            context: Strategy context.

        Returns:
            Signal or None.
        """
        # Check spread
        if ob_signals.spread_pct > self.MAX_SPREAD_PCT:
            logger.debug(
                "orderflow_wide_spread",
                market_id=market.id,
                outcome_id=outcome.id,
                spread_pct=ob_signals.spread_pct,
            )
            return None

        # Check signal strength
        if abs(ob_signals.signal_strength) < self.MIN_SIGNAL_STRENGTH:
            return None

        # Check confidence
        if ob_signals.confidence < self.MIN_CONFIDENCE:
            return None

        # BUY signal: Strong bid imbalance + positive flow
        if ob_signals.signal_strength > 0:
            # Check imbalance
            if ob_signals.imbalance_ratio < self.MIN_IMBALANCE_RATIO:
                return None

            # Check informed trading (optional but increases confidence)
            if ob_signals.informed_score < self.MIN_INFORMED_SCORE:
                # Require stronger imbalance if not informed
                if ob_signals.imbalance_ratio < self.STRONG_IMBALANCE_RATIO:
                    return None

            # Generate BUY signal
            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=SignalDirection.LONG,
                strength=ob_signals.confidence,
                timestamp=datetime.utcnow(),
                source=self.name,
                metadata={
                    "signal_type": "entry",
                    "imbalance_ratio": ob_signals.imbalance_ratio,
                    "net_flow": ob_signals.net_flow,
                    "informed_score": ob_signals.informed_score,
                    "signal_strength": ob_signals.signal_strength,
                    "target_profit": self.TARGET_PROFIT_MIN,
                    "stop_loss": self.STOP_LOSS,
                },
            )

            logger.info(
                "orderflow_buy_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                imbalance=ob_signals.imbalance_ratio,
                informed=ob_signals.informed_score,
                strength=ob_signals.signal_strength,
            )

            return signal

        # SELL signal: Strong ask imbalance + negative flow
        elif ob_signals.signal_strength < 0:
            # Check inverse imbalance (ask > bid)
            inverse_imbalance = 1.0 / ob_signals.imbalance_ratio if ob_signals.imbalance_ratio > 0 else 0.0
            if inverse_imbalance < self.MIN_IMBALANCE_RATIO:
                return None

            # Check informed trading
            if ob_signals.informed_score < self.MIN_INFORMED_SCORE:
                if inverse_imbalance < self.STRONG_IMBALANCE_RATIO:
                    return None

            # Generate SELL signal
            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=SignalDirection.SHORT,
                strength=ob_signals.confidence,
                timestamp=datetime.utcnow(),
                source=self.name,
                metadata={
                    "signal_type": "entry",
                    "imbalance_ratio": ob_signals.imbalance_ratio,
                    "inverse_imbalance": inverse_imbalance,
                    "net_flow": ob_signals.net_flow,
                    "informed_score": ob_signals.informed_score,
                    "signal_strength": ob_signals.signal_strength,
                    "target_profit": self.TARGET_PROFIT_MIN,
                    "stop_loss": self.STOP_LOSS,
                },
            )

            logger.info(
                "orderflow_sell_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                inverse_imbalance=inverse_imbalance,
                informed=ob_signals.informed_score,
                strength=ob_signals.signal_strength,
            )

            return signal

        return None

    def _check_exit_conditions(
        self,
        market: Market,
        outcome,
        ob_signals: OrderbookSignals,
        existing_signal: Signal,
    ) -> Optional[Signal]:
        """Check if exit conditions are met for active position.

        Args:
            market: Market.
            outcome: Outcome.
            ob_signals: Current orderbook signals.
            existing_signal: Existing active signal.

        Returns:
            Exit signal or None.
        """
        # Exit conditions:
        # 1. Imbalance neutralized (ratio close to 1.0)
        # 2. Opposing flow detected
        # 3. Spread widening significantly

        exit_reason = None

        # Check imbalance neutralization
        if 0.8 < ob_signals.imbalance_ratio < 1.2:
            exit_reason = "imbalance_neutralized"

        # Check opposing flow
        original_direction = existing_signal.direction
        current_signal_direction = "BUY" if ob_signals.signal_strength > 0 else "SELL"

        if original_direction == SignalDirection.LONG and current_signal_direction == "SELL":
            # Opposing flow for LONG position
            if ob_signals.signal_strength < -self.MIN_SIGNAL_STRENGTH:
                exit_reason = "opposing_flow"

        elif original_direction == SignalDirection.SHORT and current_signal_direction == "BUY":
            # Opposing flow for SHORT position
            if ob_signals.signal_strength > self.MIN_SIGNAL_STRENGTH:
                exit_reason = "opposing_flow"

        # Check spread widening
        if ob_signals.spread_pct > self.MAX_SPREAD_PCT * 1.5:
            exit_reason = "wide_spread"

        if not exit_reason:
            return None

        # Generate exit signal
        exit_signal = Signal(
            symbol=None,
            market_id=market.id,
            outcome_id=outcome.id,
            direction=SignalDirection.FLAT,  # Exit position
            strength=0.0,  # Exit signal
            timestamp=datetime.utcnow(),
            source=self.name,
            metadata={
                "signal_type": "exit",
                "exit_reason": exit_reason,
                "imbalance_ratio": ob_signals.imbalance_ratio,
                "signal_strength": ob_signals.signal_strength,
            },
        )

        logger.info(
            "orderflow_exit_signal",
            market_id=market.id,
            outcome_id=outcome.id,
            reason=exit_reason,
        )

        return exit_signal

    def is_stateful(self) -> bool:
        """Check if strategy maintains state.

        Returns:
            True (tracks active signals).
        """
        return True

    def reset_state(self) -> None:
        """Reset strategy state."""
        self.active_signals.clear()
        logger.info("orderflow_strategy_state_reset")

    def get_state(self) -> dict:
        """Get current strategy state.

        Returns:
            State dictionary.
        """
        return {
            "active_signals_count": len(self.active_signals),
            "active_markets": [{"market_id": k[0], "outcome_id": k[1]} for k in self.active_signals.keys()],
        }
