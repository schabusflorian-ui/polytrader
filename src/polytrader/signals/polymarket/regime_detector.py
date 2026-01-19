"""
Market regime detection for adaptive strategy selection.

Classifies market conditions into regimes and enables regime-aware
strategy allocation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class MarketRegime(Enum):
    """Market regime classifications."""
    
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
    ):
        """Initialize regime detector.
        
        Args:
            lookback_hours: Hours of data to analyze.
            update_frequency: How often to update regime (seconds).
            database: Database for persistence.
        """
        self.lookback_hours = lookback_hours
        self.update_frequency = update_frequency
        self.database = database
        
        # Current regime state
        self.current_regime: Optional[MarketRegime] = None
        self.current_detection: Optional[RegimeDetection] = None
        self.regime_start_time: Optional[datetime] = None
        self.last_update_time: Optional[datetime] = None
        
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
        now = datetime.utcnow()
        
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
        
        elapsed = (datetime.utcnow() - self.last_update_time).total_seconds()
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
        
        cutoff = datetime.utcnow() - timedelta(hours=hours)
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
                    """
                    INSERT INTO market_regime_history (
                        regime, confidence, volatility, trend_strength,
                        volume_profile, detected_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        detection.regime.value,
                        detection.confidence,
                        detection.metrics.volatility,
                        detection.metrics.trend_strength,
                        detection.metrics.volume_profile,
                        detection.timestamp,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "save_regime_to_db_failed",
                regime=detection.regime.value,
                error=str(e),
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
