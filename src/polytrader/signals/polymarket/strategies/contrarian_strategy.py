"""
Contrarian Reversal Strategy.

Trades against sentiment extremes when market overreacts.
Edge: Markets overreact to news/events; mean reversion from extremes.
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
from polytrader.risk.polymarket.edge_types import EdgeType

logger = get_logger(__name__)


class ContrarianStrategy(BaseStrategy):
    """Trade against sentiment extremes.
    
    Strategy Logic:
    - Identifies sentiment/price extremes (>80% or <20% probability)
    - Combines with RSI overbought/oversold confirmation
    - Trades AGAINST the crowd when both conditions align
    - Assumes market overreaction will revert
    
    Edge:
    - Markets overreact to news and events
    - Extreme sentiment often marks turning points
    - Mean reversion from extremes is statistically favorable
    
    Example:
        ```python
        strategy = ContrarianStrategy(
            extreme_threshold_high=0.80,
            extreme_threshold_low=0.20,
            rsi_overbought=70,
            rsi_oversold=30,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        extreme_threshold_high: float = 0.75,  # Lowered from 0.80 for more signals
        extreme_threshold_low: float = 0.25,  # Raised from 0.20 for more signals
        rsi_period: int = 14,
        rsi_overbought: float = 65.0,  # Lowered from 70 for more signals
        rsi_oversold: float = 35.0,  # Raised from 30 for more signals
        require_rsi_confirmation: bool = False,  # Disabled for paper trading (more signals)
        min_liquidity: Decimal = Decimal("500"),  # Reduced from 5000 for more market coverage
        lookback_bars: int = 30,  # Reduced from 50 for sparse data
        blocked_categories: Optional[Sequence[str]] = (),  # Removed default sports exclusion
        allowed_categories: Optional[Sequence[str]] = (),
        use_regime_filter: bool = False,  # Disabled for paper trading (more signals)
    ):
        """Initialize contrarian strategy.

        Args:
            extreme_threshold_high: High probability threshold (0-1).
            extreme_threshold_low: Low probability threshold (0-1).
            rsi_period: RSI calculation period.
            rsi_overbought: RSI overbought threshold.
            rsi_oversold: RSI oversold threshold.
            require_rsi_confirmation: Require RSI to confirm extreme.
            min_liquidity: Minimum market liquidity.
            lookback_bars: Minimum bars needed for RSI.
            blocked_categories: Market categories to skip (e.g. sports).
            allowed_categories: If non-empty, only trade these categories.
            use_regime_filter: Skip or down-weight trending regimes.
        """
        super().__init__()

        self.extreme_threshold_high = extreme_threshold_high
        self.extreme_threshold_low = extreme_threshold_low
        self.rsi_period = rsi_period
        self.rsi_overbought = rsi_overbought
        self.rsi_oversold = rsi_oversold
        self.require_rsi_confirmation = require_rsi_confirmation
        self.min_liquidity = min_liquidity
        self.lookback_bars = lookback_bars
        self.blocked_categories = tuple(blocked_categories or ())
        self.allowed_categories = tuple(allowed_categories or ())
        self.use_regime_filter = use_regime_filter
        self._param_optimizer = AdaptiveParameterOptimizer() if use_regime_filter else None

    @property
    def name(self) -> str:
        """Strategy name."""
        return "contrarian_reversal"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    @property
    def edge_type(self) -> EdgeType:
        """Edge type for this strategy.
        
        BEHAVIORAL edge: Exploits market overreaction at extremes.
        Edge = deviation from extreme threshold (not probability estimation).
        CLV tracking validates whether contrarian signals produce positive edge.
        """
        return EdgeType.BEHAVIORAL

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for contrarian reversal signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals if extreme detected.
        """
        # Validate market has outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return self._empty_result("no_outcomes")
        
        # Check minimum liquidity
        if market.liquidity and market.liquidity < self.min_liquidity:
            return self._empty_result("insufficient_liquidity")

        # Category filter (ex-ante: contrarian works better in politics/entertainment)
        category = getattr(market, "category", None) or ""
        if self.blocked_categories and category and category.lower() in (c.lower() for c in self.blocked_categories):
            return self._empty_result("category_excluded", metadata={"category": str(category)})
        if self.allowed_categories and category and category.lower() not in (c.lower() for c in self.allowed_categories):
            return self._empty_result("category_excluded", metadata={"category": str(category)})

        # Need OHLCV data for RSI
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return self._empty_result("no_ohlcv_data")
        
        if "close" not in market_data.ohlcv.columns:
            return self._empty_result("no_close_prices")

        # Regime filter: skip or down-weight trending (contrarian loses in trends)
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
            if regime == MarketRegime.MEAN_REVERTING or regime == MarketRegime.CHOPPY:
                regime_boost = 1.0
            elif regime == MarketRegime.HIGH_VOLATILITY:
                regime_boost = 0.5
            else:
                regime_boost = 0.8

        # Get primary outcome
        outcome = market_data.all_outcomes[0]
        
        # Get current price
        prices = market_data.ohlcv["close"].dropna()
        if len(prices) == 0:
            return self._empty_result("no_price_data")
        
        current_price = float(prices.iloc[-1])
        
        # Check for sentiment extreme
        is_extreme_high = current_price >= self.extreme_threshold_high
        is_extreme_low = current_price <= self.extreme_threshold_low
        
        if not (is_extreme_high or is_extreme_low):
            return self._empty_result(
                "price_not_extreme",
                metadata={
                    "current_price": current_price,
                    "high_threshold": self.extreme_threshold_high,
                    "low_threshold": self.extreme_threshold_low,
                }
            )
        
        # Calculate RSI for confirmation
        rsi_value = None
        rsi_confirms = False
        
        if len(prices) >= self.rsi_period:
            rsi_value = self._calculate_rsi(prices, self.rsi_period)
            
            if rsi_value is not None:
                # Check RSI confirmation
                if is_extreme_high and rsi_value >= self.rsi_overbought:
                    rsi_confirms = True  # Overbought + high price = SHORT
                elif is_extreme_low and rsi_value <= self.rsi_oversold:
                    rsi_confirms = True  # Oversold + low price = LONG
        
        # If RSI confirmation required but not met, skip
        if self.require_rsi_confirmation and not rsi_confirms:
            return self._empty_result(
                "rsi_confirmation_failed",
                metadata={
                    "rsi": rsi_value,
                    "is_extreme_high": is_extreme_high,
                    "is_extreme_low": is_extreme_low,
                }
            )
        
        # Determine direction (contrarian = opposite of extreme)
        if is_extreme_high:
            # Market too bullish = SHORT (bet on reversion down)
            direction = SignalDirection.SHORT
            deviation = current_price - self.extreme_threshold_high
        else:
            # Market too bearish = LONG (bet on reversion up)
            direction = SignalDirection.LONG
            deviation = self.extreme_threshold_low - current_price
        
        # Calculate strength (how far beyond threshold)
        # Maximum deviation from threshold = 0.20 (e.g., 0.80 -> 1.00 or 0.20 -> 0.00)
        strength = min(1.0, deviation / 0.20)
        
        # Calculate confidence (higher if RSI confirms)
        base_confidence = 0.6
        if rsi_confirms:
            confidence = 0.8
        else:
            confidence = base_confidence
        
        # Boost confidence based on strength
        confidence = min(1.0, confidence + (strength * 0.2))
        confidence = confidence * regime_boost

        # Optional: Check external sentiment for additional confirmation
        external_boost = self._check_external_sentiment(
            market_data,
            is_extreme_high,
        )
        if external_boost:
            confidence = min(1.0, confidence * 1.15)

        # Category boost for priority (politics/entertainment = 1.0, crypto = 0.8, other = 0.6)
        cat = (category or "").lower()
        category_boost = 1.0 if cat in ("politics", "entertainment") else 0.8 if cat == "crypto" else 0.6
        priority = min(1.0, max(0.0, confidence * category_boost * regime_boost))
        edge_estimate = min(0.25, abs(deviation) / 0.20 * 0.5) if deviation else 0.1

        # Calculate fair value (partial reversion toward mean)
        if is_extreme_high:
            fair_value_estimate = current_price - abs(float(deviation)) * 0.5
        else:
            fair_value_estimate = current_price + abs(float(deviation)) * 0.5
        fair_value_estimate = max(0.01, min(0.99, fair_value_estimate))

        # Build metadata (convert all to strings for Pydantic)
        metadata = {
            "current_price": str(current_price),
            "is_extreme_high": str(is_extreme_high),
            "is_extreme_low": str(is_extreme_low),
            "deviation": str(float(deviation)),
            "rsi": str(float(rsi_value)) if rsi_value else "None",
            "rsi_confirms": str(rsi_confirms),
            "external_boost": str(external_boost),
            "priority": str(round(priority, 4)),
            "regime": regime.value if regime else "unknown",
            "edge_estimate_for_sizing": str(round(edge_estimate, 4)),
            "fair_value": str(fair_value_estimate),
        }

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
            "contrarian_signal_generated",
            market_id=market.id,
            price=f"{current_price:.3f}",
            direction=direction.value,
            rsi=f"{rsi_value:.1f}" if rsi_value else "N/A",
            confidence=f"{confidence:.3f}",
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "condition": "extreme_high" if is_extreme_high else "extreme_low",
                "price": current_price,
                "rsi": rsi_value,
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def _calculate_rsi(
        self,
        prices: pd.Series,
        period: int,
    ) -> Optional[float]:
        """Calculate RSI indicator.
        
        Args:
            prices: Price series.
            period: RSI period.
        
        Returns:
            RSI value (0-100) or None.
        """
        if len(prices) < period + 1:
            return None
        
        try:
            # Calculate price changes
            delta = prices.diff()
            
            # Separate gains and losses
            gains = delta.where(delta > 0, 0.0)
            losses = -delta.where(delta < 0, 0.0)
            
            # Calculate average gains and losses
            avg_gain = gains.rolling(window=period, min_periods=period).mean()
            avg_loss = losses.rolling(window=period, min_periods=period).mean()
            
            # Calculate RS and RSI
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))
            
            # Get latest RSI value
            latest_rsi = rsi.iloc[-1]
            
            if pd.isna(latest_rsi):
                return None
            
            return float(latest_rsi)
            
        except Exception as e:
            logger.warning("rsi_calculation_failed", error=str(e))
            return None

    def _check_external_sentiment(
        self,
        market_data: MarketData,
        is_extreme_high: bool,
    ) -> bool:
        """Check if external sentiment confirms extreme.
        
        Args:
            market_data: Market data.
            is_extreme_high: Whether price is at extreme high.
        
        Returns:
            True if external sentiment confirms extreme.
        """
        if not market_data.external_data:
            return False
        
        external_sentiment = market_data.external_data.get("external_sentiment")
        if external_sentiment is None:
            return False
        
        # If price extreme high, check if sentiment also extremely positive
        if is_extreme_high and external_sentiment > 0.5:
            return True
        
        # If price extreme low, check if sentiment also extremely negative
        if not is_extreme_high and external_sentiment < -0.5:
            return True
        
        return False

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
        """Define risk controls for contrarian positions (regime-aware).

        Contrarian strategies need:
        - Wider stop-loss (extremes can extend)
        - Large take-profit (full reversal target)
        - Regime-aware: tighter in high vol, wider in mean-reverting.
        """
        regime_str = (getattr(signal, "metadata", None) or {}).get("regime", "unknown")
        if regime_str == "high_volatility":
            stop_pct = -0.08
            take_profit_pct = 0.25
            max_days = 5
        elif regime_str in ("mean_reverting", "choppy"):
            stop_pct = -0.12
            take_profit_pct = 0.35
            max_days = 7
        elif regime_str in ("trending_up", "trending_down"):
            stop_pct = -0.10
            take_profit_pct = 0.20
            max_days = 3
        else:
            stop_pct = -0.10
            take_profit_pct = 0.30
            max_days = 7

        return [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=stop_pct,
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
                control_type=RiskControlType.TRAILING_STOP,
                trigger_price=entry_price * Decimal("0.80"),
                trailing_distance=entry_price * Decimal("0.20"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name},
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
