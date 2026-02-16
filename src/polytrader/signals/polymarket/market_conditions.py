"""
Market condition analyzer.

Analyzes market conditions to help meta-strategy select optimal strategies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from enum import Enum
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.core.types import MarketRegime as UnifiedMarketRegime

logger = get_logger(__name__)


class VolatilityLevel(str, Enum):
    """Volatility level classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class LiquidityLevel(str, Enum):
    """Liquidity level classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class VolumeProfile(str, Enum):
    """Volume profile classification."""

    INCREASING = "increasing"
    DECREASING = "decreasing"
    STABLE = "stable"


class MarketRegime(str, Enum):
    """Market regime classification."""

    TRENDING = "trending"
    RANGING = "ranging"
    VOLATILE = "volatile"

    def to_unified(self) -> UnifiedMarketRegime:
        """Convert to unified MarketRegime from core.types.

        Returns:
            Unified MarketRegime enum value.
        """
        mapping = {
            MarketRegime.TRENDING: UnifiedMarketRegime.TRENDING,
            MarketRegime.RANGING: UnifiedMarketRegime.MEAN_REVERTING,  # Ranging ≈ Mean reverting
            MarketRegime.VOLATILE: UnifiedMarketRegime.VOLATILE,
        }
        return mapping.get(self, UnifiedMarketRegime.NORMAL)


@dataclass
class MarketConditions:
    """Analyzed market conditions for strategy selection.
    
    This class represents the current state of a market, analyzed to help
    the meta-strategy select the most appropriate trading strategies.
    """

    volatility: float
    """Volatility measure (0.0 to 1.0, where 1.0 is maximum volatility)."""
    
    volatility_level: VolatilityLevel
    """Volatility level classification (low/medium/high)."""
    
    trend_strength: float
    """Trend strength (0.0 to 1.0, where 1.0 is strong trend)."""
    
    liquidity_level: LiquidityLevel
    """Liquidity level classification (low/medium/high)."""
    
    time_to_resolution: Optional[timedelta]
    """Time until market resolution."""
    
    volume_profile: VolumeProfile
    """Volume profile (increasing/decreasing/stable)."""
    
    arbitrage_opportunities: bool
    """Whether arbitrage opportunities exist."""
    
    market_regime: MarketRegime
    """Market regime classification (trending/ranging/volatile)."""
    
    liquidity: Decimal
    """Current market liquidity."""
    
    volume_24h: Decimal
    """24-hour trading volume."""


class MarketConditionAnalyzer:
    """Analyzer for market conditions."""

    def __init__(self):
        """Initialize analyzer."""
        pass

    def analyze(
        self,
        market: Market,
        ohlcv_data: Optional[pd.DataFrame] = None,
        orderbook_spread: Optional[Decimal] = None,
    ) -> MarketConditions:
        """Analyze market conditions.
        
        Args:
            market: Market to analyze.
            ohlcv_data: Optional OHLCV data for volatility/trend analysis.
            orderbook_spread: Optional orderbook spread for arbitrage detection.
            
        Returns:
            MarketConditions with analyzed conditions.
        """
        # Calculate volatility
        volatility, volatility_level = self._calculate_volatility(ohlcv_data)
        
        # Calculate trend strength
        trend_strength = self._calculate_trend_strength(ohlcv_data)
        
        # Classify liquidity
        liquidity_level = self._classify_liquidity(market.liquidity)
        
        # Calculate time to resolution
        time_to_resolution = self._calculate_time_to_resolution(market)
        
        # Analyze volume profile
        volume_profile = self._analyze_volume_profile(ohlcv_data)
        
        # Check for arbitrage
        arbitrage_opportunities = self._check_arbitrage(orderbook_spread)
        
        # Classify market regime
        market_regime = self._classify_regime(volatility, trend_strength)
        
        return MarketConditions(
            volatility=volatility,
            volatility_level=volatility_level,
            trend_strength=trend_strength,
            liquidity_level=liquidity_level,
            time_to_resolution=time_to_resolution,
            volume_profile=volume_profile,
            arbitrage_opportunities=arbitrage_opportunities,
            market_regime=market_regime,
            liquidity=market.liquidity,
            volume_24h=market.volume_24h,
        )

    def _calculate_volatility(
        self, ohlcv_data: Optional[pd.DataFrame]
    ) -> tuple[float, VolatilityLevel]:
        """Calculate volatility from OHLCV data.
        
        Args:
            ohlcv_data: OHLCV DataFrame.
            
        Returns:
            Tuple of (volatility score, volatility level).
        """
        if ohlcv_data is None or len(ohlcv_data) < 2:
            return (0.5, VolatilityLevel.MEDIUM)
        
        # Calculate price returns
        if "close" not in ohlcv_data.columns:
            return (0.5, VolatilityLevel.MEDIUM)
        
        returns = ohlcv_data["close"].pct_change().dropna()
        
        if len(returns) == 0:
            return (0.5, VolatilityLevel.MEDIUM)
        
        # Calculate standard deviation of returns
        std_dev = returns.std()
        
        # Normalize to 0-1 range (assuming max reasonable volatility is 0.1 = 10%)
        volatility_score = min(1.0, float(std_dev) * 10.0)
        
        # Classify
        if volatility_score < 0.3:
            level = VolatilityLevel.LOW
        elif volatility_score < 0.7:
            level = VolatilityLevel.MEDIUM
        else:
            level = VolatilityLevel.HIGH
        
        return (volatility_score, level)

    def _calculate_trend_strength(
        self, ohlcv_data: Optional[pd.DataFrame]
    ) -> float:
        """Calculate trend strength from OHLCV data.
        
        Args:
            ohlcv_data: OHLCV DataFrame.
            
        Returns:
            Trend strength (0.0 to 1.0).
        """
        if ohlcv_data is None or len(ohlcv_data) < 20:
            return 0.5
        
        if "close" not in ohlcv_data.columns:
            return 0.5
        
        # Calculate moving averages
        short_ma = ohlcv_data["close"].rolling(window=5).mean()
        long_ma = ohlcv_data["close"].rolling(window=20).mean()
        
        if short_ma.iloc[-1] is None or long_ma.iloc[-1] is None:
            return 0.5
        
        # Trend strength based on divergence
        divergence = abs(float(short_ma.iloc[-1] - long_ma.iloc[-1]))
        avg_price = float(ohlcv_data["close"].iloc[-1])
        
        if avg_price == 0:
            return 0.5
        
        # Normalize divergence
        trend_strength = min(1.0, divergence / avg_price * 10.0)
        
        return trend_strength

    def _classify_liquidity(self, liquidity: Decimal) -> LiquidityLevel:
        """Classify liquidity level.
        
        Args:
            liquidity: Market liquidity.
            
        Returns:
            Liquidity level.
        """
        liquidity_float = float(liquidity)
        
        if liquidity_float < 1000:
            return LiquidityLevel.LOW
        elif liquidity_float < 10000:
            return LiquidityLevel.MEDIUM
        else:
            return LiquidityLevel.HIGH

    def _calculate_time_to_resolution(
        self, market: Market
    ) -> Optional[timedelta]:
        """Calculate time until market resolution.
        
        Args:
            market: Market to analyze.
            
        Returns:
            Time delta or None if not available.
        """
        time_seconds = market.time_until_close()
        if time_seconds is None:
            return None
        return timedelta(seconds=time_seconds)

    def _analyze_volume_profile(
        self, ohlcv_data: Optional[pd.DataFrame]
    ) -> VolumeProfile:
        """Analyze volume profile.
        
        Args:
            ohlcv_data: OHLCV DataFrame.
            
        Returns:
            Volume profile classification.
        """
        if ohlcv_data is None or len(ohlcv_data) < 10:
            return VolumeProfile.STABLE
        
        if "volume" not in ohlcv_data.columns:
            return VolumeProfile.STABLE
        
        # Calculate recent vs older volume
        recent_volume = ohlcv_data["volume"].tail(5).mean()
        older_volume = ohlcv_data["volume"].head(len(ohlcv_data) - 5).mean()
        
        if older_volume == 0:
            return VolumeProfile.STABLE
        
        ratio = float(recent_volume / older_volume)
        
        if ratio > 1.2:
            return VolumeProfile.INCREASING
        elif ratio < 0.8:
            return VolumeProfile.DECREASING
        else:
            return VolumeProfile.STABLE

    def _check_arbitrage(self, orderbook_spread: Optional[Decimal]) -> bool:
        """Check for arbitrage opportunities.
        
        Args:
            orderbook_spread: Orderbook spread.
            
        Returns:
            True if arbitrage opportunities exist.
        """
        if orderbook_spread is None:
            return False
        
        # Arbitrage exists if spread is significant (> 5%)
        return float(orderbook_spread) > 0.05

    def _classify_regime(
        self, volatility: float, trend_strength: float
    ) -> MarketRegime:
        """Classify market regime.
        
        Args:
            volatility: Volatility score.
            trend_strength: Trend strength score.
            
        Returns:
            Market regime classification.
        """
        if volatility > 0.7:
            return MarketRegime.VOLATILE
        elif trend_strength > 0.6:
            return MarketRegime.TRENDING
        else:
            return MarketRegime.RANGING
