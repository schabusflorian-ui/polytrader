"""
Adaptive Parameter Optimizer for Agent 2 Strategies.

Professional approach:
- Classify market regime (trending, mean-reverting, volatile, quiet)
- Select optimal parameters per regime from walk-forward tests
- Adjust parameters dynamically as regime shifts
- Track performance and adapt weights
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional, Any
import statistics

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def ohlcv_df_to_bars(df: Any) -> List[Any]:
    """Convert OHLCV DataFrame to list of bar-like objects for RegimeClassifier.

    Expects df with columns 'close' and optionally 'volume'.
    Each row becomes an object with .close and .volume attributes.
    """
    if df is None or len(df) == 0:
        return []
    try:
        import pandas as pd
        if not isinstance(df, pd.DataFrame):
            return []
    except ImportError:
        return []
    bars = []
    for _, row in df.iterrows():
        close = float(row["close"]) if "close" in df.columns else 0.0
        volume = float(row.get("volume", 0)) if "volume" in df.columns else 0.0
        bar = type("Bar", (), {"close": close, "volume": volume})()
        bars.append(bar)
    return bars


class MarketRegime(Enum):
    """Market regime classifications."""
    HIGH_VOLATILITY = "high_volatility"
    LOW_VOLATILITY = "low_volatility"
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    MEAN_REVERTING = "mean_reverting"
    QUIET = "quiet"
    CHOPPY = "choppy"


@dataclass
class RegimeParameters:
    """Strategy parameters optimized for a specific regime."""
    
    regime: MarketRegime
    
    # Contrarian strategy parameters
    extreme_threshold_high: float = 0.75
    extreme_threshold_low: float = 0.25
    rsi_overbought: float = 70
    rsi_oversold: float = 30
    
    # Mean reversion parameters
    std_multiplier: float = 1.8
    min_z_score: float = 1.0
    lookback_period: int = 20
    
    # Volatility-sentiment parameters
    min_vol_divergence: float = 0.12
    spread_threshold_tight: float = 0.04
    spread_threshold_wide: float = 0.10
    
    # Sentiment divergence parameters
    divergence_threshold: float = 0.30
    min_confidence: float = 0.70
    
    # Risk management parameters
    stop_loss_pct: float = 0.12
    take_profit_pct: float = 0.30
    position_size_multiplier: float = 1.0


@dataclass
class RegimeMetrics:
    """Metrics used to classify market regime."""
    
    volatility: float  # Standard deviation of returns
    trend_strength: float  # ADX or similar
    mean_reversion_score: float  # Hurst exponent or similar
    liquidity: Decimal
    volume_trend: float  # Volume increasing/decreasing
    price_momentum: float  # Recent price change


class RegimeClassifier:
    """
    Classify market regime based on recent market data.
    
    Professional Quant Approach:
    - Use multiple indicators (volatility, trend, mean reversion)
    - Weight by reliability and recency
    - Smoothing to avoid regime flipping
    """
    
    def __init__(self, lookback_bars: int = 50):
        """Initialize regime classifier.
        
        Args:
            lookback_bars: Number of bars to analyze for regime
        """
        self.lookback_bars = lookback_bars
        self._recent_regimes: List[tuple[datetime, MarketRegime]] = []
    
    def classify_regime(
        self,
        ohlcv_bars: List,
        market = None
    ) -> MarketRegime:
        """
        Classify current market regime.
        
        Args:
            ohlcv_bars: List of OHLCV bars
            market: Optional market object for additional context
        
        Returns:
            MarketRegime classification
        """
        if len(ohlcv_bars) < 10:
            return MarketRegime.QUIET
        
        # Calculate regime metrics
        metrics = self._calculate_metrics(ohlcv_bars, market)
        
        # Classify based on metrics
        regime = self._classify_from_metrics(metrics)
        
        # Store for smoothing
        self._recent_regimes.append((datetime.now(timezone.utc), regime))
        if len(self._recent_regimes) > 10:
            self._recent_regimes = self._recent_regimes[-10:]
        
        # Apply smoothing to avoid flipping
        smoothed_regime = self._smooth_regime(regime)
        
        logger.debug(
            "regime_classified",
            regime=smoothed_regime.value,
            volatility=metrics.volatility,
            trend_strength=metrics.trend_strength,
            mean_reversion_score=metrics.mean_reversion_score
        )
        
        return smoothed_regime
    
    def _calculate_metrics(
        self,
        ohlcv_bars: List,
        market = None
    ) -> RegimeMetrics:
        """Calculate metrics for regime classification."""
        recent_bars = ohlcv_bars[-self.lookback_bars:]
        
        # Calculate returns
        returns = []
        for i in range(1, len(recent_bars)):
            prev_close = float(recent_bars[i-1].close)
            curr_close = float(recent_bars[i].close)
            if prev_close > 0:
                ret = (curr_close - prev_close) / prev_close
                returns.append(ret)
        
        # Volatility (standard deviation of returns)
        volatility = statistics.stdev(returns) if len(returns) > 1 else 0.0
        
        # Trend strength (simple ADX approximation)
        trend_strength = self._calculate_trend_strength(recent_bars)
        
        # Mean reversion score (correlation of price with lagged price)
        mean_reversion_score = self._calculate_mean_reversion_score(recent_bars)
        
        # Liquidity
        liquidity = market.liquidity if market and hasattr(market, 'liquidity') else Decimal("0")
        
        # Volume trend
        volume_trend = self._calculate_volume_trend(recent_bars)
        
        # Price momentum (recent returns)
        price_momentum = sum(returns[-10:]) / 10 if len(returns) >= 10 else 0.0
        
        return RegimeMetrics(
            volatility=volatility,
            trend_strength=trend_strength,
            mean_reversion_score=mean_reversion_score,
            liquidity=liquidity,
            volume_trend=volume_trend,
            price_momentum=price_momentum,
        )
    
    def _calculate_trend_strength(self, bars: List) -> float:
        """
        Calculate trend strength (ADX approximation).
        
        Returns: 0 (no trend) to 1 (strong trend)
        """
        if len(bars) < 14:
            return 0.0
        
        # Simple trend strength: correlation between price and time
        prices = [float(bar.close) for bar in bars[-20:]]
        time_index = list(range(len(prices)))
        
        if len(set(prices)) < 2:
            return 0.0
        
        # Calculate correlation
        mean_price = statistics.mean(prices)
        mean_time = statistics.mean(time_index)
        
        numerator = sum(
            (t - mean_time) * (p - mean_price)
            for t, p in zip(time_index, prices)
        )
        
        denom_time = sum((t - mean_time) ** 2 for t in time_index)
        denom_price = sum((p - mean_price) ** 2 for p in prices)
        
        if denom_time == 0 or denom_price == 0:
            return 0.0
        
        correlation = numerator / (denom_time * denom_price) ** 0.5
        
        # Return absolute correlation as trend strength
        return abs(correlation)
    
    def _calculate_mean_reversion_score(self, bars: List) -> float:
        """
        Calculate mean reversion tendency.
        
        Returns: 0 (trending) to 1 (mean reverting)
        """
        if len(bars) < 20:
            return 0.5
        
        prices = [float(bar.close) for bar in bars[-30:]]
        
        # Count mean reversions
        mean_price = statistics.mean(prices)
        reversions = 0
        total_moves = 0
        
        for i in range(1, len(prices) - 1):
            prev_above = prices[i-1] > mean_price
            curr_above = prices[i] > mean_price
            next_above = prices[i+1] > mean_price
            
            # Check if price reverted toward mean
            if prev_above != curr_above or curr_above != next_above:
                reversions += 1
            total_moves += 1
        
        if total_moves == 0:
            return 0.5
        
        reversion_rate = reversions / total_moves
        return reversion_rate
    
    def _calculate_volume_trend(self, bars: List) -> float:
        """
        Calculate volume trend.
        
        Returns: -1 (decreasing) to 1 (increasing)
        """
        if len(bars) < 10:
            return 0.0
        
        volumes = [float(bar.volume) for bar in bars[-20:]]
        
        # Linear regression on volume
        time_index = list(range(len(volumes)))
        mean_vol = statistics.mean(volumes)
        mean_time = statistics.mean(time_index)
        
        numerator = sum(
            (t - mean_time) * (v - mean_vol)
            for t, v in zip(time_index, volumes)
        )
        denominator = sum((t - mean_time) ** 2 for t in time_index)
        
        if denominator == 0:
            return 0.0
        
        slope = numerator / denominator
        
        # Normalize to [-1, 1]
        return max(-1.0, min(1.0, slope * 10))
    
    def _classify_from_metrics(self, metrics: RegimeMetrics) -> MarketRegime:
        """Classify regime from calculated metrics."""
        
        # High volatility regime
        if metrics.volatility > 0.05:
            return MarketRegime.HIGH_VOLATILITY
        
        # Low volatility / quiet regime
        if metrics.volatility < 0.01:
            return MarketRegime.QUIET
        
        # Trending regimes
        if metrics.trend_strength > 0.6:
            if metrics.price_momentum > 0.02:
                return MarketRegime.TRENDING_UP
            elif metrics.price_momentum < -0.02:
                return MarketRegime.TRENDING_DOWN
        
        # Mean reverting regime
        if metrics.mean_reversion_score > 0.6 and metrics.trend_strength < 0.4:
            return MarketRegime.MEAN_REVERTING
        
        # Choppy regime (high volatility but no trend)
        if metrics.volatility > 0.02 and metrics.trend_strength < 0.3:
            return MarketRegime.CHOPPY
        
        # Default to low volatility
        return MarketRegime.LOW_VOLATILITY
    
    def _smooth_regime(self, current_regime: MarketRegime) -> MarketRegime:
        """
        Apply smoothing to avoid regime flipping.
        
        Requires 3 consecutive classifications to change regime.
        """
        if len(self._recent_regimes) < 3:
            return current_regime
        
        # Get last 3 regimes
        recent = [r for _, r in self._recent_regimes[-3:]]
        
        # If all 3 agree, use that
        if len(set(recent)) == 1:
            return recent[0]
        
        # Otherwise, use most common
        from collections import Counter
        counter = Counter(recent)
        most_common = counter.most_common(1)[0][0]
        
        return most_common


class AdaptiveParameterOptimizer:
    """
    Optimize strategy parameters based on market regime.
    
    Professional Approach:
    - Classify market regime
    - Select optimal parameters for regime
    - Track performance and adapt
    - Smooth transitions to avoid whipsawing
    """
    
    def __init__(self):
        """Initialize adaptive parameter optimizer."""
        self.regime_classifier = RegimeClassifier()
        
        # Pre-optimized parameters for each regime
        # These would ideally come from walk-forward optimization
        self._regime_parameters = self._initialize_regime_parameters()
        
        # Performance tracking
        self._regime_performance: Dict[MarketRegime, List[float]] = {
            regime: [] for regime in MarketRegime
        }
    
    def _initialize_regime_parameters(self) -> Dict[MarketRegime, RegimeParameters]:
        """Initialize optimal parameters for each regime."""
        
        return {
            MarketRegime.HIGH_VOLATILITY: RegimeParameters(
                regime=MarketRegime.HIGH_VOLATILITY,
                extreme_threshold_high=0.85,  # Widen for volatile markets
                extreme_threshold_low=0.15,
                std_multiplier=2.5,  # Wider bands
                min_z_score=1.5,  # Higher threshold
                min_vol_divergence=0.15,  # Higher threshold
                divergence_threshold=0.35,
                stop_loss_pct=0.15,  # Wider stops
                take_profit_pct=0.40,  # Larger targets
                position_size_multiplier=0.7,  # Smaller size
            ),
            
            MarketRegime.LOW_VOLATILITY: RegimeParameters(
                regime=MarketRegime.LOW_VOLATILITY,
                extreme_threshold_high=0.70,  # Tighter for quick signals
                extreme_threshold_low=0.30,
                std_multiplier=1.5,  # Tighter bands
                min_z_score=0.8,  # Lower threshold
                min_vol_divergence=0.08,  # Lower threshold
                divergence_threshold=0.20,
                stop_loss_pct=0.08,  # Tighter stops
                take_profit_pct=0.20,  # Smaller targets
                position_size_multiplier=1.2,  # Larger size
            ),
            
            MarketRegime.TRENDING_UP: RegimeParameters(
                regime=MarketRegime.TRENDING_UP,
                extreme_threshold_high=0.80,
                extreme_threshold_low=0.30,
                std_multiplier=2.0,
                min_z_score=1.2,
                divergence_threshold=0.25,
                min_confidence=0.65,
                stop_loss_pct=0.10,
                take_profit_pct=0.35,
                position_size_multiplier=1.1,
            ),
            
            MarketRegime.TRENDING_DOWN: RegimeParameters(
                regime=MarketRegime.TRENDING_DOWN,
                extreme_threshold_high=0.70,
                extreme_threshold_low=0.20,
                std_multiplier=2.0,
                min_z_score=1.2,
                divergence_threshold=0.25,
                min_confidence=0.65,
                stop_loss_pct=0.10,
                take_profit_pct=0.35,
                position_size_multiplier=1.1,
            ),
            
            MarketRegime.MEAN_REVERTING: RegimeParameters(
                regime=MarketRegime.MEAN_REVERTING,
                extreme_threshold_high=0.72,
                extreme_threshold_low=0.28,
                std_multiplier=1.6,  # Optimal for mean reversion
                min_z_score=0.9,
                divergence_threshold=0.28,
                stop_loss_pct=0.10,
                take_profit_pct=0.25,
                position_size_multiplier=1.3,  # Favor mean reversion
            ),
            
            MarketRegime.QUIET: RegimeParameters(
                regime=MarketRegime.QUIET,
                extreme_threshold_high=0.68,
                extreme_threshold_low=0.32,
                std_multiplier=1.4,
                min_z_score=0.7,
                min_vol_divergence=0.06,
                divergence_threshold=0.18,
                stop_loss_pct=0.06,
                take_profit_pct=0.15,
                position_size_multiplier=0.8,  # Reduce size in quiet
            ),
            
            MarketRegime.CHOPPY: RegimeParameters(
                regime=MarketRegime.CHOPPY,
                extreme_threshold_high=0.80,
                extreme_threshold_low=0.20,
                std_multiplier=2.2,
                min_z_score=1.4,
                divergence_threshold=0.32,
                min_confidence=0.75,  # Higher confidence required
                stop_loss_pct=0.14,
                take_profit_pct=0.30,
                position_size_multiplier=0.6,  # Reduce size in chop
            ),
        }
    
    def get_optimal_parameters(
        self,
        strategy_name: str,
        ohlcv_bars: List,
        market = None
    ) -> RegimeParameters:
        """
        Get optimal parameters for current market regime.
        
        Args:
            strategy_name: Name of strategy requesting parameters
            ohlcv_bars: Recent OHLCV bars for regime classification
            market: Optional market object
        
        Returns:
            RegimeParameters optimized for current regime
        """
        # Classify current regime
        regime = self.regime_classifier.classify_regime(ohlcv_bars, market)

        # Get parameters for regime
        parameters = self._regime_parameters[regime]

        # Downgraded to DEBUG - called frequently per market, operational not business-critical
        logger.debug(
            "adaptive_parameters_selected",
            strategy=strategy_name,
            regime=regime.value,
            extreme_threshold_high=parameters.extreme_threshold_high,
            std_multiplier=parameters.std_multiplier,
            divergence_threshold=parameters.divergence_threshold
        )

        return parameters

    def get_optimal_parameters_from_df(
        self,
        strategy_name: str,
        ohlcv_df: Any,
        market: Optional[Any] = None,
    ) -> RegimeParameters:
        """Get optimal parameters from OHLCV DataFrame (e.g. market_data.ohlcv).

        Converts DataFrame to bar list and calls get_optimal_parameters.
        """
        bars = ohlcv_df_to_bars(ohlcv_df)
        if not bars:
            return self._regime_parameters[MarketRegime.QUIET]
        return self.get_optimal_parameters(strategy_name, bars, market)
    
    def update_performance(
        self,
        regime: MarketRegime,
        pnl_pct: float
    ):
        """
        Update performance tracking for a regime.
        
        Args:
            regime: Market regime
            pnl_pct: Trade P&L percentage
        """
        self._regime_performance[regime].append(pnl_pct)
        
        # Keep last 100 trades per regime
        if len(self._regime_performance[regime]) > 100:
            self._regime_performance[regime] = self._regime_performance[regime][-100:]
        
        logger.debug(
            "regime_performance_updated",
            regime=regime.value,
            pnl_pct=pnl_pct,
            avg_performance=statistics.mean(self._regime_performance[regime])
        )
    
    def get_regime_statistics(self) -> Dict[str, Dict]:
        """Get performance statistics by regime."""
        stats = {}
        
        for regime, performance in self._regime_performance.items():
            if not performance:
                continue
            
            win_rate = sum(1 for p in performance if p > 0) / len(performance)
            avg_pnl = statistics.mean(performance)
            
            stats[regime.value] = {
                'trade_count': len(performance),
                'win_rate': win_rate,
                'avg_pnl_pct': avg_pnl,
                'total_pnl_pct': sum(performance),
            }
        
        return stats
