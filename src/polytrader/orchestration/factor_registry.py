"""
Factor Registry - All trackable factors and their metadata.

Extracted from recalibration_orchestrator.py for reuse across
IC monitoring, weight optimization, and factor computation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class FactorMetadata:
    """Metadata about a factor for recalibration."""
    name: str
    category: str  # "core", "whale", "flow", "microstructure", "sharp_money"
    default_weight: float
    ic_trackable: bool = True  # Whether IC can be calculated for this factor
    higher_is_better: bool = True  # For IC interpretation
    description: str = ""


# All factors available in the system
FACTOR_REGISTRY: Dict[str, FactorMetadata] = {
    # Core factors (original)
    "momentum_factor": FactorMetadata(
        name="momentum_factor",
        category="core",
        default_weight=0.20,
        description="7-day price change percentage",
    ),
    "liquidity_factor": FactorMetadata(
        name="liquidity_factor",
        category="core",
        default_weight=0.15,
        higher_is_better=False,  # Contrarian - low liquidity = opportunity
        description="Market depth (log scale)",
    ),
    "volume_factor": FactorMetadata(
        name="volume_factor",
        category="core",
        default_weight=0.15,
        description="24h trading volume (log scale)",
    ),
    "volatility_factor": FactorMetadata(
        name="volatility_factor",
        category="core",
        default_weight=0.10,
        description="7-day annualized volatility",
    ),
    "time_to_close_factor": FactorMetadata(
        name="time_to_close_factor",
        category="core",
        default_weight=0.05,
        description="Days until market resolution",
    ),

    # Whale/Smart Money factors
    "smart_money_factor": FactorMetadata(
        name="smart_money_factor",
        category="whale",
        default_weight=0.10,
        description="Presence of profitable/whale traders",
    ),
    "whale_activity_factor": FactorMetadata(
        name="whale_activity_factor",
        category="whale",
        default_weight=0.08,
        description="Large trader activity level",
    ),
    "sentiment_divergence_factor": FactorMetadata(
        name="sentiment_divergence_factor",
        category="whale",
        default_weight=0.05,
        description="Whale vs retail positioning divergence",
    ),
    "smart_money_momentum_factor": FactorMetadata(
        name="smart_money_momentum_factor",
        category="whale",
        default_weight=0.05,
        description="Recent whale accumulation/distribution",
    ),
    "tier_performance_factor": FactorMetadata(
        name="tier_performance_factor",
        category="whale",
        default_weight=0.03,
        description="Whale win rate in this category",
    ),
    "crowding_risk_factor": FactorMetadata(
        name="crowding_risk_factor",
        category="whale",
        default_weight=0.02,
        higher_is_better=False,  # Lower crowding = better
        description="Position concentration risk",
    ),

    # Flow factors
    "flow_imbalance_factor": FactorMetadata(
        name="flow_imbalance_factor",
        category="flow",
        default_weight=0.05,
        description="Buy vs sell pressure",
    ),
    "orderbook_pressure_factor": FactorMetadata(
        name="orderbook_pressure_factor",
        category="flow",
        default_weight=0.05,
        description="Bid vs ask depth imbalance",
    ),

    # Sharp Money factors (sports betting inspired)
    "steam_move_factor": FactorMetadata(
        name="steam_move_factor",
        category="sharp_money",
        default_weight=0.05,
        description="Rapid price movement (sharp action)",
    ),
    "reverse_line_factor": FactorMetadata(
        name="reverse_line_factor",
        category="sharp_money",
        default_weight=0.05,
        description="Price vs public flow divergence",
    ),

    # Microstructure factors
    "toxicity_score": FactorMetadata(
        name="toxicity_score",
        category="microstructure",
        default_weight=0.02,
        higher_is_better=False,  # Lower toxicity = better
        description="Flow toxicity/adverse selection",
    ),
    "liquidity_score": FactorMetadata(
        name="liquidity_score",
        category="microstructure",
        default_weight=0.02,
        description="Overall liquidity quality",
    ),
    "price_impact_asymmetry": FactorMetadata(
        name="price_impact_asymmetry",
        category="microstructure",
        default_weight=0.01,
        ic_trackable=False,  # Hard to correlate with outcomes
        description="Buy vs sell price impact ratio",
    ),

    # Quality factors
    "quality_factor": FactorMetadata(
        name="quality_factor",
        category="quality",
        default_weight=0.03,
        description="Market resolution quality",
    ),
    "manipulation_risk_factor": FactorMetadata(
        name="manipulation_risk_factor",
        category="quality",
        default_weight=0.02,
        higher_is_better=False,
        description="Suspicious pattern detection",
    ),
    "market_profitability_factor": FactorMetadata(
        name="market_profitability_factor",
        category="quality",
        default_weight=0.02,
        description="Historical edge in this market",
    ),

    # Cross-market factors
    "correlation_factor": FactorMetadata(
        name="correlation_factor",
        category="cross_market",
        default_weight=0.02,
        ic_trackable=False,
        description="Correlation to related markets",
    ),
    "category_momentum_factor": FactorMetadata(
        name="category_momentum_factor",
        category="cross_market",
        default_weight=0.02,
        description="Category trend strength",
    ),
}


def get_factors_by_category(category: str) -> List[str]:
    """Get factor names for a specific category."""
    return [
        name for name, meta in FACTOR_REGISTRY.items()
        if meta.category == category
    ]


def get_ic_trackable_factors() -> List[str]:
    """Get factors that can have IC calculated."""
    return [
        name for name, meta in FACTOR_REGISTRY.items()
        if meta.ic_trackable
    ]


def get_default_weights() -> Dict[str, float]:
    """Get default weights for all factors, normalized to sum to 1."""
    weights = {name: meta.default_weight for name, meta in FACTOR_REGISTRY.items()}
    total = sum(weights.values())
    return {name: w / total for name, w in weights.items()}
