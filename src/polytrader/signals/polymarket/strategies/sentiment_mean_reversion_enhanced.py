"""
Enhanced Sentiment Mean Reversion Strategy with Regime Detection.

Improvements over base strategy:
- ADX-based regime detection (only trade in range-bound markets)
- Dynamic Bollinger Band width based on volatility
- Multi-timeframe confirmation
- Sentiment divergence requirement for higher conviction
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid
import statistics

from types import SimpleNamespace

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.adaptive_parameters import (
    AdaptiveParameterOptimizer,
    MarketRegime
)


def _df_to_bars(df) -> list:
    """Convert OHLCV DataFrame to list of bar objects with .open/.high/.low/.close/.volume."""
    import pandas as pd
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return []
    bars = []
    for _, row in df.iterrows():
        bars.append(SimpleNamespace(
            open=float(row.get("open", 0)),
            high=float(row.get("high", 0)),
            low=float(row.get("low", 0)),
            close=float(row.get("close", 0)),
            volume=float(row.get("volume", 0)),
        ))
    return bars

logger = get_logger(__name__)


class SentimentMeanReversionEnhanced(BaseStrategy):
    """
    Enhanced mean reversion strategy with regime detection.
    
    Professional Enhancements:
    1. ADX-based regime filter
       - Only trade when ADX < 20 (range-bound)
       - Skip when ADX > 25 (strong trend)
    
    2. Dynamic Bollinger Bands
       - Volatility-adjusted band width
       - Adaptive std_multiplier
    
    3. Sentiment divergence confirmation
       - Require whale/retail divergence alignment
       - Boost confidence when sentiment supports mean reversion
    
    4. Multi-timeframe validation
       - Check that price hasn't been trending on higher timeframe
    """
    
    def __init__(
        self,
        lookback_period: int = 20,
        base_std_multiplier: float = 1.8,
        use_dynamic_bands: bool = True,
        min_z_score: float = 1.0,
        require_regime_filter: bool = True,
        adx_threshold: float = 20.0,
        require_sentiment_alignment: bool = True,
        min_liquidity: Decimal = Decimal("500"),  # Reduced from $5000 - data provider already filters
        use_adaptive_parameters: bool = True,
        backtest_mode: bool = False,
    ):
        """Initialize enhanced mean reversion strategy.
        
        Args:
            lookback_period: Period for mean calculation
            base_std_multiplier: Base multiplier for bands (adjusted dynamically)
            use_dynamic_bands: Enable volatility-based band adjustment
            min_z_score: Minimum z-score to generate signal
            require_regime_filter: Require range-bound regime
            adx_threshold: ADX threshold for range-bound detection
            require_sentiment_alignment: Require sentiment confirmation
            min_liquidity: Minimum market liquidity
            use_adaptive_parameters: Use adaptive parameter optimizer
            backtest_mode: If True, use relaxed thresholds to generate more signals
        """
        super().__init__()
        
        self.lookback_period = lookback_period
        self.base_std_multiplier = base_std_multiplier
        self.use_dynamic_bands = use_dynamic_bands
        self.require_regime_filter = require_regime_filter
        self.adx_threshold = adx_threshold
        self.require_sentiment_alignment = require_sentiment_alignment
        self.min_liquidity = min_liquidity
        self.use_adaptive_parameters = use_adaptive_parameters
        self.backtest_mode = backtest_mode
        
        # Z-score threshold (relaxed in backtest mode)
        if backtest_mode:
            self.min_z_score = min(min_z_score, 0.3)  # Relaxed threshold
        else:
            self.min_z_score = min_z_score
        
        # Initialize adaptive optimizer
        if self.use_adaptive_parameters:
            self.param_optimizer = AdaptiveParameterOptimizer()
        else:
            self.param_optimizer = None
        
        # Sentiment divergence calculator (optional)
        self._sentiment_divergence_calc = None
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "sentiment_mean_reversion_enhanced"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "2.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for mean reversion opportunities."""
        
        # Check liquidity
        if market.liquidity < self.min_liquidity:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "insufficient_liquidity"},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Require OHLCV data — convert DataFrame to bar objects
        ohlcv_bars = market_data.ohlcv_bars or _df_to_bars(market_data.ohlcv)
        if not ohlcv_bars or len(ohlcv_bars) < self.lookback_period + 10:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "insufficient_data"},
                timestamp=datetime.now(timezone.utc),
            )

        # Get adaptive parameters if enabled
        if self.param_optimizer:
            params = self.param_optimizer.get_optimal_parameters(
                self.name,
                ohlcv_bars,
                market
            )
            std_multiplier = params.std_multiplier
            lookback = params.lookback_period
            min_z = params.min_z_score
        else:
            std_multiplier = self.base_std_multiplier
            lookback = self.lookback_period
            min_z = self.min_z_score
        
        # Apply regime filter
        if self.require_regime_filter:
            is_range_bound = self._is_range_bound(ohlcv_bars)
            if not is_range_bound:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reason": "trending_regime_detected"},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # Calculate Bollinger Bands
        recent_bars = ohlcv_bars[-lookback:]
        prices = [float(bar.close) for bar in recent_bars]
        
        mean_val = statistics.mean(prices)
        std_val = statistics.stdev(prices) if len(prices) > 1 else 0.0
        
        # Dynamic band adjustment
        if self.use_dynamic_bands:
            std_multiplier = self._calculate_dynamic_multiplier(
                ohlcv_bars,
                std_multiplier
            )
        
        upper_band = mean_val + (std_val * std_multiplier)
        lower_band = mean_val - (std_val * std_multiplier)
        
        current_price = float(ohlcv_bars[-1].close)
        
        # Calculate z-score
        if std_val == 0:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "zero_volatility"},
                timestamp=datetime.now(timezone.utc),
            )
        
        z_score = (current_price - mean_val) / std_val
        
        # Check if outside bands
        if abs(z_score) < min_z:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "insufficient_deviation", "z_score": str(z_score)},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Determine signal direction
        if current_price > upper_band:
            # Price above upper band - expect reversion DOWN (SHORT)
            signal_direction = SignalDirection.SHORT
            deviation_score = (current_price - upper_band) / std_val
        elif current_price < lower_band:
            # Price below lower band - expect reversion UP (LONG)
            signal_direction = SignalDirection.LONG
            deviation_score = (lower_band - current_price) / std_val
        else:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "within_bands"},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Base confidence from z-score
        base_confidence = min(0.85, 0.5 + abs(z_score) * 0.15)
        
        # Sentiment alignment check
        sentiment_aligns = False
        sentiment_divergence = 0.0
        
        if self.require_sentiment_alignment and self._sentiment_divergence_calc:
            try:
                # Check if sentiment supports mean reversion
                # (e.g., whales buying when price is low)
                sentiment_aligns, sentiment_divergence = self._check_sentiment_alignment(
                    signal_direction,
                    market.id
                )
                
                if not sentiment_aligns:
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={},
                        metadata={
                            "reason": "sentiment_not_aligned",
                            "divergence": str(sentiment_divergence)
                        },
                        timestamp=datetime.now(timezone.utc),
                    )
                
                # Boost confidence when sentiment strongly supports
                if abs(sentiment_divergence) > 0.3:
                    base_confidence *= 1.15
            
            except Exception as e:
                logger.debug("sentiment_alignment_check_failed", error=str(e))
        
        # Multi-timeframe validation
        mtf_boost = self._multi_timeframe_validation(ohlcv_bars, signal_direction)
        
        # Calculate final confidence
        final_confidence = base_confidence * mtf_boost
        final_confidence = min(0.90, max(0.5, final_confidence))
        
        # Fair value is the mean (reversion target)
        fair_value_estimate = max(0.01, min(0.99, mean_val))

        # Create signal
        signal = Signal(
            signal_id=str(uuid.uuid4()),
            strategy_name=self.name,
            market_id=market.id,
            outcome_id=market_data.all_outcomes[0].id if market_data.all_outcomes else market.id,
            direction=signal_direction,
            confidence=final_confidence,
            entry_price=Decimal(str(current_price)),
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=6),
            metadata={
                "current_price": str(current_price),
                "mean": str(mean_val),
                "std": str(std_val),
                "upper_band": str(upper_band),
                "lower_band": str(lower_band),
                "z_score": str(z_score),
                "sentiment_divergence": str(sentiment_divergence),
                "sentiment_aligns": str(sentiment_aligns),
                "lookback_period": str(lookback),
                "std_multiplier": str(std_multiplier),
                "mtf_boost": str(mtf_boost),
                "fair_value": str(fair_value_estimate),
            }
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=final_confidence,
            market_conditions={},
            metadata={
                "strategy_type": "mean_reversion_enhanced",
                "regime": "range_bound",
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def _is_range_bound(self, ohlcv_bars: list) -> bool:
        """
        Check if market is range-bound using ADX approximation.
        
        ADX < 20 = range-bound (good for mean reversion)
        ADX > 25 = trending (skip mean reversion)
        """
        if len(ohlcv_bars) < 30:
            return True  # Assume range-bound if insufficient data
        
        # Calculate ADX approximation
        adx = self._calculate_adx_approx(ohlcv_bars)
        
        is_range_bound = adx < self.adx_threshold
        
        logger.debug(
            "regime_check",
            adx=adx,
            is_range_bound=is_range_bound,
            threshold=self.adx_threshold
        )
        
        return is_range_bound
    
    def _calculate_adx_approx(self, ohlcv_bars: list, period: int = 14) -> float:
        """
        Calculate ADX approximation.
        
        Simplified ADX using directional movement.
        Returns: 0 (no trend) to 100 (strong trend)
        """
        if len(ohlcv_bars) < period + 1:
            return 0.0
        
        recent_bars = ohlcv_bars[-(period + 1):]
        
        # Calculate directional movements
        up_moves = []
        down_moves = []
        
        for i in range(1, len(recent_bars)):
            high_diff = float(recent_bars[i].high) - float(recent_bars[i-1].high)
            low_diff = float(recent_bars[i-1].low) - float(recent_bars[i].low)
            
            if high_diff > low_diff and high_diff > 0:
                up_moves.append(high_diff)
                down_moves.append(0)
            elif low_diff > high_diff and low_diff > 0:
                down_moves.append(low_diff)
                up_moves.append(0)
            else:
                up_moves.append(0)
                down_moves.append(0)
        
        if not up_moves:
            return 0.0
        
        # Average directional movements
        avg_up = statistics.mean(up_moves)
        avg_down = statistics.mean(down_moves)
        
        # Calculate directional index
        total_movement = avg_up + avg_down
        if total_movement == 0:
            return 0.0
        
        dx = abs(avg_up - avg_down) / total_movement * 100
        
        return dx
    
    def _calculate_dynamic_multiplier(
        self,
        ohlcv_bars: list,
        base_multiplier: float
    ) -> float:
        """
        Calculate dynamic Bollinger Band multiplier based on volatility regime.
        
        High volatility = wider bands
        Low volatility = tighter bands
        """
        if len(ohlcv_bars) < 40:
            return base_multiplier
        
        # Calculate recent volatility vs historical
        recent_bars = ohlcv_bars[-20:]
        historical_bars = ohlcv_bars[-40:-20]
        
        recent_returns = []
        for i in range(1, len(recent_bars)):
            prev = float(recent_bars[i-1].close)
            curr = float(recent_bars[i].close)
            if prev > 0:
                recent_returns.append(abs(curr - prev) / prev)
        
        hist_returns = []
        for i in range(1, len(historical_bars)):
            prev = float(historical_bars[i-1].close)
            curr = float(historical_bars[i].close)
            if prev > 0:
                hist_returns.append(abs(curr - prev) / prev)
        
        if not recent_returns or not hist_returns:
            return base_multiplier
        
        recent_vol = statistics.mean(recent_returns)
        hist_vol = statistics.mean(hist_returns)
        
        if hist_vol == 0:
            return base_multiplier
        
        vol_ratio = recent_vol / hist_vol
        
        # Adjust multiplier: high vol = wider, low vol = tighter
        adjustment = (vol_ratio - 1.0) * 0.3
        dynamic_multiplier = base_multiplier * (1 + adjustment)
        
        # Keep within reasonable bounds
        dynamic_multiplier = max(1.2, min(2.5, dynamic_multiplier))
        
        return dynamic_multiplier
    
    def _check_sentiment_alignment(
        self,
        signal_direction: SignalDirection,
        market_id: str
    ) -> tuple[bool, float]:
        """
        Check if sentiment aligns with mean reversion signal.
        
        Returns: (aligns: bool, divergence: float)
        """
        # This would use SentimentDivergenceCalculator in production
        # For now, return neutral
        return True, 0.0
    
    def _multi_timeframe_validation(
        self,
        ohlcv_bars: list,
        signal_direction: SignalDirection
    ) -> float:
        """
        Validate signal on higher timeframe.
        
        Returns: Boost multiplier (0.8 to 1.2)
        """
        if len(ohlcv_bars) < 50:
            return 1.0
        
        # Check longer-term trend
        long_term_bars = ohlcv_bars[-50:]
        prices = [float(bar.close) for bar in long_term_bars]
        
        # Linear regression to detect long-term trend
        time_index = list(range(len(prices)))
        mean_price = statistics.mean(prices)
        mean_time = statistics.mean(time_index)
        
        numerator = sum(
            (t - mean_time) * (p - mean_price)
            for t, p in zip(time_index, prices)
        )
        denominator = sum((t - mean_time) ** 2 for t in time_index)
        
        if denominator == 0:
            return 1.0
        
        slope = numerator / denominator
        
        # If long-term trend opposes mean reversion, reduce confidence
        # If long-term trend supports, boost confidence
        if signal_direction == SignalDirection.LONG and slope < -0.001:
            # Long signal but downtrend = reduced confidence
            return 0.85
        elif signal_direction == SignalDirection.SHORT and slope > 0.001:
            # Short signal but uptrend = reduced confidence
            return 0.85
        else:
            # Trend supports or neutral
            return 1.1
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal
    ) -> list[RiskControl]:
        """Generate risk controls for mean reversion trade."""
        
        return [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.25,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=4),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
