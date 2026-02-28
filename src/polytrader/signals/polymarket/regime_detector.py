"""
Market regime detection for adaptive strategy selection.

Classifies market conditions into regimes and enables regime-aware
strategy allocation.

This is the CANONICAL regime detector for the system. Other regime detector
implementations should import from here or from polytrader.core.types.

Unified regime types are defined in polytrader.core.types:
- MarketRegime: Unified regime classification
- RiskRegime: Risk-focused regime for limit scaling
- KellyRegime: Kelly sizing regime

For backward compatibility, this module maintains its own enum definitions
that map to the unified types.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional, Dict

import numpy as np
import pandas as pd
from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.types import (
    MarketRegime as UnifiedMarketRegime,
    RiskRegime as UnifiedRiskRegime,
    KellyRegime as UnifiedKellyRegime,
)

logger = get_logger(__name__)


class MarketRegime(Enum):
    """Market regime classifications for strategy adaptation."""
    
    TRENDING = "trending"
    """Strong trend, good for trend-following strategies."""
    
    MEAN_REVERTING = "mean_reverting"
    """Range-bound, good for mean reversion strategies."""
    
    VOLATILE = "volatile"
    """High volatility, use caution or volatility strategies."""
    
    STABLE = "stable"
    """Low volatility, stable conditions."""
    
    TRENDING_VOLATILE = "trending_volatile"
    """Trending with high volatility."""
    
    NORMAL = "normal"
    """Normal/mixed conditions."""


class RiskMarketRegime(str, Enum):
    """Risk-focused regime classification for dynamic limits.
    
    Used by DynamicLimitAdjuster to scale position limits based on
    market stress conditions.
    
    Note: This maps to UnifiedRiskRegime in polytrader.core.types
    """

    NORMAL = "normal"
    """Normal market conditions - 100% of base limits."""

    VOLATILE = "volatile"
    """Elevated volatility - 75% of base limits."""

    STRESS = "stress"
    """Market stress conditions - 50% of base limits."""

    CRISIS = "crisis"
    """Market crisis conditions - 25% of base limits."""
    
    def to_unified(self) -> UnifiedRiskRegime:
        """Convert to unified RiskRegime type.
        
        Returns:
            Equivalent UnifiedRiskRegime value.
        """
        mapping = {
            RiskMarketRegime.NORMAL: UnifiedRiskRegime.NORMAL,
            RiskMarketRegime.VOLATILE: UnifiedRiskRegime.VOLATILE,
            RiskMarketRegime.STRESS: UnifiedRiskRegime.STRESS,
            RiskMarketRegime.CRISIS: UnifiedRiskRegime.CRISIS,
        }
        return mapping.get(self, UnifiedRiskRegime.NORMAL)
    
    @classmethod
    def from_unified(cls, unified: UnifiedRiskRegime) -> "RiskMarketRegime":
        """Create from unified RiskRegime type.
        
        Args:
            unified: Unified RiskRegime value.
            
        Returns:
            Equivalent RiskMarketRegime value.
        """
        mapping = {
            UnifiedRiskRegime.NORMAL: cls.NORMAL,
            UnifiedRiskRegime.ELEVATED: cls.NORMAL,  # No direct equivalent
            UnifiedRiskRegime.VOLATILE: cls.VOLATILE,
            UnifiedRiskRegime.STRESS: cls.STRESS,
            UnifiedRiskRegime.CRISIS: cls.CRISIS,
        }
        return mapping.get(unified, cls.NORMAL)


# =============================================================================
# Regime Conversion Utilities
# =============================================================================

def market_regime_to_unified(regime: MarketRegime) -> UnifiedMarketRegime:
    """Convert local MarketRegime to unified MarketRegime.
    
    Args:
        regime: Local MarketRegime enum value.
        
    Returns:
        Equivalent unified MarketRegime value.
    """
    mapping = {
        MarketRegime.TRENDING: UnifiedMarketRegime.TRENDING,
        MarketRegime.MEAN_REVERTING: UnifiedMarketRegime.MEAN_REVERTING,
        MarketRegime.VOLATILE: UnifiedMarketRegime.VOLATILE,
        MarketRegime.STABLE: UnifiedMarketRegime.STABLE,
        MarketRegime.TRENDING_VOLATILE: UnifiedMarketRegime.TRENDING_VOLATILE,
        MarketRegime.NORMAL: UnifiedMarketRegime.NORMAL,
    }
    return mapping.get(regime, UnifiedMarketRegime.UNKNOWN)


def market_regime_from_unified(unified: UnifiedMarketRegime) -> MarketRegime:
    """Convert unified MarketRegime to local MarketRegime.
    
    Args:
        unified: Unified MarketRegime enum value.
        
    Returns:
        Closest local MarketRegime value.
    """
    mapping = {
        UnifiedMarketRegime.CALM: MarketRegime.STABLE,
        UnifiedMarketRegime.VOLATILE: MarketRegime.VOLATILE,
        UnifiedMarketRegime.HIGH_VOLATILITY: MarketRegime.VOLATILE,
        UnifiedMarketRegime.LOW_VOLATILITY: MarketRegime.STABLE,
        UnifiedMarketRegime.STABLE: MarketRegime.STABLE,
        UnifiedMarketRegime.TRENDING: MarketRegime.TRENDING,
        UnifiedMarketRegime.TRENDING_UP: MarketRegime.TRENDING,
        UnifiedMarketRegime.TRENDING_DOWN: MarketRegime.TRENDING,
        UnifiedMarketRegime.MEAN_REVERTING: MarketRegime.MEAN_REVERTING,
        UnifiedMarketRegime.TRENDING_VOLATILE: MarketRegime.TRENDING_VOLATILE,
        UnifiedMarketRegime.EFFICIENT: MarketRegime.STABLE,
        UnifiedMarketRegime.INEFFICIENT: MarketRegime.NORMAL,
        UnifiedMarketRegime.CRISIS: MarketRegime.VOLATILE,
        UnifiedMarketRegime.STRESS: MarketRegime.VOLATILE,
        UnifiedMarketRegime.BREAKOUT: MarketRegime.TRENDING_VOLATILE,
        UnifiedMarketRegime.NORMAL: MarketRegime.NORMAL,
        UnifiedMarketRegime.UNKNOWN: MarketRegime.NORMAL,
    }
    return mapping.get(unified, MarketRegime.NORMAL)


def kelly_regime_to_unified(kelly_regime: str) -> UnifiedKellyRegime:
    """Convert Kelly regime string to unified KellyRegime.
    
    Args:
        kelly_regime: Kelly regime string ("calm", "volatile", "crisis").
        
    Returns:
        Equivalent unified KellyRegime value.
    """
    mapping = {
        "calm": UnifiedKellyRegime.CALM,
        "volatile": UnifiedKellyRegime.VOLATILE,
        "crisis": UnifiedKellyRegime.CRISIS,
    }
    return mapping.get(kelly_regime.lower(), UnifiedKellyRegime.CALM)


@dataclass
class RegimeMetrics:
    """Metrics used for regime classification."""
    
    volatility: float
    """Price volatility (standard deviation of returns)."""
    
    trend_strength: float
    """Strength of trend (0.0 to 1.0)."""
    
    volume_profile: str
    """Volume profile ('high', 'normal', 'low')."""
    
    mean_reversion_score: float
    """Score indicating mean-reverting behavior (0.0 to 1.0)."""
    
    autocorrelation: float
    """Price autocorrelation."""


@dataclass
class RiskRegimeMetrics:
    """Risk-focused regime metrics for dynamic limit adjustment.
    
    Used by DynamicLimitAdjuster and API routes for risk monitoring.
    """

    regime: RiskMarketRegime
    """Current risk regime."""

    volatility: float
    """Current volatility (0.0 to 1.0)."""

    stress_score: float
    """Stress score (0.0 to 1.0, higher = more stress)."""

    confidence: float
    """Regime classification confidence (0.0 to 1.0)."""


@dataclass
class RegimeDetection:
    """Result of regime detection."""
    
    regime: MarketRegime
    """Detected regime."""
    
    confidence: float
    """Confidence in detection (0.0 to 1.0)."""
    
    metrics: RegimeMetrics
    """Metrics used for detection."""
    
    timestamp: datetime
    """When detection occurred."""
    
    duration: Optional[timedelta] = None
    """Duration of current regime."""


class RegimeDetector:
    """
    Detects market regimes for adaptive strategy selection.
    
    Uses statistical indicators to classify market conditions into regimes,
    enabling strategies to adapt to changing market dynamics.
    
    Features:
    - Multiple regime types (trending, mean-reverting, volatile, etc.)
    - Confidence scoring
    - Regime change detection
    - Historical regime tracking
    
    Example:
        ```python
        detector = RegimeDetector(
            lookback_hours=24,
            update_frequency=3600,  # 1 hour
        )
        
        # Detect current regime
        detection = detector.detect_regime(market_data)
        
        if detection.regime == MarketRegime.TRENDING:
            # Use trend-following strategies
            pass
        elif detection.regime == MarketRegime.MEAN_REVERTING:
            # Use mean reversion strategies
            pass
        ```
    """
    
    def __init__(
        self,
        lookback_hours: int = 24,
        update_frequency: int = 3600,
        database=None,
        config=None,
        # Risk regime thresholds (can be overridden)
        volatility_threshold_normal: float = 0.2,
        volatility_threshold_volatile: float = 0.4,
        volatility_threshold_stress: float = 0.6,
    ):
        """Initialize regime detector.
        
        Args:
            lookback_hours: Hours of data to analyze.
            update_frequency: How often to update regime (seconds).
            database: Database for persistence.
            config: Optional Kelly config (for compatibility with Kelly engine).
            volatility_threshold_normal: Volatility threshold for normal regime.
            volatility_threshold_volatile: Volatility threshold for volatile regime.
            volatility_threshold_stress: Volatility threshold for stress regime.
        """
        self.lookback_hours = lookback_hours
        self.update_frequency = update_frequency
        self.database = database
        self.config = config  # Store for Kelly compatibility
        
        # Override class-level thresholds if provided
        self.VOLATILITY_THRESHOLD_NORMAL = volatility_threshold_normal
        self.VOLATILITY_THRESHOLD_VOLATILE = volatility_threshold_volatile
        self.VOLATILITY_THRESHOLD_STRESS = volatility_threshold_stress
        
        # Current regime state
        self.current_regime: Optional[MarketRegime] = None
        self.current_detection: Optional[RegimeDetection] = None
        self.regime_start_time: Optional[datetime] = None
        self.last_update_time: Optional[datetime] = None
        
        # Kelly regime tracking (for compatibility)
        self._kelly_regime: str = "calm"
        self._return_history: dict[str, list[float]] = {}
        self.window_size = 100  # Lookback window for Kelly regime detection
        
        # Regime history
        self.regime_history: list[RegimeDetection] = []
        
        logger.info(
            "regime_detector_initialized",
            lookback_hours=lookback_hours,
            update_frequency=update_frequency,
        )
    
    def detect_regime(
        self,
        price_data: pd.DataFrame,
        volume_data: Optional[pd.DataFrame] = None,
    ) -> RegimeDetection:
        """Detect current market regime.
        
        Args:
            price_data: DataFrame with 'close' prices (and optionally 'high', 'low').
            volume_data: Optional DataFrame with volume data.
        
        Returns:
            RegimeDetection with classified regime.
        """
        now = datetime.now(timezone.utc)
        
        # Compute regime metrics
        metrics = self._compute_metrics(price_data, volume_data)
        
        # Classify regime
        regime, confidence = self._classify_regime(metrics)
        
        # Calculate duration if regime unchanged
        duration = None
        if regime == self.current_regime and self.regime_start_time:
            duration = now - self.regime_start_time
        else:
            # Regime changed
            if self.current_regime:
                logger.info(
                    "regime_changed",
                    old_regime=self.current_regime.value,
                    new_regime=regime.value,
                    confidence=confidence,
                )
            self.regime_start_time = now
        
        # Create detection
        detection = RegimeDetection(
            regime=regime,
            confidence=confidence,
            metrics=metrics,
            timestamp=now,
            duration=duration,
        )
        
        # Update state
        self.current_regime = regime
        self.current_detection = detection
        self.last_update_time = now
        
        # Add to history
        self.regime_history.append(detection)
        if len(self.regime_history) > 1000:
            self.regime_history.pop(0)
        
        # Persist to database
        if self.database:
            self._save_regime_to_db(detection)
        
        return detection
    
    def _compute_metrics(
        self,
        price_data: pd.DataFrame,
        volume_data: Optional[pd.DataFrame],
    ) -> RegimeMetrics:
        """Compute metrics for regime classification.
        
        Args:
            price_data: Price data DataFrame.
            volume_data: Optional volume data.
        
        Returns:
            RegimeMetrics object.
        """
        # Get prices
        if "close" not in price_data.columns:
            raise ValueError("price_data must have 'close' column")
        
        prices = price_data["close"].dropna()
        
        if len(prices) < 10:
            # Not enough data, return default metrics
            return RegimeMetrics(
                volatility=0.0,
                trend_strength=0.0,
                volume_profile="normal",
                mean_reversion_score=0.5,
                autocorrelation=0.0,
            )
        
        # Compute returns
        returns = prices.pct_change().dropna()
        
        # 1. Volatility
        volatility = float(returns.std())
        
        # 2. Trend strength (using linear regression)
        x = np.arange(len(prices))
        y = prices.values
        
        # Fit line
        coeffs = np.polyfit(x, y, 1)
        slope = coeffs[0]
        
        # R-squared as trend strength
        y_pred = np.polyval(coeffs, x)
        ss_res = np.sum((y - y_pred) ** 2)
        ss_tot = np.sum((y - np.mean(y)) ** 2)
        r_squared = 1 - (ss_res / (ss_tot + 1e-10))
        trend_strength = float(np.clip(r_squared, 0, 1))
        
        # 3. Volume profile
        if volume_data is not None and "volume" in volume_data.columns:
            volumes = volume_data["volume"].dropna()
            if len(volumes) > 0:
                recent_vol = volumes.iloc[-len(volumes)//3:].mean()
                avg_vol = volumes.mean()
                if recent_vol > avg_vol * 1.5:
                    volume_profile = "high"
                elif recent_vol < avg_vol * 0.5:
                    volume_profile = "low"
                else:
                    volume_profile = "normal"
            else:
                volume_profile = "normal"
        else:
            volume_profile = "normal"
        
        # 4. Mean reversion score (using Hurst exponent approximation)
        # Higher values indicate trending, lower indicate mean reversion
        if len(returns) > 20:
            # Simple range/std ratio
            price_range = float(prices.max() - prices.min())
            price_std = float(prices.std())
            if price_std > 0:
                range_std_ratio = price_range / price_std
                # Normalize to 0-1 (mean reverting to trending)
                mean_reversion_score = 1.0 - np.clip(range_std_ratio / 4.0, 0, 1)
            else:
                mean_reversion_score = 0.5
        else:
            mean_reversion_score = 0.5
        
        # 5. Autocorrelation (lag-1)
        if len(returns) > 1:
            autocorr = float(returns.autocorr(lag=1))
            if np.isnan(autocorr):
                autocorr = 0.0
        else:
            autocorr = 0.0
        
        return RegimeMetrics(
            volatility=volatility,
            trend_strength=trend_strength,
            volume_profile=volume_profile,
            mean_reversion_score=mean_reversion_score,
            autocorrelation=autocorr,
        )
    
    def _classify_regime(
        self,
        metrics: RegimeMetrics,
    ) -> tuple[MarketRegime, float]:
        """Classify regime based on metrics.
        
        Args:
            metrics: RegimeMetrics.
        
        Returns:
            Tuple of (MarketRegime, confidence).
        """
        # Classification rules
        volatility = metrics.volatility
        trend_strength = metrics.trend_strength
        mean_rev_score = metrics.mean_reversion_score
        
        # Initialize scores for each regime
        regime_scores = {
            MarketRegime.TRENDING: 0.0,
            MarketRegime.MEAN_REVERTING: 0.0,
            MarketRegime.VOLATILE: 0.0,
            MarketRegime.STABLE: 0.0,
            MarketRegime.TRENDING_VOLATILE: 0.0,
            MarketRegime.NORMAL: 0.5,  # Default baseline
        }
        
        # Trending: strong trend, moderate volatility
        if trend_strength > 0.6:
            regime_scores[MarketRegime.TRENDING] = trend_strength
        
        # Mean reverting: low trend, high mean reversion score
        if mean_rev_score > 0.6 and trend_strength < 0.4:
            regime_scores[MarketRegime.MEAN_REVERTING] = mean_rev_score
        
        # Volatile: high volatility
        if volatility > 0.03:
            regime_scores[MarketRegime.VOLATILE] = min(1.0, volatility / 0.05)
        
        # Stable: low volatility
        if volatility < 0.01:
            regime_scores[MarketRegime.STABLE] = 1.0 - (volatility / 0.01)
        
        # Trending volatile: both trend and volatility
        if trend_strength > 0.5 and volatility > 0.02:
            regime_scores[MarketRegime.TRENDING_VOLATILE] = min(
                trend_strength, volatility / 0.03
            )
        
        # Select regime with highest score
        best_regime = max(regime_scores.items(), key=lambda x: x[1])
        regime = best_regime[0]
        confidence = best_regime[1]
        
        # Ensure confidence is in [0, 1]
        confidence = float(np.clip(confidence, 0.0, 1.0))
        
        return regime, confidence
    
    def get_current_regime(self) -> Optional[RegimeDetection]:
        """Get current regime detection.
        
        Returns:
            Current RegimeDetection or None.
        """
        return self.current_detection
    
    def should_update(self) -> bool:
        """Check if regime should be updated.
        
        Returns:
            True if update is due.
        """
        if self.last_update_time is None:
            return True
        
        elapsed = (datetime.now(timezone.utc) - self.last_update_time).total_seconds()
        return elapsed >= self.update_frequency
    
    def get_regime_history(
        self,
        hours: Optional[int] = None,
    ) -> list[RegimeDetection]:
        """Get regime history.
        
        Args:
            hours: Optional number of hours to look back.
        
        Returns:
            List of RegimeDetection objects.
        """
        if hours is None:
            return self.regime_history.copy()
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        return [
            d for d in self.regime_history
            if d.timestamp >= cutoff
        ]
    
    def _save_regime_to_db(self, detection: RegimeDetection) -> None:
        """Save regime detection to database.

        Args:
            detection: RegimeDetection to save.
        """
        if not self.database:
            return

        try:
            with self.database.session() as session:
                session.execute(
                    text("""
                        INSERT INTO market_regime_history (
                            regime, confidence, volatility, trend_strength,
                            volume_profile, detected_at
                        ) VALUES (
                            :regime, :confidence, :volatility, :trend_strength,
                            :volume_profile, :detected_at
                        )
                    """),
                    {
                        "regime": detection.regime.value,
                        "confidence": detection.confidence,
                        "volatility": detection.metrics.volatility,
                        "trend_strength": detection.metrics.trend_strength,
                        "volume_profile": detection.metrics.volume_profile,
                        "detected_at": detection.timestamp,
                    },
                )
                session.commit()
                logger.debug(
                    "regime_saved_to_db",
                    regime=detection.regime.value,
                    confidence=detection.confidence,
                )
        except Exception as e:
            logger.error(
                "save_regime_to_db_failed",
                regime=detection.regime.value,
                error=str(e),
            )

    # ========================================================================
    # Kelly Sizing Integration Methods
    # ========================================================================
    
    def detect_regime_from_returns(
        self,
        market_returns: dict[str, list[float]],
        current_volatility: Optional[float] = None,
    ) -> RiskRegimeMetrics:
        """Detect regime from market returns (Kelly-compatible interface).
        
        This method provides compatibility with the Kelly engine's regime
        detection approach, which uses market returns rather than price data.
        
        Args:
            market_returns: Dictionary of market_id -> returns.
            current_volatility: Optional current volatility measure.
        
        Returns:
            RiskRegimeMetrics with regime classification.
        """
        if not market_returns:
            return RiskRegimeMetrics(
                regime=RiskMarketRegime.NORMAL,
                volatility=0.0,
                stress_score=0.0,
                confidence=0.5,
            )
        
        # Calculate aggregate volatility from returns
        all_returns = []
        for returns in market_returns.values():
            all_returns.extend(returns[-self.window_size:])  # Recent returns
        
        if len(all_returns) < 10:
            return RiskRegimeMetrics(
                regime=RiskMarketRegime.NORMAL,
                volatility=0.0,
                stress_score=0.0,
                confidence=0.3,
            )
        
        returns_array = np.array(all_returns)
        volatility = float(np.std(returns_array))
        
        # Calculate price movement magnitude
        price_movement = float(np.mean(np.abs(returns_array)))
        
        # Detect correlation spike (crisis indicator)
        correlation_spike = False
        if len(market_returns) >= 3:
            correlations = []
            market_ids = list(market_returns.keys())
            for i, m1 in enumerate(market_ids):
                for m2 in market_ids[i+1:]:
                    r1 = np.array(market_returns[m1][-self.window_size:])
                    r2 = np.array(market_returns[m2][-self.window_size:])
                    min_len = min(len(r1), len(r2))
                    if min_len >= 10:
                        r1_aligned = r1[-min_len:]
                        r2_aligned = r2[-min_len:]
                        if np.std(r1_aligned) > 0 and np.std(r2_aligned) > 0:
                            corr = np.corrcoef(r1_aligned, r2_aligned)[0, 1]
                            if not np.isnan(corr):
                                correlations.append(corr)
            
            avg_correlation = float(np.mean(correlations)) if correlations else 0.0
            correlation_spike = avg_correlation > 0.7
        
        # Classify regime (Kelly-style thresholds)
        if correlation_spike and volatility > 0.3:
            regime = RiskMarketRegime.CRISIS
            confidence = 0.8
            self._kelly_regime = "crisis"
        elif volatility > 0.2 or price_movement > 0.15:
            regime = RiskMarketRegime.STRESS
            confidence = 0.7
            self._kelly_regime = "volatile"
        else:
            regime = RiskMarketRegime.NORMAL
            confidence = 0.6
            self._kelly_regime = "calm"
        
        logger.info(
            "regime_detected_from_returns",
            regime=regime.value,
            kelly_regime=self._kelly_regime,
            volatility=volatility,
            correlation_spike=correlation_spike,
            price_movement=price_movement,
            confidence=confidence,
        )
        
        return RiskRegimeMetrics(
            regime=regime,
            volatility=volatility,
            stress_score=price_movement,
            confidence=confidence,
        )
    
    def update_price_history(
        self, market_id: str, prices: list[float]
    ) -> None:
        """Update price history for a market (Kelly-compatible).
        
        Args:
            market_id: Market identifier.
            prices: Price history.
        """
        # Calculate returns and store
        if len(prices) >= 2:
            returns = np.diff(prices) / np.array(prices[:-1])
            self._return_history[market_id] = returns.tolist()[-self.window_size:]
    
    def get_kelly_regime(self) -> str:
        """Get current regime mapped to Kelly regime categories.
        
        Maps the detailed market regime to simplified Kelly categories
        used for position sizing adjustments.
        
        Returns:
            Kelly regime: "calm", "volatile", or "crisis".
        """
        if self.current_regime is None:
            return "calm"
        
        # Map MarketRegime to Kelly regime
        regime_mapping = {
            MarketRegime.STABLE: "calm",
            MarketRegime.NORMAL: "calm",
            MarketRegime.MEAN_REVERTING: "calm",
            MarketRegime.TRENDING: "calm",
            MarketRegime.VOLATILE: "volatile",
            MarketRegime.TRENDING_VOLATILE: "volatile",
        }
        
        kelly_regime = regime_mapping.get(self.current_regime, "volatile")
        
        # Check for crisis conditions based on recent history
        if self._is_crisis_condition():
            kelly_regime = "crisis"
        
        return kelly_regime
    
    def _is_crisis_condition(self) -> bool:
        """Check if current conditions indicate a crisis.
        
        Crisis is detected when:
        - Recent volatility is extremely high
        - Multiple regime changes in short period (instability)
        
        Returns:
            True if crisis conditions detected.
        """
        if not self.current_detection:
            return False
        
        # Check extreme volatility
        if self.current_detection.metrics.volatility > 0.1:
            return True
        
        # Check for rapid regime changes (instability)
        recent_history = self.get_regime_history(hours=6)
        if len(recent_history) >= 3:
            unique_regimes = set(d.regime for d in recent_history[-5:])
            if len(unique_regimes) >= 3:
                return True
        
        return False
    
    def get_regime_adjustment(self, regime: Optional[str] = None) -> float:
        """Get Kelly adjustment factor for a regime.
        
        Returns a multiplier to scale Kelly bet sizes based on market
        conditions. Higher values in calm markets, lower in volatile/crisis.
        
        Args:
            regime: Kelly regime ("calm", "volatile", "crisis").
                    If None, uses current detected regime.
        
        Returns:
            Adjustment factor between 0.4 and 1.0.
        """
        if regime is None:
            regime = self.get_kelly_regime()
        
        adjustments = {
            "calm": 1.0,      # Full Kelly sizing
            "volatile": 0.7,  # Reduce by 30%
            "crisis": 0.4,    # Reduce by 60%
        }
        
        return adjustments.get(regime, 1.0)

    # ========================================================================
    # Risk Limits Integration Methods
    # ========================================================================
    
    # Volatility thresholds for risk regime classification
    VOLATILITY_THRESHOLD_NORMAL = 0.2
    VOLATILITY_THRESHOLD_VOLATILE = 0.4
    VOLATILITY_THRESHOLD_STRESS = 0.6
    
    def get_risk_regime(
        self,
        current_volatility: Optional[float] = None,
        historical_volatility: Optional[list[float]] = None,
    ) -> RiskRegimeMetrics:
        """Get risk regime for dynamic limit adjustment.
        
        Classifies market conditions based on volatility thresholds
        for use by DynamicLimitAdjuster.
        
        Args:
            current_volatility: Current volatility (0.0 to 1.0).
                               If None, uses detected regime metrics.
            historical_volatility: Historical volatility series for stress calculation.
        
        Returns:
            RiskRegimeMetrics with regime classification.
        """
        # Use provided volatility or fall back to detected metrics
        if current_volatility is None:
            if self.current_detection:
                current_volatility = self.current_detection.metrics.volatility
            else:
                # Default to normal if no data
                return RiskRegimeMetrics(
                    regime=RiskMarketRegime.NORMAL,
                    volatility=0.2,
                    stress_score=0.0,
                    confidence=0.5,
                )

        # Classify regime based on volatility thresholds
        if current_volatility >= self.VOLATILITY_THRESHOLD_STRESS:
            regime = RiskMarketRegime.CRISIS
        elif current_volatility >= self.VOLATILITY_THRESHOLD_VOLATILE:
            regime = RiskMarketRegime.STRESS
        elif current_volatility >= self.VOLATILITY_THRESHOLD_NORMAL:
            regime = RiskMarketRegime.VOLATILE
        else:
            regime = RiskMarketRegime.NORMAL

        # Calculate stress score (0.0 to 1.0)
        if historical_volatility:
            avg_volatility = sum(historical_volatility) / len(historical_volatility)
            stress_score = min(1.0, current_volatility / max(avg_volatility, 0.1))
        else:
            stress_score = current_volatility

        # Calculate confidence (higher if volatility is well above/below thresholds)
        if regime == RiskMarketRegime.NORMAL:
            confidence = 1.0 - min(1.0, current_volatility / self.VOLATILITY_THRESHOLD_NORMAL)
        elif regime == RiskMarketRegime.CRISIS:
            confidence = min(1.0, (current_volatility - self.VOLATILITY_THRESHOLD_STRESS) / 0.2)
        else:
            confidence = 0.7  # Medium confidence for intermediate regimes

        return RiskRegimeMetrics(
            regime=regime,
            volatility=current_volatility,
            stress_score=stress_score,
            confidence=confidence,
        )


class RegimeAwareAllocator:
    """
    Allocates capital based on market regime.
    
    Maps regimes to optimal strategies and reallocates dynamically.
    """
    
    def __init__(self, regime_detector: RegimeDetector):
        """Initialize regime-aware allocator.
        
        Args:
            regime_detector: RegimeDetector instance.
        """
        self.regime_detector = regime_detector
        
        # Strategy performance by regime (learned from history)
        self.regime_rankings: dict[MarketRegime, list[tuple[str, float]]] = {}
        
        logger.info("regime_aware_allocator_initialized")
    
    def allocate_by_regime(
        self,
        strategies: list[str],
        total_capital: float,
    ) -> dict[str, float]:
        """Allocate capital based on current regime.
        
        Args:
            strategies: List of strategy names.
            total_capital: Total capital to allocate.
        
        Returns:
            Dictionary mapping strategy names to capital allocations.
        """
        detection = self.regime_detector.get_current_regime()
        
        if not detection:
            # No regime detected, use equal allocation
            equal_alloc = total_capital / len(strategies)
            return {s: equal_alloc for s in strategies}
        
        regime = detection.regime
        
        # Get rankings for this regime
        if regime not in self.regime_rankings:
            # No historical data, use equal allocation
            equal_alloc = total_capital / len(strategies)
            return {s: equal_alloc for s in strategies}
        
        rankings = self.regime_rankings[regime]
        
        # Allocate based on rankings
        allocations = {}
        total_score = sum(score for _, score in rankings)
        
        for strategy_name, score in rankings:
            if strategy_name in strategies:
                allocation = (score / total_score) * total_capital
                allocations[strategy_name] = allocation
        
        # Fill in any missing strategies with minimal allocation
        min_alloc = total_capital * 0.01
        for strategy in strategies:
            if strategy not in allocations:
                allocations[strategy] = min_alloc
        
        return allocations
    
    def update_regime_rankings(
        self,
        regime: MarketRegime,
        strategy_performances: dict[str, float],
    ) -> None:
        """Update strategy rankings for a regime.
        
        Args:
            regime: Market regime.
            strategy_performances: Dictionary mapping strategy names to performance scores.
        """
        # Sort by performance
        rankings = sorted(
            strategy_performances.items(),
            key=lambda x: x[1],
            reverse=True,
        )
        
        self.regime_rankings[regime] = rankings
        
        logger.info(
            "regime_rankings_updated",
            regime=regime.value,
            top_strategy=rankings[0][0] if rankings else None,
        )
