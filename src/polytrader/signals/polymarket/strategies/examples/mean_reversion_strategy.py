"""
Mean reversion strategy example.

Demonstrates a stateless strategy using Bollinger Bands or Z-score
to detect oversold/overbought conditions.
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


class MeanReversionStrategy(MarketEfficiencyMixin, TimeDecayMixin, BaseStrategy):
    """Mean reversion strategy using Bollinger Bands.
    
    This is an example stateless strategy that:
    - Uses Bollinger Bands to detect oversold/overbought conditions
    - Generates LONG signals when price < lower band (oversold)
    - Generates SHORT signals when price > upper band (overbought)
    - Confidence based on deviation from mean
    
    Example:
        ```python
        strategy = MeanReversionStrategy(
            lookback_period=20,
            std_multiplier=2.0,
            min_z_score=1.5,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        lookback_period: int = 20,
        std_multiplier: float = 2.0,
        min_z_score: float = 1.5,
        use_efficiency_filter: bool = True,
        max_efficiency_score: float = 0.7,
        min_priority_score: float = 0.3,
        use_timing_optimization: bool = True,
        min_hours_before_expiry: float = 1.0,
        max_hours_before_expiry: float = 720.0,
    ):
        """Initialize mean reversion strategy.
        
        Args:
            lookback_period: Period for calculating mean and std dev.
            std_multiplier: Multiplier for Bollinger Bands (e.g., 2.0 = 2 std devs).
            min_z_score: Minimum Z-score to generate signal.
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
                timing_confidence_multiplier=1.15,  # Moderate boost for mean reversion
                skip_late_entries=True,
                skip_early_entries=False,
            )
        
        self.lookback_period = lookback_period
        self.std_multiplier = std_multiplier
        self.min_z_score = min_z_score

    @property
    def name(self) -> str:
        """Strategy name."""
        return "mean_reversion"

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
        """Analyze market and generate mean reversion signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data (should contain OHLCV).
            context: Strategy context.
        
        Returns:
            Strategy result with signals if mean reversion opportunity detected.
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
                    market_conditions={"filtered": True, "reason": reason},
                    metadata={"efficiency_filter": reason},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # ENHANCEMENT 2: Check timing optimization (Agent 08 integration)
        if self.use_timing_optimization:
            if not self.should_enter_now(market_data):
                logger.debug(
                    "market_filtered_by_timing",
                    market_id=market.id,
                    strategy=self.name,
                )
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
        
        if len(prices) < self.lookback_period:
            logger.debug(
                "insufficient_data",
                market_id=market.id,
                required=self.lookback_period,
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

        # Calculate Bollinger Bands
        mean = prices.rolling(window=self.lookback_period).mean()
        std = prices.rolling(window=self.lookback_period).std()

        # Get latest values
        if pd.isna(mean.iloc[-1]) or pd.isna(std.iloc[-1]):
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "bb_calculation_failed"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        mean_val = float(mean.iloc[-1])
        std_val = float(std.iloc[-1])
        current_price = float(prices.iloc[-1])

        if std_val == 0:
            # No volatility - no signal
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_volatility"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        # Calculate Z-score
        z_score = (current_price - mean_val) / std_val

        # Calculate Bollinger Bands
        upper_band = mean_val + (self.std_multiplier * std_val)
        lower_band = mean_val - (self.std_multiplier * std_val)

        # Determine signal direction
        if current_price < lower_band:
            # Oversold - LONG signal (expect price to revert up)
            direction = SignalDirection.LONG
            # Strength based on how far below lower band
            deviation = (lower_band - current_price) / std_val
            strength = min(1.0, deviation / self.std_multiplier)
        elif current_price > upper_band:
            # Overbought - SHORT signal (expect price to revert down)
            direction = SignalDirection.SHORT
            deviation = (current_price - upper_band) / std_val
            strength = min(1.0, deviation / self.std_multiplier)
        else:
            # Price within bands - no signal
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"position": "within_bands"},
                metadata={
                    "z_score": str(z_score),
                    "upper_band": str(upper_band),
                    "lower_band": str(lower_band),
                    "current_price": str(current_price),
                },
                timestamp=datetime.now(timezone.utc),
            )

        # Check minimum Z-score threshold
        if abs(z_score) < self.min_z_score:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"z_score": "below_threshold"},
                metadata={
                    "z_score": str(z_score),
                    "min_z_score": str(self.min_z_score),
                },
                timestamp=datetime.now(timezone.utc),
            )

        # ENHANCEMENT 3: Adjust confidence based on market efficiency
        base_confidence = strength
        if self.use_efficiency_filter:
            base_confidence = self.adjust_signal_confidence_by_efficiency(
                base_confidence=base_confidence,
                market=market,
                market_data=market_data,
            )
        
        # ENHANCEMENT 4: Adjust confidence based on timing quality
        confidence = base_confidence
        if self.use_timing_optimization:
            confidence = self.adjust_signal_confidence_by_timing(
                base_confidence=confidence,
                market_data=market_data,
            )

        # Create signal - get outcome ID from market_data
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_outcomes"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Use first outcome (primary outcome)
        outcome = market_data.all_outcomes[0]
        
        # Build signal metadata
        signal_metadata = {
            "z_score": str(z_score),
            "upper_band": str(upper_band),
            "lower_band": str(lower_band),
            "mean": str(mean_val),
            "std": str(std_val),
        }
        
        # Add timing metadata if available
        if self.use_timing_optimization:
            signal_metadata["timing"] = self.get_timing_metadata(market_data)
        signal_metadata["fair_value"] = str(self.estimate_fair_value(current_price, direction, strength))

        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,  # Use actual outcome ID, not market.id!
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
                "condition": "oversold" if direction == SignalDirection.LONG else "overbought",
                "z_score": z_score,
            },
            metadata={
                "z_score": str(z_score),
                "upper_band": str(upper_band),
                "lower_band": str(lower_band),
                "mean": str(mean_val),
                "std": str(std_val),
                "current_price": str(current_price),
                "lookback_period": self.lookback_period,
                "std_multiplier": self.std_multiplier,
            },
            timestamp=datetime.now(timezone.utc),
        )
