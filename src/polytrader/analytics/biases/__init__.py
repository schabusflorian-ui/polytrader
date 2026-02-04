"""
Bias Analysis Module - Quantifying Systematic Market Biases.

This module identifies and quantifies systematic biases in prediction markets,
enabling exploitative trading strategies.

Key Biases:
- Favorite-Longshot Bias: Overpricing of favorites, underpricing of longshots
- Recency Bias: Overweighting of recent events
- Anchoring Bias: Price stickiness to round numbers
- Herding: Correlated trading behavior
- Information Cascades: Sequential copying behavior

Exploitation Components:
- BiasQuantifier: Measure individual biases
- ExploitabilityScorer: Unified market selection score
- InformationCascadeDetector: Detect sequential herding
- ExploitabilityService: Unified service layer for TradePlanner integration

Inspired by:
- Sports betting research (Favorite-Longshot bias is well-documented)
- Behavioral finance (Kahneman, Tversky, Thaler)
- Poker exploitation strategies (table selection, opponent modeling)
"""

from polytrader.analytics.biases.bias_quantifier import (
    BiasQuantifier,
    BiasMetrics,
    BiasOpportunity,
)

from polytrader.analytics.biases.exploitability_scorer import (
    ExploitabilityScorer,
    ExploitabilityScore,
    ParticipantProfile,
)

from polytrader.analytics.biases.information_cascade import (
    InformationCascadeDetector,
    CascadeSignal,
)

from polytrader.analytics.biases.exploitability_service import (
    ExploitabilityService,
    MarketExploitabilityMetrics,
    create_exploitability_service,
)

__all__ = [
    # Core bias quantification
    "BiasQuantifier",
    "BiasMetrics",
    "BiasOpportunity",
    # Market selection
    "ExploitabilityScorer",
    "ExploitabilityScore",
    "ParticipantProfile",
    # Cascade detection
    "InformationCascadeDetector",
    "CascadeSignal",
    # Service layer
    "ExploitabilityService",
    "MarketExploitabilityMetrics",
    "create_exploitability_service",
]
