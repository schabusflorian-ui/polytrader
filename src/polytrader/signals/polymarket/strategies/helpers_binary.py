"""
Helper utilities for binary market analysis.

Handles Polymarket's binary market structure where only one outcome is stored
and the opposite is implied.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional
from dataclasses import dataclass

from polytrader.core.models_polymarket import Outcome


@dataclass
class ImpliedOutcome:
    """Outcome with implied price for binary markets."""
    id: str
    market_id: str
    name: str
    price: Decimal
    is_implied: bool = False
    

def create_implied_opposite_outcome(outcome: Outcome) -> ImpliedOutcome:
    """Create the implied opposite outcome for a binary market.
    
    For binary markets, Polymarket stores only one side (e.g., "Yes" or "No").
    The opposite side has an implied price of (1.0 - stored_price).
    
    Args:
        outcome: The stored outcome.
    
    Returns:
        Implied opposite outcome.
    
    Example:
        outcome = Outcome(name="Yes", price=0.65)
        implied = create_implied_opposite_outcome(outcome)
        # implied.name = "No", implied.price = 0.35
    """
    # Determine opposite name
    if outcome.name.lower() in ["yes", "y"]:
        opposite_name = "No"
    elif outcome.name.lower() in ["no", "n"]:
        opposite_name = "Yes"
    else:
        # For other names, use inverse logic
        opposite_name = f"Not {outcome.name}"
    
    # Calculate implied price (complement to 1.0)
    implied_price = Decimal("1.0") - outcome.price
    
    return ImpliedOutcome(
        id=f"{outcome.id}-implied",
        market_id=outcome.market_id,
        name=opposite_name,
        price=implied_price,
        is_implied=True,
    )


def get_all_outcomes_with_implied(
    outcomes: list[Outcome],
    market_type: str = "binary",
) -> list[Outcome | ImpliedOutcome]:
    """Get all outcomes including implied ones for binary markets.
    
    For binary markets with only 1 stored outcome, creates the implied
    opposite outcome to enable arbitrage detection.
    
    Args:
        outcomes: List of stored outcomes.
        market_type: Market type ("binary" or other).
    
    Returns:
        List of all outcomes (stored + implied).
    
    Example:
        outcomes = [Outcome(name="Yes", price=0.65)]
        all_outcomes = get_all_outcomes_with_implied(outcomes, "binary")
        # Returns: [Outcome("Yes", 0.65), ImpliedOutcome("No", 0.35)]
    """
    if market_type == "binary" and len(outcomes) == 1:
        outcome = outcomes[0]
        implied = create_implied_opposite_outcome(outcome)
        return [outcome, implied]
    
    return outcomes


def validate_binary_market_prices(outcomes: list[Outcome | ImpliedOutcome]) -> bool:
    """Validate that binary market prices are reasonable.
    
    Checks:
    - Prices are between 0 and 1
    - Sum is close to 1.0 (within reasonable deviation)
    
    Args:
        outcomes: List of outcomes (including implied).
    
    Returns:
        True if prices are valid, False otherwise.
    """
    if not outcomes:
        return False
    
    # Check individual prices
    for outcome in outcomes:
        if outcome.price < 0 or outcome.price > Decimal("1.0"):
            return False
    
    # Check sum (allow small deviation for rounding)
    total = sum(o.price for o in outcomes)
    if total < Decimal("0.90") or total > Decimal("1.10"):
        return False
    
    return True


def calculate_arbitrage_opportunity_binary(
    outcomes: list[Outcome | ImpliedOutcome],
    threshold: Decimal = Decimal("0.01"),
) -> Optional[dict]:
    """Calculate arbitrage opportunity for binary market.
    
    Args:
        outcomes: List of outcomes (stored + implied).
        threshold: Minimum deviation to consider arbitrage.
    
    Returns:
        Dictionary with arbitrage details, or None if no opportunity.
    """
    if len(outcomes) < 2:
        return None
    
    # Validate prices
    if not validate_binary_market_prices(outcomes):
        return None
    
    # Calculate probability sum
    total_prob = sum(o.price for o in outcomes)
    deviation = abs(total_prob - Decimal("1.0"))
    
    if deviation < threshold:
        return None
    
    # Determine direction
    if total_prob < Decimal("0.99"):
        direction = "UNDERPRICED"
        explanation = f"Market underpriced: sum = {total_prob:.4f} < 1.0"
    else:
        direction = "OVERPRICED"
        explanation = f"Market overpriced: sum = {total_prob:.4f} > 1.0"
    
    return {
        "total_probability": float(total_prob),
        "deviation": float(deviation),
        "direction": direction,
        "explanation": explanation,
        "opportunity_size": float(deviation),
        "outcomes": [
            {
                "name": o.name,
                "price": float(o.price),
                "is_implied": getattr(o, 'is_implied', False),
            }
            for o in outcomes
        ],
    }
