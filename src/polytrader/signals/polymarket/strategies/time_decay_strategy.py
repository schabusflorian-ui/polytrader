"""
Time Decay Strategy for Agent 08.

Optimizes entry timing based on convergence patterns and market expiry.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    StrategyMetadata,
    StrategyResult,
    TradeOutcome,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.time_decay_analyzer import TimeDecayAnalyzer, TimingDecision

logger = get_logger(__name__)


class TimeDecayStrategy(BaseStrategy):
    """Strategy that optimizes entry/exit timing based on convergence patterns."""
    
    def __init__(
        self,
        name: str = "time_decay_strategy",
        version: str = "1.0.0",
        min_signal_strength: float = 0.6,
        min_time_to_close_hours: float = 1.0,
    ):
        """Initialize Time Decay Strategy.
        
        Args:
            name: Strategy name
            version: Strategy version
            min_signal_strength: Minimum signal strength to consider
            min_time_to_close_hours: Minimum time remaining to enter
        """
        super().__init__(name=name, version=version)
        self.min_signal_strength = min_signal_strength
        self.min_time_to_close_hours = min_time_to_close_hours
        self.time_decay_analyzer = TimeDecayAnalyzer()
    
    def get_metadata(self) -> StrategyMetadata:
        """Get strategy metadata."""
        return StrategyMetadata(
            name=self.name,
            version=self.version,
            description="Optimizes entry/exit timing based on time decay and convergence patterns",
            categories_preferred=["sports", "crypto", "entertainment"],  # Fast-moving markets
            categories_excluded=None,
            min_volume_24h=Decimal("2000"),
            min_liquidity=Decimal("5000"),
            min_time_to_close_hours=self.min_time_to_close_hours,
            max_time_to_close_hours=168,  # Max 1 week
            parameters={
                "min_signal_strength": self.min_signal_strength,
                "min_time_to_close_hours": self.min_time_to_close_hours,
            },
        )
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for time-decay-optimized trading opportunity.
        
        Args:
            market: Market to analyze
            market_data: Market data including OHLCV, orderbook
            context: Strategy context with account info
        
        Returns:
            StrategyResult with signals or None
        """
        try:
            # Check if market is close to expiry
            if not market.end_date:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"error": "No end_date available"},
                    trade_outcome=TradeOutcome.INSUFFICIENT_DATA,
                )
            
            time_to_close = market.end_date - datetime.utcnow()
            hours_to_close = time_to_close.total_seconds() / 3600
            
            # Skip if too close to expiry (not enough time for convergence)
            if hours_to_close < self.min_time_to_close_hours:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "hours_to_close": hours_to_close,
                        "reason": "Too close to expiry",
                    },
                    trade_outcome=TradeOutcome.ADVERSE_CONDITIONS,
                )
            
            # Check if in acceleration phase (exit existing positions)
            in_acceleration = self.time_decay_analyzer.detect_acceleration_phase(market)
            if in_acceleration:
                logger.info(
                    "acceleration_phase_detected",
                    market_id=market.id,
                    hours_to_close=hours_to_close,
                )
                # In acceleration phase, we should exit, not enter
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "hours_to_close": hours_to_close,
                        "in_acceleration_phase": True,
                        "reason": "In final convergence phase - exit window",
                    },
                    trade_outcome=TradeOutcome.ADVERSE_CONDITIONS,
                )
            
            # Check if we have outcomes
            if not market_data.all_outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"error": "No outcomes available"},
                    trade_outcome=TradeOutcome.INSUFFICIENT_DATA,
                )
            
            # Need OHLCV data for signal
            if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 5:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"error": "Insufficient OHLCV data"},
                    trade_outcome=TradeOutcome.INSUFFICIENT_DATA,
                )
            
            # Get current price
            latest_bar = market_data.ohlcv_bars[-1]
            current_price = latest_bar.close
            
            # Calculate simple trend (for demonstration)
            if len(market_data.ohlcv_bars) >= 10:
                old_price = market_data.ohlcv_bars[-10].close
                price_change = float((current_price - old_price) / old_price)
            else:
                old_price = market_data.ohlcv_bars[0].close
                price_change = float((current_price - old_price) / old_price)
            
            # Generate signal strength based on trend and time to close
            # Stronger trends + optimal timing = higher signal strength
            base_signal_strength = min(0.9, abs(price_change) * 10)  # Scale price change
            
            # Check if we're in optimal entry window
            optimal_timing = self.time_decay_analyzer.estimate_optimal_entry_time(
                market=market,
                signal_strength=base_signal_strength,
                market_data=market_data,
            )
            
            # Adjust signal strength based on timing
            time_until_entry = (optimal_timing.recommended_entry - datetime.utcnow()).total_seconds()
            if time_until_entry > 0:
                # Not yet in optimal window - defer
                timing_decision = TimingDecision(
                    action="WAIT",
                    confidence=optimal_timing.confidence,
                    reason=optimal_timing.entry_rationale,
                    recommended_time=optimal_timing.recommended_entry,
                )
                
                logger.info(
                    "timing_decision_wait",
                    market_id=market.id,
                    wait_until=optimal_timing.recommended_entry.isoformat(),
                    reason=timing_decision.reason,
                )
                
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "timing_decision": timing_decision.action,
                        "wait_until": optimal_timing.recommended_entry.isoformat(),
                        "reason": timing_decision.reason,
                        "hours_to_close": hours_to_close,
                    },
                    trade_outcome=TradeOutcome.TIMING_SUBOPTIMAL,
                )
            
            # We're in the optimal window - generate signal
            signal_strength = min(0.9, base_signal_strength * optimal_timing.confidence)
            
            if signal_strength < self.min_signal_strength:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "signal_strength": signal_strength,
                        "min_required": self.min_signal_strength,
                        "reason": "Signal too weak",
                    },
                    trade_outcome=TradeOutcome.NO_OPPORTUNITY,
                )
            
            # Determine side based on trend direction
            side = OrderSide.BUY if price_change > 0 else OrderSide.SELL
            
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.all_outcomes[0].id,
                side=side,
                confidence=signal_strength,
                price=current_price,
                reasoning=f"Optimal timing window (entry: {optimal_timing.entry_rationale}). Expected hold: {optimal_timing.expected_hold_time}. Price trend: {price_change:.2%}",
                metadata={
                    "hours_to_close": hours_to_close,
                    "price_change": price_change,
                    "optimal_entry": optimal_timing.recommended_entry.isoformat(),
                    "optimal_exit": optimal_timing.recommended_exit.isoformat(),
                    "expected_hold_hours": optimal_timing.expected_hold_time.total_seconds() / 3600,
                    "expected_return": optimal_timing.expected_return,
                    "timing_confidence": optimal_timing.confidence,
                },
                timestamp=datetime.utcnow(),
            )
            
            logger.info(
                "time_decay_signal_generated",
                market_id=market.id,
                side=side,
                confidence=signal_strength,
                hours_to_close=hours_to_close,
                expected_hold_hours=optimal_timing.expected_hold_time.total_seconds() / 3600,
            )
            
            return StrategyResult(
                strategy_name=self.name,
                market_id=market.id,
                timestamp=datetime.utcnow(),
                signals=[signal],
                analysis={
                    "hours_to_close": hours_to_close,
                    "in_optimal_window": True,
                    "signal_strength": signal_strength,
                    "price_change": price_change,
                    "expected_hold_hours": optimal_timing.expected_hold_time.total_seconds() / 3600,
                    "optimal_exit": optimal_timing.recommended_exit.isoformat(),
                },
                trade_outcome=TradeOutcome.SIGNAL_GENERATED,
            )
            
        except Exception as e:
            logger.error(
                "strategy_error",
                strategy=self.name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
            return StrategyResult(
                strategy_name=self.name,
                market_id=market.id,
                timestamp=datetime.utcnow(),
                signals=[],
                analysis={"error": str(e)},
                trade_outcome=TradeOutcome.ERROR,
            )
