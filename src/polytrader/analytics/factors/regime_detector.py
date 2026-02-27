"""
Market Regime Detector - Detect market regime changes for adaptive factor weighting.

Detects: TRENDING, MEAN_REVERTING, HIGH_VOL, LOW_VOL regimes.

This is a SPECIALIZED regime detector for factor analysis that provides:
- Hurst exponent calculation for trend vs mean-reversion detection
- Factor weight recommendations per regime

For the canonical regime detector, see: polytrader.signals.polymarket.regime_detector

Unified regime types are defined in: polytrader.core.types
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.types import MarketRegime as UnifiedMarketRegime
from polytrader.data.storage.models import MarketModel, OHLCVBarModel

logger = get_logger(__name__)


# Regime string constants (for backward compatibility)
REGIME_TRENDING = "TRENDING"
REGIME_MEAN_REVERTING = "MEAN_REVERTING"
REGIME_HIGH_VOL = "HIGH_VOL"
REGIME_LOW_VOL = "LOW_VOL"
REGIME_DEFAULT = "DEFAULT"


def regime_to_unified(regime: str) -> UnifiedMarketRegime:
    """Convert local string regime to unified MarketRegime.
    
    Args:
        regime: Local regime string (TRENDING, MEAN_REVERTING, etc.).
        
    Returns:
        Equivalent unified MarketRegime value.
    """
    mapping = {
        REGIME_TRENDING: UnifiedMarketRegime.TRENDING,
        REGIME_MEAN_REVERTING: UnifiedMarketRegime.MEAN_REVERTING,
        REGIME_HIGH_VOL: UnifiedMarketRegime.HIGH_VOLATILITY,
        REGIME_LOW_VOL: UnifiedMarketRegime.LOW_VOLATILITY,
        REGIME_DEFAULT: UnifiedMarketRegime.NORMAL,
    }
    return mapping.get(regime, UnifiedMarketRegime.UNKNOWN)


class MarketRegimeDetector:
    """
    Detect market regime changes (bull/bear, high/low vol, trending/mean-reverting).
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize regime detector.
        
        Args:
            session: Database session
        """
        self.session = session
        
        # Default weights for each regime
        self.regime_weights = {
            'TRENDING': {
                'momentum': 0.70,
                'liquidity': 0.15,
                'volume': 0.15
            },
            'MEAN_REVERTING': {
                'momentum': 0.40,
                'liquidity': 0.40,
                'volume': 0.20
            },
            'HIGH_VOL': {
                'momentum': 0.50,
                'liquidity': 0.30,
                'volume': 0.20
            },
            'LOW_VOL': {
                'momentum': 0.65,
                'liquidity': 0.20,
                'volume': 0.15
            },
            'DEFAULT': {
                'momentum': 0.635,
                'liquidity': 0.220,
                'volume': 0.145
            }
        }
        
        logger.info("regime_detector_initialized")
    
    async def detect_regime(
        self,
        lookback_days: int = 30,
        category: Optional[str] = None
    ) -> str:
        """
        Detect current market regime.
        
        Args:
            lookback_days: Number of days to analyze
            category: Optional category filter
        
        Returns:
            Regime name: 'TRENDING', 'MEAN_REVERTING', 'HIGH_VOL', 'LOW_VOL', or 'DEFAULT'
        """
        logger.info("regime_detection_started", lookback_days=lookback_days, category=category)
        
        # Get recent market data
        market_data = await self._get_recent_market_data(lookback_days, category)
        
        if not market_data or len(market_data) < 20:
            logger.warning("insufficient_data_for_regime_detection", data_points=len(market_data) if market_data else 0)
            return 'DEFAULT'
        
        # Calculate regime metrics
        hurst = self._calculate_hurst_exponent(market_data)
        volatility = self._calculate_volatility(market_data)
        autocorr = self._calculate_autocorrelation(market_data)
        
        logger.info(
            "regime_metrics_calculated",
            hurst=f"{hurst:.3f}",
            volatility=f"{volatility:.3f}",
            autocorr=f"{autocorr:.3f}"
        )
        
        # Determine regime based on metrics
        regime = self._classify_regime(hurst, volatility, autocorr)
        
        logger.info("regime_detected", regime=regime)
        
        return regime
    
    async def _get_recent_market_data(
        self,
        lookback_days: int,
        category: Optional[str] = None
    ) -> List[float]:
        """
        Get recent market price movements.
        
        Args:
            lookback_days: Number of days to look back
            category: Optional category filter
        
        Returns:
            List of price changes
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Get markets with OHLCV data
        query = select(OHLCVBarModel).where(
            OHLCVBarModel.timestamp >= cutoff_date
        ).order_by(OHLCVBarModel.timestamp)
        
        result = await self.session.execute(query)
        bars = result.scalars().all()
        
        # Extract price changes
        price_changes = []
        for i in range(1, len(bars)):
            if bars[i].close and bars[i-1].close:
                change = float((bars[i].close - bars[i-1].close) / bars[i-1].close)
                price_changes.append(change)

        if not price_changes:
            logger.warning(
                "no_market_data_for_regime",
                lookback_days=lookback_days,
                category=category,
                bars_found=len(bars),
            )

        return price_changes
    
    def _calculate_hurst_exponent(self, data: List[float]) -> float:
        """
        Calculate Hurst exponent (trending vs mean-reverting).
        
        H > 0.5: Trending (persistent)
        H < 0.5: Mean-reverting (anti-persistent)
        H = 0.5: Random walk
        
        Args:
            data: Price changes
        
        Returns:
            Hurst exponent
        """
        if len(data) < 20:
            logger.warning(
                "insufficient_data_for_hurst",
                data_points=len(data),
                required=20,
            )
            return 0.5  # Default to random walk
        
        # Simplified Hurst calculation (R/S analysis)
        try:
            arr = np.array(data)
            
            # Calculate mean
            mean_val = np.mean(arr)
            
            # Calculate cumulative deviations
            cumulative_dev = np.cumsum(arr - mean_val)
            
            # Calculate range
            R = np.max(cumulative_dev) - np.min(cumulative_dev)
            
            # Calculate standard deviation
            S = np.std(arr)
            
            if S == 0 or R == 0:
                return 0.5
            
            # Hurst exponent approximation
            n = len(arr)
            H = np.log(R / S) / np.log(n / 2)
            
            # Clamp to reasonable range
            H = max(0.0, min(1.0, H))
            
            return H
        
        except Exception as e:
            logger.warning("hurst_calculation_failed", error=str(e))
            return 0.5
    
    def _calculate_volatility(self, data: List[float]) -> float:
        """
        Calculate rolling volatility (annualized).
        
        Args:
            data: Price changes
        
        Returns:
            Annualized volatility
        """
        if len(data) < 2:
            return 0.0
        
        arr = np.array(data)
        
        # Calculate standard deviation
        std_dev = np.std(arr)
        
        # Annualize (assuming daily data)
        annual_vol = std_dev * np.sqrt(365)
        
        return float(annual_vol)
    
    def _calculate_autocorrelation(self, data: List[float], lag: int = 1) -> float:
        """
        Calculate autocorrelation (momentum persistence).
        
        Args:
            data: Price changes
            lag: Lag period (default 1 day)
        
        Returns:
            Autocorrelation coefficient
        """
        if len(data) < lag + 2:
            return 0.0
        
        try:
            arr = np.array(data)
            
            # Calculate autocorrelation
            mean_val = np.mean(arr)
            c0 = np.sum((arr - mean_val) ** 2)
            c_lag = np.sum((arr[:-lag] - mean_val) * (arr[lag:] - mean_val))
            
            if c0 == 0:
                return 0.0
            
            autocorr = c_lag / c0
            
            return float(autocorr)
        
        except Exception as e:
            logger.warning("autocorr_calculation_failed", error=str(e))
            return 0.0
    
    def _classify_regime(self, hurst: float, volatility: float, autocorr: float) -> str:
        """
        Classify regime based on metrics.
        
        Args:
            hurst: Hurst exponent
            volatility: Volatility measure
            autocorr: Autocorrelation
        
        Returns:
            Regime classification
        """
        # High volatility regime (vol > 50%)
        if volatility > 0.50:
            return 'HIGH_VOL'
        
        # Low volatility regime (vol < 15%)
        if volatility < 0.15:
            return 'LOW_VOL'
        
        # Trending regime (Hurst > 0.55 or high autocorr)
        if hurst > 0.55 or autocorr > 0.3:
            return 'TRENDING'
        
        # Mean-reverting regime (Hurst < 0.45 or negative autocorr)
        if hurst < 0.45 or autocorr < -0.1:
            return 'MEAN_REVERTING'
        
        # Default (uncertain regime)
        return 'DEFAULT'
    
    def get_regime_weights(self, regime: str) -> Dict[str, float]:
        """
        Return optimal weights for detected regime.
        
        Args:
            regime: Regime name
        
        Returns:
            Dictionary of factor weights
        """
        weights = self.regime_weights.get(regime, self.regime_weights['DEFAULT'])
        
        logger.info(
            "regime_weights_retrieved",
            regime=regime,
            weights=weights
        )
        
        return weights.copy()
    
    async def detect_regime_unified(
        self,
        lookback_days: int = 30,
        category: Optional[str] = None
    ) -> UnifiedMarketRegime:
        """
        Detect current market regime and return as unified type.
        
        Args:
            lookback_days: Number of days to analyze
            category: Optional category filter
        
        Returns:
            UnifiedMarketRegime enum value
        """
        regime_str = await self.detect_regime(lookback_days, category)
        return regime_to_unified(regime_str)