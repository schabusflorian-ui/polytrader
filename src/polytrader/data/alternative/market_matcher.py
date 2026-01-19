"""
Market Matcher for Alternative Data.

Matches news articles and social media posts to Polymarket markets
using multiple approaches: keyword matching, entity extraction, and semantic embeddings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class MarketMatch:
    """A match between text and a market."""
    
    market_id: str
    market_question: str
    confidence: float  # 0 to 1
    match_method: str  # 'keyword', 'entity', 'embedding', 'ensemble'
    matched_terms: list[str]  # Terms that matched


class MarketMatcher:
    """
    Match text to Polymarket markets using ensemble of methods.
    
    Combines three approaches:
    1. Keyword matching (30% weight) - Fast baseline
    2. Entity extraction (30% weight) - Better accuracy
    3. Semantic embeddings (40% weight) - Most accurate
    """
    
    def __init__(
        self,
        keyword_weight: float = 0.30,
        entity_weight: float = 0.30,
        embedding_weight: float = 0.40,
        min_confidence: float = 0.5,
    ):
        """
        Initialize market matcher with entity disambiguation.
        
        Args:
            keyword_weight: Weight for keyword matching
            entity_weight: Weight for entity extraction
            embedding_weight: Weight for semantic embeddings
            min_confidence: Minimum confidence threshold to return match
        """
        self.keyword_weight = keyword_weight
        self.entity_weight = entity_weight
        self.embedding_weight = embedding_weight
        self.min_confidence = min_confidence
        
        # Lazy load heavy dependencies
        self._spacy_nlp = None
        self._sentence_transformer = None
        self._market_embeddings_cache = {}
        
        # Entity disambiguator
        from polytrader.data.alternative.entity_disambiguator import EntityDisambiguator
        self.disambiguator = EntityDisambiguator()
        
        logger.info("market_matcher_initialized")
    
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
    
    def _load_sentence_transformer(self):
        """Lazy load sentence transformer model."""
        if self._sentence_transformer is not None:
            return
        
        try:
            from sentence_transformers import SentenceTransformer
            self._sentence_transformer = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("sentence_transformer_loaded")
        except ImportError:
            logger.warning("sentence_transformers_not_installed")
            self._sentence_transformer = None
    
    def match(
        self,
        text: str,
        markets: list[Market],
        top_k: int = 5,
    ) -> list[MarketMatch]:
        """
        Match text to markets using ensemble approach.
        
        Args:
            text: Text to match (news article, social post, etc.)
            markets: List of markets to match against
            top_k: Return top K matches
        
        Returns:
            List of MarketMatch objects, sorted by confidence
        """
        if not text or not markets:
            return []
        
        # Get matches from each method
        keyword_matches = self.match_by_keywords(text, markets)
        entity_matches = self.match_by_entities(text, markets)
        embedding_matches = self.match_by_embeddings(text, markets)
        
        # Combine using weighted ensemble
        combined_scores = {}
        
        # Add keyword matches
        for market_id, score, terms in keyword_matches:
            if market_id not in combined_scores:
                combined_scores[market_id] = {
                    'score': 0.0,
                    'methods': [],
                    'terms': set(),
                }
            combined_scores[market_id]['score'] += score * self.keyword_weight
            combined_scores[market_id]['methods'].append('keyword')
            combined_scores[market_id]['terms'].update(terms)
        
        # Add entity matches
        for market_id, score, terms in entity_matches:
            if market_id not in combined_scores:
                combined_scores[market_id] = {
                    'score': 0.0,
                    'methods': [],
                    'terms': set(),
                }
            combined_scores[market_id]['score'] += score * self.entity_weight
            combined_scores[market_id]['methods'].append('entity')
            combined_scores[market_id]['terms'].update(terms)
        
        # Add embedding matches
        for market_id, score in embedding_matches:
            if market_id not in combined_scores:
                combined_scores[market_id] = {
                    'score': 0.0,
                    'methods': [],
                    'terms': set(),
                }
            combined_scores[market_id]['score'] += score * self.embedding_weight
            combined_scores[market_id]['methods'].append('embedding')
        
        # Convert to MarketMatch objects
        matches = []
        market_dict = {m.id: m for m in markets}
        
        for market_id, data in combined_scores.items():
            if data['score'] >= self.min_confidence:
                market = market_dict.get(market_id)
                if market:
                    matches.append(MarketMatch(
                        market_id=market_id,
                        market_question=market.question,
                        confidence=min(1.0, data['score']),
                        match_method='+'.join(data['methods']),
                        matched_terms=list(data['terms']),
                    ))
        
        # Sort by confidence and return top K
        matches.sort(key=lambda x: x.confidence, reverse=True)
        return matches[:top_k]
    
    def match_by_keywords(
        self,
        text: str,
        markets: list[Market],
    ) -> list[tuple[str, float, list[str]]]:
        """
        Match by keyword overlap.
        
        Args:
            text: Text to match
            markets: Markets to match against
        
        Returns:
            List of (market_id, score, matched_keywords)
        """
        # Extract keywords from text (simple: lowercase, remove punctuation)
        text_lower = text.lower()
        text_words = set(re.findall(r'\b\w+\b', text_lower))
        
        # Remove stop words (common words)
        stop_words = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'be',
            'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will',
            'would', 'could', 'should', 'may', 'might', 'can', 'this', 'that',
            'these', 'those', 'it', 'its', 'they', 'them', 'their',
        }
        text_words = text_words - stop_words
        
        matches = []
        for market in markets:
            # Extract keywords from market question
            question_lower = market.question.lower()
            question_words = set(re.findall(r'\b\w+\b', question_lower))
            question_words = question_words - stop_words
            
            # Calculate overlap
            overlap = text_words & question_words
            if not overlap:
                continue
            
            # Score based on Jaccard similarity
            union = text_words | question_words
            score = len(overlap) / len(union) if union else 0.0
            
            # Boost if market question appears directly in text
            if question_lower in text_lower:
                score *= 1.5
            
            matches.append((market.id, min(1.0, score), list(overlap)))
        
        return matches
    
    def match_by_entities(
        self,
        text: str,
        markets: list[Market],
    ) -> list[tuple[str, float, list[str]]]:
        """
        Match by extracted entities (people, organizations, locations).
        
        Args:
            text: Text to match
            markets: Markets to match against
        
        Returns:
            List of (market_id, score, matched_entities)
        """
        # Load spaCy if not loaded
        self._load_spacy()
        if self._spacy_nlp is None:
            # Fallback to empty list if spaCy not available
            return []
        
        # Extract entities from text
        doc = self._spacy_nlp(text)
        raw_text_entities = [
            (ent.text, ent.label_)
            for ent in doc.ents
            if ent.label_ in ['PERSON', 'ORG', 'GPE', 'EVENT', 'PRODUCT', 'LAW']
        ]
        
        # Disambiguate entities to prevent false positives
        text_entities = set()
        for ent_text, ent_label in raw_text_entities:
            resolved = self.disambiguator.disambiguate(text, ent_text, ent_label)
            if resolved:  # Keep if disambiguator approves
                text_entities.add((resolved.entity.lower(), ent_label))
        
        if not text_entities:
            return []
        
        matches = []
        for market in markets:
            # Extract entities from market question
            question_doc = self._spacy_nlp(market.question)
            raw_question_entities = [
                (ent.text, ent.label_)
                for ent in question_doc.ents
                if ent.label_ in ['PERSON', 'ORG', 'GPE', 'EVENT', 'PRODUCT', 'LAW']
            ]
            
            # Disambiguate market entities too
            question_entities = set()
            for ent_text, ent_label in raw_question_entities:
                resolved = self.disambiguator.disambiguate(market.question, ent_text, ent_label)
                if resolved:
                    question_entities.add((resolved.entity.lower(), ent_label))
            
            if not question_entities:
                continue
            
            # Calculate entity overlap
            overlap = {e[0] for e in text_entities} & {e[0] for e in question_entities}
            if not overlap:
                continue
            
            # Weight by entity type importance
            entity_weights = {
                'PERSON': 1.0,
                'ORG': 0.9,
                'GPE': 0.8,  # Geopolitical entity (countries, cities)
                'EVENT': 1.0,
                'PRODUCT': 0.7,
                'LAW': 0.9,
            }
            
            # Calculate weighted score
            overlap_score = 0.0
            for text_ent, text_label in text_entities:
                for question_ent, question_label in question_entities:
                    if text_ent == question_ent:
                        weight = entity_weights.get(text_label, 0.5)
                        overlap_score += weight
            
            # Normalize by number of entities in question
            score = overlap_score / len(question_entities) if question_entities else 0.0
            score = min(1.0, score)
            
            matches.append((market.id, score, list(overlap)))
        
        return matches
    
    def match_by_embeddings(
        self,
        text: str,
        markets: list[Market],
    ) -> list[tuple[str, float]]:
        """
        Match by semantic similarity using sentence embeddings.
        
        Args:
            text: Text to match
            markets: Markets to match against
        
        Returns:
            List of (market_id, similarity_score)
        """
        # Load sentence transformer if not loaded
        self._load_sentence_transformer()
        if self._sentence_transformer is None:
            # Fallback to empty list if model not available
            return []
        
        try:
            import numpy as np
            from sklearn.metrics.pairwise import cosine_similarity
            
            # Get embedding for text
            text_embedding = self._sentence_transformer.encode([text])[0]
            
            # Get or compute embeddings for markets
            market_embeddings = []
            market_ids = []
            
            for market in markets:
                if market.id not in self._market_embeddings_cache:
                    # Compute and cache
                    self._market_embeddings_cache[market.id] = \
                        self._sentence_transformer.encode([market.question])[0]
                
                market_embeddings.append(self._market_embeddings_cache[market.id])
                market_ids.append(market.id)
            
            # Calculate cosine similarities
            text_embedding = text_embedding.reshape(1, -1)
            market_embeddings = np.array(market_embeddings)
            
            similarities = cosine_similarity(text_embedding, market_embeddings)[0]
            
            # Return matches with scores
            matches = [
                (market_id, float(score))
                for market_id, score in zip(market_ids, similarities)
                if score > 0.3  # Minimum similarity threshold
            ]
            
            return matches
            
        except ImportError:
            logger.warning("sklearn_not_installed")
            return []
    
    def clear_cache(self):
        """Clear the market embeddings cache."""
        self._market_embeddings_cache.clear()
        logger.info("market_embeddings_cache_cleared")
