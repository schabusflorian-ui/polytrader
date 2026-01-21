"""
Category-based probability priors for Bayesian estimation.

Calculates empirical priors from historical resolution data to improve
probability estimates through Bayesian shrinkage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.repositories.resolution_repository import ResolutionRepository
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class CategoryPrior:
    """Prior probability for a market category."""
    
    category: str
    """Market category."""
    
    prior_probability: float
    """Prior probability estimate (0-1)."""
    
    sample_size: int
    """Number of historical resolutions used."""
    
    confidence: float
    """Confidence in prior (0-1), based on sample size."""
    
    def __repr__(self) -> str:
        return (
            f"CategoryPrior(category='{self.category}', "
            f"prior={self.prior_probability:.3f}, n={self.sample_size})"
        )


class CategoryPriorCalculator:
    """Calculate category-specific probability priors from historical data.
    
    Uses empirical Bayesian approach to estimate base rates for different
    market categories (sports, crypto, politics, etc.).
    
    Example:
        ```python
        calculator = CategoryPriorCalculator()
        
        # Get prior for a specific category
        prior = calculator.get_prior("Sports - NBA")
        print(f"NBA prior: {prior.prior_probability:.2%}")
        
        # Use prior to adjust strategy estimate
        adjusted = calculator.adjust_probability(
            strategy_prob=0.65,
            category="Sports - NBA",
            alpha=0.3  # 30% weight to prior
        )
        ```
    """
    
    # Default priors when no historical data available
    DEFAULT_PRIORS = {
        "Sports": 0.55,  # Home team advantage
        "Crypto": 0.52,  # Slight upward bias
        "Politics": 0.50,  # Neutral
        "Pop Culture": 0.50,  # Neutral
        "default": 0.50,  # Neutral for unknown categories
    }
    
    # Minimum sample size for each confidence level
    CONFIDENCE_THRESHOLDS = {
        "high": 100,  # 100+ samples = high confidence
        "medium": 30,  # 30-99 samples = medium confidence
        "low": 10,  # 10-29 samples = low confidence
        "very_low": 1,  # 1-9 samples = very low confidence
    }
    
    def __init__(
        self,
        database: Optional[Database] = None,
        lookback_days: int = 90,
        min_sample_size: int = 10,
    ):
        """Initialize category prior calculator.
        
        Args:
            database: Database instance (uses global if None).
            lookback_days: Days to look back for historical data.
            min_sample_size: Minimum resolutions to calculate prior.
        """
        self.database = database or get_database()
        self.resolution_repo = ResolutionRepository(self.database)
        self.lookback_days = lookback_days
        self.min_sample_size = min_sample_size
        
        # Cache for priors
        self._prior_cache: dict[str, CategoryPrior] = {}
    
    def get_prior(
        self,
        category: str,
        use_cache: bool = True,
    ) -> CategoryPrior:
        """Get prior probability for a category.
        
        Args:
            category: Market category.
            use_cache: Whether to use cached priors.
        
        Returns:
            CategoryPrior with estimate and confidence.
        """
        # Check cache
        if use_cache and category in self._prior_cache:
            return self._prior_cache[category]
        
        # Get historical statistics
        stats = self.resolution_repo.get_category_statistics(
            category=category,
            lookback_days=self.lookback_days,
        )
        
        if stats and stats.total_resolutions >= self.min_sample_size:
            # Calculate prior from historical data
            prior_prob = stats.win_rate
            sample_size = stats.total_resolutions
            confidence = self._calculate_confidence(sample_size)
            
            prior = CategoryPrior(
                category=category,
                prior_probability=prior_prob,
                sample_size=sample_size,
                confidence=confidence,
            )
            
            logger.info(
                "calculated_category_prior",
                category=category,
                prior=prior_prob,
                sample_size=sample_size,
                confidence=confidence,
            )
        else:
            # Use default prior
            default_prob = self._get_default_prior(category)
            sample_size = stats.total_resolutions if stats else 0
            
            prior = CategoryPrior(
                category=category,
                prior_probability=default_prob,
                sample_size=sample_size,
                confidence=0.3,  # Low confidence for defaults
            )
            
            logger.debug(
                "using_default_prior",
                category=category,
                default_prior=default_prob,
                sample_size=sample_size,
            )
        
        # Cache result
        self._prior_cache[category] = prior
        
        return prior
    
    def get_all_priors(
        self,
        min_resolutions: int = 10,
    ) -> dict[str, CategoryPrior]:
        """Get priors for all categories with sufficient data.
        
        Args:
            min_resolutions: Minimum resolutions required.
        
        Returns:
            Dictionary mapping category to CategoryPrior.
        """
        stats_by_category = self.resolution_repo.get_all_category_statistics(
            min_resolutions=min_resolutions,
            lookback_days=self.lookback_days,
        )
        
        priors = {}
        for category, stats in stats_by_category.items():
            confidence = self._calculate_confidence(stats.total_resolutions)
            
            priors[category] = CategoryPrior(
                category=category,
                prior_probability=stats.win_rate,
                sample_size=stats.total_resolutions,
                confidence=confidence,
            )
        
        logger.info(
            "calculated_all_priors",
            categories=len(priors),
            min_resolutions=min_resolutions,
        )
        
        return priors
    
    def adjust_probability(
        self,
        strategy_prob: float,
        category: str,
        alpha: Optional[float] = None,
    ) -> float:
        """Adjust strategy probability using category prior (Bayesian shrinkage).
        
        Formula:
            adjusted = alpha * strategy_prob + (1 - alpha) * prior
        
        Where alpha depends on prior confidence:
        - High confidence (100+ samples): alpha = 0.7 (30% prior weight)
        - Medium confidence (30-99): alpha = 0.8 (20% prior weight)
        - Low confidence (10-29): alpha = 0.9 (10% prior weight)
        - Very low (<10): alpha = 0.95 (5% prior weight)
        
        Args:
            strategy_prob: Strategy's probability estimate (0-1).
            category: Market category.
            alpha: Optional override for blend weight (0-1).
                  If None, automatically determined by prior confidence.
        
        Returns:
            Adjusted probability incorporating prior.
        """
        prior = self.get_prior(category)
        
        # Determine alpha based on prior confidence if not provided
        if alpha is None:
            if prior.confidence >= 0.8:  # High confidence
                alpha = 0.7
            elif prior.confidence >= 0.6:  # Medium confidence
                alpha = 0.8
            elif prior.confidence >= 0.4:  # Low confidence
                alpha = 0.9
            else:  # Very low confidence
                alpha = 0.95
        
        # Bayesian shrinkage
        adjusted_prob = alpha * strategy_prob + (1 - alpha) * prior.prior_probability
        
        # Ensure valid probability
        adjusted_prob = max(0.01, min(0.99, adjusted_prob))
        
        logger.debug(
            "adjusted_probability_with_prior",
            strategy_prob=strategy_prob,
            prior_prob=prior.prior_probability,
            alpha=alpha,
            adjusted_prob=adjusted_prob,
            category=category,
        )
        
        return adjusted_prob
    
    def _get_default_prior(self, category: str) -> float:
        """Get default prior for category when no historical data available.
        
        Args:
            category: Market category.
        
        Returns:
            Default prior probability.
        """
        # Try exact match
        if category in self.DEFAULT_PRIORS:
            return self.DEFAULT_PRIORS[category]
        
        # Try category prefix (e.g., "Sports - NBA" -> "Sports")
        for key, prior in self.DEFAULT_PRIORS.items():
            if category.startswith(key):
                return prior
        
        # Fall back to neutral default
        return self.DEFAULT_PRIORS["default"]
    
    def _calculate_confidence(self, sample_size: int) -> float:
        """Calculate confidence score based on sample size.
        
        Uses log-scale to map sample size to confidence:
        - 1-9 samples: 0.2-0.4 confidence
        - 10-29 samples: 0.4-0.6 confidence
        - 30-99 samples: 0.6-0.8 confidence
        - 100+ samples: 0.8-1.0 confidence
        
        Args:
            sample_size: Number of historical resolutions.
        
        Returns:
            Confidence score (0-1).
        """
        if sample_size >= self.CONFIDENCE_THRESHOLDS["high"]:
            # High confidence: 0.8-1.0
            # Scale from 100 to 500+ samples
            excess = min(sample_size - 100, 400)
            return 0.8 + (excess / 400) * 0.2
        elif sample_size >= self.CONFIDENCE_THRESHOLDS["medium"]:
            # Medium confidence: 0.6-0.8
            # Scale from 30 to 100 samples
            excess = sample_size - 30
            return 0.6 + (excess / 70) * 0.2
        elif sample_size >= self.CONFIDENCE_THRESHOLDS["low"]:
            # Low confidence: 0.4-0.6
            # Scale from 10 to 30 samples
            excess = sample_size - 10
            return 0.4 + (excess / 20) * 0.2
        else:
            # Very low confidence: 0.2-0.4
            # Scale from 1 to 10 samples
            return 0.2 + (sample_size / 10) * 0.2
    
    def clear_cache(self) -> None:
        """Clear the prior cache.
        
        Call this after new resolutions are tracked to ensure
        fresh priors are calculated.
        """
        self._prior_cache.clear()
        logger.debug("cleared_prior_cache")
    
    def get_cache_size(self) -> int:
        """Get number of cached priors.
        
        Returns:
            Number of categories in cache.
        """
        return len(self._prior_cache)
