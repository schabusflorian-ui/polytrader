"""
Market relationship graph for detecting related markets and logical constraints.

Builds a graph of related markets to identify:
- Logical dependencies (e.g., "wins championship" implies "wins conference")
- Mutually exclusive outcomes across markets
- Correlation clusters
- Arbitrage cycles
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
import re

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class MarketRelationship:
    """Relationship between two markets."""
    
    market_a_id: str
    market_b_id: str
    relationship_type: str  # "implies", "mutex", "correlated", "independent"
    strength: float  # 0-1 for correlation, 1.0 for logical constraints
    description: str


@dataclass
class LogicalConstraint:
    """Logical constraint between market probabilities."""
    
    constraint_id: str
    constraint_type: str  # "subset", "complement", "mutex"
    markets: list[str]  # Market IDs involved
    formula: str  # e.g., "P(A) <= P(B)", "P(A) + P(B) = 1"
    expected_relation: str  # Mathematical relation
    
    def is_violated(self, probabilities: dict[str, Decimal]) -> bool:
        """Check if constraint is violated by given probabilities."""
        # This would be implemented with actual constraint checking logic
        return False


class MarketRelationshipGraph:
    """
    Build and analyze graph of related markets.
    
    Identifies relationships through:
    - Text similarity (shared entities, topics)
    - Logical dependencies (implied outcomes)
    - Historical correlation
    - Event dependencies
    
    Example:
        ```python
        graph = MarketRelationshipGraph()
        
        # Add markets
        graph.add_market("m1", "Trump wins 2024")
        graph.add_market("m2", "Republican wins 2024")
        graph.add_market("m3", "Trump wins popular vote")
        
        # Detect relationships
        relationships = graph.detect_relationships()
        
        # Find arbitrage cycles
        cycles = graph.find_arbitrage_cycles(market_prices)
        ```
    """
    
    def __init__(self):
        """Initialize relationship graph."""
        self.markets: dict[str, dict] = {}  # market_id -> market info
        self.relationships: list[MarketRelationship] = []
        self.constraints: list[LogicalConstraint] = []
    
    def add_market(
        self,
        market_id: str,
        question: str,
        category: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ):
        """
        Add market to graph.
        
        Args:
            market_id: Market identifier.
            question: Market question text.
            category: Market category (optional).
            tags: Market tags (optional).
        """
        self.markets[market_id] = {
            "id": market_id,
            "question": question,
            "category": category or "",
            "tags": tags or [],
            "entities": self._extract_entities(question),
            "keywords": self._extract_keywords(question),
        }
    
    def detect_relationships(self) -> list[MarketRelationship]:
        """
        Detect relationships between markets.
        
        Returns:
            List of MarketRelationship objects.
        """
        relationships = []
        
        market_ids = list(self.markets.keys())
        
        # Compare each pair of markets
        for i, market_a_id in enumerate(market_ids):
            for market_b_id in market_ids[i+1:]:
                market_a = self.markets[market_a_id]
                market_b = self.markets[market_b_id]
                
                # Check for logical implication
                if self._is_logical_subset(market_a, market_b):
                    relationships.append(MarketRelationship(
                        market_a_id=market_a_id,
                        market_b_id=market_b_id,
                        relationship_type="implies",
                        strength=1.0,
                        description=f"{market_a['question']} implies {market_b['question']}",
                    ))
                
                # Check for mutual exclusivity
                elif self._is_mutually_exclusive(market_a, market_b):
                    relationships.append(MarketRelationship(
                        market_a_id=market_a_id,
                        market_b_id=market_b_id,
                        relationship_type="mutex",
                        strength=1.0,
                        description=f"{market_a['question']} and {market_b['question']} are mutually exclusive",
                    ))
                
                # Check for high correlation potential
                elif self._shares_entities(market_a, market_b):
                    similarity = self._calculate_similarity(market_a, market_b)
                    if similarity > 0.5:
                        relationships.append(MarketRelationship(
                            market_a_id=market_a_id,
                            market_b_id=market_b_id,
                            relationship_type="correlated",
                            strength=similarity,
                            description=f"Likely correlated (similarity: {similarity:.2f})",
                        ))
        
        self.relationships = relationships
        
        logger.info(
            "relationships_detected",
            num_markets=len(self.markets),
            num_relationships=len(relationships),
            implies=len([r for r in relationships if r.relationship_type == "implies"]),
            mutex=len([r for r in relationships if r.relationship_type == "mutex"]),
            correlated=len([r for r in relationships if r.relationship_type == "correlated"]),
        )
        
        return relationships
    
    def build_logical_constraints(self) -> list[LogicalConstraint]:
        """
        Build logical constraints from relationships.
        
        Returns:
            List of LogicalConstraint objects.
        """
        constraints = []
        
        for relationship in self.relationships:
            if relationship.relationship_type == "implies":
                # A implies B: P(A) <= P(B)
                constraint = LogicalConstraint(
                    constraint_id=f"impl_{relationship.market_a_id}_{relationship.market_b_id}",
                    constraint_type="subset",
                    markets=[relationship.market_a_id, relationship.market_b_id],
                    formula=f"P({relationship.market_a_id}) <= P({relationship.market_b_id})",
                    expected_relation="<=",
                )
                constraints.append(constraint)
            
            elif relationship.relationship_type == "mutex":
                # A and B are mutually exclusive: P(A) + P(B) <= 1
                constraint = LogicalConstraint(
                    constraint_id=f"mutex_{relationship.market_a_id}_{relationship.market_b_id}",
                    constraint_type="mutex",
                    markets=[relationship.market_a_id, relationship.market_b_id],
                    formula=f"P({relationship.market_a_id}) + P({relationship.market_b_id}) <= 1",
                    expected_relation="<=1",
                )
                constraints.append(constraint)
        
        self.constraints = constraints
        
        logger.info(
            "logical_constraints_built",
            num_constraints=len(constraints),
            subset_constraints=len([c for c in constraints if c.constraint_type == "subset"]),
            mutex_constraints=len([c for c in constraints if c.constraint_type == "mutex"]),
        )
        
        return constraints
    
    def find_arbitrage_cycles(
        self,
        market_prices: dict[str, Decimal],
    ) -> list[dict]:
        """
        Find arbitrage cycles where probabilities don't reconcile.
        
        Args:
            market_prices: Dictionary of market_id -> probability.
        
        Returns:
            List of arbitrage opportunities (cycles).
        """
        opportunities = []
        
        # Check each constraint
        for constraint in self.constraints:
            markets = constraint.markets
            
            # Ensure we have prices for all markets
            if not all(m_id in market_prices for m_id in markets):
                continue
            
            if constraint.constraint_type == "subset":
                # P(A) <= P(B) constraint
                p_a = market_prices[markets[0]]
                p_b = market_prices[markets[1]]
                
                if p_a > p_b:
                    # Constraint violated: arbitrage opportunity
                    violation_amount = p_a - p_b
                    
                    opportunities.append({
                        "type": "logical_subset_violation",
                        "markets": markets,
                        "constraint": constraint.formula,
                        "actual_probabilities": {
                            markets[0]: float(p_a),
                            markets[1]: float(p_b),
                        },
                        "violation_amount": float(violation_amount),
                        "explanation": f"{constraint.formula} violated: {p_a:.3f} > {p_b:.3f}",
                        "trade": f"Sell {markets[0]}, Buy {markets[1]}",
                        "edge_estimate": float(violation_amount),
                    })
            
            elif constraint.constraint_type == "mutex":
                # P(A) + P(B) <= 1 constraint
                p_a = market_prices[markets[0]]
                p_b = market_prices[markets[1]]
                total = p_a + p_b
                
                if total > Decimal("1.0"):
                    # Constraint violated: overpriced
                    violation_amount = total - Decimal("1.0")
                    
                    opportunities.append({
                        "type": "mutex_overpriced",
                        "markets": markets,
                        "constraint": constraint.formula,
                        "actual_probabilities": {
                            markets[0]: float(p_a),
                            markets[1]: float(p_b),
                        },
                        "total_probability": float(total),
                        "violation_amount": float(violation_amount),
                        "explanation": f"{constraint.formula} violated: {p_a:.3f} + {p_b:.3f} = {total:.3f} > 1.0",
                        "trade": f"Sell {markets[0]} and {markets[1]}",
                        "edge_estimate": float(violation_amount),
                    })
        
        if opportunities:
            logger.info(
                "arbitrage_cycles_found",
                num_opportunities=len(opportunities),
                total_edge=sum(opp["edge_estimate"] for opp in opportunities),
            )
        
        return opportunities
    
    def _extract_entities(self, text: str) -> list[str]:
        """Extract named entities from text (simple version)."""
        # Simple entity extraction: capitalized words/phrases
        entities = []
        
        # Common political figures
        known_entities = [
            "Trump", "Biden", "Harris", "DeSantis", "Obama",
            "Republican", "Democrat", "GOP",
            "Fed", "Federal Reserve", "Senate", "House",
            "Bitcoin", "Ethereum", "ETH", "BTC",
        ]
        
        for entity in known_entities:
            if entity.lower() in text.lower():
                entities.append(entity)
        
        return entities
    
    def _extract_keywords(self, text: str) -> list[str]:
        """Extract keywords from text."""
        # Simple keyword extraction
        keywords = []
        
        # Remove common words
        stop_words = {"will", "the", "a", "an", "in", "on", "at", "to", "for", "of", "by"}
        
        words = re.findall(r'\w+', text.lower())
        keywords = [w for w in words if w not in stop_words and len(w) > 3]
        
        return keywords
    
    def _is_logical_subset(self, market_a: dict, market_b: dict) -> bool:
        """Check if market A logically implies market B."""
        # Check for subset relationships
        # e.g., "wins championship" implies "makes playoffs"
        
        a_question = market_a["question"].lower()
        b_question = market_b["question"].lower()
        
        # Championship -> Playoffs
        if "championship" in a_question and "playoff" in b_question:
            if market_a["entities"] == market_b["entities"]:
                return True
        
        # Wins -> Nominated
        if "wins" in a_question and ("nominated" in b_question or "runs" in b_question):
            if market_a["entities"] == market_b["entities"]:
                return True
        
        return False
    
    def _is_mutually_exclusive(self, market_a: dict, market_b: dict) -> bool:
        """Check if market A and B are mutually exclusive."""
        # Check for mutual exclusivity
        # e.g., "Trump wins" and "Biden wins" for same election
        
        a_question = market_a["question"].lower()
        b_question = market_b["question"].lower()
        
        # Different entities winning same thing
        if "wins" in a_question and "wins" in b_question:
            # Different entities
            if market_a["entities"] and market_b["entities"]:
                if market_a["entities"][0] != market_b["entities"][0]:
                    # Same event (overlap in keywords)
                    common_keywords = set(market_a["keywords"]) & set(market_b["keywords"])
                    if len(common_keywords) >= 2:
                        return True
        
        return False
    
    def _shares_entities(self, market_a: dict, market_b: dict) -> bool:
        """Check if markets share entities."""
        entities_a = set(market_a["entities"])
        entities_b = set(market_b["entities"])
        
        return len(entities_a & entities_b) > 0
    
    def _calculate_similarity(self, market_a: dict, market_b: dict) -> float:
        """Calculate similarity score between markets."""
        # Entity overlap
        entities_a = set(market_a["entities"])
        entities_b = set(market_b["entities"])
        entity_overlap = len(entities_a & entities_b) / max(1, len(entities_a | entities_b))
        
        # Keyword overlap
        keywords_a = set(market_a["keywords"])
        keywords_b = set(market_b["keywords"])
        keyword_overlap = len(keywords_a & keywords_b) / max(1, len(keywords_a | keywords_b))
        
        # Category match
        category_match = 1.0 if market_a["category"] == market_b["category"] else 0.0
        
        # Weighted average
        similarity = (
            entity_overlap * 0.5 +
            keyword_overlap * 0.3 +
            category_match * 0.2
        )
        
        return similarity
