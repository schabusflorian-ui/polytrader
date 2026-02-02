"""
Convergence Calibration Module.

Provides category-specific probability calibration based on historical patterns.
Different market types (sports, crypto, politics) have different convergence
characteristics that this module captures.

Key insights:
- Sports: Fast convergence in final 1-2 hours, high reliability
- Crypto: Volatile until last minute, lower reliability
- Politics: Slow convergence over days/weeks, medium reliability
- General: Default patterns for unknown categories
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
from enum import Enum

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class MarketCategory(Enum):
    """Standardized market categories."""
    SPORTS = "sports"
    CRYPTO = "crypto"
    POLITICS = "politics"
    ECONOMICS = "economics"
    ENTERTAINMENT = "entertainment"
    SCIENCE = "science"
    WEATHER = "weather"
    GENERAL = "general"


@dataclass
class ConvergenceProfile:
    """
    Category-specific convergence characteristics.
    
    Attributes:
        optimal_entry_window: Tuple of (min_hours, max_hours) before close for optimal entry
        convergence_rate: Expected rate of price convergence (0-1, higher = faster)
        reliability: How reliable the convergence pattern is (0-1)
        resolution_accuracy: Historical accuracy at high probabilities (e.g., 90% -> actual 95%)
        volatility_multiplier: Expected volatility relative to baseline
        typical_resolution_time: Typical time from market creation to resolution
    """
    category: MarketCategory
    optimal_entry_window: tuple[float, float]  # (min_hours, max_hours)
    convergence_rate: float
    reliability: float
    resolution_accuracy: dict[float, float]  # {probability_bucket: actual_resolution_rate}
    volatility_multiplier: float
    typical_resolution_time: timedelta


# Category-specific convergence profiles based on market characteristics
CONVERGENCE_PROFILES = {
    MarketCategory.SPORTS: ConvergenceProfile(
        category=MarketCategory.SPORTS,
        optimal_entry_window=(1.0, 6.0),  # Enter 1-6 hours before event
        convergence_rate=0.9,  # Fast convergence
        reliability=0.85,  # High reliability
        resolution_accuracy={
            0.90: 0.96,  # 90% priced -> 96% actual resolution
            0.80: 0.88,
            0.70: 0.78,
            0.60: 0.65,
        },
        volatility_multiplier=0.8,  # Lower volatility near close
        typical_resolution_time=timedelta(hours=4),
    ),
    
    MarketCategory.CRYPTO: ConvergenceProfile(
        category=MarketCategory.CRYPTO,
        optimal_entry_window=(0.5, 4.0),  # Tighter window, volatile
        convergence_rate=0.6,  # Slower convergence
        reliability=0.65,  # Lower reliability (volatile)
        resolution_accuracy={
            0.90: 0.92,  # Less reliable than sports
            0.80: 0.83,
            0.70: 0.72,
            0.60: 0.62,
        },
        volatility_multiplier=1.5,  # Higher volatility
        typical_resolution_time=timedelta(days=1),
    ),
    
    MarketCategory.POLITICS: ConvergenceProfile(
        category=MarketCategory.POLITICS,
        optimal_entry_window=(6.0, 48.0),  # Enter 6-48 hours before
        convergence_rate=0.5,  # Slow convergence
        reliability=0.75,  # Medium reliability
        resolution_accuracy={
            0.90: 0.94,
            0.80: 0.85,
            0.70: 0.74,
            0.60: 0.63,
        },
        volatility_multiplier=1.0,  # Normal volatility
        typical_resolution_time=timedelta(days=30),
    ),
    
    MarketCategory.ECONOMICS: ConvergenceProfile(
        category=MarketCategory.ECONOMICS,
        optimal_entry_window=(4.0, 24.0),
        convergence_rate=0.7,
        reliability=0.70,
        resolution_accuracy={
            0.90: 0.93,
            0.80: 0.84,
            0.70: 0.73,
            0.60: 0.62,
        },
        volatility_multiplier=1.1,
        typical_resolution_time=timedelta(days=7),
    ),
    
    MarketCategory.ENTERTAINMENT: ConvergenceProfile(
        category=MarketCategory.ENTERTAINMENT,
        optimal_entry_window=(2.0, 12.0),
        convergence_rate=0.75,
        reliability=0.72,
        resolution_accuracy={
            0.90: 0.94,
            0.80: 0.85,
            0.70: 0.74,
            0.60: 0.63,
        },
        volatility_multiplier=0.9,
        typical_resolution_time=timedelta(days=3),
    ),
    
    MarketCategory.SCIENCE: ConvergenceProfile(
        category=MarketCategory.SCIENCE,
        optimal_entry_window=(12.0, 72.0),
        convergence_rate=0.6,
        reliability=0.70,
        resolution_accuracy={
            0.90: 0.93,
            0.80: 0.83,
            0.70: 0.72,
            0.60: 0.61,
        },
        volatility_multiplier=0.8,
        typical_resolution_time=timedelta(days=14),
    ),
    
    MarketCategory.WEATHER: ConvergenceProfile(
        category=MarketCategory.WEATHER,
        optimal_entry_window=(2.0, 12.0),
        convergence_rate=0.85,
        reliability=0.80,
        resolution_accuracy={
            0.90: 0.95,
            0.80: 0.86,
            0.70: 0.75,
            0.60: 0.64,
        },
        volatility_multiplier=0.7,
        typical_resolution_time=timedelta(days=1),
    ),
    
    # Default profile for unknown categories
    MarketCategory.GENERAL: ConvergenceProfile(
        category=MarketCategory.GENERAL,
        optimal_entry_window=(1.0, 24.0),  # Conservative default
        convergence_rate=0.7,
        reliability=0.70,
        resolution_accuracy={
            0.90: 0.93,
            0.80: 0.84,
            0.70: 0.73,
            0.60: 0.62,
        },
        volatility_multiplier=1.0,
        typical_resolution_time=timedelta(days=7),
    ),
}


class ConvergenceCalibrator:
    """
    Calibrates probability estimates based on market category and historical patterns.
    
    This class provides category-aware probability adjustments to improve
    edge estimation accuracy.
    
    Example:
        ```python
        calibrator = ConvergenceCalibrator()
        
        # Get calibrated probability for a sports market at 90%
        calibrated = calibrator.calibrate_probability(
            market_probability=0.90,
            category="sports",
            time_to_close_hours=4.0,
        )
        print(f"Calibrated: {calibrated:.2%}")  # ~96%
        ```
    """
    
    def __init__(self):
        """Initialize calibrator with default profiles."""
        self.profiles = CONVERGENCE_PROFILES
    
    def _normalize_category(self, category: Optional[str]) -> MarketCategory:
        """
        Normalize category string to MarketCategory enum.
        
        Args:
            category: Raw category string from market.
        
        Returns:
            Normalized MarketCategory.
        """
        if not category:
            return MarketCategory.GENERAL
        
        category_lower = category.lower().strip()
        
        # Map common category strings to enum
        category_map = {
            "sports": MarketCategory.SPORTS,
            "sport": MarketCategory.SPORTS,
            "nfl": MarketCategory.SPORTS,
            "nba": MarketCategory.SPORTS,
            "mlb": MarketCategory.SPORTS,
            "soccer": MarketCategory.SPORTS,
            "football": MarketCategory.SPORTS,
            "basketball": MarketCategory.SPORTS,
            "baseball": MarketCategory.SPORTS,
            "hockey": MarketCategory.SPORTS,
            "tennis": MarketCategory.SPORTS,
            "esports": MarketCategory.SPORTS,
            
            "crypto": MarketCategory.CRYPTO,
            "cryptocurrency": MarketCategory.CRYPTO,
            "bitcoin": MarketCategory.CRYPTO,
            "ethereum": MarketCategory.CRYPTO,
            "defi": MarketCategory.CRYPTO,
            "nft": MarketCategory.CRYPTO,
            
            "politics": MarketCategory.POLITICS,
            "political": MarketCategory.POLITICS,
            "election": MarketCategory.POLITICS,
            "elections": MarketCategory.POLITICS,
            "government": MarketCategory.POLITICS,
            "policy": MarketCategory.POLITICS,
            
            "economics": MarketCategory.ECONOMICS,
            "economic": MarketCategory.ECONOMICS,
            "economy": MarketCategory.ECONOMICS,
            "finance": MarketCategory.ECONOMICS,
            "financial": MarketCategory.ECONOMICS,
            "fed": MarketCategory.ECONOMICS,
            "inflation": MarketCategory.ECONOMICS,
            
            "entertainment": MarketCategory.ENTERTAINMENT,
            "tv": MarketCategory.ENTERTAINMENT,
            "movies": MarketCategory.ENTERTAINMENT,
            "music": MarketCategory.ENTERTAINMENT,
            "awards": MarketCategory.ENTERTAINMENT,
            "oscars": MarketCategory.ENTERTAINMENT,
            "celebrity": MarketCategory.ENTERTAINMENT,
            
            "science": MarketCategory.SCIENCE,
            "technology": MarketCategory.SCIENCE,
            "tech": MarketCategory.SCIENCE,
            "ai": MarketCategory.SCIENCE,
            "space": MarketCategory.SCIENCE,
            
            "weather": MarketCategory.WEATHER,
            "climate": MarketCategory.WEATHER,
            "temperature": MarketCategory.WEATHER,
        }
        
        return category_map.get(category_lower, MarketCategory.GENERAL)
    
    def get_profile(self, category: Optional[str]) -> ConvergenceProfile:
        """
        Get convergence profile for a category.
        
        Args:
            category: Market category string.
        
        Returns:
            ConvergenceProfile for the category.
        """
        normalized = self._normalize_category(category)
        return self.profiles.get(normalized, self.profiles[MarketCategory.GENERAL])
    
    def calibrate_probability(
        self,
        market_probability: float,
        category: Optional[str],
        time_to_close_hours: Optional[float] = None,
    ) -> float:
        """
        Calibrate market probability based on category-specific patterns.
        
        This adjusts the market probability to reflect what outcomes at this
        probability level actually resolve to historically.
        
        Args:
            market_probability: Current market price/probability (0-1).
            category: Market category.
            time_to_close_hours: Hours until market closes.
        
        Returns:
            Calibrated probability (0-1).
        """
        profile = self.get_profile(category)
        
        # Find nearest bucket
        buckets = sorted(profile.resolution_accuracy.keys(), reverse=True)
        calibrated = market_probability
        
        for bucket in buckets:
            if market_probability >= bucket:
                # Interpolate between this bucket and the market price
                bucket_resolution = profile.resolution_accuracy[bucket]
                
                # Weight interpolation by reliability and time to close
                weight = profile.reliability
                
                if time_to_close_hours is not None:
                    min_window, max_window = profile.optimal_entry_window
                    if min_window <= time_to_close_hours <= max_window:
                        # In optimal window, higher confidence in calibration
                        weight = min(1.0, weight * 1.2)
                    elif time_to_close_hours < min_window:
                        # Very close to close, even higher confidence
                        weight = min(1.0, weight * 1.3)
                
                # Calibrate toward bucket resolution
                calibrated = market_probability + (bucket_resolution - bucket) * weight
                break
        
        # Handle very low probabilities (mirror of high)
        if market_probability < 0.40:
            # Mirror calibration for low probabilities
            mirror_prob = 1.0 - market_probability
            mirror_calibrated = self.calibrate_probability(
                mirror_prob, category, time_to_close_hours
            )
            calibrated = 1.0 - mirror_calibrated
        
        # Clamp to valid range
        return max(0.01, min(0.99, calibrated))
    
    def calculate_edge(
        self,
        market_probability: float,
        category: Optional[str],
        time_to_close_hours: Optional[float] = None,
    ) -> dict:
        """
        Calculate calibrated edge for a market position.
        
        Args:
            market_probability: Current market price.
            category: Market category.
            time_to_close_hours: Hours until close.
        
        Returns:
            Dictionary with edge metrics.
        """
        calibrated = self.calibrate_probability(
            market_probability, category, time_to_close_hours
        )
        profile = self.get_profile(category)
        
        # Edge is difference between calibrated and market probability
        raw_edge = calibrated - market_probability
        
        # Adjust edge by reliability
        adjusted_edge = raw_edge * profile.reliability
        
        # Adjust for volatility (higher volatility = lower edge confidence)
        vol_adjusted_edge = adjusted_edge / profile.volatility_multiplier
        
        return {
            "market_probability": market_probability,
            "calibrated_probability": calibrated,
            "raw_edge": raw_edge,
            "adjusted_edge": adjusted_edge,
            "vol_adjusted_edge": vol_adjusted_edge,
            "category": profile.category.value,
            "reliability": profile.reliability,
            "convergence_rate": profile.convergence_rate,
            "optimal_window": profile.optimal_entry_window,
            "in_optimal_window": (
                time_to_close_hours is not None and
                profile.optimal_entry_window[0] <= time_to_close_hours <= profile.optimal_entry_window[1]
            ),
        }
    
    def is_in_optimal_window(
        self,
        category: Optional[str],
        time_to_close_hours: float,
    ) -> bool:
        """
        Check if current time is in optimal entry window for category.
        
        Args:
            category: Market category.
            time_to_close_hours: Hours until market closes.
        
        Returns:
            True if in optimal window.
        """
        profile = self.get_profile(category)
        min_hours, max_hours = profile.optimal_entry_window
        return min_hours <= time_to_close_hours <= max_hours
    
    def get_optimal_entry_time(
        self,
        category: Optional[str],
        end_date: datetime,
    ) -> tuple[datetime, datetime]:
        """
        Calculate optimal entry time range for a market.
        
        Args:
            category: Market category.
            end_date: Market end/resolution date.
        
        Returns:
            Tuple of (earliest_entry, latest_entry) datetime.
        """
        profile = self.get_profile(category)
        max_hours, min_hours = profile.optimal_entry_window  # Note: reversed
        
        earliest_entry = end_date - timedelta(hours=max_hours)
        latest_entry = end_date - timedelta(hours=min_hours)
        
        return (earliest_entry, latest_entry)
    
    def get_confidence_multiplier(
        self,
        category: Optional[str],
        time_to_close_hours: float,
    ) -> float:
        """
        Get confidence multiplier based on time position in optimal window.
        
        Args:
            category: Market category.
            time_to_close_hours: Hours until close.
        
        Returns:
            Multiplier (0.5-1.5) to apply to base confidence.
        """
        profile = self.get_profile(category)
        min_hours, max_hours = profile.optimal_entry_window
        
        if time_to_close_hours < min_hours:
            # Too close to close - very high confidence in convergence
            return 1.3
        elif time_to_close_hours <= max_hours:
            # In optimal window - linear interpolation
            window_position = (max_hours - time_to_close_hours) / (max_hours - min_hours)
            return 1.0 + (window_position * 0.3)  # 1.0 to 1.3
        elif time_to_close_hours <= max_hours * 2:
            # Approaching optimal window
            return 0.9
        else:
            # Too far from close
            return 0.7


# Singleton instance for easy access
_calibrator = None


def get_calibrator() -> ConvergenceCalibrator:
    """Get singleton calibrator instance."""
    global _calibrator
    if _calibrator is None:
        _calibrator = ConvergenceCalibrator()
    return _calibrator
