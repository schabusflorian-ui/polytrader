"""
Cross-Platform Market Matcher.

Matches Polymarket markets to Kalshi/Manifold markets and detects arbitrage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fuzzywuzzy import fuzz

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class PlatformMatch:
    """A match between Polymarket and another platform."""
    
    polymarket_market_id: str
    platform: str
    platform_market_id: str
    platform_ticker: Optional[str]
    similarity_score: float  # 0-1
    match_method: str


@dataclass
class ArbitrageOpportunity:
    """An arbitrage opportunity between platforms."""
    
    polymarket_market_id: str
    polymarket_price: float
    platform: str
    platform_price: float
    price_differential: float
    arbitrage_size: float  # Absolute value of differential
    fees_adjusted_opportunity: float  # After estimated fees


class CrossPlatformMatcher:
    """
    Match markets across prediction market platforms.
    
    Uses fuzzy string matching and semantic similarity.
    """
    
    def __init__(
        self,
        min_similarity: float = 0.7,
        polymarket_fee: float = 0.02,  # 2%
        kalshi_fee: float = 0.07,  # 7% (5% + 2% settlement)
    ):
        """
        Initialize matcher.
        
        Args:
            min_similarity: Minimum similarity score to consider a match
            polymarket_fee: Polymarket total fees
            kalshi_fee: Kalshi total fees
        """
        self.min_similarity = min_similarity
        self.polymarket_fee = polymarket_fee
        self.kalshi_fee = kalshi_fee
        
        logger.info("cross_platform_matcher_initialized")
    
    def match_markets(
        self,
        polymarket_markets: list[Market],
        platform_markets: list[dict],
        platform: str,
    ) -> list[PlatformMatch]:
        """
        Match Polymarket markets to platform markets.
        
        Args:
            polymarket_markets: List of Polymarket markets
            platform_markets: List of platform market dicts
            platform: Platform name ('kalshi', 'manifold')
        
        Returns:
            List of PlatformMatch objects
        """
        matches = []
        
        for poly_market in polymarket_markets:
            best_match = None
            best_score = 0.0
            
            for plat_market in platform_markets:
                # Extract question from platform market
                if platform == 'kalshi':
                    plat_question = plat_market.get('title', '')
                    plat_id = plat_market.get('ticker', '')
                elif platform == 'manifold':
                    plat_question = plat_market.get('question', '')
                    plat_id = plat_market.get('id', '')
                else:
                    continue
                
                # Calculate similarity
                score = self._calculate_similarity(
                    poly_market.question,
                    plat_question
                )
                
                if score > best_score and score >= self.min_similarity:
                    best_score = score
                    best_match = PlatformMatch(
                        polymarket_market_id=poly_market.id,
                        platform=platform,
                        platform_market_id=plat_id,
                        platform_ticker=plat_id if platform == 'kalshi' else None,
                        similarity_score=score,
                        match_method='fuzzy',
                    )
            
            if best_match:
                matches.append(best_match)
        
        logger.info("markets_matched",
                   platform=platform,
                   poly_count=len(polymarket_markets),
                   matched=len(matches))
        
        return matches
    
    def detect_arbitrage(
        self,
        polymarket_price: float,
        platform_price: float,
        platform: str,
    ) -> Optional[ArbitrageOpportunity]:
        """
        Detect arbitrage opportunity.
        
        Args:
            polymarket_price: Polymarket probability (0-1)
            platform_price: Platform probability (0-1)
            platform: Platform name
        
        Returns:
            ArbitrageOpportunity or None
        """
        # Calculate price differential
        price_diff = platform_price - polymarket_price
        arbitrage_size = abs(price_diff)
        
        # Estimate fees
        if platform == 'kalshi':
            total_fees = self.polymarket_fee + self.kalshi_fee
        else:
            total_fees = self.polymarket_fee + 0.02  # Assume 2% for other platforms
        
        # Calculate opportunity after fees
        fees_adjusted = arbitrage_size - total_fees
        
        # Only consider if opportunity exceeds fees
        if fees_adjusted <= 0:
            return None
        
        return ArbitrageOpportunity(
            polymarket_market_id='',  # Filled by caller
            polymarket_price=polymarket_price,
            platform=platform,
            platform_price=platform_price,
            price_differential=price_diff,
            arbitrage_size=arbitrage_size,
            fees_adjusted_opportunity=fees_adjusted,
        )
    
    def _calculate_similarity(
        self,
        question1: str,
        question2: str,
    ) -> float:
        """
        Calculate similarity between two questions.
        
        Uses fuzzy string matching (Levenshtein distance).
        
        Args:
            question1: First question
            question2: Second question
        
        Returns:
            Similarity score (0-1)
        """
        # Use token sort ratio (less sensitive to word order)
        score = fuzz.token_sort_ratio(question1, question2)
        
        # Normalize to 0-1
        return score / 100.0
