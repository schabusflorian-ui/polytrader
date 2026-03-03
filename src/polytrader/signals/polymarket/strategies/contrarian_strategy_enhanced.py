"""
Enhanced Contrarian Reversal Strategy with Dynamic Thresholds.

Improvements over base strategy:
- Dynamic thresholds based on market volatility
- Adaptive RSI levels
- Multi-timeframe confirmation
- Regime-aware parameter adjustment
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Sequence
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
    MarketRegime,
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


class ContrarianStrategyEnhanced(BaseStrategy):
    """
    Enhanced contrarian reversal strategy with dynamic thresholds.
    
    Professional Enhancements:
    1. Dynamic thresholds based on volatility
       - High volatility = wider thresholds (0.85/0.15)
       - Low volatility = tighter thresholds (0.70/0.30)
    
    2. Adaptive RSI levels
       - Volatility-adjusted overbought/oversold
       - Multi-timeframe RSI confirmation
    
    3. Regime awareness
       - Only trade in mean-reverting or choppy regimes
       - Skip trending regimes
    
    4. Enhanced confirmation
       - Volume confirmation
       - Sentiment confirmation
       - Orderbook imbalance
    """
    
    def __init__(
        self,
        base_extreme_threshold_high: float = 0.75,
        base_extreme_threshold_low: float = 0.25,
        use_dynamic_thresholds: bool = True,
        require_rsi_confirmation: bool = False,
        rsi_period: int = 14,
        require_volume_confirmation: bool = True,
        min_liquidity: Decimal = Decimal("500"),  # Reduced from 5000 for more market coverage
        use_adaptive_parameters: bool = True,
        blocked_categories: Optional[Sequence[str]] = (),  # Removed default sports exclusion
        allowed_categories: Optional[Sequence[str]] = (),
    ):
        """Initialize enhanced contrarian strategy.
        
        Args:
            base_extreme_threshold_high: Base high threshold (adjusted dynamically)
            base_extreme_threshold_low: Base low threshold (adjusted dynamically)
            use_dynamic_thresholds: Enable volatility-based threshold adjustment
            require_rsi_confirmation: Require RSI confirmation
            rsi_period: RSI calculation period
            require_volume_confirmation: Require volume confirmation
            min_liquidity: Minimum market liquidity
            use_adaptive_parameters: Use adaptive parameter optimizer
            blocked_categories: Market categories to skip (e.g. sports).
            allowed_categories: If non-empty, only trade these categories.
        """
        super().__init__()
        
        self.base_extreme_threshold_high = base_extreme_threshold_high
        self.base_extreme_threshold_low = base_extreme_threshold_low
        self.use_dynamic_thresholds = use_dynamic_thresholds
        self.require_rsi_confirmation = require_rsi_confirmation
        self.rsi_period = rsi_period
        self.require_volume_confirmation = require_volume_confirmation
        self.min_liquidity = min_liquidity
        self.use_adaptive_parameters = use_adaptive_parameters
        self.blocked_categories = tuple(blocked_categories or ())
        self.allowed_categories = tuple(allowed_categories or ())
        
        # Initialize adaptive optimizer
        if self.use_adaptive_parameters:
            self.param_optimizer = AdaptiveParameterOptimizer()
        else:
            self.param_optimizer = None
        
        # External sentiment engine (optional)
        self._sentiment_engine = None
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "contrarian_enhanced"
    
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
        """Analyze market for contrarian reversal opportunities."""
        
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

        # Category filter (ex-ante)
        category = getattr(market, "category", None) or ""
        if self.blocked_categories and category and category.lower() in (c.lower() for c in self.blocked_categories):
            return StrategyResult(strategy_name=self.name, signals=[], confidence=0.0, market_conditions={}, metadata={"reason": "category_excluded", "category": str(category)}, timestamp=datetime.now(timezone.utc))
        if self.allowed_categories and category and category.lower() not in (c.lower() for c in self.allowed_categories):
            return StrategyResult(strategy_name=self.name, signals=[], confidence=0.0, market_conditions={}, metadata={"reason": "category_excluded", "category": str(category)}, timestamp=datetime.now(timezone.utc))
        
        # Convert DataFrame to bar objects for helper methods
        ohlcv_bars = market_data.ohlcv_bars or _df_to_bars(market_data.ohlcv)

        # Get adaptive parameters if enabled (use DataFrame-compatible method)
        regime = None
        regime_boost = 1.0
        if self.param_optimizer and market_data.ohlcv is not None and len(market_data.ohlcv) >= 10:
            params = self.param_optimizer.get_optimal_parameters_from_df(
                self.name, market_data.ohlcv, market
            )
            regime = params.regime
            extreme_high = params.extreme_threshold_high
            extreme_low = params.extreme_threshold_low
            # Skip trending regimes (contrarian loses)
            if regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN):
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[], confidence=0.0,
                    market_conditions={},
                    metadata={"reason": "trending_regime", "regime": regime.value},
                    timestamp=datetime.now(timezone.utc),
                )
            regime_boost = 1.0 if regime in (MarketRegime.MEAN_REVERTING, MarketRegime.CHOPPY) else (0.5 if regime == MarketRegime.HIGH_VOLATILITY else 0.8)
        elif self.use_dynamic_thresholds and ohlcv_bars and len(ohlcv_bars) >= 10:
            # Calculate dynamic thresholds
            extreme_high, extreme_low = self._calculate_dynamic_thresholds(
                ohlcv_bars
            )
        else:
            extreme_high = self.base_extreme_threshold_high
            extreme_low = self.base_extreme_threshold_low
        
        # Get current price from outcome or OHLCV
        current_price = None

        # Try outcome price first
        if market_data.all_outcomes and len(market_data.all_outcomes) > 0:
            outcome = market_data.all_outcomes[0]
            if outcome.price and 0 < float(outcome.price) < 1:
                current_price = float(outcome.price)

        # Fallback to OHLCV
        if current_price is None and market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                latest_close = market_data.ohlcv["close"].iloc[-1]
                if 0 < latest_close < 1:
                    current_price = float(latest_close)

        # Error if no valid price
        if current_price is None:
            return StrategyResult.no_signal(
                reason="no_valid_price",
                metadata={"market_id": market.id},
                strategy_name=self.name,
            )
        
        # Check for extreme levels
        is_extreme_high = current_price >= extreme_high
        is_extreme_low = current_price <= extreme_low
        
        if not (is_extreme_high or is_extreme_low):
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "not_at_extreme"},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Calculate base confidence
        if is_extreme_high:
            # Price too high, consider SHORT
            signal_direction = SignalDirection.SHORT
            deviation = (current_price - extreme_high) / (1 - extreme_high) if extreme_high < 1 else 0
        else:
            # Price too low, consider LONG
            signal_direction = SignalDirection.LONG
            deviation = (extreme_low - current_price) / extreme_low if extreme_low > 0 else 0
        
        base_confidence = min(0.9, 0.5 + deviation * 0.4)
        
        # RSI confirmation
        rsi_confirms = True
        rsi = None
        if self.require_rsi_confirmation and ohlcv_bars and len(ohlcv_bars) > 0:
            rsi = self._calculate_rsi(ohlcv_bars, self.rsi_period)
            if rsi is not None:
                if signal_direction == SignalDirection.SHORT:
                    rsi_confirms = rsi > 70
                else:
                    rsi_confirms = rsi < 30
                
                if not rsi_confirms:
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={},
                        metadata={"reason": "rsi_not_confirmed", "rsi": str(rsi)},
                        timestamp=datetime.now(timezone.utc),
                    )
        
        # Volume confirmation
        volume_boost = 1.0
        if self.require_volume_confirmation and ohlcv_bars and len(ohlcv_bars) > 0:
            volume_boost = self._calculate_volume_boost(ohlcv_bars)
            if volume_boost < 0.8:
                # Insufficient volume
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reason": "insufficient_volume"},
                    timestamp=datetime.now(timezone.utc),
                )
        
        # External sentiment boost (if available)
        sentiment_boost = 1.0
        if self._sentiment_engine:
            try:
                sentiment = self._sentiment_engine.analyze_text(market.question or "")
                # Contrarian: negative sentiment on high price = stronger SHORT
                if signal_direction == SignalDirection.SHORT and sentiment.score < -0.2:
                    sentiment_boost = 1.15
                elif signal_direction == SignalDirection.LONG and sentiment.score > 0.2:
                    sentiment_boost = 1.15
            except Exception as e:
                logger.debug("sentiment_analysis_failed", error=str(e))
        
        # Calculate final confidence
        final_confidence = base_confidence * volume_boost * sentiment_boost
        final_confidence = min(0.95, max(0.5, final_confidence)) * regime_boost
        
        # Priority and edge for Kelly sizing
        cat = (category or "").lower()
        category_boost = 1.0 if cat in ("politics", "entertainment") else 0.8 if cat == "crypto" else 0.6
        priority = min(1.0, max(0.0, final_confidence * category_boost * regime_boost))
        edge_estimate = min(0.25, abs(deviation) * 0.5) if deviation else 0.1
        regime_str = regime.value if regime else "unknown"
        
        # Calculate fair value (partial reversion toward mean)
        if is_extreme_high:
            fair_value_estimate = current_price - abs(float(deviation)) * 0.5
        else:
            fair_value_estimate = current_price + abs(float(deviation)) * 0.5
        fair_value_estimate = max(0.01, min(0.99, fair_value_estimate))

        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=market_data.all_outcomes[0].id if market_data.all_outcomes else market.id,
            direction=signal_direction,
            strength=final_confidence,  # Use confidence as strength
            source=self.name,
            timestamp=datetime.now(timezone.utc),
            metadata={
                "current_price": str(current_price),
                "is_extreme_high": str(is_extreme_high),
                "is_extreme_low": str(is_extreme_low),
                "deviation": str(deviation),
                "rsi": str(rsi) if rsi else "None",
                "rsi_confirms": str(rsi_confirms),
                "volume_boost": str(volume_boost),
                "sentiment_boost": str(sentiment_boost),
                "extreme_threshold_high": str(extreme_high),
                "extreme_threshold_low": str(extreme_low),
                "priority": str(round(priority, 4)),
                "regime": regime_str,
                "edge_estimate_for_sizing": str(round(edge_estimate, 4)),
                "confidence": str(final_confidence),  # Store original confidence in metadata
                "entry_price": str(current_price),
                "fair_value": str(fair_value_estimate),
            }
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=final_confidence,
            market_conditions={},
            metadata={
                "strategy_type": "contrarian_enhanced",
                "extreme_high": str(extreme_high),
                "extreme_low": str(extreme_low),
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def _calculate_dynamic_thresholds(
        self,
        ohlcv_bars: list
    ) -> tuple[float, float]:
        """
        Calculate dynamic thresholds based on market volatility.
        
        Professional Logic:
        - High volatility = wider thresholds (avoid false signals)
        - Low volatility = tighter thresholds (catch small moves)
        """
        if len(ohlcv_bars) < 20:
            return self.base_extreme_threshold_high, self.base_extreme_threshold_low
        
        # Calculate recent volatility
        recent_bars = ohlcv_bars[-20:]
        returns = []
        for i in range(1, len(recent_bars)):
            prev_close = float(recent_bars[i-1].close)
            curr_close = float(recent_bars[i].close)
            if prev_close > 0:
                ret = abs(curr_close - prev_close) / prev_close
                returns.append(ret)
        
        if not returns:
            return self.base_extreme_threshold_high, self.base_extreme_threshold_low
        
        current_volatility = statistics.mean(returns)
        
        # Calculate historical median volatility for comparison
        all_returns = []
        for i in range(1, len(ohlcv_bars)):
            prev_close = float(ohlcv_bars[i-1].close)
            curr_close = float(ohlcv_bars[i].close)
            if prev_close > 0:
                ret = abs(curr_close - prev_close) / prev_close
                all_returns.append(ret)
        
        if not all_returns:
            median_volatility = current_volatility
        else:
            median_volatility = statistics.median(all_returns)
        
        # Adjust thresholds
        if median_volatility == 0:
            vol_ratio = 1.0
        else:
            vol_ratio = current_volatility / median_volatility
        
        # High volatility = widen thresholds
        # Low volatility = tighten thresholds
        adjustment = (vol_ratio - 1.0) * 0.1  # 10% adjustment per 100% vol change
        
        extreme_high = self.base_extreme_threshold_high + adjustment
        extreme_low = self.base_extreme_threshold_low - adjustment
        
        # Keep within reasonable bounds
        extreme_high = min(0.90, max(0.65, extreme_high))
        extreme_low = max(0.10, min(0.35, extreme_low))
        
        logger.debug(
            "dynamic_thresholds_calculated",
            current_vol=current_volatility,
            median_vol=median_volatility,
            vol_ratio=vol_ratio,
            extreme_high=extreme_high,
            extreme_low=extreme_low
        )
        
        return extreme_high, extreme_low
    
    def _calculate_rsi(self, ohlcv_bars: list, period: int = 14) -> Optional[float]:
        """Calculate RSI indicator."""
        if len(ohlcv_bars) < period + 1:
            return None
        
        # Calculate price changes
        changes = []
        for i in range(1, len(ohlcv_bars)):
            prev_close = float(ohlcv_bars[i-1].close)
            curr_close = float(ohlcv_bars[i].close)
            changes.append(curr_close - prev_close)
        
        if len(changes) < period:
            return None
        
        # Separate gains and losses
        recent_changes = changes[-period:]
        gains = [c for c in recent_changes if c > 0]
        losses = [abs(c) for c in recent_changes if c < 0]
        
        avg_gain = statistics.mean(gains) if gains else 0.0
        avg_loss = statistics.mean(losses) if losses else 0.0
        
        if avg_loss == 0:
            return 100.0
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def _calculate_volume_boost(self, ohlcv_bars: list) -> float:
        """
        Calculate volume confirmation boost.
        
        Higher volume at extremes = stronger signal
        """
        if len(ohlcv_bars) < 10:
            return 1.0
        
        recent_bars = ohlcv_bars[-20:]
        current_volume = float(recent_bars[-1].volume)
        avg_volume = statistics.mean([float(bar.volume) for bar in recent_bars[:-1]])
        
        if avg_volume == 0:
            return 1.0
        
        volume_ratio = current_volume / avg_volume
        
        # Volume boost: 1.0 (average) to 1.3 (3x average)
        boost = min(1.3, 0.7 + (volume_ratio * 0.3))
        
        return boost
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal
    ) -> list[RiskControl]:
        """Generate regime-aware risk controls."""
        meta = getattr(signal, "metadata", None) or {}
        regime_str = meta.get("regime", "unknown")
        if regime_str == "high_volatility":
            stop_pct, take_profit_pct, max_days = 0.08, 0.25, 5
        elif regime_str in ("mean_reverting", "choppy"):
            stop_pct, take_profit_pct, max_days = 0.12, 0.35, 7
        elif regime_str in ("trending_up", "trending_down"):
            stop_pct, take_profit_pct, max_days = 0.10, 0.20, 3
        else:
            stop_pct, take_profit_pct, max_days = 0.10, 0.30, 7
        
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
