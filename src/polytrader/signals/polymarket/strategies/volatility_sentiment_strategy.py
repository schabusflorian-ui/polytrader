"""
Volatility-Sentiment Strategy.

Trades when implied volatility diverges from sentiment volatility.
Edge: Market misprices volatility when sentiment is unclear.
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


class VolatilitySentimentStrategy(BaseStrategy):
    """Trade volatility mispricing based on sentiment.
    
    Strategy Logic:
    - Compares implied volatility (from orderbook spread) to historical volatility
    - Considers sentiment uncertainty as volatility indicator
    - High sentiment uncertainty + tight spreads = underpriced volatility
    - High sentiment conviction + wide spreads = overpriced volatility
    - Trades when volatility divergence exceeds threshold
    
    Edge:
    - Market misprices volatility when sentiment is unclear
    - Spreads don't always reflect true uncertainty
    - Arbitrage between implied and expected volatility
    
    Example:
        ```python
        strategy = VolatilitySentimentStrategy(
            min_vol_divergence=0.3,
            historical_vol_period=20,
            spread_threshold_tight=0.02,
            spread_threshold_wide=0.10,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        min_vol_divergence: float = 0.3,
        historical_vol_period: int = 20,
        spread_threshold_tight: float = 0.02,  # 2% spread = tight
        spread_threshold_wide: float = 0.10,   # 10% spread = wide
        sentiment_uncertainty_threshold: float = 0.3,
        min_liquidity: Decimal = Decimal("500"),  # Reduced from 5000 for more market coverage
        blocked_categories: Optional[Sequence[str]] = (),  # Removed default sports exclusion
        allowed_categories: Optional[Sequence[str]] = (),
        use_regime_filter: bool = True,
    ):
        """Initialize volatility-sentiment strategy.
        
        Args:
            min_vol_divergence: Minimum volatility divergence to trade.
            historical_vol_period: Period for historical volatility calculation.
            spread_threshold_tight: Threshold for tight spread.
            spread_threshold_wide: Threshold for wide spread.
            sentiment_uncertainty_threshold: Sentiment uncertainty threshold.
            min_liquidity: Minimum market liquidity.
            blocked_categories: Market categories to skip (e.g. sports).
            allowed_categories: If non-empty, only trade these categories.
            use_regime_filter: Skip or down-weight trending regimes.
        """
        super().__init__()
        
        self.min_vol_divergence = min_vol_divergence
        self.historical_vol_period = historical_vol_period
        self.spread_threshold_tight = spread_threshold_tight
        self.spread_threshold_wide = spread_threshold_wide
        self.sentiment_uncertainty_threshold = sentiment_uncertainty_threshold
        self.min_liquidity = min_liquidity
        self.blocked_categories = tuple(blocked_categories or ())
        self.allowed_categories = tuple(allowed_categories or ())
        self.use_regime_filter = use_regime_filter
        self._param_optimizer = AdaptiveParameterOptimizer() if use_regime_filter else None

    @property
    def name(self) -> str:
        """Strategy name."""
        return "volatility_sentiment"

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
        """Analyze market for volatility-sentiment divergence signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals if divergence detected.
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
        
        # Need orderbook for implied volatility (spread)
        # Fallback: Estimate spread from OHLCV if orderbook unavailable
        use_orderbook = market_data.orderbook is not None
        if not use_orderbook:
            logger.debug(
                "no_orderbook_data_using_ohlcv_fallback",
                market_id=market.id,
            )
        
        # Need OHLCV for historical volatility
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return self._empty_result("no_ohlcv_data")

        # Regime filter: skip trending when OHLCV available
        regime = None
        regime_boost = 1.0
        if self._param_optimizer and market_data.ohlcv is not None and len(market_data.ohlcv) >= 10:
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
        
        if "close" not in market_data.ohlcv.columns:
            return self._empty_result("no_close_prices")
        
        # Get primary outcome
        outcome = market_data.all_outcomes[0]
        
        # Calculate implied volatility from spread
        if use_orderbook:
            implied_vol = self._calculate_implied_volatility(market_data.orderbook)
        else:
            # Fallback: Estimate spread from OHLCV high-low range
            implied_vol = self._estimate_implied_volatility_from_ohlcv(market_data.ohlcv)
        
        if implied_vol is None:
            return self._empty_result("no_implied_volatility")
        
        # Calculate historical volatility
        prices = market_data.ohlcv["close"].dropna()
        if len(prices) < self.historical_vol_period:
            return self._empty_result(
                "insufficient_data",
                metadata={
                    "required": self.historical_vol_period,
                    "available": len(prices),
                }
            )
        
        historical_vol = self._calculate_historical_volatility(prices)
        if historical_vol is None:
            return self._empty_result("historical_vol_calculation_failed")
        
        # Calculate sentiment uncertainty
        sentiment_uncertainty = self._calculate_sentiment_uncertainty(market_data)
        
        # Analyze volatility divergence
        vol_divergence = implied_vol - historical_vol
        
        # Determine signal based on divergence patterns
        signal_type = None
        direction = None
        
        # Pattern 1: High uncertainty + tight spread = underpriced vol
        if (sentiment_uncertainty >= self.sentiment_uncertainty_threshold and 
            implied_vol <= self.spread_threshold_tight and
            vol_divergence < -self.min_vol_divergence):
            signal_type = "underpriced_volatility"
            # Trade the side with more uncertainty potential
            # In high uncertainty, trade toward the middle (mean reversion expected)
            current_price = float(prices.iloc[-1])
            direction = SignalDirection.LONG if current_price < 0.5 else SignalDirection.SHORT
        
        # Pattern 2: High conviction + wide spread = overpriced vol
        elif (sentiment_uncertainty < self.sentiment_uncertainty_threshold and
              implied_vol >= self.spread_threshold_wide and
              vol_divergence > self.min_vol_divergence):
            signal_type = "overpriced_volatility"
            # When vol overpriced but sentiment clear, follow sentiment direction
            sentiment_direction = self._get_sentiment_direction(market_data)
            if sentiment_direction:
                direction = sentiment_direction
        
        # Pattern 3: Rising historical vol but spread not reflecting it
        elif historical_vol > implied_vol and vol_divergence < -self.min_vol_divergence:
            signal_type = "vol_catching_up"
            # Avoid trading when vol is about to spike (reduce position size via confidence)
            # Actually, this is more of a "don't trade" signal, so we skip it
            pass
        
        if signal_type is None or direction is None:
            return self._empty_result(
                "no_volatility_divergence_pattern",
                metadata={
                    "implied_vol": implied_vol,
                    "historical_vol": historical_vol,
                    "vol_divergence": vol_divergence,
                    "sentiment_uncertainty": sentiment_uncertainty,
                }
            )
        
        # Calculate strength based on magnitude of divergence
        strength = min(1.0, abs(vol_divergence) / (self.min_vol_divergence * 2))
        
        # Calculate confidence
        base_confidence = 0.6
        
        # Boost confidence if patterns are strong
        if signal_type == "underpriced_volatility":
            # Stronger signal if spread very tight and uncertainty very high
            if implied_vol < self.spread_threshold_tight * 0.5:
                base_confidence += 0.15
        elif signal_type == "overpriced_volatility":
            # Stronger signal if spread very wide and sentiment very clear
            if implied_vol > self.spread_threshold_wide * 1.5:
                base_confidence += 0.15
        
        confidence = min(1.0, base_confidence) * regime_boost
        
        # Priority and edge for Kelly sizing
        cat = (category or "").lower()
        category_boost = 1.0 if cat in ("politics", "entertainment") else 0.8 if cat == "crypto" else 0.6
        priority = min(1.0, max(0.0, confidence * category_boost * regime_boost))
        edge_estimate = min(0.25, abs(vol_divergence) * 0.5)
        regime_str = regime.value if regime else "unknown"
        
        # Build metadata (convert all to strings for Pydantic)
        metadata = {
            "implied_volatility": str(implied_vol),
            "historical_volatility": str(historical_vol),
            "volatility_divergence": str(vol_divergence),
            "sentiment_uncertainty": str(sentiment_uncertainty),
            "signal_type": str(signal_type),
            "spread": str(float(market_data.orderbook.spread)) if use_orderbook and market_data.orderbook and getattr(market_data.orderbook, "spread", None) else "estimated_from_ohlcv",
            "data_source": "orderbook" if use_orderbook else "ohlcv_estimate",
            "priority": str(round(priority, 4)),
            "regime": regime_str,
            "edge_estimate_for_sizing": str(round(edge_estimate, 4)),
        }
        
        # Create signal — use fresh OHLCV price for fair_value, not stale outcome.price
        ohlcv_current_price = float(prices.iloc[-1])
        metadata["fair_value"] = str(self.estimate_fair_value(ohlcv_current_price, direction, strength))
        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=direction,
            strength=strength,
            source=self.name,
            metadata=metadata,
        )
        
        logger.info(
            "volatility_sentiment_signal",
            market_id=market.id,
            signal_type=signal_type,
            direction=direction.value,
            implied_vol=f"{implied_vol:.4f}",
            historical_vol=f"{historical_vol:.4f}",
            confidence=f"{confidence:.3f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "signal_type": signal_type,
                "vol_divergence": vol_divergence,
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def _calculate_implied_volatility(
        self,
        orderbook,
    ) -> Optional[float]:
        """Calculate implied volatility from orderbook spread.
        
        Args:
            orderbook: Orderbook snapshot.
        
        Returns:
            Implied volatility (0-1) or None.
        """
        if not orderbook.spread or not orderbook.midpoint:
            return None
        
        spread = float(orderbook.spread)
        midpoint = float(orderbook.midpoint)
        
        if midpoint == 0:
            return None
        
        # Spread as percentage of midpoint is proxy for implied vol
        implied_vol = spread / midpoint
        
        return implied_vol
    
    def _estimate_implied_volatility_from_ohlcv(
        self,
        ohlcv: pd.DataFrame,
    ) -> Optional[float]:
        """Estimate implied volatility from OHLCV high-low range.
        
        Uses recent high-low range as proxy for spread.
        This is less accurate than orderbook but allows strategy to work.
        
        Args:
            ohlcv: OHLCV DataFrame.
        
        Returns:
            Estimated implied volatility (0-1) or None.
        """
        if ohlcv is None or len(ohlcv) == 0:
            return None
        
        if "high" not in ohlcv.columns or "low" not in ohlcv.columns or "close" not in ohlcv.columns:
            return None
        
        # Use recent bars (last 10) to estimate spread
        recent = ohlcv.tail(10)
        
        # Calculate average high-low range as proxy for spread
        ranges = (recent["high"] - recent["low"]).dropna()
        if len(ranges) == 0:
            return None
        
        avg_range = float(ranges.mean())
        current_price = float(recent["close"].iloc[-1])
        
        if current_price == 0:
            return None
        
        # Range as percentage of price is proxy for implied vol
        # This is less accurate than orderbook spread, so we apply a penalty
        implied_vol = (avg_range / current_price) * 0.8  # 20% penalty for using estimate
        
        return implied_vol

    def _calculate_historical_volatility(
        self,
        prices: pd.Series,
    ) -> Optional[float]:
        """Calculate historical volatility from price series.
        
        Args:
            prices: Price series.
        
        Returns:
            Historical volatility or None.
        """
        try:
            # Calculate returns
            returns = prices.pct_change().dropna()
            
            if len(returns) < self.historical_vol_period:
                return None
            
            # Calculate rolling standard deviation (volatility)
            recent_returns = returns.tail(self.historical_vol_period)
            volatility = float(recent_returns.std())
            
            return volatility
            
        except Exception as e:
            logger.warning("historical_volatility_calculation_failed", error=str(e))
            return None

    def _calculate_sentiment_uncertainty(
        self,
        market_data: MarketData,
    ) -> float:
        """Calculate sentiment uncertainty score.
        
        Args:
            market_data: Market data.
        
        Returns:
            Uncertainty score (0-1).
        """
        uncertainty = 0.5  # Default: moderate uncertainty
        
        if not market_data.external_data:
            return uncertainty
        
        # Check sentiment divergence - high divergence = high uncertainty
        sentiment_data = market_data.external_data.get("sentiment_divergence")
        if sentiment_data:
            divergence = abs(sentiment_data.get("divergence", 0.0))
            confidence = sentiment_data.get("confidence", 0.5)
            
            # Low confidence or near-zero divergence = high uncertainty
            if confidence < 0.5:
                uncertainty = max(uncertainty, 0.7)
            elif divergence < 0.1:
                uncertainty = max(uncertainty, 0.6)
        
        # Check external sentiment - neutral sentiment = high uncertainty
        external_sentiment = market_data.external_data.get("external_sentiment")
        if external_sentiment is not None:
            # Near-zero sentiment = high uncertainty
            if abs(external_sentiment) < 0.2:
                uncertainty = max(uncertainty, 0.6)
        
        # Check if price near 50% (maximum uncertainty point)
        if market_data.ohlcv is not None and "close" in market_data.ohlcv.columns:
            prices = market_data.ohlcv["close"].dropna()
            if len(prices) > 0:
                current_price = float(prices.iloc[-1])
                # Price near 0.5 = maximum uncertainty
                distance_from_50 = abs(current_price - 0.5)
                if distance_from_50 < 0.1:
                    uncertainty = max(uncertainty, 0.7)
        
        return min(1.0, uncertainty)

    def _get_sentiment_direction(
        self,
        market_data: MarketData,
    ) -> Optional[SignalDirection]:
        """Get sentiment direction when conviction is high.
        
        Args:
            market_data: Market data.
        
        Returns:
            Signal direction or None.
        """
        if not market_data.external_data:
            return None
        
        # Check sentiment divergence
        sentiment_data = market_data.external_data.get("sentiment_divergence")
        if sentiment_data:
            divergence = sentiment_data.get("divergence", 0.0)
            if divergence > 0.2:
                return SignalDirection.LONG
            elif divergence < -0.2:
                return SignalDirection.SHORT
        
        # Check external sentiment
        external_sentiment = market_data.external_data.get("external_sentiment")
        if external_sentiment is not None:
            if external_sentiment > 0.3:
                return SignalDirection.LONG
            elif external_sentiment < -0.3:
                return SignalDirection.SHORT
        
        return None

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
        """Define regime-aware risk controls for volatility-sentiment."""
        meta = getattr(signal, "metadata", None) or {}
        regime_str = meta.get("regime", "unknown")
        if regime_str == "high_volatility":
            stop_pct, take_profit_pct, max_days = 0.08, 0.25, 5
        elif regime_str in ("mean_reverting", "choppy"):
            stop_pct, take_profit_pct, max_days = 0.12, 0.35, 7
        elif regime_str in ("trending_up", "trending_down"):
            stop_pct, take_profit_pct, max_days = 0.10, 0.20, 3
        else:
            stop_pct, take_profit_pct, max_days = 0.10, 0.25, 5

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
