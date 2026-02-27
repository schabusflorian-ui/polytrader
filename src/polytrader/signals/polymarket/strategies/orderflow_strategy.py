"""
Order Flow Strategy - Trade based on orderbook microstructure.

Exploits orderbook imbalances, informed flow, and large order positioning.
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import OrderSide, SignalDirection
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.core.models import RiskControl
from polytrader.core.types import RiskControlStatus, RiskControlType
from polytrader.revenue.maker_rebates import MakerRebateTracker
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer, OrderbookSignals
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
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
        use_rebate_optimization: bool = True,
        max_toxicity_for_entry: float = 0.4,
        toxicity_exit_threshold: float = 0.6,
        treat_none_toxicity_as_toxic: bool = True,
        min_imbalance_ratio: float = 1.5,  # Reduced from 2.0 for more signals
        strong_imbalance_ratio: float = 2.5,  # Reduced from 3.0
        min_informed_score: float = 0.4,  # Reduced from 0.6 for more signals
        min_signal_strength: float = 0.2,  # Reduced from 0.3 for more signals
        min_confidence: float = 0.4,  # Reduced from 0.5 for more signals
        max_spread_pct: float = 5.0,
        target_profit_min: float = 0.01,
        target_profit_max: float = 0.03,
        stop_loss_pct: float = 0.01,
    ):
        """Initialize strategy.

        Args:
            orderbook_analyzer: Orderbook analyzer instance.
            streaming_service: Streaming service for real-time data.
            use_rebate_optimization: Enable maker rebate optimization (default: True).
            max_toxicity_for_entry: Do not enter when flow toxicity > this (default: 0.4).
            toxicity_exit_threshold: Exit when flow toxicity exceeds this (default: 0.6).
            treat_none_toxicity_as_toxic: When toxicity is None (e.g. < 20 trades), skip entry if True (default: True).
            min_imbalance_ratio: Minimum bid/ask imbalance for entry (default: 2.0).
            strong_imbalance_ratio: Strong imbalance when informed score is low (default: 3.0).
            min_informed_score: Minimum informed trading score (default: 0.6).
            min_signal_strength: Minimum absolute signal strength (default: 0.3).
            min_confidence: Minimum confidence (default: 0.5).
            max_spread_pct: Maximum spread % to enter (default: 5.0).
            target_profit_min: Take-profit target min (default: 0.01 = 1%).
            target_profit_max: Take-profit target max (default: 0.03 = 3%).
            stop_loss_pct: Stop-loss % (default: 0.01 = 1%).
        """
        self.orderbook_analyzer = orderbook_analyzer or OrderbookAnalyzer(streaming_service=streaming_service)
        self.streaming_service = streaming_service

        # Maker rebate optimization (Phase 1 enhancement)
        self.use_rebate_optimization = use_rebate_optimization
        self.rebate_tracker = MakerRebateTracker(aggressiveness_factor=Decimal("0.8")) if use_rebate_optimization else None

        # Flow toxicity (adverse selection avoidance)
        self.max_toxicity_for_entry = max_toxicity_for_entry
        self.toxicity_exit_threshold = toxicity_exit_threshold
        self.treat_none_toxicity_as_toxic = treat_none_toxicity_as_toxic

        # Configurable thresholds
        self.min_imbalance_ratio = min_imbalance_ratio
        self.strong_imbalance_ratio = strong_imbalance_ratio
        self.min_informed_score = min_informed_score
        self.min_signal_strength = min_signal_strength
        self.min_confidence = min_confidence
        self.max_spread_pct = max_spread_pct
        self.target_profit_min = target_profit_min
        self.target_profit_max = target_profit_max
        self.stop_loss_pct = stop_loss_pct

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

    # Note: Strategy preferences removed - not required by base class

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
            # Check if we have outcomes data
            if not market_data.all_outcomes:
                logger.debug("no_outcomes_data", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_outcomes"},
                    metadata={},
                    timestamp=datetime.now(timezone.utc),
                )
            
            # Analyze each outcome
            for outcome in market_data.all_outcomes:
                # Get orderbook signals (pass snapshot from market_data for backtest correctness)
                # In backtest: market_data has point-in-time snapshot
                # In live: market_data may have None snapshot, analyzer loads latest from DB
                ob_signals = self.orderbook_analyzer.analyze_order_book(
                    market.id,
                    outcome.id,
                    snapshot_override=market_data.orderbook_snapshot  # Point-in-time snapshot for backtest
                )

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
            timestamp=datetime.now(timezone.utc),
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
        # Check spread (with rebate adjustment if enabled)
        max_spread_pct = self.MAX_SPREAD_PCT
        if self.rebate_tracker:
            # Adjust max spread based on rebates (can tolerate wider spreads with rebates)
            rebate_rate = self.rebate_tracker.get_rebate_rate(market)
            max_spread_pct = self.rebate_tracker.get_effective_spread_with_rebates(
                self.max_spread_pct, market
            )
            logger.debug(
                "orderflow_rebate_adjusted_spread",
                market_id=market.id[:12] + "...",
                base_max=self.MAX_SPREAD_PCT,
                adjusted_max=max_spread_pct,
                rebate_rate=float(rebate_rate),
            )

        if ob_signals.spread_pct > max_spread_pct:
            logger.debug(
                "orderflow_wide_spread",
                market_id=market.id,
                outcome_id=outcome.id,
                spread_pct=ob_signals.spread_pct,
                max_spread=max_spread_pct,
            )
            return None

        # Check flow toxicity (adverse selection avoidance)
        toxicity = self.orderbook_analyzer.calculate_flow_toxicity(market.id, outcome.id)
        if toxicity is not None and toxicity.toxicity_score > self.max_toxicity_for_entry:
            logger.debug(
                "orderflow_toxic_flow_skip",
                market_id=market.id,
                outcome_id=outcome.id,
                toxicity_score=toxicity.toxicity_score,
                max_allowed=self.max_toxicity_for_entry,
            )
            return None
        if toxicity is None and self.treat_none_toxicity_as_toxic:
            logger.debug(
                "orderflow_toxicity_unknown_skip",
                market_id=market.id,
                outcome_id=outcome.id,
            )
            return None

        # Check signal strength
        if abs(ob_signals.signal_strength) < self.min_signal_strength:
            return None

        # Check confidence
        if ob_signals.confidence < self.min_confidence:
            return None

        # BUY signal: Strong bid imbalance + positive flow
        if ob_signals.signal_strength > 0:
            # Check imbalance
            if ob_signals.imbalance_ratio < self.min_imbalance_ratio:
                return None

            # Check informed trading (optional but increases confidence)
            if ob_signals.informed_score < self.min_informed_score:
                # Require stronger imbalance if not informed
                if ob_signals.imbalance_ratio < self.strong_imbalance_ratio:
                    return None

            # Calculate expected rebate if enabled
            rebate_value = None
            if self.rebate_tracker:
                # Estimate position size for rebate calculation
                estimated_size = Decimal("1000")  # $1k default
                rebate_value = self.rebate_tracker.calculate_rebate_value(estimated_size, market)

            # Generate BUY signal
            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=SignalDirection.LONG,
                strength=ob_signals.confidence,
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "signal_type": "entry",
                    "imbalance_ratio": ob_signals.imbalance_ratio,
                    "net_flow": ob_signals.net_flow,
                    "informed_score": ob_signals.informed_score,
                    "signal_strength": ob_signals.signal_strength,
                    "target_profit": self.target_profit_min,
                    "stop_loss": self.stop_loss_pct,
                    "rebate_optimized": self.use_rebate_optimization,
                    "expected_rebate": str(rebate_value) if rebate_value else None,
                    "slippage_100": str(ob_signals.slippage_100) if ob_signals.slippage_100 is not None else None,
                    "slippage_1000": str(ob_signals.slippage_1000) if ob_signals.slippage_1000 is not None else None,
                    "recommend_exit_at": (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                    "recommend_entry_after": (datetime.now(timezone.utc) + timedelta(seconds=random.randint(0, 120))).isoformat(),
                    "fair_value": str(self.estimate_fair_value(float(outcome.price or 0.5), SignalDirection.LONG, ob_signals.confidence)),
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
            if inverse_imbalance < self.min_imbalance_ratio:
                return None

            # Check informed trading
            if ob_signals.informed_score < self.min_informed_score:
                if inverse_imbalance < self.strong_imbalance_ratio:
                    return None

            # Calculate expected rebate if enabled
            rebate_value = None
            if self.rebate_tracker:
                estimated_size = Decimal("1000")
                rebate_value = self.rebate_tracker.calculate_rebate_value(estimated_size, market)

            # Generate SELL signal
            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=SignalDirection.SHORT,
                strength=ob_signals.confidence,
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "signal_type": "entry",
                    "imbalance_ratio": ob_signals.imbalance_ratio,
                    "inverse_imbalance": inverse_imbalance,
                    "net_flow": ob_signals.net_flow,
                    "informed_score": ob_signals.informed_score,
                    "signal_strength": ob_signals.signal_strength,
                    "target_profit": self.target_profit_min,
                    "stop_loss": self.stop_loss_pct,
                    "rebate_optimized": self.use_rebate_optimization,
                    "expected_rebate": str(rebate_value) if rebate_value else None,
                    "slippage_100": str(ob_signals.slippage_100) if ob_signals.slippage_100 is not None else None,
                    "slippage_1000": str(ob_signals.slippage_1000) if ob_signals.slippage_1000 is not None else None,
                    "recommend_exit_at": (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                    "recommend_entry_after": (datetime.now(timezone.utc) + timedelta(seconds=random.randint(0, 120))).isoformat(),
                    "fair_value": str(self.estimate_fair_value(float(outcome.price or 0.5), SignalDirection.SHORT, ob_signals.confidence)),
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
            if ob_signals.signal_strength < -self.min_signal_strength:
                exit_reason = "opposing_flow"

        elif original_direction == SignalDirection.SHORT and current_signal_direction == "BUY":
            # Opposing flow for SHORT position
            if ob_signals.signal_strength > self.min_signal_strength:
                exit_reason = "opposing_flow"

        # Check spread widening
        if ob_signals.spread_pct > self.max_spread_pct * 1.5:
            exit_reason = "wide_spread"

        # Check flow toxicity spike (adverse selection risk)
        toxicity = self.orderbook_analyzer.calculate_flow_toxicity(market.id, outcome.id)
        if toxicity is not None and toxicity.toxicity_score > self.toxicity_exit_threshold:
            exit_reason = "toxicity_spike"

        if not exit_reason:
            return None

        # Build exit metadata (include toxicity when exiting due to toxicity spike; recommend_exit_at for execution)
        exit_metadata = {
            "signal_type": "exit",
            "exit_reason": exit_reason,
            "imbalance_ratio": ob_signals.imbalance_ratio,
            "signal_strength": ob_signals.signal_strength,
            "recommend_exit_at": datetime.now(timezone.utc).isoformat(),
        }
        if exit_reason == "toxicity_spike" and toxicity is not None:
            exit_metadata["toxicity_score"] = toxicity.toxicity_score

        # Generate exit signal
        exit_metadata["fair_value"] = str(self.estimate_fair_value(float(outcome.price or 0.5), SignalDirection.FLAT, 0.0))
        exit_signal = Signal(
            symbol=None,
            market_id=market.id,
            outcome_id=outcome.id,
            direction=SignalDirection.FLAT,  # Exit position
            strength=0.0,  # Exit signal
            timestamp=datetime.now(timezone.utc),
            source=self.name,
            metadata=exit_metadata,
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

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for order flow strategy.

        Market making with orderbook signals requires tight risk controls
        for inventory management and rapid turnover.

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
                trigger_pnl_pct=-0.05,  # -5% stop (inventory risk management)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=float(self.target_profit_min),  # spread capture target
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(hours=4),  # 4 hour turnover
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
