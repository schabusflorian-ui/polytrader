"""
Volatility regime detection for dynamic strategy adjustment.

Classifies market conditions into volatility regimes to optimize:
- Threshold sensitivity
- Position sizing
- Risk controls
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class VolatilityRegime(Enum):
    """Market volatility regimes."""
    
    LOW_VOL = "low_volatility"  # Tight spreads, stable prices, high quality arbitrage
    NORMAL = "normal"  # Standard conditions
    HIGH_VOL = "high_volatility"  # Wide spreads, erratic prices, lower quality
    CRISIS = "crisis"  # Extreme conditions, shut down trading


@dataclass
class RegimeMetrics:
    """Metrics used for regime classification."""
    
    volatility_percentile: float  # 0-1 scale
    spread_percentile: float  # 0-1 scale
    liquidity_score: float  # 0-1 scale
    price_stability_score: float  # 0-1 scale
    regime: VolatilityRegime
    confidence: float  # Classification confidence


@dataclass
class RegimeAdjustments:
    """Strategy adjustments based on regime."""
    
    threshold_multiplier: Decimal  # Multiply base threshold
    position_size_multiplier: Decimal  # Multiply base position size
    stop_loss_multiplier: Decimal  # Multiply base stop loss
    time_exit_multiplier: Decimal  # Multiply base time exit
    enabled: bool  # Whether to trade in this regime


class VolatilityRegimeDetector:
    """
    Detect market volatility regimes for dynamic strategy adjustment.
    
    Analyzes multiple factors:
    - Price volatility (rolling standard deviation)
    - Spread width (bid-ask spread percentile)
    - Liquidity depth (orderbook depth)
    - Price stability (autocorrelation)
    
    Example:
        ```python
        detector = VolatilityRegimeDetector()
        
        regime = detector.detect_regime(
            price_history=[0.52, 0.51, 0.53, 0.52, 0.54],
            spread_history=[0.02, 0.02, 0.03, 0.02, 0.02],
            liquidity=Decimal("50000"),
        )
        
        adjustments = detector.get_regime_adjustments(regime.regime)
        adjusted_threshold = base_threshold * adjustments.threshold_multiplier
        ```
    """
    
    def __init__(
        self,
        lookback_periods: int = 20,
        low_vol_threshold: float = 0.3,
        high_vol_threshold: float = 0.7,
        crisis_threshold: float = 0.9,
    ):
        """
        Initialize regime detector.
        
        Args:
            lookback_periods: Number of periods for rolling calculations.
            low_vol_threshold: Percentile threshold for low volatility.
            high_vol_threshold: Percentile threshold for high volatility.
            crisis_threshold: Percentile threshold for crisis regime.
        """
        self.lookback_periods = lookback_periods
        self.low_vol_threshold = low_vol_threshold
        self.high_vol_threshold = high_vol_threshold
        self.crisis_threshold = crisis_threshold
        
    def detect_regime(
        self,
        price_history: list[float],
        spread_history: Optional[list[float]] = None,
        liquidity: Optional[Decimal] = None,
        volume_history: Optional[list[float]] = None,
    ) -> RegimeMetrics:
        """
        Detect current volatility regime.
        
        Args:
            price_history: Recent price observations.
            spread_history: Recent spread observations (optional).
            liquidity: Current liquidity (optional).
            volume_history: Recent volume observations (optional).
        
        Returns:
            RegimeMetrics with classification and confidence.
        """
        if len(price_history) < 3:
            # Insufficient data - assume normal regime
            return RegimeMetrics(
                volatility_percentile=0.5,
                spread_percentile=0.5,
                liquidity_score=0.5,
                price_stability_score=0.5,
                regime=VolatilityRegime.NORMAL,
                confidence=0.3,
            )
        
        # Calculate volatility percentile
        volatility_percentile = self._calculate_volatility_percentile(price_history)
        
        # Calculate spread percentile
        spread_percentile = 0.5
        if spread_history and len(spread_history) >= 3:
            spread_percentile = self._calculate_spread_percentile(spread_history)
        
        # Calculate liquidity score
        liquidity_score = self._calculate_liquidity_score(liquidity)
        
        # Calculate price stability
        price_stability_score = self._calculate_price_stability(price_history)
        
        # Classify regime
        regime, confidence = self._classify_regime(
            volatility_percentile=volatility_percentile,
            spread_percentile=spread_percentile,
            liquidity_score=liquidity_score,
            price_stability_score=price_stability_score,
        )
        
        logger.debug(
            "regime_detection",
            regime=regime.value,
            volatility_pct=f"{volatility_percentile:.2f}",
            spread_pct=f"{spread_percentile:.2f}",
            liquidity_score=f"{liquidity_score:.2f}",
            stability_score=f"{price_stability_score:.2f}",
            confidence=f"{confidence:.2f}",
        )
        
        return RegimeMetrics(
            volatility_percentile=volatility_percentile,
            spread_percentile=spread_percentile,
            liquidity_score=liquidity_score,
            price_stability_score=price_stability_score,
            regime=regime,
            confidence=confidence,
        )
    
    def get_regime_adjustments(self, regime: VolatilityRegime) -> RegimeAdjustments:
        """
        Get strategy adjustments for a given regime.
        
        Args:
            regime: Detected volatility regime.
        
        Returns:
            RegimeAdjustments with multipliers for strategy parameters.
        """
        if regime == VolatilityRegime.LOW_VOL:
            # Low volatility: High quality arbitrage
            # - Tighter thresholds (catch smaller opportunities)
            # - Larger positions (lower risk)
            # - Tighter stops (less noise)
            # - Longer time exits (stable edge)
            return RegimeAdjustments(
                threshold_multiplier=Decimal("0.6"),  # 40% tighter thresholds
                position_size_multiplier=Decimal("1.3"),  # 30% larger positions
                stop_loss_multiplier=Decimal("0.8"),  # 20% tighter stops
                time_exit_multiplier=Decimal("1.5"),  # 50% longer time exits
                enabled=True,
            )
        
        elif regime == VolatilityRegime.NORMAL:
            # Normal regime: Standard parameters
            return RegimeAdjustments(
                threshold_multiplier=Decimal("1.0"),
                position_size_multiplier=Decimal("1.0"),
                stop_loss_multiplier=Decimal("1.0"),
                time_exit_multiplier=Decimal("1.0"),
                enabled=True,
            )
        
        elif regime == VolatilityRegime.HIGH_VOL:
            # High volatility: Lower quality arbitrage
            # - Wider thresholds (avoid false signals)
            # - Smaller positions (higher risk)
            # - Wider stops (more noise)
            # - Shorter time exits (fast-decaying edge)
            return RegimeAdjustments(
                threshold_multiplier=Decimal("1.5"),  # 50% wider thresholds
                position_size_multiplier=Decimal("0.6"),  # 40% smaller positions
                stop_loss_multiplier=Decimal("1.5"),  # 50% wider stops
                time_exit_multiplier=Decimal("0.5"),  # 50% shorter time exits
                enabled=True,
            )
        
        else:  # CRISIS
            # Crisis regime: Shut down trading
            return RegimeAdjustments(
                threshold_multiplier=Decimal("1.0"),
                position_size_multiplier=Decimal("0.0"),
                stop_loss_multiplier=Decimal("1.0"),
                time_exit_multiplier=Decimal("1.0"),
                enabled=False,  # Do not trade
            )
    
    def _calculate_volatility_percentile(self, price_history: list[float]) -> float:
        """Calculate volatility percentile (0-1 scale)."""
        if len(price_history) < 3:
            return 0.5
        
        # Calculate rolling standard deviation of returns
        prices = np.array(price_history)
        returns = np.diff(prices) / prices[:-1]
        
        if len(returns) == 0:
            return 0.5
        
        # Current volatility (recent period)
        recent_vol = np.std(returns[-min(5, len(returns)):])
        
        # Historical volatility (full period)
        full_vol = np.std(returns)
        
        if full_vol == 0:
            return 0.5
        
        # Percentile: current vs historical
        percentile = min(1.0, max(0.0, recent_vol / (full_vol * 1.5)))
        
        return percentile
    
    def _calculate_spread_percentile(self, spread_history: list[float]) -> float:
        """Calculate spread percentile (0-1 scale)."""
        if len(spread_history) < 3:
            return 0.5
        
        spreads = np.array(spread_history)
        current_spread = spreads[-1]
        
        # Percentile of current spread
        percentile_rank = np.sum(spreads <= current_spread) / len(spreads)
        
        return float(percentile_rank)
    
    def _calculate_liquidity_score(self, liquidity: Optional[Decimal]) -> float:
        """Calculate liquidity score (0-1 scale)."""
        if liquidity is None:
            return 0.5
        
        # Liquidity thresholds
        LOW_LIQUIDITY = Decimal("5000")  # $5k
        HIGH_LIQUIDITY = Decimal("100000")  # $100k
        
        if liquidity < LOW_LIQUIDITY:
            return 0.2
        elif liquidity > HIGH_LIQUIDITY:
            return 1.0
        else:
            # Linear interpolation
            score = float((liquidity - LOW_LIQUIDITY) / (HIGH_LIQUIDITY - LOW_LIQUIDITY))
            return min(1.0, max(0.0, score))
    
    def _calculate_price_stability(self, price_history: list[float]) -> float:
        """Calculate price stability score (0-1 scale)."""
        if len(price_history) < 3:
            return 0.5
        
        prices = np.array(price_history)
        
        # Calculate autocorrelation (mean reversion indicator)
        if len(prices) >= 3:
            returns = np.diff(prices) / prices[:-1]
            if len(returns) >= 2:
                # Lag-1 autocorrelation
                autocorr = np.corrcoef(returns[:-1], returns[1:])[0, 1]
                
                # High autocorrelation = trending (less stable)
                # Low/negative autocorrelation = mean reverting (more stable)
                stability = (1.0 - abs(autocorr)) if not np.isnan(autocorr) else 0.5
                return stability
        
        return 0.5
    
    def _classify_regime(
        self,
        volatility_percentile: float,
        spread_percentile: float,
        liquidity_score: float,
        price_stability_score: float,
    ) -> tuple[VolatilityRegime, float]:
        """
        Classify regime based on multiple factors.
        
        Returns:
            (regime, confidence) tuple.
        """
        # Weighted composite score
        composite_score = (
            volatility_percentile * 0.4 +
            spread_percentile * 0.3 +
            (1.0 - liquidity_score) * 0.2 +  # Invert: low liquidity = high risk
            (1.0 - price_stability_score) * 0.1  # Invert: low stability = high risk
        )
        
        # Classify based on composite score
        if composite_score > self.crisis_threshold:
            regime = VolatilityRegime.CRISIS
            confidence = min(1.0, (composite_score - self.crisis_threshold) / (1.0 - self.crisis_threshold))
        elif composite_score > self.high_vol_threshold:
            regime = VolatilityRegime.HIGH_VOL
            confidence = min(1.0, (composite_score - self.high_vol_threshold) / (self.crisis_threshold - self.high_vol_threshold))
        elif composite_score < self.low_vol_threshold:
            regime = VolatilityRegime.LOW_VOL
            confidence = min(1.0, (self.low_vol_threshold - composite_score) / self.low_vol_threshold)
        else:
            regime = VolatilityRegime.NORMAL
            # Distance from nearest threshold
            distance_to_low = abs(composite_score - self.low_vol_threshold)
            distance_to_high = abs(composite_score - self.high_vol_threshold)
            min_distance = min(distance_to_low, distance_to_high)
            confidence = min(1.0, min_distance / (self.high_vol_threshold - self.low_vol_threshold))
        
        return regime, confidence
