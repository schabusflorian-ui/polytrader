"""
Sentiment Divergence Strategy.

Trades when whale/smart money sentiment diverges from retail sentiment.
Edge: Whales often have superior information; retail often wrong at extremes.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Sequence
import uuid

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.adaptive_parameters import (
    AdaptiveParameterOptimizer,
    MarketRegime,
)
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.risk.polymarket.edge_types import EdgeType

logger = get_logger(__name__)


class SentimentDivergenceStrategy(BaseStrategy):
    """Trade on whale vs retail sentiment divergence.
    
    Strategy Logic:
    - Uses SentimentDivergenceCalculator to detect disagreement between whales and retail
    - Follows smart money (whales) when divergence is high
    - Positive divergence (whales buying, retail selling) = LONG
    - Negative divergence (whales selling, retail buying) = SHORT
    - Requires divergence > threshold AND confidence > min_confidence
    
    Edge:
    - Whales have superior information/analysis
    - Retail often wrong at extremes
    - Market inefficiency: takes time for prices to reflect smart money moves
    
    Example:
        ```python
        strategy = SentimentDivergenceStrategy(
            divergence_threshold=0.3,
            min_confidence=0.7,
            lookback_hours=24,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        divergence_threshold: float = 0.3,
        min_confidence: float = 0.7,
        lookback_hours: int = 24,
        use_sentiment_engine: bool = False,  # External sentiment (optional)
        use_orderbook_confirmation: bool = True,
        min_liquidity: Decimal = Decimal("500"),  # Reduced from 5000 for more market coverage
        blocked_categories: Optional[Sequence[str]] = (),  # Removed default sports exclusion
        allowed_categories: Optional[Sequence[str]] = (),
        use_regime_filter: bool = True,
    ):
        """Initialize sentiment divergence strategy.
        
        Args:
            divergence_threshold: Minimum absolute divergence to trade (0-1).
            min_confidence: Minimum confidence level to trade (0-1).
            lookback_hours: Hours to analyze for divergence.
            use_sentiment_engine: Whether to use external sentiment (SentimentEngine).
            use_orderbook_confirmation: Use orderbook pressure as confirmation.
            min_liquidity: Minimum market liquidity to trade.
            blocked_categories: Market categories to skip (e.g. sports).
            allowed_categories: If non-empty, only trade these categories.
            use_regime_filter: Skip or down-weight trending regimes.
        """
        super().__init__()
        
        self.divergence_threshold = divergence_threshold
        self.min_confidence = min_confidence
        self.lookback_hours = lookback_hours
        self.use_sentiment_engine = use_sentiment_engine
        self.use_orderbook_confirmation = use_orderbook_confirmation
        self.min_liquidity = min_liquidity
        self.blocked_categories = tuple(blocked_categories or ())
        self.allowed_categories = tuple(allowed_categories or ())
        self.use_regime_filter = use_regime_filter
        self._param_optimizer = AdaptiveParameterOptimizer() if use_regime_filter else None
        
        # Lazy-load sentiment calculator (requires database session)
        self._sentiment_calculator = None
        self._sentiment_engine = None
        self._orderbook_analyzer = None

    @property
    def name(self) -> str:
        """Strategy name."""
        return "sentiment_divergence"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def edge_type(self) -> EdgeType:
        """Edge type for this strategy.
        
        FLOW edge: Follows whale/smart money positioning.
        Edge = divergence magnitude (not probability estimation).
        CLV tracking validates whether following whales produces positive edge.
        """
        return EdgeType.FLOW

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for sentiment divergence signals.
        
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

        # Regime filter when OHLCV available (skip trending)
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
        
        # Get primary outcome
        outcome = market_data.all_outcomes[0]
        
        # Calculate sentiment divergence (internal: whale vs retail)
        divergence_result = self._calculate_sentiment_divergence(
            market.id,
            outcome.id,
            market_data,
        )
        
        if divergence_result is None:
            return self._empty_result("no_divergence_data")
        
        divergence, confidence, metadata = divergence_result
        
        # Check thresholds
        # Quality check: Require stronger divergence if using fallback data (lower confidence)
        effective_threshold = self.divergence_threshold
        if metadata.get("source") in ["orderbook_proxy", "momentum_proxy"]:
            # Require 50% stronger divergence for fallback signals
            effective_threshold = self.divergence_threshold * 1.5
            logger.debug(
                "using_fallback_threshold",
                market_id=market.id,
                original_threshold=self.divergence_threshold,
                effective_threshold=effective_threshold,
                source=metadata.get("source"),
            )
        
        if abs(divergence) < effective_threshold:
            return self._empty_result(
                "divergence_below_threshold",
                metadata={"divergence": str(divergence), "threshold": str(effective_threshold)}
            )
        
        # Quality check: Minimum confidence even for fallback signals
        min_effective_confidence = self.min_confidence
        if metadata.get("source") in ["orderbook_proxy", "momentum_proxy"]:
            # Require higher confidence for fallback signals (they're less reliable)
            # Raise minimum to 0.5 to maintain quality (was 0.3)
            min_effective_confidence = max(self.min_confidence, 0.5)  # At least 50% confidence
        
        if confidence < min_effective_confidence:
            return self._empty_result(
                "confidence_below_threshold",
                metadata={"confidence": str(confidence), "min_confidence": str(min_effective_confidence)}
            )
        
        # Determine direction (follow smart money)
        if divergence > 0:
            # Whales buying, retail selling = LONG
            direction = SignalDirection.LONG
        else:
            # Whales selling, retail buying = SHORT
            direction = SignalDirection.SHORT
        
        # Calculate signal strength (normalized divergence * confidence)
        strength = min(1.0, abs(divergence)) * confidence
        
        # Optional: Boost confidence with external sentiment
        if self.use_sentiment_engine and market_data.external_data:
            external_sentiment = self._get_external_sentiment(market, market_data)
            if external_sentiment is not None:
                # If external sentiment agrees with divergence, boost confidence
                sentiment_agrees = (
                    (divergence > 0 and external_sentiment > 0) or
                    (divergence < 0 and external_sentiment < 0)
                )
                if sentiment_agrees:
                    confidence = min(1.0, confidence * 1.2)
                    metadata["external_sentiment"] = str(external_sentiment)
                    metadata["sentiment_boost"] = "True"
        
        # Optional: Confirm with orderbook pressure
        if self.use_orderbook_confirmation and market_data.orderbook:
            orderbook_signal = self._get_orderbook_confirmation(market_data)
            if orderbook_signal is not None:
                orderbook_agrees = (
                    (divergence > 0 and orderbook_signal > 0) or
                    (divergence < 0 and orderbook_signal < 0)
                )
                if orderbook_agrees:
                    confidence = min(1.0, confidence * 1.1)
                    metadata["orderbook_confirmation"] = "True"
                else:
                    # Orderbook disagrees - reduce confidence slightly
                    confidence = confidence * 0.9
                    metadata["orderbook_conflict"] = "True"

        confidence = confidence * regime_boost
        # Priority and edge for Kelly sizing
        cat = (category or "").lower()
        category_boost = 1.0 if cat in ("politics", "entertainment") else 0.8 if cat == "crypto" else 0.6
        priority = min(1.0, max(0.0, confidence * category_boost * regime_boost))
        edge_estimate = min(0.25, abs(divergence) * 0.5)
        regime_str = regime.value if regime else "unknown"
        metadata["priority"] = str(round(priority, 4))
        metadata["regime"] = regime_str
        metadata["edge_estimate_for_sizing"] = str(round(edge_estimate, 4))
        
        # Create signal
        metadata["fair_value"] = str(self.estimate_fair_value(float(outcome.price or 0.5), direction, strength))
        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=direction,
            strength=strength,
            source=self.name,
            metadata=metadata,
        )
        
        logger.info(
            "sentiment_divergence_signal_generated",
            market_id=market.id,
            divergence=f"{divergence:.3f}",
            confidence=f"{confidence:.3f}",
            direction=direction.value,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "sentiment_divergence": divergence,
                "signal_type": "whale_following",
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def _calculate_sentiment_divergence(
        self,
        market_id: str,
        outcome_id: str,
        market_data: MarketData,
    ) -> Optional[tuple[float, float, dict]]:
        """Calculate sentiment divergence using internal data.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            market_data: Market data.
        
        Returns:
            Tuple of (divergence, confidence, metadata) or None if unavailable.
        """
        # First, check if sentiment divergence is pre-calculated in external_data
        if market_data.external_data:
            sentiment_data = market_data.external_data.get("sentiment_divergence")
            if sentiment_data:
                return (
                    sentiment_data.get("divergence", 0.0),
                    sentiment_data.get("confidence", 0.0),
                    {
                        "whale_flow": str(sentiment_data.get("whale_flow", 0.0)),
                        "retail_flow": str(sentiment_data.get("retail_flow", 0.0)),
                        "total_volume": str(sentiment_data.get("total_volume", 0.0)),
                        "whale_count": str(sentiment_data.get("whale_count", 0)),
                        "retail_count": str(sentiment_data.get("retail_count", 0)),
                        "source": "pre_calculated",
                    },
                )
        
        # Fallback: Calculate divergence from orderbook if available
        if market_data.orderbook and market_data.orderbook.imbalance_ratio:
            return self._calculate_divergence_from_orderbook(market_data)
        
        # Fallback: Calculate divergence from OHLCV price momentum
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            return self._calculate_divergence_from_momentum(market_data)
        
        logger.debug(
            "no_sentiment_data_available",
            market_id=market_id,
        )
        return None
    
    def _calculate_divergence_from_orderbook(
        self,
        market_data: MarketData,
    ) -> Optional[tuple[float, float, dict]]:
        """Calculate sentiment divergence from orderbook imbalance.
        
        Uses orderbook imbalance as proxy for whale/retail divergence.
        High imbalance = whales on one side, retail on other.
        
        Args:
            market_data: Market data.
        
        Returns:
            Tuple of (divergence, confidence, metadata) or None.
        """
        if not market_data.orderbook or not market_data.orderbook.imbalance_ratio:
            return None
        
        ratio = float(market_data.orderbook.imbalance_ratio)
        
        # Convert imbalance ratio to divergence
        # Ratio > 1 = more bids (whales buying, retail selling) = positive divergence
        # Ratio < 1 = more asks (whales selling, retail buying) = negative divergence
        if ratio > 1:
            # Buy pressure (normalize to 0-1)
            divergence = min(1.0, (ratio - 1.0) / 2.0)  # Ratio of 3 = max divergence
        else:
            # Sell pressure (normalize to -1-0)
            divergence = max(-1.0, -(1.0 - ratio) * 2.0)  # Ratio of 0.5 = max divergence
        
        # Confidence based on how extreme the imbalance is
        # More extreme = higher confidence
        imbalance_strength = abs(ratio - 1.0)
        confidence = min(0.7, 0.4 + (imbalance_strength * 0.3))  # 0.4-0.7 range
        
        # Lower confidence for orderbook-only signals (no actual whale/retail data)
        confidence *= 0.8  # 20% penalty for using proxy
        
        metadata = {
            "imbalance_ratio": str(ratio),
            "source": "orderbook_proxy",
            "note": "using_orderbook_as_proxy_for_sentiment",
        }
        
        return (divergence, confidence, metadata)
    
    def _calculate_divergence_from_momentum(
        self,
        market_data: MarketData,
    ) -> Optional[tuple[float, float, dict]]:
        """Calculate sentiment divergence from price momentum.
        
        Uses price momentum as weak proxy for sentiment.
        Strong momentum = positive divergence (buying pressure)
        Weak/negative momentum = negative divergence (selling pressure)
        
        This is a weak signal, so we use lower confidence and higher threshold.
        
        Args:
            market_data: Market data.
        
        Returns:
            Tuple of (divergence, confidence, metadata) or None.
        """
        if market_data.ohlcv is None or "close" not in market_data.ohlcv.columns:
            return None
        
        prices = market_data.ohlcv["close"].dropna()
        if len(prices) < 10:
            return None
        
        # Calculate momentum (rate of change)
        recent_prices = prices.tail(10)
        momentum = (recent_prices.iloc[-1] - recent_prices.iloc[0]) / recent_prices.iloc[0]
        
        # Convert momentum to divergence (normalize to -1 to 1)
        # Strong positive momentum = positive divergence
        # Strong negative momentum = negative divergence
        divergence = max(-1.0, min(1.0, momentum * 10))  # Scale momentum
        
        # Very low confidence for momentum-based signals
        # Only use if momentum is very strong
        if abs(momentum) < 0.05:  # Less than 5% move = too weak
            return None
        
        confidence = 0.3  # Low confidence for momentum proxy
        confidence *= (abs(momentum) / 0.1)  # Boost if momentum > 10%
        confidence = min(0.5, confidence)  # Cap at 0.5
        
        metadata = {
            "momentum": str(momentum),
            "source": "momentum_proxy",
            "note": "using_momentum_as_weak_proxy_for_sentiment",
        }
        
        return (divergence, confidence, metadata)

    def _get_external_sentiment(
        self,
        market,
        market_data: MarketData,
    ) -> Optional[float]:
        """Get external sentiment from SentimentEngine.
        
        Args:
            market: Market.
            market_data: Market data.
        
        Returns:
            Sentiment score (-1 to 1) or None.
        """
        if not market_data.external_data:
            return None
        
        external_sentiment = market_data.external_data.get("external_sentiment")
        if external_sentiment and isinstance(external_sentiment, (int, float)):
            return float(external_sentiment)
        
        return None

    def _get_orderbook_confirmation(
        self,
        market_data: MarketData,
    ) -> Optional[float]:
        """Get orderbook pressure as confirmation.
        
        Args:
            market_data: Market data.
        
        Returns:
            Orderbook pressure (-1 to 1) or None.
        """
        if not market_data.orderbook:
            return None
        
        # Calculate imbalance from orderbook
        if market_data.orderbook.imbalance_ratio:
            # Convert imbalance ratio to pressure score
            # Ratio > 1 = more bids (buy pressure)
            # Ratio < 1 = more asks (sell pressure)
            ratio = market_data.orderbook.imbalance_ratio
            if ratio > 1:
                # Buy pressure (normalize to 0-1)
                pressure = min(1.0, (ratio - 1.0) / 3.0)  # Ratio of 4 = max pressure
            else:
                # Sell pressure (normalize to -1-0)
                pressure = max(-1.0, -(1.0 - ratio) * 3.0)  # Ratio of 0.25 = max pressure
            return pressure
        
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
        """Define regime-aware risk controls for sentiment divergence."""
        meta = getattr(signal, "metadata", None) or {}
        regime_str = meta.get("regime", "unknown")
        if regime_str == "high_volatility":
            stop_pct, take_profit_pct, max_days = 0.08, 0.25, 5
        elif regime_str in ("mean_reverting", "choppy"):
            stop_pct, take_profit_pct, max_days = 0.12, 0.35, 7
        elif regime_str in ("trending_up", "trending_down"):
            stop_pct, take_profit_pct, max_days = 0.10, 0.20, 3
        else:
            stop_pct, take_profit_pct, max_days = 0.12, 0.30, 5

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
