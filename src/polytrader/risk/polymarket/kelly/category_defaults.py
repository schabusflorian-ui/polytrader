"""
Category and tag-based correlation defaults for Kelly bet sizing.

Provides conservative default correlation estimates based on market categories
and keyword matching when insufficient price data is available.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


class CategoryCorrelationDefaults:
    """Assigns default correlations based on market categories and keywords.
    
    Uses a hierarchical approach:
    1. Keyword-based overrides (most specific)
    2. Category-based defaults (medium specificity)
    3. Global default (fallback)
    
    Philosophy: Be conservative. Better to overestimate correlation
    and size down than to underestimate and blow up the portfolio.
    """

    # Category-level defaults (same category pairs)
    # Calibrated 2026-02-28 from realized OHLCV correlations (RMSE validation).
    # Keyword overrides (below) handle high-correlation same-event pairs.
    CATEGORY_DEFAULTS = {
        ("politics", "politics"): 0.35,
        ("crypto", "crypto"): 0.35,
        ("sports", "sports"): 0.15,
        ("pop-culture", "pop-culture"): 0.2,
        ("business", "business"): 0.3,
        ("science", "science"): 0.2,
        # Cross-category (typically near zero)
        ("politics", "crypto"): 0.05,
        ("politics", "sports"): 0.0,
        ("politics", "business"): 0.1,
        ("crypto", "sports"): 0.0,
        ("crypto", "business"): 0.15,
        ("sports", "pop-culture"): 0.1,
    }
    
    # Keyword-based overrides (higher correlation for specific topics)
    # These are extracted from market questions
    KEYWORD_OVERRIDES = {
        # US Politics - highly correlated
        ("trump", "trump"): 0.8,
        ("biden", "biden"): 0.8,
        ("republican", "republican"): 0.7,
        ("democrat", "democrat"): 0.7,
        ("election", "election"): 0.7,
        ("president", "president"): 0.7,
        ("2024", "2024"): 0.6,  # Likely election-related in 2024
        
        # Crypto - medium correlation
        ("bitcoin", "bitcoin"): 0.6,
        ("ethereum", "ethereum"): 0.6,
        ("btc", "btc"): 0.6,
        ("eth", "eth"): 0.6,
        ("crypto", "crypto"): 0.5,
        
        # Sports teams/events
        ("nfl", "nfl"): 0.4,
        ("nba", "nba"): 0.4,
        ("mlb", "mlb"): 0.4,
        ("superbowl", "superbowl"): 0.5,
        
        # Cross-topic correlations
        ("trump", "republican"): 0.7,
        ("biden", "democrat"): 0.7,
        ("bitcoin", "eth"): 0.5,
        ("bitcoin", "ethereum"): 0.5,
    }
    
    # Global default for unrelated markets
    # Validation shows median realized correlation ~0.0; 0.05 is conservative above zero.
    DEFAULT_CORRELATION = 0.05

    # Same category but no explicit default in CATEGORY_DEFAULTS
    SAME_CATEGORY_DEFAULT = 0.25

    def estimate_correlation(
        self,
        market1: Market,
        market2: Market,
    ) -> float:
        """Estimate correlation between two markets.
        
        Uses keyword matching on questions and category information
        to provide a reasonable prior when price data is insufficient.
        
        Args:
            market1: First market.
            market2: Second market.
        
        Returns:
            Correlation estimate [0.0, 1.0].
        """
        # Same market = perfect correlation
        if market1.id == market2.id:
            return 1.0
        
        # Extract keywords from questions
        keywords1 = self._extract_keywords(market1.question)
        keywords2 = self._extract_keywords(market2.question)
        
        # Check keyword-based overrides first (most specific)
        max_keyword_corr = self._check_keyword_correlations(
            keywords1, keywords2
        )
        if max_keyword_corr is not None:
            sampled_debug(
                logger,
                "keyword_correlation_match",
                market1_id=market1.id,
                market2_id=market2.id,
                correlation=max_keyword_corr,
            )
            return max_keyword_corr
        
        # Check category-based defaults
        cat1 = market1.category.lower() if market1.category else None
        cat2 = market2.category.lower() if market2.category else None
        
        if cat1 and cat2:
            cat_key = tuple(sorted([cat1, cat2]))
            if cat_key in self.CATEGORY_DEFAULTS:
                sampled_debug(
                    logger,
                    "category_correlation_match",
                    market1_id=market1.id,
                    market2_id=market2.id,
                    categories=(cat1, cat2),
                    correlation=self.CATEGORY_DEFAULTS[cat_key],
                )
                return self.CATEGORY_DEFAULTS[cat_key]
            
            # Same category but no explicit default
            if cat1 == cat2:
                sampled_debug(
                    logger,
                    "same_category_default",
                    market1_id=market1.id,
                    market2_id=market2.id,
                    category=cat1,
                    correlation=self.SAME_CATEGORY_DEFAULT,
                )
                return self.SAME_CATEGORY_DEFAULT
        
        # Fallback to global default
        sampled_debug(
            logger,
            "default_correlation",
            market1_id=market1.id,
            market2_id=market2.id,
            correlation=self.DEFAULT_CORRELATION,
        )
        return self.DEFAULT_CORRELATION

    def _extract_keywords(self, question: str) -> set[str]:
        """Extract relevant keywords from market question.
        
        Args:
            question: Market question text.
        
        Returns:
            Set of lowercase keywords.
        """
        # Convert to lowercase and split
        words = question.lower().split()
        
        # Extract known keywords
        known_keywords = set()
        for word in words:
            # Remove punctuation
            word = word.strip(".,?!:;\"'()")
            
            # Check if it's a keyword we track
            for keyword in self._get_all_keywords():
                if keyword in word or word in keyword:
                    known_keywords.add(keyword)
        
        return known_keywords

    def _get_all_keywords(self) -> set[str]:
        """Get all keywords tracked in KEYWORD_OVERRIDES.
        
        Returns:
            Set of all keywords.
        """
        keywords = set()
        for key in self.KEYWORD_OVERRIDES.keys():
            keywords.add(key[0])
            keywords.add(key[1])
        return keywords

    def _check_keyword_correlations(
        self,
        keywords1: set[str],
        keywords2: set[str],
    ) -> Optional[float]:
        """Check for keyword-based correlation overrides.
        
        Finds the maximum correlation among all keyword pair matches.
        
        Args:
            keywords1: Keywords from first market.
            keywords2: Keywords from second market.
        
        Returns:
            Maximum correlation found, or None if no matches.
        """
        if not keywords1 or not keywords2:
            return None
        
        max_corr = None
        
        for kw1 in keywords1:
            for kw2 in keywords2:
                # Check both orderings
                key1 = tuple(sorted([kw1, kw2]))
                key2 = (kw1, kw2)
                key3 = (kw2, kw1)
                
                for key in [key1, key2, key3]:
                    if key in self.KEYWORD_OVERRIDES:
                        corr = self.KEYWORD_OVERRIDES[key]
                        if max_corr is None or corr > max_corr:
                            max_corr = corr
        
        return max_corr
