"""
Sentiment Mean Reversion Strategy.

Combines technical mean reversion with sentiment divergence.
Edge: Technical + sentiment alignment = higher win rate.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Sequence
import uuid

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.adaptive_parameters import (
    AdaptiveParameterOptimizer,
    MarketRegime,
)

logger = get_logger(__name__)


class SentimentMeanReversionStrategy(BaseStrategy):
    """Mean reversion enhanced by sentiment divergence.
    
    Strategy Logic:
    - Combines Bollinger Bands (technical) with sentiment divergence
    - Only trades mean reversion when sentiment supports it
    - Example: Price oversold (< lower BB) AND whales accumulating = strong LONG
    - Example: Price overbought (> upper BB) AND whales distributing = strong SHORT
    
    Edge:
    - Technical + sentiment alignment = higher win rate than either alone
    - Reduces false signals from pure technical analysis
    - Catches mean reversion moves backed by smart money
    
    Example:
        ```python
        strategy = SentimentMeanReversionStrategy(
            lookback_period=20,
            std_multiplier=2.0,
            min_z_score=1.5,
            min_sentiment_divergence=0.2,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        lookback_period: int = 20,
        std_multiplier: float = 1.5,  # More permissive (was 2.0, then 1.8)
        min_z_score: float = 1.0,  # More permissive (was 1.5, then 1.3)
        min_sentiment_divergence: float = 0.2,
        require_sentiment_alignment: bool = False,  # Make optional by default
        use_orderbook_pressure: bool = True,
        min_liquidity: Decimal = Decimal("500"),  # Reduced from $5000 - data provider already filters
        blocked_categories: Optional[Sequence[str]] = (),  # Removed default sports exclusion
        allowed_categories: Optional[Sequence[str]] = (),
        use_regime_filter: bool = True,
        backtest_mode: bool = False,
    ):
        """Initialize sentiment mean reversion strategy.
        
        Args:
            lookback_period: Period for Bollinger Bands calculation.
            std_multiplier: Standard deviation multiplier for bands.
            min_z_score: Minimum Z-score to generate signal.
            min_sentiment_divergence: Minimum sentiment divergence for alignment.
            require_sentiment_alignment: Require sentiment to support technical signal.
            use_orderbook_pressure: Use orderbook as additional confirmation.
            min_liquidity: Minimum market liquidity.
            blocked_categories: Market categories to skip (e.g. sports).
            allowed_categories: If non-empty, only trade these categories.
            use_regime_filter: Skip or down-weight trending regimes.
            backtest_mode: If True, use relaxed thresholds to generate more signals for analysis.
        """
        super().__init__()
        
        self.lookback_period = lookback_period
        self.std_multiplier = std_multiplier
        self.min_z_score = min_z_score
        self.min_sentiment_divergence = min_sentiment_divergence
        self.require_sentiment_alignment = require_sentiment_alignment
        self.use_orderbook_pressure = use_orderbook_pressure
        self.min_liquidity = min_liquidity
        self.blocked_categories = tuple(blocked_categories or ())
        self.allowed_categories = tuple(allowed_categories or ())
        self.use_regime_filter = use_regime_filter
        self.backtest_mode = backtest_mode
        self._param_optimizer = AdaptiveParameterOptimizer() if use_regime_filter else None
        
        # Z-score thresholds (relaxed in backtest mode to generate more signals)
        if backtest_mode:
            self.z_score_hard_block = 0.1  # Was 0.3
            self.z_score_outside_bands = 0.3  # Was 0.5
            self.z_score_inside_bands = 0.4  # Was 0.7
        else:
            self.z_score_hard_block = 0.3
            self.z_score_outside_bands = 0.5
            self.z_score_inside_bands = 0.7

    @property
    def name(self) -> str:
        """Strategy name."""
        return "sentiment_mean_reversion"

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
        """Analyze market for sentiment-enhanced mean reversion signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals if conditions met.
        """
        # Validate market has outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return self._empty_result("no_outcomes")
        
        # Check minimum liquidity
        if market.liquidity and market.liquidity < self.min_liquidity:
            return self._empty_result("insufficient_liquidity")

        # Category filter (ex-ante)
        category = getattr(market, "category", None) or ""
        if self.blocked_categories and category and category.lower() in (c.lower() for c in self.blocked_categories):
            return self._empty_result("category_excluded", metadata={"category": str(category)})
        if self.allowed_categories and category and category.lower() not in (c.lower() for c in self.allowed_categories):
            return self._empty_result("category_excluded", metadata={"category": str(category)})
        
        # Need OHLCV data for Bollinger Bands
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return self._empty_result("no_ohlcv_data")
        
        if "close" not in market_data.ohlcv.columns:
            return self._empty_result("no_close_prices")
        
        # Regime filter: skip or down-weight trending (mean reversion works best in range-bound)
        regime = None
        regime_boost = 1.0
        if self._param_optimizer and len(market_data.ohlcv) >= 10:
            params = self._param_optimizer.get_optimal_parameters_from_df(
                self.name, market_data.ohlcv, market
            )
            regime = params.regime
            if regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN):
                return self._empty_result(
                    "trending_regime",
                    metadata={"regime": regime.value if regime else "unknown"},
                )
            regime_boost = 1.0 if regime in (MarketRegime.MEAN_REVERTING, MarketRegime.CHOPPY) else (0.5 if regime == MarketRegime.HIGH_VOLATILITY else 0.8)
        
        # Get primary outcome
        outcome = market_data.all_outcomes[0]
        
        # Extract close prices
        prices = market_data.ohlcv["close"].dropna()
        
        if len(prices) < self.lookback_period:
            return self._empty_result(
                "insufficient_data",
                metadata={
                    "required": self.lookback_period,
                    "available": len(prices),
                }
            )
        
        # Calculate Bollinger Bands
        bb_result = self._calculate_bollinger_bands(prices)
        if bb_result is None:
            return self._empty_result("bb_calculation_failed")
        
        current_price, mean_val, std_val, upper_band, lower_band, z_score = bb_result
        
        # Simplified, more permissive logic: Use Z-score as primary filter
        # Price outside bands: Very permissive (0.4)
        # Price within bands: Moderate threshold (0.6)
        # This allows mean reversion signals when price deviates from mean
        
        price_outside_bands = (current_price < lower_band or current_price > upper_band)
        
        # Determine minimum Z-score required
        # Use instance thresholds (relaxed in backtest_mode)
        if price_outside_bands:
            min_z_required = self.z_score_outside_bands
        else:
            min_z_required = self.z_score_inside_bands
        
        # Quality check: Don't allow signals with very weak Z-scores
        # This prevents "stupid bets" on markets with no meaningful deviation
        if abs(z_score) < self.z_score_hard_block:
            return self._empty_result(
                "z_score_too_weak",
                metadata={
                    "z_score": z_score,
                    "min_z_required": self.z_score_hard_block,
                    "note": "preventing_weak_signals",
                    "backtest_mode": self.backtest_mode,
                }
            )
        
        if abs(z_score) < min_z_required:
            return self._empty_result(
                "z_score_below_threshold",
                metadata={
                    "current_price": current_price,
                    "upper_band": upper_band,
                    "lower_band": lower_band,
                    "z_score": z_score,
                    "min_z_required": min_z_required,
                    "price_outside_bands": price_outside_bands,
                    "backtest_mode": self.backtest_mode,
                }
            )
        
        # Determine technical direction
        # Use Z-score to determine direction (more reliable than band position)
        if z_score < 0:
            # Negative Z-score = below mean = oversold = LONG
            technical_direction = SignalDirection.LONG
            if current_price < lower_band:
                deviation = (lower_band - current_price) / std_val
            else:
                # Price within bands but below mean - use distance to mean
                deviation = abs(z_score) / self.std_multiplier
        else:
            # Positive Z-score = above mean = overbought = SHORT
            technical_direction = SignalDirection.SHORT
            if current_price > upper_band:
                deviation = (current_price - upper_band) / std_val
            else:
                # Price within bands but above mean - use distance to mean
                deviation = abs(z_score) / self.std_multiplier
        
        # Check sentiment alignment
        sentiment_data = self._get_sentiment_divergence(market_data)
        sentiment_aligns = False
        sentiment_divergence = 0.0
        
        if sentiment_data:
            sentiment_divergence = sentiment_data.get("divergence", 0.0)
            
            # Check if sentiment supports technical signal
            if technical_direction == SignalDirection.LONG:
                # For LONG, want positive divergence (whales buying)
                sentiment_aligns = sentiment_divergence >= self.min_sentiment_divergence
            else:
                # For SHORT, want negative divergence (whales selling)
                sentiment_aligns = sentiment_divergence <= -self.min_sentiment_divergence
        
        # Calculate base confidence early so it's available for all branches
        base_confidence = 0.6

        # If alignment required but not met, skip
        # BUT: If sentiment data unavailable, allow technical-only signal with lower confidence
        if self.require_sentiment_alignment:
            if sentiment_data is None:
                # No sentiment data available - allow technical signal but reduce confidence
                logger.debug(
                    "no_sentiment_data_technical_only",
                    market_id=market.id,
                    z_score=z_score,
                )
                # Reduce confidence by 30% for technical-only signals
                confidence = base_confidence * 0.7
            elif not sentiment_aligns:
                # Sentiment data available but doesn't align - skip
                return self._empty_result(
                    "sentiment_not_aligned",
                    metadata={
                        "technical_direction": technical_direction.value,
                        "sentiment_divergence": sentiment_divergence,
                        "min_divergence": self.min_sentiment_divergence,
                    }
                )
        
        # Calculate strength (normalized deviation)
        strength = min(1.0, deviation / self.std_multiplier)
        
        # Calculate confidence (base + sentiment boost)
        # base_confidence already defined above
        confidence = base_confidence
        
        # Boost if sentiment aligns
        if sentiment_aligns:
            confidence += 0.2
        
        # Additional boost from orderbook pressure
        if self.use_orderbook_pressure and market_data.orderbook:
            orderbook_pressure = self._get_orderbook_pressure(market_data)
            if orderbook_pressure is not None:
                # Check if orderbook supports direction
                pressure_aligns = (
                    (technical_direction == SignalDirection.LONG and orderbook_pressure > 0) or
                    (technical_direction == SignalDirection.SHORT and orderbook_pressure < 0)
                )
                if pressure_aligns:
                    confidence += 0.1
        
        confidence = min(1.0, confidence) * regime_boost
        
        # Priority and edge for Kelly sizing
        cat = (category or "").lower()
        category_boost = 1.0 if cat in ("politics", "entertainment") else 0.8 if cat == "crypto" else 0.6
        priority = min(1.0, max(0.0, confidence * category_boost * regime_boost))
        edge_estimate = min(0.25, abs(z_score) * 0.05)
        regime_str = regime.value if regime else "unknown"
        
        # Fair value is the mean (reversion target)
        fair_value_estimate = max(0.01, min(0.99, mean_val))

        # Build metadata (convert all to strings for Pydantic)
        metadata = {
            "current_price": str(current_price),
            "mean": str(mean_val),
            "std": str(std_val),
            "upper_band": str(upper_band),
            "lower_band": str(lower_band),
            "z_score": str(z_score),
            "sentiment_divergence": str(sentiment_divergence),
            "sentiment_aligns": str(sentiment_aligns),
            "lookback_period": str(self.lookback_period),
            "priority": str(round(priority, 4)),
            "regime": regime_str,
            "edge_estimate_for_sizing": str(round(edge_estimate, 4)),
            "fair_value": str(fair_value_estimate),
        }
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=technical_direction,
            strength=strength,
            source=self.name,
            metadata=metadata,
        )
        
        logger.info(
            "sentiment_mean_reversion_signal",
            market_id=market.id,
            price=f"{current_price:.3f}",
            direction=technical_direction.value,
            z_score=f"{z_score:.2f}",
            sentiment_divergence=f"{sentiment_divergence:.3f}",
            confidence=f"{confidence:.3f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "condition": "oversold" if technical_direction == SignalDirection.LONG else "overbought",
                "z_score": z_score,
                "sentiment_aligned": sentiment_aligns,
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def _calculate_bollinger_bands(
        self,
        prices: pd.Series,
    ) -> Optional[tuple[float, float, float, float, float, float]]:
        """Calculate Bollinger Bands and Z-score.
        
        Args:
            prices: Price series.
        
        Returns:
            Tuple of (current_price, mean, std, upper_band, lower_band, z_score) or None.
        """
        try:
            # Calculate mean and std
            mean = prices.rolling(window=self.lookback_period).mean()
            std = prices.rolling(window=self.lookback_period).std()
            
            # Get latest values
            if pd.isna(mean.iloc[-1]) or pd.isna(std.iloc[-1]):
                return None
            
            mean_val = float(mean.iloc[-1])
            std_val = float(std.iloc[-1])
            current_price = float(prices.iloc[-1])
            
            if std_val == 0:
                return None
            
            # Calculate bands
            upper_band = mean_val + (self.std_multiplier * std_val)
            lower_band = mean_val - (self.std_multiplier * std_val)
            
            # Calculate Z-score
            z_score = (current_price - mean_val) / std_val
            
            return (current_price, mean_val, std_val, upper_band, lower_band, z_score)
            
        except Exception as e:
            logger.warning("bollinger_bands_calculation_failed", error=str(e))
            return None

    def _get_sentiment_divergence(
        self,
        market_data: MarketData,
    ) -> Optional[dict]:
        """Get sentiment divergence data.
        
        Args:
            market_data: Market data.
        
        Returns:
            Sentiment data dict or None.
        """
        if not market_data.external_data:
            return None
        
        return market_data.external_data.get("sentiment_divergence")

    def _get_orderbook_pressure(
        self,
        market_data: MarketData,
    ) -> Optional[float]:
        """Get orderbook pressure.
        
        Args:
            market_data: Market data.
        
        Returns:
            Pressure (-1 to 1) or None.
        """
        if not market_data.orderbook or not market_data.orderbook.imbalance_ratio:
            return None
        
        ratio = market_data.orderbook.imbalance_ratio
        
        # Convert imbalance ratio to pressure
        if ratio > 1:
            # Buy pressure
            pressure = min(1.0, (ratio - 1.0) / 3.0)
        else:
            # Sell pressure
            pressure = max(-1.0, -(1.0 - ratio) * 3.0)
        
        return pressure

    def _empty_result(
        self,
        reason: str,
        metadata: Optional[dict] = None,
    ) -> StrategyResult:
        """Return empty result with reason.
        
        Args:
            reason: Reason for no signal.
            metadata: Optional metadata.
        
        Returns:
            Empty StrategyResult.
        """
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            market_conditions={"filtered": True, "reason": reason},
            metadata=metadata or {},
            timestamp=datetime.now(timezone.utc),
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define regime-aware risk controls for sentiment mean reversion."""
        meta = getattr(signal, "metadata", None) or {}
        regime_str = meta.get("regime", "unknown")
        if regime_str == "high_volatility":
            stop_pct, take_profit_pct, max_days = 0.08, 0.25, 5
        elif regime_str in ("mean_reverting", "choppy"):
            stop_pct, take_profit_pct, max_days = 0.12, 0.35, 7
        elif regime_str in ("trending_up", "trending_down"):
            stop_pct, take_profit_pct, max_days = 0.10, 0.20, 3
        else:
            stop_pct, take_profit_pct, max_days = 0.08, 0.20, 5

        return [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-stop_pct,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "regime": regime_str},
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=take_profit_pct,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "regime": regime_str},
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=max_days),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "regime": regime_str},
            ),
        ]
