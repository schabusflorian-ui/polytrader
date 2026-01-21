"""
Sentiment Divergence Strategy.

Trades when whale/smart money sentiment diverges from retail sentiment.
Edge: Whales often have superior information; retail often wrong at extremes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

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
        min_liquidity: Decimal = Decimal("5000"),
    ):
        """Initialize sentiment divergence strategy.
        
        Args:
            divergence_threshold: Minimum absolute divergence to trade (0-1).
            min_confidence: Minimum confidence level to trade (0-1).
            lookback_hours: Hours to analyze for divergence.
            use_sentiment_engine: Whether to use external sentiment (SentimentEngine).
            use_orderbook_confirmation: Use orderbook pressure as confirmation.
            min_liquidity: Minimum market liquidity to trade.
        """
        super().__init__()
        
        self.divergence_threshold = divergence_threshold
        self.min_confidence = min_confidence
        self.lookback_hours = lookback_hours
        self.use_sentiment_engine = use_sentiment_engine
        self.use_orderbook_confirmation = use_orderbook_confirmation
        self.min_liquidity = min_liquidity
        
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
        if abs(divergence) < self.divergence_threshold:
            return self._empty_result(
                "divergence_below_threshold",
                metadata={"divergence": str(divergence), "threshold": str(self.divergence_threshold)}
            )
        
        if confidence < self.min_confidence:
            return self._empty_result(
                "confidence_below_threshold",
                metadata={"confidence": str(confidence), "min_confidence": str(self.min_confidence)}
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
        
        # Create signal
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
            timestamp=datetime.utcnow(),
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
        # Note: SentimentDivergenceCalculator requires database session
        # In a real backtest, this would be passed via market_data.external_data
        # or context. For now, we'll check if it's available in external_data.
        
        if not market_data.external_data:
            logger.debug(
                "no_external_data_for_sentiment",
                market_id=market_id,
            )
            return None
        
        # Check if sentiment divergence is pre-calculated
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
                },
            )
        
        return None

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
            timestamp=datetime.utcnow(),
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for sentiment divergence positions.
        
        Sentiment strategies need:
        - Moderate stop-loss (sentiment takes time to play out)
        - Wide take-profit (sentiment swings can be large)
        - Time exit (don't hold forever)
        
        Args:
            signal: Trading signal.
            position_id: Position ID.
            entry_price: Entry price.
        
        Returns:
            List of risk controls.
        """
        return [
            # 1. Stop-loss at -12% (sentiment needs room to develop)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.12,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "sentiment_takes_time_to_play_out",
                },
            ),
            
            # 2. Take-profit at +30% (capture sentiment swings)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.30,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "capture_sentiment_driven_move",
                },
            ),
            
            # 3. Time-based exit at 5 days (sentiment-driven moves resolve)
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.utcnow() + timedelta(days=5),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.utcnow(),
                metadata={
                    "strategy": self.name,
                    "rationale": "sentiment_moves_resolve_in_days",
                },
            ),
        ]
