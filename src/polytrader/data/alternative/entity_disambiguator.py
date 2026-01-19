"""
Entity Disambiguator for Alternative Data.

Resolves ambiguous entities using context clues to prevent false positives.
Example: "cost" (word) vs "COST" (Costco ticker)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ResolvedEntity:
    """A resolved entity with confidence score."""
    
    entity: str  # Resolved entity name
    entity_type: str  # PERSON, ORG, GPE, etc.
    confidence: float  # 0-1 confidence in resolution
    original: str  # Original text that was disambiguated


class EntityDisambiguator:
    """
    Resolve ambiguous entities using context clues.
    
    Prevents false positives like:
    - "cost" (word) matching Costco markets
    - "apple" (fruit) matching Apple Inc markets
    - "trump card" matching Donald Trump
    """
    
    def __init__(self):
        """Initialize disambiguator with knowledge bases."""
        # Financial context keywords
        self.financial_keywords = {
            'stock', 'ticker', 'shares', 'equity', 'market', 'trading',
            'earnings', 'revenue', 'profit', 'loss', 'dividend', 'ipo',
            'nasdaq', 'nyse', 'price', 'valuation', 'pe ratio',
        }
        
        # Word context patterns (articles, determiners, adjectives)
        self.word_patterns = {
            'the', 'a', 'an', 'high', 'low', 'total', 'additional',
            'increased', 'decreased', 'rising', 'falling',
        }
        
        # Ambiguous entities knowledge base
        self.ambiguous_entities = {
            'cost': {
                'company': {'name': 'Costco', 'ticker': 'COST', 'type': 'ORG'},
                'word': {'meaning': 'expense or price', 'type': 'WORD'},
            },
            'apple': {
                'company': {'name': 'Apple Inc', 'ticker': 'AAPL', 'type': 'ORG'},
                'fruit': {'meaning': 'edible fruit', 'type': 'WORD'},
            },
            'trump': {
                'person': {'name': 'Donald Trump', 'type': 'PERSON'},
                'word': {'meaning': 'to surpass or beat', 'type': 'WORD'},
            },
            'target': {
                'company': {'name': 'Target Corporation', 'ticker': 'TGT', 'type': 'ORG'},
                'word': {'meaning': 'aim or goal', 'type': 'WORD'},
            },
            'amazon': {
                'company': {'name': 'Amazon', 'ticker': 'AMZN', 'type': 'ORG'},
                'place': {'name': 'Amazon River/Rainforest', 'type': 'GPE'},
            },
        }
        
        logger.info("entity_disambiguator_initialized")
    
    def disambiguate(
        self,
        text: str,
        entity: str,
        entity_type: str,
    ) -> Optional[ResolvedEntity]:
        """
        Disambiguate an entity using context clues.
        
        Args:
            text: Full text containing the entity
            entity: The entity to disambiguate
            entity_type: spaCy entity type (PERSON, ORG, etc.)
        
        Returns:
            ResolvedEntity if entity should be kept, None if it should be filtered
        """
        entity_lower = entity.lower()
        
        # Check if entity is in our ambiguous list
        if entity_lower not in self.ambiguous_entities:
            # Not ambiguous, keep as-is
            return ResolvedEntity(
                entity=entity,
                entity_type=entity_type,
                confidence=1.0,
                original=entity,
            )
        
        # Get context clues
        has_financial_context = self._has_financial_context(text)
        is_proper_capitalization = self._is_proper_capitalization(entity)
        has_word_context = self._has_word_context(text, entity)
        
        # Disambiguate based on entity
        if entity_lower == 'cost':
            return self._disambiguate_cost(
                entity, has_financial_context, is_proper_capitalization, has_word_context
            )
        elif entity_lower == 'apple':
            return self._disambiguate_apple(
                entity, has_financial_context, is_proper_capitalization, has_word_context
            )
        elif entity_lower == 'trump':
            return self._disambiguate_trump(
                entity, has_financial_context, is_proper_capitalization, has_word_context
            )
        elif entity_lower == 'target':
            return self._disambiguate_target(
                entity, has_financial_context, is_proper_capitalization, has_word_context
            )
        elif entity_lower == 'amazon':
            return self._disambiguate_amazon(
                entity, text, has_financial_context, is_proper_capitalization
            )
        
        # Default: keep entity with medium confidence
        return ResolvedEntity(
            entity=entity,
            entity_type=entity_type,
            confidence=0.6,
            original=entity,
        )
    
    def _has_financial_context(self, text: str) -> bool:
        """Check if text has financial context."""
        text_lower = text.lower()
        return any(keyword in text_lower for keyword in self.financial_keywords)
    
    def _is_proper_capitalization(self, entity: str) -> bool:
        """Check if entity has proper capitalization (first letter uppercase or all caps)."""
        if not entity:
            return False
        return entity[0].isupper() or entity.isupper()
    
    def _has_word_context(self, text: str, entity: str) -> bool:
        """Check if entity is preceded by word context (articles, adjectives)."""
        text_lower = text.lower()
        entity_lower = entity.lower()
        
        # Find entity position
        entity_pos = text_lower.find(entity_lower)
        if entity_pos == -1:
            return False
        
        # Check preceding words
        preceding_text = text_lower[:entity_pos].strip()
        if not preceding_text:
            return False
        
        preceding_words = preceding_text.split()
        if not preceding_words:
            return False
        
        last_word = preceding_words[-1]
        return last_word in self.word_patterns
    
    def _disambiguate_cost(
        self,
        entity: str,
        has_financial_context: bool,
        is_proper_capitalization: bool,
        has_word_context: bool,
    ) -> Optional[ResolvedEntity]:
        """Disambiguate 'cost' vs 'Costco'."""
        # "the cost", "high cost" → word (filter out)
        if has_word_context:
            logger.debug("entity_filtered_word_context", entity=entity, reason="word_context")
            return None
        
        # "COST stock", "Costco earnings" → company (keep)
        if has_financial_context and is_proper_capitalization:
            return ResolvedEntity(
                entity='Costco',
                entity_type='ORG',
                confidence=0.85,
                original=entity,
            )
        
        # Ambiguous → filter to be safe
        logger.debug("entity_filtered_ambiguous", entity=entity, reason="ambiguous_cost")
        return None
    
    def _disambiguate_apple(
        self,
        entity: str,
        has_financial_context: bool,
        is_proper_capitalization: bool,
        has_word_context: bool,
    ) -> Optional[ResolvedEntity]:
        """Disambiguate 'apple' (fruit) vs 'Apple' (company)."""
        # "an apple", "eat apple" → fruit (filter out)
        if has_word_context or not is_proper_capitalization:
            logger.debug("entity_filtered_word_context", entity=entity, reason="fruit")
            return None
        
        # "Apple stock", "Apple earnings" → company (keep)
        if has_financial_context and is_proper_capitalization:
            return ResolvedEntity(
                entity='Apple Inc',
                entity_type='ORG',
                confidence=0.90,
                original=entity,
            )
        
        # "Apple" with proper capitalization but no financial context
        # Could be company or just proper noun usage → keep with lower confidence
        if is_proper_capitalization:
            return ResolvedEntity(
                entity='Apple Inc',
                entity_type='ORG',
                confidence=0.65,
                original=entity,
            )
        
        return None
    
    def _disambiguate_trump(
        self,
        entity: str,
        has_financial_context: bool,
        is_proper_capitalization: bool,
        has_word_context: bool,
    ) -> Optional[ResolvedEntity]:
        """Disambiguate 'trump' (word) vs 'Trump' (person)."""
        # "trump card", "will trump" → word (filter out)
        if not is_proper_capitalization or has_word_context:
            logger.debug("entity_filtered_word_context", entity=entity, reason="verb")
            return None
        
        # "Trump", "Donald Trump" → person (keep)
        if is_proper_capitalization:
            return ResolvedEntity(
                entity='Donald Trump',
                entity_type='PERSON',
                confidence=0.85,
                original=entity,
            )
        
        return None
    
    def _disambiguate_target(
        self,
        entity: str,
        has_financial_context: bool,
        is_proper_capitalization: bool,
        has_word_context: bool,
    ) -> Optional[ResolvedEntity]:
        """Disambiguate 'target' (word) vs 'Target' (company)."""
        # "the target", "target audience" → word (filter out)
        if has_word_context or not is_proper_capitalization:
            logger.debug("entity_filtered_word_context", entity=entity, reason="word")
            return None
        
        # "Target stock", "Target earnings" → company (keep)
        if has_financial_context and is_proper_capitalization:
            return ResolvedEntity(
                entity='Target Corporation',
                entity_type='ORG',
                confidence=0.85,
                original=entity,
            )
        
        # Ambiguous
        return None
    
    def _disambiguate_amazon(
        self,
        entity: str,
        text: str,
        has_financial_context: bool,
        is_proper_capitalization: bool,
    ) -> Optional[ResolvedEntity]:
        """Disambiguate 'Amazon' (company) vs 'Amazon' (place)."""
        text_lower = text.lower()
        
        # Check for place context
        place_keywords = ['river', 'rainforest', 'jungle', 'brazil', 'deforestation']
        has_place_context = any(keyword in text_lower for keyword in place_keywords)
        
        if has_place_context:
            return ResolvedEntity(
                entity='Amazon Rainforest',
                entity_type='GPE',
                confidence=0.80,
                original=entity,
            )
        
        # Default to company if financial context or proper capitalization
        if has_financial_context or is_proper_capitalization:
            return ResolvedEntity(
                entity='Amazon',
                entity_type='ORG',
                confidence=0.85,
                original=entity,
            )
        
        # Keep with medium confidence
        return ResolvedEntity(
            entity='Amazon',
            entity_type='ORG',
            confidence=0.60,
            original=entity,
        )
