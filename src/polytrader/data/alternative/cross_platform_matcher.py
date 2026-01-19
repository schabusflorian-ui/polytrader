"""
Cross-Platform Market Matcher.

Matches Polymarket markets to Kalshi/Manifold markets and detects arbitrage
using multiple matching strategies including semantic similarity and entity extraction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import re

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
class PlatformMatchCandidate:
    """A candidate match with detailed scoring breakdown."""
    
    polymarket_market_id: str
    polymarket_question: str
    platform: str
    platform_market_id: str
    platform_ticker: Optional[str]
    platform_question: str
    
    # Scoring breakdown
    keyword_score: float
    fuzzy_score: float
    semantic_score: float
    entity_score: float
    ensemble_score: float
    
    # Metadata
    confidence_level: str  # "high", "medium", "low"
    requires_verification: bool
    matched_entities: list[str]
    price_differential: Optional[float] = None
    
    def to_platform_match(self) -> PlatformMatch:
        """Convert to simple PlatformMatch."""
        return PlatformMatch(
            polymarket_market_id=self.polymarket_market_id,
            platform=self.platform,
            platform_market_id=self.platform_market_id,
            platform_ticker=self.platform_ticker,
            similarity_score=self.ensemble_score,
            match_method="ensemble",
        )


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


class EnhancedCrossPlatformMatcher(CrossPlatformMatcher):
    """
    Enhanced matcher with semantic similarity and entity extraction.
    
    Uses multi-stage pipeline:
    1. Keyword filter (quick elimination)
    2. Fuzzy string matching
    3. Semantic similarity (sentence transformers)
    4. Entity overlap scoring
    5. Ensemble scoring
    """
    
    def __init__(
        self,
        min_similarity: float = 0.7,
        polymarket_fee: float = 0.00,  # 0% (currently subsidized)
        kalshi_fee: float = 0.07,  # 7% total
        keyword_weight: float = 0.15,
        fuzzy_weight: float = 0.25,
        semantic_weight: float = 0.40,
        entity_weight: float = 0.20,
    ):
        """
        Initialize enhanced matcher.
        
        Args:
            min_similarity: Minimum ensemble score to consider a match
            polymarket_fee: Polymarket fees
            kalshi_fee: Kalshi fees
            keyword_weight: Weight for keyword matching
            fuzzy_weight: Weight for fuzzy matching
            semantic_weight: Weight for semantic similarity
            entity_weight: Weight for entity matching
        """
        super().__init__(min_similarity, polymarket_fee, kalshi_fee)
        
        self.keyword_weight = keyword_weight
        self.fuzzy_weight = fuzzy_weight
        self.semantic_weight = semantic_weight
        self.entity_weight = entity_weight
        
        # Lazy load heavy dependencies
        self._sentence_model = None
        self._spacy_nlp = None
        
        logger.info("enhanced_matcher_initialized",
                   weights={
                       "keyword": keyword_weight,
                       "fuzzy": fuzzy_weight,
                       "semantic": semantic_weight,
                       "entity": entity_weight,
                   })
    
    def _load_sentence_model(self):
        """Lazy load sentence transformer model."""
        if self._sentence_model is not None:
            return
        
        try:
            from sentence_transformers import SentenceTransformer
            self._sentence_model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("sentence_transformer_loaded")
        except ImportError:
            logger.warning("sentence_transformers_not_installed",
                         message="Install with: pip install sentence-transformers")
            self._sentence_model = None
    
    def _load_spacy(self):
        """Lazy load spaCy model."""
        if self._spacy_nlp is not None:
            return
        
        try:
            import spacy
            self._spacy_nlp = spacy.load("en_core_web_sm")
            logger.info("spacy_model_loaded")
        except OSError:
            logger.warning("spacy_model_not_found",
                         message="Run: python -m spacy download en_core_web_sm")
            self._spacy_nlp = None
        except ImportError:
            logger.warning("spacy_not_installed")
            self._spacy_nlp = None
    
    def match_with_confidence(
        self,
        poly_market: Market,
        platform_markets: list[dict],
        platform: str = "kalshi",
    ) -> list[PlatformMatchCandidate]:
        """
        Match with detailed confidence scores using multi-stage pipeline.
        
        Args:
            poly_market: Polymarket market
            platform_markets: Platform market dictionaries
            platform: Platform name
        
        Returns:
            List of PlatformMatchCandidate sorted by ensemble score
        """
        candidates = []
        
        # Stage 1: Quick keyword filter
        filtered_markets = self._keyword_filter(poly_market, platform_markets, platform)
        logger.debug("keyword_filter_results",
                    poly_market=poly_market.id[:8],
                    original=len(platform_markets),
                    filtered=len(filtered_markets))
        
        if not filtered_markets:
            return []
        
        # Stages 2-5: Multi-signal scoring
        for plat_market in filtered_markets:
            candidate = self._score_match(poly_market, plat_market, platform)
            if candidate and candidate.ensemble_score >= self.min_similarity:
                candidates.append(candidate)
        
        # Sort by ensemble score
        candidates.sort(key=lambda x: x.ensemble_score, reverse=True)
        
        logger.info("matching_complete",
                   poly_market=poly_market.id[:8],
                   candidates=len(candidates))
        
        return candidates
    
    def _keyword_filter(
        self,
        poly_market: Market,
        platform_markets: list[dict],
        platform: str,
    ) -> list[dict]:
        """
        Stage 1: Quick keyword filter to eliminate obvious non-matches.
        
        Args:
            poly_market: Polymarket market
            platform_markets: Platform markets
            platform: Platform name
        
        Returns:
            Filtered list of platform markets
        """
        # Extract keywords from Polymarket question
        poly_keywords = self._extract_keywords(poly_market.question)
        
        filtered = []
        for plat_market in platform_markets:
            # Extract platform question
            if platform == 'kalshi':
                plat_question = plat_market.get('title', '')
            else:
                plat_question = plat_market.get('question', '')
            
            plat_keywords = self._extract_keywords(plat_question)
            
            # Check for at least some keyword overlap
            overlap = poly_keywords & plat_keywords
            if len(overlap) >= 2:  # At least 2 keywords in common
                filtered.append(plat_market)
        
        return filtered
    
    def _extract_keywords(self, text: str) -> set[str]:
        """Extract keywords from text (lowercase, no stopwords)."""
        # Lowercase and extract words
        words = set(re.findall(r'\b\w+\b', text.lower()))
        
        # Remove common stopwords
        stopwords = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'be',
            'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will',
            'would', 'could', 'should', 'may', 'might', 'can', 'this', 'that',
            'these', 'those', 'it', 'its', 'they', 'them', 'their',
        }
        
        return words - stopwords
    
    def _score_match(
        self,
        poly_market: Market,
        plat_market: dict,
        platform: str,
    ) -> Optional[PlatformMatchCandidate]:
        """
        Score a single match using all methods.
        
        Args:
            poly_market: Polymarket market
            plat_market: Platform market
            platform: Platform name
        
        Returns:
            PlatformMatchCandidate or None
        """
        # Extract platform details
        if platform == 'kalshi':
            plat_question = plat_market.get('title', '')
            plat_id = plat_market.get('ticker', '')
            plat_ticker = plat_id
        else:
            plat_question = plat_market.get('question', '')
            plat_id = plat_market.get('id', '')
            plat_ticker = None
        
        # Stage 2: Keyword score
        poly_keywords = self._extract_keywords(poly_market.question)
        plat_keywords = self._extract_keywords(plat_question)
        overlap = poly_keywords & plat_keywords
        union = poly_keywords | plat_keywords
        keyword_score = len(overlap) / len(union) if union else 0.0
        
        # Stage 3: Fuzzy score
        fuzzy_score = self._calculate_similarity(poly_market.question, plat_question)
        
        # Stage 4: Semantic score
        semantic_score = self._calculate_semantic_similarity(
            poly_market.question,
            plat_question
        )
        
        # Stage 5: Entity score
        entity_score, matched_entities = self._calculate_entity_overlap(
            poly_market.question,
            plat_question
        )
        
        # Ensemble score
        ensemble_score = (
            self.keyword_weight * keyword_score +
            self.fuzzy_weight * fuzzy_score +
            self.semantic_weight * semantic_score +
            self.entity_weight * entity_score
        )
        
        # Determine confidence level
        if ensemble_score >= 0.9:
            confidence = "high"
            requires_verification = False
        elif ensemble_score >= 0.75:
            confidence = "medium"
            requires_verification = True
        else:
            confidence = "low"
            requires_verification = True
        
        return PlatformMatchCandidate(
            polymarket_market_id=poly_market.id,
            polymarket_question=poly_market.question,
            platform=platform,
            platform_market_id=plat_id,
            platform_ticker=plat_ticker,
            platform_question=plat_question,
            keyword_score=keyword_score,
            fuzzy_score=fuzzy_score,
            semantic_score=semantic_score,
            entity_score=entity_score,
            ensemble_score=ensemble_score,
            confidence_level=confidence,
            requires_verification=requires_verification,
            matched_entities=matched_entities,
        )
    
    def _calculate_semantic_similarity(
        self,
        question1: str,
        question2: str,
    ) -> float:
        """
        Calculate semantic similarity using sentence transformers.
        
        Args:
            question1: First question
            question2: Second question
        
        Returns:
            Similarity score (0-1)
        """
        self._load_sentence_model()
        
        if self._sentence_model is None:
            # Fallback to fuzzy if model not available
            return self._calculate_similarity(question1, question2)
        
        try:
            from sklearn.metrics.pairwise import cosine_similarity
            import numpy as np
            
            # Get embeddings
            embeddings = self._sentence_model.encode([question1, question2])
            
            # Calculate cosine similarity
            similarity = cosine_similarity([embeddings[0]], [embeddings[1]])[0][0]
            
            # Normalize to 0-1 (cosine similarity is already -1 to 1)
            return float((similarity + 1) / 2)
            
        except Exception as e:
            logger.warning("semantic_similarity_error", error=str(e))
            # Fallback to fuzzy
            return self._calculate_similarity(question1, question2)
    
    def _calculate_entity_overlap(
        self,
        question1: str,
        question2: str,
    ) -> tuple[float, list[str]]:
        """
        Calculate entity overlap using spaCy.
        
        Args:
            question1: First question
            question2: Second question
        
        Returns:
            Tuple of (score, matched_entities)
        """
        self._load_spacy()
        
        if self._spacy_nlp is None:
            return 0.0, []
        
        try:
            # Extract entities
            doc1 = self._spacy_nlp(question1)
            doc2 = self._spacy_nlp(question2)
            
            entities1 = {ent.text.lower() for ent in doc1.ents 
                        if ent.label_ in ['PERSON', 'ORG', 'GPE', 'EVENT', 'DATE']}
            entities2 = {ent.text.lower() for ent in doc2.ents
                        if ent.label_ in ['PERSON', 'ORG', 'GPE', 'EVENT', 'DATE']}
            
            if not entities1 or not entities2:
                return 0.0, []
            
            overlap = entities1 & entities2
            union = entities1 | entities2
            
            score = len(overlap) / len(union) if union else 0.0
            
            return score, list(overlap)
            
        except Exception as e:
            logger.warning("entity_extraction_error", error=str(e))
            return 0.0, []
