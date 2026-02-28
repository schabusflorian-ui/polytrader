"""
Market Regime Detection and Classification.

Analyzes historical data to identify market regimes:
- Trending: Sustained directional movement
- Mean-Reverting: Oscillating around a mean
- Volatile: High volatility, large swings
- Calm: Low volatility, stable prices
- Breakout: Transitioning between regimes

Uses multiple indicators to classify market state and help strategies adapt.

This is a SPECIALIZED regime detector for backtesting that provides:
- ADX (Average Directional Index) calculation
- Hurst exponent calculation
- Strategy suggestions per regime

For the canonical regime detector, see: polytrader.signals.polymarket.regime_detector

Unified regime types are defined in: polytrader.core.types
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.types import MarketRegime as UnifiedMarketRegime

logger = get_logger(__name__)


class MarketRegime(Enum):
    """Market regime classifications for backtesting.
    
    Note: This is a local enum for backtesting. Use UnifiedMarketRegime
    from polytrader.core.types for cross-module compatibility.
    """
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    MEAN_REVERTING = "mean_reverting"
    HIGH_VOLATILITY = "high_volatility"
    LOW_VOLATILITY = "low_volatility"
    BREAKOUT = "breakout"
    UNKNOWN = "unknown"
    
    def to_unified(self) -> UnifiedMarketRegime:
        """Convert to unified MarketRegime type.
        
        Returns:
            Equivalent UnifiedMarketRegime value.
        """
        mapping = {
            MarketRegime.TRENDING_UP: UnifiedMarketRegime.TRENDING_UP,
            MarketRegime.TRENDING_DOWN: UnifiedMarketRegime.TRENDING_DOWN,
            MarketRegime.MEAN_REVERTING: UnifiedMarketRegime.MEAN_REVERTING,
            MarketRegime.HIGH_VOLATILITY: UnifiedMarketRegime.HIGH_VOLATILITY,
            MarketRegime.LOW_VOLATILITY: UnifiedMarketRegime.LOW_VOLATILITY,
            MarketRegime.BREAKOUT: UnifiedMarketRegime.BREAKOUT,
            MarketRegime.UNKNOWN: UnifiedMarketRegime.UNKNOWN,
        }
        return mapping.get(self, UnifiedMarketRegime.UNKNOWN)


@dataclass
class RegimeIndicators:
    """Indicators used for regime detection."""
    adx: float  # Average Directional Index (trend strength)
    volatility: float  # Realized volatility
    volatility_percentile: float  # Volatility relative to history
    hurst_exponent: float  # Mean reversion vs trend (0.5 = random, <0.5 mean-reverting, >0.5 trending)
    momentum: float  # Price momentum
    trend_direction: int  # 1 = up, -1 = down, 0 = neutral
    regime_stability: float  # How stable the current regime is (0-1)


@dataclass
class RegimeClassification:
    """Result of regime classification for a market."""
    market_id: str
    timestamp: datetime
    regime: MarketRegime
    confidence: float
    indicators: RegimeIndicators
    regime_duration_hours: float
    suggested_strategies: list[str] = field(default_factory=list)


class RegimeDetector:
    """
    Detects market regimes from historical price data.
    
    Uses multiple technical indicators to classify the current market state:
    - ADX for trend strength
    - Realized volatility for volatility regime
    - Hurst exponent for mean reversion vs trending
    - Moving average relationships for direction
    """
    
    def __init__(
        self,
        volatility_lookback: int = 20,
        adx_period: int = 14,
        trend_period: int = 20,
        hurst_period: int = 100,
        volatility_low_threshold: float = 0.02,
        volatility_high_threshold: float = 0.05,
        adx_trend_threshold: float = 25.0,
        hurst_trending_threshold: float = 0.55,
        hurst_mean_revert_threshold: float = 0.45,
    ):
        """Initialize regime detector.
        
        Args:
            volatility_lookback: Period for volatility calculation.
            adx_period: Period for ADX calculation.
            trend_period: Period for trend detection.
            hurst_period: Period for Hurst exponent.
            volatility_low_threshold: Below this = low volatility.
            volatility_high_threshold: Above this = high volatility.
            adx_trend_threshold: ADX above this indicates trend.
            hurst_trending_threshold: Hurst above this = trending.
            hurst_mean_revert_threshold: Hurst below this = mean reverting.
        """
        self.volatility_lookback = volatility_lookback
        self.adx_period = adx_period
        self.trend_period = trend_period
        self.hurst_period = hurst_period
        self.volatility_low_threshold = volatility_low_threshold
        self.volatility_high_threshold = volatility_high_threshold
        self.adx_trend_threshold = adx_trend_threshold
        self.hurst_trending_threshold = hurst_trending_threshold
        self.hurst_mean_revert_threshold = hurst_mean_revert_threshold
    
    def calculate_indicators(self, ohlcv_df: pd.DataFrame) -> RegimeIndicators:
        """Calculate all regime indicators from OHLCV data.
        
        Args:
            ohlcv_df: DataFrame with 'open', 'high', 'low', 'close', 'volume' columns.
            
        Returns:
            RegimeIndicators with all calculated values.
        """
        if len(ohlcv_df) < max(self.volatility_lookback, self.adx_period, self.trend_period):
            return RegimeIndicators(
                adx=0.0,
                volatility=0.0,
                volatility_percentile=0.5,
                hurst_exponent=0.5,
                momentum=0.0,
                trend_direction=0,
                regime_stability=0.0,
            )
        
        df = ohlcv_df.copy()
        
        # Ensure columns exist
        if 'close' not in df.columns:
            raise ValueError("DataFrame must have 'close' column")
        
        # Calculate returns
        df['returns'] = df['close'].pct_change()
        
        # 1. Volatility (annualized)
        volatility = df['returns'].rolling(self.volatility_lookback).std() * np.sqrt(252)
        current_volatility = volatility.iloc[-1] if not pd.isna(volatility.iloc[-1]) else 0.0
        
        # Volatility percentile (where current vol ranks historically)
        vol_percentile = 0.5
        if len(volatility.dropna()) > 10:
            vol_percentile = (volatility.dropna() < current_volatility).mean()
        
        # 2. ADX (trend strength)
        adx = self._calculate_adx(df)
        
        # 3. Hurst exponent (mean reversion vs trending)
        hurst = self._calculate_hurst(df['close'].values)
        
        # 4. Momentum and trend direction
        if self.trend_period <= len(df):
            sma = df['close'].rolling(self.trend_period).mean()
            momentum = (df['close'].iloc[-1] / sma.iloc[-1] - 1) if sma.iloc[-1] > 0 else 0.0
        else:
            momentum = 0.0
        
        # Trend direction from short vs long MA
        if len(df) >= 20:
            short_ma = df['close'].rolling(5).mean().iloc[-1]
            long_ma = df['close'].rolling(20).mean().iloc[-1]
            if short_ma > long_ma * 1.01:
                trend_direction = 1
            elif short_ma < long_ma * 0.99:
                trend_direction = -1
            else:
                trend_direction = 0
        else:
            trend_direction = 0
        
        # 5. Regime stability (how consistent the regime indicators are)
        regime_stability = self._calculate_regime_stability(df, adx, volatility)
        
        return RegimeIndicators(
            adx=adx,
            volatility=current_volatility,
            volatility_percentile=vol_percentile,
            hurst_exponent=hurst,
            momentum=momentum,
            trend_direction=trend_direction,
            regime_stability=regime_stability,
        )
    
    def _calculate_adx(self, df: pd.DataFrame) -> float:
        """Calculate Average Directional Index (ADX).
        
        Args:
            df: OHLCV DataFrame.
            
        Returns:
            ADX value (0-100).
        """
        if len(df) < self.adx_period + 1:
            return 0.0
        
        if 'high' not in df.columns or 'low' not in df.columns:
            return 0.0
        
        # True Range
        high_low = df['high'] - df['low']
        high_close = abs(df['high'] - df['close'].shift(1))
        low_close = abs(df['low'] - df['close'].shift(1))
        
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        
        # Directional Movement
        up_move = df['high'] - df['high'].shift(1)
        down_move = df['low'].shift(1) - df['low']
        
        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)
        
        # Smoothed values
        atr = pd.Series(tr).rolling(self.adx_period).mean()
        plus_di = 100 * (pd.Series(plus_dm).rolling(self.adx_period).mean() / atr)
        minus_di = 100 * (pd.Series(minus_dm).rolling(self.adx_period).mean() / atr)
        
        # ADX
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di + 1e-10)
        adx = dx.rolling(self.adx_period).mean()
        
        return float(adx.iloc[-1]) if not pd.isna(adx.iloc[-1]) else 0.0
    
    def _calculate_hurst(self, prices: np.ndarray) -> float:
        """Calculate Hurst exponent using R/S analysis.
        
        Args:
            prices: Array of prices.
            
        Returns:
            Hurst exponent (0-1). <0.5 = mean reverting, >0.5 = trending.
        """
        if len(prices) < 20:
            return 0.5  # Default to random walk
        
        n = min(len(prices), self.hurst_period)
        prices = prices[-n:]
        
        # Calculate returns
        returns = np.diff(np.log(prices + 1e-10))
        
        if len(returns) < 10:
            return 0.5
        
        # R/S analysis
        try:
            # Split into halves and calculate R/S for each
            rs_list = []
            for div in [2, 4, 8]:
                if len(returns) // div < 5:
                    continue
                    
                chunk_size = len(returns) // div
                for i in range(div):
                    chunk = returns[i * chunk_size:(i + 1) * chunk_size]
                    if len(chunk) < 5:
                        continue
                    
                    # Mean-adjusted cumulative sum
                    mean_adj = chunk - chunk.mean()
                    cumsum = np.cumsum(mean_adj)
                    
                    # Range and standard deviation
                    r = cumsum.max() - cumsum.min()
                    s = chunk.std()
                    
                    if s > 0:
                        rs_list.append((len(chunk), r / s))
            
            if len(rs_list) < 2:
                return 0.5
            
            # Linear regression of log(R/S) vs log(n)
            log_n = np.log([x[0] for x in rs_list])
            log_rs = np.log([x[1] for x in rs_list])
            
            # Slope is the Hurst exponent
            slope = np.polyfit(log_n, log_rs, 1)[0]

            # Bound between 0 and 1
            return max(0.0, min(1.0, slope))

        except (ValueError, TypeError, np.linalg.LinAlgError, ZeroDivisionError):
            return 0.5
    
    def _calculate_regime_stability(
        self,
        df: pd.DataFrame,
        current_adx: float,
        volatility: pd.Series,
    ) -> float:
        """Calculate regime stability score.
        
        Args:
            df: OHLCV DataFrame.
            current_adx: Current ADX value.
            volatility: Volatility series.
            
        Returns:
            Stability score (0-1).
        """
        if len(df) < 20:
            return 0.5
        
        # Stability based on volatility consistency
        vol_std = volatility.rolling(10).std()
        if len(vol_std.dropna()) > 0 and volatility.iloc[-1] > 0:
            vol_stability = 1 - min(vol_std.iloc[-1] / (volatility.iloc[-1] + 1e-10), 1.0)
        else:
            vol_stability = 0.5
        
        # Stability based on ADX consistency
        adx_stability = min(current_adx / 50.0, 1.0)  # Higher ADX = more stable trend
        
        # Combined score
        return (vol_stability + adx_stability) / 2
    
    def classify_regime(
        self,
        ohlcv_df: pd.DataFrame,
        market_id: str = "",
        timestamp: Optional[datetime] = None,
    ) -> RegimeClassification:
        """Classify the current market regime.
        
        Args:
            ohlcv_df: OHLCV DataFrame.
            market_id: Market identifier.
            timestamp: Classification timestamp.
            
        Returns:
            RegimeClassification with regime and indicators.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
        
        indicators = self.calculate_indicators(ohlcv_df)
        
        # Classification logic
        regime = MarketRegime.UNKNOWN
        confidence = 0.0
        suggested_strategies = []
        
        # High volatility regime takes precedence
        if indicators.volatility > self.volatility_high_threshold:
            regime = MarketRegime.HIGH_VOLATILITY
            confidence = min(indicators.volatility / self.volatility_high_threshold, 1.0)
            suggested_strategies = ["tail_risk_optionality", "volatility_sentiment"]
        
        # Low volatility regime
        elif indicators.volatility < self.volatility_low_threshold:
            regime = MarketRegime.LOW_VOLATILITY
            confidence = 1 - indicators.volatility / self.volatility_low_threshold
            suggested_strategies = ["spread_capture_strategy", "bonding_strategy"]
        
        # Trending regime (strong ADX + consistent direction)
        elif indicators.adx > self.adx_trend_threshold:
            if indicators.trend_direction > 0:
                regime = MarketRegime.TRENDING_UP
            elif indicators.trend_direction < 0:
                regime = MarketRegime.TRENDING_DOWN
            else:
                regime = MarketRegime.BREAKOUT
            confidence = min(indicators.adx / 50.0, 1.0)
            suggested_strategies = ["time_decay_strategy", "information_flow"]
        
        # Mean-reverting regime (low ADX + Hurst < 0.5)
        elif indicators.hurst_exponent < self.hurst_mean_revert_threshold:
            regime = MarketRegime.MEAN_REVERTING
            confidence = 1 - indicators.hurst_exponent / 0.5
            suggested_strategies = ["sentiment_mean_reversion_enhanced", "contrarian_enhanced", "statistical_arbitrage"]
        
        # Trending based on Hurst
        elif indicators.hurst_exponent > self.hurst_trending_threshold:
            if indicators.trend_direction > 0:
                regime = MarketRegime.TRENDING_UP
            elif indicators.trend_direction < 0:
                regime = MarketRegime.TRENDING_DOWN
            else:
                regime = MarketRegime.UNKNOWN
            confidence = (indicators.hurst_exponent - 0.5) / 0.5
            suggested_strategies = ["whale_following_enhanced", "technical_pattern_recognition"]
        
        else:
            # Mixed regime - could be transitional
            regime = MarketRegime.UNKNOWN
            confidence = 0.5
            suggested_strategies = ["systematic_risk_parity", "market_efficiency_strategy"]
        
        # Estimate regime duration (simplified - would need historical classification)
        regime_duration = indicators.regime_stability * 24.0  # Hours
        
        return RegimeClassification(
            market_id=market_id,
            timestamp=timestamp,
            regime=regime,
            confidence=confidence,
            indicators=indicators,
            regime_duration_hours=regime_duration,
            suggested_strategies=suggested_strategies,
        )
    
    def classify_batch(
        self,
        market_data: dict[str, pd.DataFrame],
        timestamp: Optional[datetime] = None,
    ) -> dict[str, RegimeClassification]:
        """Classify regimes for multiple markets.
        
        Args:
            market_data: Dict of market_id -> OHLCV DataFrame.
            timestamp: Classification timestamp.
            
        Returns:
            Dict of market_id -> RegimeClassification.
        """
        results = {}
        for market_id, ohlcv_df in market_data.items():
            try:
                results[market_id] = self.classify_regime(
                    ohlcv_df=ohlcv_df,
                    market_id=market_id,
                    timestamp=timestamp,
                )
            except Exception as e:
                logger.warning(
                    "regime_classification_failed",
                    market_id=market_id,
                    error=str(e),
                )
        return results
    
    def get_regime_distribution(
        self,
        classifications: list[RegimeClassification],
    ) -> dict[MarketRegime, int]:
        """Get distribution of regimes across markets.
        
        Args:
            classifications: List of classifications.
            
        Returns:
            Dict of regime -> count.
        """
        distribution = {regime: 0 for regime in MarketRegime}
        for c in classifications:
            distribution[c.regime] += 1
        return distribution


def create_regime_report(classifications: list[RegimeClassification]) -> str:
    """Create a text report of regime classifications.
    
    Args:
        classifications: List of classifications.
        
    Returns:
        Formatted text report.
    """
    detector = RegimeDetector()
    distribution = detector.get_regime_distribution(classifications)
    
    lines = []
    lines.append("=" * 60)
    lines.append("MARKET REGIME CLASSIFICATION REPORT")
    lines.append("=" * 60)
    lines.append("")
    
    lines.append("REGIME DISTRIBUTION")
    lines.append("-" * 40)
    total = len(classifications)
    for regime, count in sorted(distribution.items(), key=lambda x: -x[1]):
        if count > 0:
            pct = 100 * count / total
            lines.append(f"  {regime.value:<20} {count:>5} ({pct:>5.1f}%)")
    lines.append("")
    
    lines.append("SUGGESTED STRATEGY ALLOCATION")
    lines.append("-" * 40)
    
    strategy_counts = {}
    for c in classifications:
        for strategy in c.suggested_strategies:
            strategy_counts[strategy] = strategy_counts.get(strategy, 0) + 1
    
    for strategy, count in sorted(strategy_counts.items(), key=lambda x: -x[1])[:10]:
        pct = 100 * count / total
        lines.append(f"  {strategy:<35} {count:>5} ({pct:>5.1f}%)")
    
    lines.append("")
    lines.append("=" * 60)
    
    return "\n".join(lines)
