"""
Triangular and multi-leg arbitrage detection.

Professional enhancement: Detect complex arbitrage across 3+ related markets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
import itertools

import networkx as nx

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, Outcome

logger = get_logger(__name__)


@dataclass
class MarketRelationship:
    """Relationship between two markets."""
    
    market_a_id: str
    market_b_id: str
    relationship_type: str  # "mutually_exclusive", "dependent", "independent", "subset"
    constraint: Optional[str] = None  # Probability constraint (e.g., "P(A) <= P(B)")
    correlation: Optional[float] = None  # Historical correlation


@dataclass
class MultiLegArbitrage:
    """Multi-leg arbitrage opportunity."""
    
    opportunity_id: str
    market_ids: list[str]
    arbitrage_type: str  # "triangular", "subset", "mutually_exclusive"
    total_deviation: Decimal  # Total mispricing
    edge_percentage: float  # Expected profit percentage
    legs: list[dict]  # Individual legs with direction and size
    explanation: str
    confidence: float  # 0-1
    complexity: int  # Number of legs
    timestamp: datetime


class TriangularArbitrageDetector:
    """
    Detect multi-market arbitrage cycles.
    
    Professional approach: Use graph theory to find arbitrage cycles where
    probability constraints are violated across related markets.
    
    Key patterns:
    1. Mutually exclusive events: P(A) + P(B) + P(C) ≤ 1.0
    2. Subset relationships: P(subset) ≤ P(superset)
    3. Logical dependencies: P(A and B) ≤ min(P(A), P(B))
    """
    
    def __init__(
        self,
        min_deviation: Decimal = Decimal("0.03"),  # 3% minimum for multi-leg
        max_legs: int = 5,  # Maximum complexity
    ):
        """Initialize triangular arbitrage detector.
        
        Args:
            min_deviation: Minimum total deviation to trade.
            max_legs: Maximum number of legs in a trade.
        """
        self.min_deviation = min_deviation
        self.max_legs = max_legs
        
        # Build market relationship graph
        self.relationship_graph = nx.DiGraph()
    
    def add_market_relationship(
        self,
        relationship: MarketRelationship
    ):
        """Add a relationship between markets to the graph.
        
        Args:
            relationship: Market relationship definition.
        """
        self.relationship_graph.add_edge(
            relationship.market_a_id,
            relationship.market_b_id,
            relationship_type=relationship.relationship_type,
            constraint=relationship.constraint,
            correlation=relationship.correlation,
        )
    
    def find_triangular_arbitrage(
        self,
        markets: dict[str, Market],
        prices: dict[str, Decimal],
    ) -> list[MultiLegArbitrage]:
        """Find triangular arbitrage opportunities.
        
        Example:
            Market A: "Trump wins" @ 60%
            Market B: "Biden wins" @ 45%
            Market C: "Other wins" @ 10%
            
            Relationship: Mutually exclusive (only one can win)
            Constraint: P(A) + P(B) + P(C) ≤ 1.0
            Current sum: 1.15 (OVERPRICED)
            Arbitrage: Sell all three → guaranteed 15% profit
        
        Args:
            markets: Dictionary of market_id -> Market.
            prices: Dictionary of market_id -> current price.
        
        Returns:
            List of multi-leg arbitrage opportunities.
        """
        opportunities = []
        
        # 1. Find mutually exclusive market groups
        mutex_groups = self._find_mutually_exclusive_groups(markets)
        
        for group in mutex_groups:
            opportunity = self._check_mutex_arbitrage(
                group,
                markets,
                prices
            )
            if opportunity:
                opportunities.append(opportunity)
        
        # 2. Find subset/superset relationships
        subset_pairs = self._find_subset_relationships(markets)
        
        for parent_id, child_id in subset_pairs:
            opportunity = self._check_subset_arbitrage(
                parent_id,
                child_id,
                markets,
                prices
            )
            if opportunity:
                opportunities.append(opportunity)
        
        # 3. Find correlation-based multi-leg opportunities
        correlation_clusters = self._find_correlation_clusters(markets)
        
        for cluster in correlation_clusters:
            opportunity = self._check_correlation_cluster_arbitrage(
                cluster,
                markets,
                prices
            )
            if opportunity:
                opportunities.append(opportunity)
        
        # Sort by edge percentage (highest first)
        opportunities.sort(key=lambda x: x.edge_percentage, reverse=True)
        
        logger.info(
            "triangular_arbitrage_scan_complete",
            num_markets=len(markets),
            opportunities_found=len(opportunities),
        )
        
        return opportunities
    
    def _find_mutually_exclusive_groups(
        self,
        markets: dict[str, Market]
    ) -> list[list[str]]:
        """Find groups of mutually exclusive markets.
        
        Example: Presidential election markets where only one can win.
        """
        groups = []
        
        # Group by question similarity (naive approach)
        # In production, would use NLP to detect mutual exclusivity
        question_groups = {}
        
        for market_id, market in markets.items():
            # Extract base question (remove candidate names, outcomes)
            base_question = self._extract_base_question(market.question)
            
            if base_question not in question_groups:
                question_groups[base_question] = []
            
            question_groups[base_question].append(market_id)
        
        # Only include groups with 2+ markets
        for group in question_groups.values():
            if len(group) >= 2:
                groups.append(group)
        
        return groups
    
    def _extract_base_question(self, question: str) -> str:
        """Extract base question by removing specific candidates/outcomes.
        
        Example:
            "Will Trump win 2024?" → "Will X win 2024?"
            "Will Bitcoin hit $100k?" → "Will Bitcoin hit X?"
        """
        # Simple heuristic: Remove proper nouns and numbers
        # In production, would use NLP
        import re
        
        # Remove proper nouns (capitalized words)
        base = re.sub(r'\b[A-Z][a-z]+\b', 'X', question)
        
        # Remove numbers
        base = re.sub(r'\$?[\d,]+k?', 'X', base)
        
        return base
    
    def _check_mutex_arbitrage(
        self,
        market_ids: list[str],
        markets: dict[str, Market],
        prices: dict[str, Decimal],
    ) -> Optional[MultiLegArbitrage]:
        """Check if mutually exclusive markets present arbitrage.
        
        For mutex events: P(A) + P(B) + ... + P(N) ≤ 1.0
        """
        # Get prices for all markets in group
        group_prices = []
        valid_market_ids = []
        
        for market_id in market_ids:
            if market_id in prices:
                group_prices.append(prices[market_id])
                valid_market_ids.append(market_id)
        
        if len(group_prices) < 2:
            return None
        
        # Calculate total probability
        total_prob = sum(group_prices)
        deviation = total_prob - Decimal("1.0")
        
        if abs(deviation) < self.min_deviation:
            return None
        
        # Arbitrage opportunity!
        if total_prob > Decimal("1.0"):
            # OVERPRICED: Sell all
            direction = "SELL_ALL"
            explanation = (
                f"Mutually exclusive markets sum to {total_prob:.2%} (should be ≤100%). "
                f"Guaranteed profit by selling all {len(valid_market_ids)} markets."
            )
            edge = float(deviation)  # Pure arbitrage edge
            
        else:
            # UNDERPRICED: Buy all
            direction = "BUY_ALL"
            explanation = (
                f"Mutually exclusive markets sum to {total_prob:.2%} (should be ≥100%). "
                f"Opportunity by buying all {len(valid_market_ids)} markets."
            )
            edge = float(-deviation)
        
        # Build legs
        legs = []
        for market_id, price in zip(valid_market_ids, group_prices):
            legs.append({
                "market_id": market_id,
                "direction": "SELL" if direction == "SELL_ALL" else "BUY",
                "price": float(price),
                "size_weight": 1.0 / len(valid_market_ids),  # Equal weighting
            })
        
        opportunity = MultiLegArbitrage(
            opportunity_id=f"mutex_{datetime.now(timezone.utc).timestamp()}",
            market_ids=valid_market_ids,
            arbitrage_type="mutually_exclusive",
            total_deviation=abs(deviation),
            edge_percentage=edge * 100,  # As percentage
            legs=legs,
            explanation=explanation,
            confidence=0.95,  # High confidence for mutex arbitrage
            complexity=len(legs),
            timestamp=datetime.now(timezone.utc),
        )
        
        logger.info(
            "mutex_arbitrage_detected",
            num_markets=len(valid_market_ids),
            total_prob=str(total_prob),
            deviation=str(deviation),
            edge_pct=f"{edge*100:.2f}%",
        )
        
        return opportunity
    
    def _find_subset_relationships(
        self,
        markets: dict[str, Market]
    ) -> list[tuple[str, str]]:
        """Find subset/superset relationships between markets.
        
        Example:
            Parent: "Team wins championship"
            Child: "Team wins conference"
            Constraint: P(championship) ≤ P(conference)
        """
        subset_pairs = []
        
        # Naive approach: Look for hierarchical keywords
        hierarchy_keywords = {
            "championship": ["conference", "division", "playoffs"],
            "wins election": ["wins primary", "on ballot"],
            "passes Congress": ["passes House", "passes Senate"],
        }
        
        for parent_id, parent_market in markets.items():
            parent_q = parent_market.question.lower()
            
            for parent_key, child_keys in hierarchy_keywords.items():
                if parent_key in parent_q:
                    # Look for child markets
                    for child_id, child_market in markets.items():
                        if child_id == parent_id:
                            continue
                        
                        child_q = child_market.question.lower()
                        for child_key in child_keys:
                            if child_key in child_q:
                                # Found potential subset relationship
                                subset_pairs.append((parent_id, child_id))
                                break
        
        return subset_pairs
    
    def _check_subset_arbitrage(
        self,
        parent_id: str,
        child_id: str,
        markets: dict[str, Market],
        prices: dict[str, Decimal],
    ) -> Optional[MultiLegArbitrage]:
        """Check if subset relationship presents arbitrage.
        
        Constraint: P(child) ≥ P(parent)
        (Must win conference before winning championship)
        """
        if parent_id not in prices or child_id not in prices:
            return None
        
        parent_price = prices[parent_id]
        child_price = prices[child_id]
        
        # Violation: Parent price > Child price
        deviation = parent_price - child_price
        
        if deviation < self.min_deviation:
            return None
        
        # Arbitrage: Buy parent (underpriced), sell child (overpriced)
        explanation = (
            f"Subset relationship violated: "
            f"Parent '{markets[parent_id].question[:50]}' @ {parent_price:.2%}, "
            f"Child '{markets[child_id].question[:50]}' @ {child_price:.2%}. "
            f"Parent should be ≤ Child. Arbitrage by buying parent, selling child."
        )
        
        legs = [
            {
                "market_id": parent_id,
                "direction": "BUY",
                "price": float(parent_price),
                "size_weight": 0.5,
            },
            {
                "market_id": child_id,
                "direction": "SELL",
                "price": float(child_price),
                "size_weight": 0.5,
            }
        ]
        
        opportunity = MultiLegArbitrage(
            opportunity_id=f"subset_{datetime.now(timezone.utc).timestamp()}",
            market_ids=[parent_id, child_id],
            arbitrage_type="subset",
            total_deviation=deviation,
            edge_percentage=float(deviation) * 100,
            legs=legs,
            explanation=explanation,
            confidence=0.80,  # Medium-high confidence
            complexity=2,
            timestamp=datetime.now(timezone.utc),
        )
        
        logger.info(
            "subset_arbitrage_detected",
            parent_id=parent_id,
            child_id=child_id,
            parent_price=str(parent_price),
            child_price=str(child_price),
            deviation=str(deviation),
        )
        
        return opportunity
    
    def _find_correlation_clusters(
        self,
        markets: dict[str, Market]
    ) -> list[list[str]]:
        """Find clusters of highly correlated markets.
        
        Example: All crypto-related markets move together.
        """
        # Simplified: Group by category
        clusters_by_category = {}
        
        for market_id, market in markets.items():
            category = getattr(market, 'category', 'unknown')
            
            if category not in clusters_by_category:
                clusters_by_category[category] = []
            
            clusters_by_category[category].append(market_id)
        
        # Return clusters with 3+ markets
        clusters = [
            cluster for cluster in clusters_by_category.values()
            if len(cluster) >= 3
        ]
        
        return clusters
    
    def _check_correlation_cluster_arbitrage(
        self,
        cluster: list[str],
        markets: dict[str, Market],
        prices: dict[str, Decimal],
    ) -> Optional[MultiLegArbitrage]:
        """Check if correlated cluster presents basket arbitrage.
        
        Example:
            Crypto markets: BTC, ETH, SOL all correlated ~0.7
            If market prices assume independence, joint probability is underpriced.
        """
        # Get cluster prices
        cluster_prices = []
        valid_ids = []
        
        for market_id in cluster[:5]:  # Max 5 markets in cluster
            if market_id in prices:
                cluster_prices.append(prices[market_id])
                valid_ids.append(market_id)
        
        if len(cluster_prices) < 3:
            return None
        
        # Calculate joint probability (assuming independence)
        # P(all win) = P(A) × P(B) × P(C)
        implied_joint = Decimal("1.0")
        for price in cluster_prices:
            implied_joint *= price
        
        # With high correlation, actual joint probability is higher
        # Rough estimate: correlation boosts joint probability
        assumed_correlation = 0.6  # Conservative estimate
        
        # Adjust joint probability for correlation
        # Higher correlation → higher joint probability
        correlation_factor = Decimal(str(1.0 + assumed_correlation * 0.5))
        expected_joint = implied_joint * correlation_factor
        
        deviation = expected_joint - implied_joint
        
        if deviation < self.min_deviation:
            return None
        
        # Arbitrage: Buy basket (joint probability underpriced)
        explanation = (
            f"Correlated market cluster ({len(valid_ids)} markets) underprices correlation. "
            f"Implied joint: {implied_joint:.2%}, Expected: {expected_joint:.2%}. "
            f"Buy basket to capture correlation premium."
        )
        
        legs = []
        for market_id, price in zip(valid_ids, cluster_prices):
            legs.append({
                "market_id": market_id,
                "direction": "BUY",
                "price": float(price),
                "size_weight": 1.0 / len(valid_ids),
            })
        
        opportunity = MultiLegArbitrage(
            opportunity_id=f"cluster_{datetime.now(timezone.utc).timestamp()}",
            market_ids=valid_ids,
            arbitrage_type="correlation_cluster",
            total_deviation=deviation,
            edge_percentage=float(deviation) * 100,
            legs=legs,
            explanation=explanation,
            confidence=0.65,  # Lower confidence (correlation estimate)
            complexity=len(legs),
            timestamp=datetime.now(timezone.utc),
        )
        
        logger.info(
            "cluster_arbitrage_detected",
            num_markets=len(valid_ids),
            implied_joint=str(implied_joint),
            expected_joint=str(expected_joint),
            deviation=str(deviation),
        )
        
        return opportunity
