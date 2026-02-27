"""
Stateful learning strategy example.

Demonstrates a stateful strategy that learns from trade outcomes
and adjusts its behavior based on historical performance.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    TradeOutcome,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.market_efficiency_mixin import MarketEfficiencyMixin
from polytrader.signals.polymarket.strategies.time_decay_mixin import TimeDecayMixin
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class StatefulLearningStrategy(MarketEfficiencyMixin, TimeDecayMixin, BaseStrategy):
    """Stateful learning strategy that adapts based on performance.
    
    This is an example stateful strategy that:
    - Maintains internal state (is_stateful = True)
    - Tracks historical performance per market condition
    - Adjusts confidence based on past outcomes
    - Learns which conditions work best
    - ENHANCED: Now includes market efficiency filtering (Agent 07)
    - ENHANCED: Now includes timing optimization (Agent 08)
    
    Example:
        ```python
        strategy = StatefulLearningStrategy(
            base_confidence=0.7,
            learning_rate=0.1,
            use_efficiency_filter=True,
            use_timing_optimization=True,
        )
        
        result = strategy.analyze(market, market_data, context)
        
        # After trade completes:
        outcome = TradeOutcome(...)
        strategy.update_state(result, outcome)
        ```
    """

    def __init__(
        self,
        base_confidence: float = 0.7,
        learning_rate: float = 0.1,
        use_efficiency_filter: bool = True,
        max_efficiency_score: float = 0.7,
        min_priority_score: float = 0.3,
        use_timing_optimization: bool = True,
        min_hours_before_expiry: float = 1.0,
        max_hours_before_expiry: float = 720.0,
    ):
        """Initialize learning strategy.
        
        Args:
            base_confidence: Base confidence level.
            learning_rate: How quickly to adapt (0.0 to 1.0).
            use_efficiency_filter: Enable market efficiency filtering (Agent 07).
            max_efficiency_score: Maximum efficiency score to trade.
            min_priority_score: Minimum priority score to trade.
            use_timing_optimization: Enable timing optimization (Agent 08).
            min_hours_before_expiry: Minimum hours before expiry to enter.
            max_hours_before_expiry: Maximum hours before expiry to enter.
        """
        # Initialize base class
        super().__init__()
        
        # Initialize mixins
        self.use_efficiency_filter = use_efficiency_filter
        if use_efficiency_filter:
            MarketEfficiencyMixin.__init__(
                self,
                use_efficiency_filter=use_efficiency_filter,
                max_efficiency_score=max_efficiency_score,
                min_priority_score=min_priority_score,
            )
        
        self.use_timing_optimization = use_timing_optimization
        if use_timing_optimization:
            self.initialize_timing_optimizer(
                min_hours_before_expiry=min_hours_before_expiry,
                max_hours_before_expiry=max_hours_before_expiry,
                timing_confidence_multiplier=1.1,  # Lower boost for learning strategy
                skip_late_entries=True,
                skip_early_entries=False,
            )
        
        self.base_confidence = base_confidence
        self.learning_rate = learning_rate
        
        # Internal state
        self._performance_by_condition: dict[str, dict[str, float]] = defaultdict(
            lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0}
        )
        self._total_trades = 0
        self._total_wins = 0

    @property
    def name(self) -> str:
        """Strategy name."""
        return "learning_strategy"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    @property
    def is_stateful(self) -> bool:
        """This is a stateful strategy."""
        return True

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate signals with learned confidence.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with adjusted confidence based on learning.
        """
        # ENHANCEMENT 1: Check market efficiency first (Agent 07 integration)
        if self.use_efficiency_filter:
            should_trade, reason = self.should_trade_market(market, market_data)
            if not should_trade:
                logger.debug(
                    "market_filtered_by_efficiency",
                    market_id=market.id,
                    strategy=self.name,
                    reason=reason,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"condition": "filtered_by_efficiency", "reason": reason},
                    metadata={"filter_reason": reason},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # ENHANCEMENT 2: Check timing optimization (Agent 08 integration)
        if self.use_timing_optimization:
            should_enter, timing_reason = self.should_enter_now(market_data)
            if not should_enter:
                logger.debug(
                    "entry_skipped_by_timing",
                    market_id=market.id,
                    strategy=self.name,
                    reason=timing_reason,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"condition": "filtered_by_timing", "reason": timing_reason},
                    metadata={"timing_reason": timing_reason},
                    timestamp=datetime.now(timezone.utc),
                )
        
        signals = []
        
        # Determine market condition (simplified)
        market_condition = self._classify_market_condition(market_data)
        
        # Get learned confidence for this condition
        confidence = self._get_learned_confidence(market_condition)
        
        # Simple signal generation (in production, would use more sophisticated logic)
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                prices = market_data.ohlcv["close"].dropna()
                if len(prices) >= 2:
                    # Simple momentum signal
                    current_price = float(prices.iloc[-1])
                    past_price = float(prices.iloc[-2])
                    momentum = (current_price - past_price) / past_price
                    
                    if abs(momentum) > 0.01 and confidence > 0.5:  # 1% move and sufficient confidence
                        direction = SignalDirection.LONG if momentum > 0 else SignalDirection.SHORT
                        strength = min(1.0, abs(momentum) * 10.0)
                        
                        # ENHANCEMENT 3: Adjust strength by efficiency (Agent 07)
                        if self.use_efficiency_filter:
                            strength = self.adjust_signal_confidence_by_efficiency(
                                strength, market, market_data
                            )
                        
                        # ENHANCEMENT 4: Adjust strength by timing (Agent 08)
                        if self.use_timing_optimization:
                            strength = self.adjust_signal_confidence_by_timing(
                                strength, market_data
                            )
                        
                        # Get outcome ID from market_data.all_outcomes
                        if market_data.all_outcomes and len(market_data.all_outcomes) > 0:
                            outcome = market_data.all_outcomes[0]  # Use primary outcome
                            signal = Signal(
                                market_id=market.id,
                                outcome_id=outcome.id,  # Use actual outcome ID, not market.id!
                                direction=direction,
                                strength=strength,
                                source=self.name,
                                metadata={
                                    "momentum": str(momentum),
                                    "market_condition": market_condition,
                                    "learned_confidence": str(confidence),
                                    "efficiency_adjusted": self.use_efficiency_filter,
                                    "timing_adjusted": self.use_timing_optimization,
                                    "fair_value": str(self.estimate_fair_value(current_price, direction, strength)),
                                },
                            )
                            signals.append(signal)

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "condition": market_condition,
                "learned_confidence": confidence,
            },
            metadata={
                "total_trades": self._total_trades,
                "win_rate": self._total_wins / self._total_trades if self._total_trades > 0 else 0.0,
                "market_condition": market_condition,
                "efficiency_filter_active": self.use_efficiency_filter,
                "timing_optimization_active": self.use_timing_optimization,
            },
            timestamp=datetime.now(timezone.utc),
        )

    def update_state(self, result: StrategyResult, outcome: TradeOutcome) -> None:
        """Update internal state based on trade outcome.
        
        Args:
            result: Original strategy result that led to trade.
            outcome: Trade outcome (profit/loss).
        """
        # Get market condition from result
        market_condition = result.market_conditions.get("condition", "unknown")
        
        # Update performance tracking
        perf = self._performance_by_condition[market_condition]
        
        if outcome.was_profitable:
            perf["wins"] += 1
            self._total_wins += 1
        else:
            perf["losses"] += 1
        
        perf["total_pnl"] += outcome.pnl
        self._total_trades += 1
        
        logger.debug(
            "state_updated",
            strategy=self.name,
            market_condition=market_condition,
            was_profitable=outcome.was_profitable,
            pnl=outcome.pnl,
            total_trades=self._total_trades,
        )

    def reset_state(self) -> None:
        """Reset strategy state."""
        self._performance_by_condition.clear()
        self._total_trades = 0
        self._total_wins = 0
        logger.debug("state_reset", strategy=self.name)

    def _classify_market_condition(self, market_data: MarketData) -> str:
        """Classify current market condition.
        
        Args:
            market_data: Market data.
        
        Returns:
            Market condition string.
        """
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return "unknown"
        
        if "close" not in market_data.ohlcv.columns:
            return "unknown"
        
        prices = market_data.ohlcv["close"].dropna()
        
        if len(prices) < 10:
            return "unknown"
        
        # Simple classification based on volatility
        returns = prices.pct_change().dropna()
        volatility = returns.std()
        
        if volatility > 0.02:
            return "volatile"
        elif volatility < 0.005:
            return "stable"
        else:
            return "normal"

    def _get_learned_confidence(self, market_condition: str) -> float:
        """Get learned confidence for market condition.
        
        Args:
            market_condition: Market condition.
        
        Returns:
            Confidence level (0.0 to 1.0).
        """
        perf = self._performance_by_condition[market_condition]
        total = perf["wins"] + perf["losses"]
        
        if total == 0:
            # No experience - use base confidence
            return self.base_confidence
        
        # Calculate win rate
        win_rate = perf["wins"] / total if total > 0 else 0.0
        
        # Adjust confidence based on win rate
        # Win rate > 0.5 increases confidence, < 0.5 decreases it
        adjustment = (win_rate - 0.5) * 2.0  # -1.0 to 1.0
        
        # Apply learning rate
        adjusted_confidence = self.base_confidence + (adjustment * self.learning_rate)
        
        # Clamp to [0.0, 1.0]
        return max(0.0, min(1.0, adjusted_confidence))
