"""
Statistical arbitrage strategy for Polymarket.

Detects market inefficiencies when outcome probabilities don't sum to 1.0,
indicating arbitrage opportunities.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection, Timeframe
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.helpers import (
    calculate_total_price,
    detect_arbitrage_opportunity,
)
from polytrader.signals.polymarket.strategies.helpers_binary import (
    get_all_outcomes_with_implied,
    validate_binary_market_prices,
    calculate_arbitrage_opportunity_binary,
)
from polytrader.signals.polymarket.strategies.volatility_regime_detector import (
    VolatilityRegimeDetector,
    VolatilityRegime,
)
from polytrader.signals.polymarket.strategies.dynamic_arbitrage_detector import (
    DynamicArbitrageDetector,
)
from polytrader.risk.polymarket.edge_decay_model import EdgeDecayModel

# Professional enhancement: Microstructure signals
try:
    from polytrader.signals.polymarket.orderbook_analyzer import (
        OrderbookAnalyzer,
        OrderbookSignals,
    )
    ORDERBOOK_AVAILABLE = True
except ImportError:
    ORDERBOOK_AVAILABLE = False
    OrderbookAnalyzer = None
    OrderbookSignals = None

logger = get_logger(__name__)


class StatisticalArbitrageStrategy(BaseStrategy):
    """Statistical arbitrage strategy using probability sum detection.
    
    In efficient markets, the sum of all outcome probabilities should equal 1.0.
    When the sum deviates significantly from 1.0, there's an arbitrage opportunity:
    
    - Sum < 0.99: Market underpriced → BUY opportunity
    - Sum > 1.01: Market overpriced → SELL opportunity
    
    This is a low-risk arbitrage strategy with fast execution windows.
    
    Example:
        ```python
        strategy = StatisticalArbitrageStrategy(
            min_deviation=0.005,  # 0.5% minimum deviation
            min_liquidity=100.0,  # $100 minimum
            max_time_to_close_hours=2160,  # 90 days max
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        min_deviation: float = 0.04,  # 4% — must exceed single-leg fee breakeven (2.5% fee + slippage)
        min_liquidity: float = 100.0,  # Align with BacktestConfig.min_liquidity
        max_time_to_close_hours: float = 2160.0,  # 90 days — Polymarket markets resolve over weeks/months
        min_outcomes: int = 2,
        enable_dynamic_thresholds: bool = True,
    ):
        """Initialize statistical arbitrage strategy.
        
        Args:
            min_deviation: Minimum deviation from 1.0 to trade (default 4%, above fee breakeven).
            min_liquidity: Minimum market liquidity in USD (default $100).
            max_time_to_close_hours: Maximum hours before market close (default 90 days).
            min_outcomes: Minimum number of outcomes required.
            enable_dynamic_thresholds: Enable volatility-adjusted thresholds (default True).
        """
        super().__init__()
        self.min_deviation = Decimal(str(min_deviation))
        self.min_liquidity = Decimal(str(min_liquidity))
        self.max_time_to_close_hours = max_time_to_close_hours
        self.min_outcomes = min_outcomes
        self.enable_dynamic_thresholds = enable_dynamic_thresholds
        
        # Professional enhancement: Dynamic threshold adjustment
        self.dynamic_detector = DynamicArbitrageDetector(
            base_threshold=self.min_deviation
        ) if enable_dynamic_thresholds else None
        
        # Professional enhancement: Microstructure signals integration
        self.orderbook_analyzer = OrderbookAnalyzer() if ORDERBOOK_AVAILABLE else None
        # Centralized edge-decay risk controls (single source of truth)
        self._edge_decay_model = EdgeDecayModel()

    @property
    def name(self) -> str:
        """Strategy name."""
        return "statistical_arbitrage"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "2.0.0"  # Enhanced with dynamic thresholds

    @property
    def min_timeframe(self) -> Timeframe:
        """Microstructure component requires ≤5-minute bars for reliable signals."""
        return Timeframe.MINUTE_5

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for statistical arbitrage opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data including all outcomes.
            context: Strategy context.
        
        Returns:
            Strategy result with signals if arbitrage detected.
        """
        # CRITICAL: Check for all_outcomes data (required for arbitrage)
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            logger.debug(
                "no_outcomes",
                market_id=market.id,
                strategy=self.name,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_outcomes"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )
        
        # ENHANCEMENT: Handle binary markets with implied outcomes
        # For binary markets with 1 outcome, create the implied opposite
        outcomes = get_all_outcomes_with_implied(
            market_data.all_outcomes,
            market_type=market.market_type if hasattr(market, 'market_type') else "binary"
        )

        # FIX: Use fresh prices instead of stale DB outcome.price (G-003).
        # Prefer: orderbook midpoint > OHLCV close > DB price.
        # IMPORTANT: Don't mutate outcome objects — they're shared across strategies.
        fresh_prices: dict[str, Decimal] = {}
        price_source = "db"
        for o in outcomes:
            if getattr(o, "is_implied", False):
                continue
            # Priority 1: Orderbook midpoint (most current, actual market state)
            if market_data.orderbook_by_outcome:
                ob = market_data.orderbook_by_outcome.get(o.id)
                if ob and ob.midpoint is not None:
                    fresh_prices[o.id] = ob.midpoint
                    price_source = "orderbook_midpoint"
                    continue
            # Priority 2: OHLCV close (last trade price, usually < 1 min old)
            if market_data.ohlcv_by_outcome:
                ohlcv_df = market_data.ohlcv_by_outcome.get(o.id)
                if ohlcv_df is not None and len(ohlcv_df) > 0:
                    fresh_prices[o.id] = Decimal(str(ohlcv_df["close"].iloc[-1]))
                    price_source = "ohlcv_close"
                    continue
            # Fallback: stale DB price (may be hours old)
            fresh_prices[o.id] = o.price

        # Recompute implied prices from refreshed stored outcome prices
        for o in outcomes:
            if getattr(o, "is_implied", False):
                stored = [s for s in outcomes if not getattr(s, "is_implied", False)]
                if len(stored) == 1:
                    fresh_prices[o.id] = Decimal("1.0") - fresh_prices.get(stored[0].id, stored[0].price)
                else:
                    fresh_prices[o.id] = o.price

        # Build lightweight outcome wrappers with fresh prices for arbitrage calc
        # (avoids mutating shared outcome objects)
        _PricedOutcome = type("_PricedOutcome", (), {})
        priced_outcomes = []
        for o in outcomes:
            po = _PricedOutcome()
            po.id = o.id
            po.market_id = getattr(o, "market_id", market.id)
            po.name = o.name
            po.price = fresh_prices.get(o.id, o.price)
            po.is_implied = getattr(o, "is_implied", False)
            priced_outcomes.append(po)

        if fresh_prices:
            logger.debug(
                "outcome_prices_for_arbitrage",
                market_id=market.id,
                price_source=price_source,
                prices={oid: str(p) for oid, p in fresh_prices.items()},
            )

        # Use priced_outcomes (not original outcomes) for arbitrage detection
        outcomes = priced_outcomes

        # Now check if we have enough outcomes (including implied)
        if len(outcomes) < self.min_outcomes:
            logger.debug(
                "insufficient_outcomes",
                market_id=market.id,
                strategy=self.name,
                available=len(outcomes),
                required=self.min_outcomes,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_outcomes"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        # Filter 1: Check liquidity (ex-ante filter - no look-ahead bias)
        if market.liquidity and market.liquidity < self.min_liquidity:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"filtered": True, "reason": "low_liquidity"},
                metadata={"liquidity": str(market.liquidity)},
                timestamp=datetime.now(timezone.utc),
            )

        # Filter 2: Check time to close (ex-ante filter)
        if market.end_date:
            reference_time = context.current_time or market_data.timestamp or datetime.now(timezone.utc)
            hours_to_close = (market.end_date - reference_time).total_seconds() / 3600
            if hours_to_close > self.max_time_to_close_hours or hours_to_close < 1:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"filtered": True, "reason": "time_window"},
                    metadata={"hours_to_close": str(hours_to_close)},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # PROFESSIONAL ENHANCEMENT: Dynamic threshold based on volatility regime
        threshold = self.min_deviation
        regime_info = {}
        regime_metrics = None  # Initialize to None in case dynamic_thresholds is disabled
        position_scale_factor = Decimal("1.0")
        
        if self.enable_dynamic_thresholds and self.dynamic_detector:
            # Extract price history from OHLCV data or market_data
            price_history = []
            
            if market_data.ohlcv is not None and hasattr(market_data.ohlcv, 'iterrows'):
                # DataFrame format
                for idx, row in market_data.ohlcv.iterrows():
                    close_price = row.get('close', None)
                    if close_price is not None:
                        price_history.append(float(close_price))
            elif hasattr(market_data, 'price_history') and market_data.price_history:
                # Direct price history
                price_history = [float(p) for p in market_data.price_history]
            elif outcomes and len(outcomes) > 0:
                # Fallback: use current outcome prices
                price_history = [float(o.price) for o in outcomes]
            
            if len(price_history) >= 3:  # Minimum data for regime detection
                # Check if we should trade in current regime
                should_trade, reason = self.dynamic_detector.should_trade_in_regime(
                    price_history=price_history,
                    liquidity=market.liquidity,
                )
                
                if not should_trade:
                    logger.info(
                        "regime_trading_disabled",
                        market_id=market.id,
                        reason=reason,
                    )
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={
                            "filtered": True,
                            "reason": reason,
                        },
                        metadata={"regime_filter": reason},
                        timestamp=datetime.now(timezone.utc),
                    )
                
                # Calculate dynamic threshold
                threshold = self.dynamic_detector.calculate_dynamic_threshold(
                    market_id=market.id,
                    price_history=price_history,
                    liquidity=market.liquidity,
                )
                
                # Get regime metrics for position scaling
                regime_metrics = self.dynamic_detector.regime_detector.detect_regime(
                    price_history=price_history,
                    liquidity=market.liquidity,
                )
                
                regime_adjustments = self.dynamic_detector.regime_detector.get_regime_adjustments(
                    regime_metrics.regime
                )
                
                position_scale_factor = regime_adjustments.position_size_multiplier
                
                regime_info = {
                    "regime": regime_metrics.regime.value,
                    "regime_confidence": f"{regime_metrics.confidence:.2f}",
                    "base_threshold": str(self.min_deviation),
                    "dynamic_threshold": str(threshold),
                    "position_scale": str(position_scale_factor),
                }
                
                logger.debug(
                    "dynamic_threshold_applied",
                    market_id=market.id,
                    **regime_info,
                )

        # PROFESSIONAL ENHANCEMENT: Check orderbook microstructure signals
        orderbook_signal = None
        microstructure_boost = 0.0
        urgency = "MEDIUM"  # Default urgency
        
        if self.orderbook_analyzer and market_data.orderbook:
            try:
                # Get microstructure signals from orderbook
                orderbook_signal = self.orderbook_analyzer.analyze_order_book(
                    market_id=market.id,
                    outcome_id=outcomes[0].id if outcomes else None,
                    snapshot_override=market_data.orderbook,
                )
                
                # Strong orderbook imbalance validates/predicts arbitrage
                if orderbook_signal.imbalance_ratio > 3.0:
                    # 3:1 book imbalance confirms directional pressure
                    microstructure_boost += 0.15
                    logger.debug(
                        "orderbook_imbalance_detected",
                        market_id=market.id,
                        imbalance_ratio=orderbook_signal.imbalance_ratio,
                        boost=0.15,
                    )
                elif orderbook_signal.imbalance_ratio < 0.33:
                    # Opposite imbalance (1:3)
                    microstructure_boost += 0.15
                
                # Informed trading detected = smart money sees the arbitrage
                if orderbook_signal.informed_score > 0.7:
                    microstructure_boost += 0.20
                    urgency = "HIGH"  # Act fast, informed traders present
                    logger.info(
                        "informed_trading_detected",
                        market_id=market.id,
                        informed_score=orderbook_signal.informed_score,
                        urgency=urgency,
                    )
                
                # Strong flow in agreement with arbitrage direction
                if abs(orderbook_signal.net_flow) > 0.5:
                    microstructure_boost += 0.10
                    
            except Exception as e:
                logger.warning(
                    "orderbook_analysis_failed",
                    market_id=market.id,
                    error=str(e),
                )

        # Calculate arbitrage opportunity (works with implied outcomes)
        # With microstructure enhancement: lower threshold if signals confirm
        effective_threshold = threshold
        if microstructure_boost > 0.2:
            # Strong microstructure signals: can trade smaller deviations
            effective_threshold = threshold * Decimal("0.7")  # 30% reduction
            logger.debug(
                "threshold_reduced_by_microstructure",
                market_id=market.id,
                original_threshold=str(threshold),
                effective_threshold=str(effective_threshold),
                microstructure_boost=microstructure_boost,
            )
        
        arb_opportunity = calculate_arbitrage_opportunity_binary(
            outcomes,
            threshold=effective_threshold,
        )
        
        if not arb_opportunity:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"position": "no_arbitrage"},
                metadata={
                    "num_outcomes": len(outcomes),
                    "threshold": str(threshold),
                    "effective_threshold": str(effective_threshold),
                    "microstructure_boost": microstructure_boost,
                },
                timestamp=datetime.now(timezone.utc),
            )
        
        total_price = Decimal(str(arb_opportunity["total_probability"]))
        deviation = Decimal(str(arb_opportunity["deviation"]))

        logger.debug(
            "probability_sum_analysis",
            market_id=market.id,
            total_price=str(total_price),
            deviation=str(deviation),
            num_outcomes=len(outcomes),
            direction=arb_opportunity["direction"],
        )

        # Determine trade direction based on arbitrage opportunity
        if arb_opportunity["direction"] == "UNDERPRICED":
            # Market underpriced - BUY opportunity
            direction = SignalDirection.LONG
            explanation = arb_opportunity["explanation"]
            # Buy the outcome with highest price (best value)
            best_outcome = max(outcomes, key=lambda o: float(o.price))
        else:  # OVERPRICED
            # Market overpriced - SELL opportunity
            direction = SignalDirection.SHORT
            explanation = arb_opportunity["explanation"]
            # Sell the most overpriced outcome
            best_outcome = min(outcomes, key=lambda o: float(o.price) if o.price > 0 else 1.0)

        # Calculate signal strength and confidence
        # Higher deviation = stronger signal
        # Base strength of 10% for detected arbitrage, plus deviation scaling
        strength = min(1.0, 0.10 + float(deviation) * 10.0)  # Scale to [0, 1]
        # Base confidence of 15% for any detected arbitrage, plus deviation scaling
        # This ensures small but valid arbitrage opportunities (0.5% deviation)
        # pass the 10% min_confidence threshold
        confidence = min(1.0, 0.15 + float(deviation) * 5.0)  # Scale to [0, 1]
        
        # PROFESSIONAL ENHANCEMENT: Adjust confidence by regime
        if regime_metrics:
            # In low volatility, boost confidence (stable arbitrage)
            # In high volatility, reduce confidence (potential noise)
            regime_confidence_multiplier = {
                VolatilityRegime.LOW_VOL: 1.2,
                VolatilityRegime.NORMAL: 1.0,
                VolatilityRegime.HIGH_VOL: 0.8,
            }.get(regime_metrics.regime, 1.0)
            
            confidence = min(1.0, confidence * regime_confidence_multiplier)
        
        # PROFESSIONAL ENHANCEMENT: Boost confidence with microstructure confirmation
        if microstructure_boost > 0:
            confidence = min(1.0, confidence + microstructure_boost)
            logger.debug(
                "confidence_boosted_by_microstructure",
                market_id=market.id,
                original_confidence=confidence - microstructure_boost,
                boost=microstructure_boost,
                final_confidence=confidence,
            )

        # Calculate fair value: normalized probability for the best outcome
        best_outcome_price = float(best_outcome.price) if best_outcome.price else 0.0
        if float(total_price) > 0:
            fair_value_estimate = max(0.01, min(0.99, best_outcome_price / float(total_price)))
        else:
            fair_value_estimate = max(0.01, min(0.99, best_outcome_price))

        # Build metadata (all values must be strings for Signal model)
        signal_metadata = {
            "total_price": str(total_price),
            "deviation": str(deviation),
            "num_outcomes": str(len(outcomes)),
            "arbitrage_type": "statistical",
            "explanation": explanation,
            "outcome_prices": json.dumps({o.id: str(o.price) for o in outcomes}),
            "has_implied_outcome": str(any(getattr(o, 'is_implied', False) for o in outcomes)),
            "threshold_used": str(threshold),
            "effective_threshold": str(effective_threshold),
            "position_scale_factor": str(position_scale_factor),
            "urgency": urgency,
            **regime_info,  # Include regime analysis
            "microstructure_boost": str(microstructure_boost),
            "fair_value": str(fair_value_estimate),
            "estimated_prob": str(fair_value_estimate),
        }
        
        # Add regime information if available
        if regime_metrics:
            signal_metadata.update({
                "volatility_regime": str(regime_metrics.regime.value),
                "regime_confidence": str(regime_metrics.confidence),
                "volatility_percentile": str(regime_metrics.volatility_percentile),
            })
        
        # Add orderbook information if available
        if orderbook_signal:
            signal_metadata.update({
                "orderbook_imbalance_ratio": str(orderbook_signal.imbalance_ratio),
                "orderbook_informed_score": str(orderbook_signal.informed_score),
                "orderbook_net_flow": str(orderbook_signal.net_flow),
                "orderbook_signal_strength": str(orderbook_signal.signal_strength),
            })

        # Create signal using best_outcome (the outcome we're trading)
        signal = Signal(
            market_id=market.id,
            outcome_id=best_outcome.id,
            direction=direction,
            strength=strength,
            source=self.name,
            metadata=signal_metadata,
        )

        logger.info(
            "statistical_arbitrage_detected",
            market_id=market.id,
            outcome_id=best_outcome.id,
            direction=direction.value,
            total_price=str(total_price),
            deviation=str(deviation),
            strength=strength,
            confidence=confidence,
        )

        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "arbitrage_detected": True,
                "direction": direction.value,
                "total_price": float(total_price),
                "deviation": float(deviation),
            },
            metadata=signal_metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for statistical arbitrage positions.

        Uses EdgeDecayModel for type-consistent, volatility-adjusted stops and exits.
        """
        entry_edge = (
            Decimal(str(signal.metadata.get("deviation", "0.02")))
            if signal.metadata
            else Decimal("0.02")
        )
        market_volatility = None
        if signal.metadata and signal.metadata.get("market_volatility") is not None:
            market_volatility = Decimal(str(signal.metadata["market_volatility"]))

        controls = self._edge_decay_model.calculate_optimal_risk_controls(
            arbitrage_type="statistical",
            entry_edge=entry_edge,
            market_volatility=market_volatility,
            signal_metadata=signal.metadata,
        )

        result = [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-float(controls.stop_loss_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=float(controls.take_profit_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=controls.time_exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
        if controls.trailing_stop_pct is not None:
            result.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TRAILING_STOP,
                    trigger_pnl_pct=-float(controls.trailing_stop_pct),
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                )
            )
        logger.debug(
            "edge_decay_risk_controls_applied",
            market_id=signal.market_id,
            arbitrage_type="statistical",
            entry_edge=str(entry_edge),
            stop_loss_pct=str(controls.stop_loss_pct),
            take_profit_pct=str(controls.take_profit_pct),
            urgency=controls.urgency,
        )
        return result