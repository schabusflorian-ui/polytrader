"""
Trend following strategy example.

Demonstrates a stateless strategy using moving average crossover
to detect trends and generate trading signals.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.market_efficiency_mixin import MarketEfficiencyMixin
from polytrader.signals.polymarket.strategies.time_decay_mixin import TimeDecayMixin

logger = get_logger(__name__)


class TrendFollowingStrategy(MarketEfficiencyMixin, TimeDecayMixin, BaseStrategy):
    """Trend following strategy using moving average crossover.
    
    This is an example stateless strategy that:
    - Uses moving average crossover to detect trends
    - Generates LONG signals when short MA > long MA (uptrend)
    - Generates SHORT signals when short MA < long MA (downtrend)
    - Confidence based on MA divergence
    
    Example:
        ```python
        strategy = TrendFollowingStrategy(
            short_period=5,
            long_period=20,
            min_strength=0.6,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        short_period: int = 5,
        long_period: int = 20,
        min_strength: float = 0.6,
        use_efficiency_filter: bool = True,
        max_efficiency_score: float = 0.7,
        min_priority_score: float = 0.3,
        use_timing_optimization: bool = True,
        min_hours_before_expiry: float = 2.0,
        max_hours_before_expiry: float = 720.0,
    ):
        """Initialize trend following strategy.
        
        Args:
            short_period: Short moving average period.
            long_period: Long moving average period.
            min_strength: Minimum signal strength to generate signal.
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
                timing_confidence_multiplier=1.25,  # Strong boost for trend following
                skip_late_entries=True,
                skip_early_entries=False,
            )
        
        self.short_period = short_period
        self.long_period = long_period
        self.min_strength = min_strength

    @property
    def name(self) -> str:
        """Strategy name."""
        return "trend_following"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate trend signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data (should contain OHLCV).
            context: Strategy context.
        
        Returns:
            Strategy result with signals if trend detected.
        """
        # ENHANCEMENT 1: Check market efficiency first (Agent 07 integration)
        if self.use_efficiency_filter:
            should_trade, reason = self.should_trade_market(market, market_data)
            if not should_trade:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"filtered": True, "reason": reason},
                    metadata={"efficiency_filter": reason},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # ENHANCEMENT 2: Check timing optimization (Agent 08 integration)
        if self.use_timing_optimization:
            if not self.should_enter_now(market_data):
                timing_meta = self.get_timing_metadata(market_data)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"filtered": True, "reason": "timing_not_optimal"},
                    metadata={"timing_filter": timing_meta},
                    timestamp=datetime.now(timezone.utc),
                )
        
        signals = []
        confidence = 0.0

        # Check if we have OHLCV data
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            logger.debug(
                "no_ohlcv_data",
                market_id=market.id,
                strategy=self.name,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_ohlcv_data"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        # Get outcomes for this market
        # Use first outcome (primary outcome) from market_data.all_outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_outcomes"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )
        
        outcome = market_data.all_outcomes[0]  # Use primary outcome
        outcome_id = outcome.id  # Use actual outcome ID, not market.id!
        
        # Extract close prices
        if "close" not in market_data.ohlcv.columns:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_close_prices"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        prices = market_data.ohlcv["close"].dropna()
        
        if len(prices) < self.long_period:
            logger.debug(
                "insufficient_data",
                market_id=market.id,
                required=self.long_period,
                available=len(prices),
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_data"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        # Calculate moving averages
        ma_short = prices.rolling(window=self.short_period).mean()
        ma_long = prices.rolling(window=self.long_period).mean()

        # Get latest values
        if pd.isna(ma_short.iloc[-1]) or pd.isna(ma_long.iloc[-1]):
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "ma_calculation_failed"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        ma_short_val = float(ma_short.iloc[-1])
        ma_long_val = float(ma_long.iloc[-1])
        current_price = float(prices.iloc[-1])

        # Determine signal direction and strength
        if ma_short_val > ma_long_val:
            # Uptrend - LONG signal
            direction = SignalDirection.LONG
            # Strength based on divergence
            divergence = (ma_short_val - ma_long_val) / ma_long_val
            base_strength = min(1.0, divergence * 10.0)  # Normalize
        elif ma_short_val < ma_long_val:
            # Downtrend - SHORT signal
            direction = SignalDirection.SHORT
            divergence = (ma_long_val - ma_short_val) / ma_long_val
            base_strength = min(1.0, divergence * 10.0)
        else:
            # No clear trend
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"trend": "none"},
                metadata={
                    "ma_short": str(ma_short_val),
                    "ma_long": str(ma_long_val),
                },
                timestamp=datetime.now(timezone.utc),
            )

        # ENHANCEMENT 3: Adjust strength based on market efficiency
        adjusted_strength = base_strength
        if self.use_efficiency_filter:
            adjusted_strength = self.adjust_signal_confidence_by_efficiency(
                base_confidence=base_strength,
                market=market,
                market_data=market_data,
            )
        
        # ENHANCEMENT 4: Adjust confidence based on timing quality
        strength = adjusted_strength
        if self.use_timing_optimization:
            strength = self.adjust_signal_confidence_by_timing(
                base_confidence=adjusted_strength,
                market_data=market_data,
            )

        # Check minimum strength threshold
        if strength < self.min_strength:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"trend": "weak"},
                metadata={
                    "strength": str(strength),
                    "min_strength": str(self.min_strength),
                },
                timestamp=datetime.now(timezone.utc),
            )

        # Confidence equals strength for this strategy
        confidence = strength

        # Build signal metadata
        signal_metadata = {
            "ma_short": str(ma_short_val),
            "ma_long": str(ma_long_val),
            "current_price": str(current_price),
            "divergence": str(divergence),
        }
        
        # Add timing metadata if available
        if self.use_timing_optimization:
            signal_metadata["timing"] = self.get_timing_metadata(market_data)
        signal_metadata["fair_value"] = str(self.estimate_fair_value(current_price, direction, strength))

        # Create signal
        # Use outcome ID from market_data.all_outcomes
        signal = Signal(
            market_id=market.id,
            outcome_id=outcome_id,  # Actual outcome ID from all_outcomes
            direction=direction,
            strength=strength,
            source=self.name,
            metadata=signal_metadata,
        )

        signals.append(signal)

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "trend": "up" if direction == SignalDirection.LONG else "down",
                "strength": strength,
            },
            metadata={
                "ma_short": str(ma_short_val),
                "ma_long": str(ma_long_val),
                "current_price": str(current_price),
                "short_period": self.short_period,
                "long_period": self.long_period,
            },
            timestamp=datetime.now(timezone.utc),
        )
