"""
Helper utilities for strategy analysis.

Provides utilities for cross-outcome analysis, margin calculation,
arbitrage detection, and other common strategy operations.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.models_polymarket import Outcome


def calculate_margin(outcome1: Outcome, outcome2: Outcome) -> Decimal:
    """Calculate margin between two outcomes.
    
    Margin is the absolute difference in prices between outcomes.
    Lower margin indicates better value (prices closer together).
    
    Args:
        outcome1: First outcome.
        outcome2: Second outcome.
    
    Returns:
        Margin as Decimal (0.0 to 1.0).
    """
    return abs(outcome1.price - outcome2.price)


def calculate_total_price(outcomes: list[Outcome]) -> Decimal:
    """Calculate sum of all outcome prices.
    
    In efficient markets, prices should sum to 1.0.
    Deviation indicates arbitrage opportunity or market inefficiency.
    
    Args:
        outcomes: List of outcomes.
    
    Returns:
        Sum of all outcome prices.
    """
    return sum(outcome.price for outcome in outcomes)


def detect_arbitrage_opportunity(outcomes: list[Outcome], threshold: Decimal = Decimal("0.01")) -> bool:
    """Detect arbitrage opportunity in market.
    
    Arbitrage exists when sum of outcome prices != 1.0.
    This indicates market inefficiency that can be exploited.
    
    Args:
        outcomes: List of outcomes for the market.
        threshold: Minimum deviation from 1.0 to consider arbitrage.
    
    Returns:
        True if arbitrage opportunity detected.
    """
    total_price = calculate_total_price(outcomes)
    deviation = abs(total_price - Decimal("1.0"))
    return deviation >= threshold


def calculate_outcome_margins(outcomes: list[Outcome]) -> dict[str, Decimal]:
    """Calculate margins between all pairs of outcomes.
    
    Args:
        outcomes: List of outcomes.
    
    Returns:
        Dictionary mapping "outcome1_id:outcome2_id" to margin value.
    """
    margins = {}
    for i, outcome1 in enumerate(outcomes):
        for outcome2 in outcomes[i + 1:]:
            key = f"{outcome1.id}:{outcome2.id}"
            margins[key] = calculate_margin(outcome1, outcome2)
    return margins


def find_min_margin_pair(outcomes: list[Outcome]) -> Optional[tuple[Outcome, Outcome, Decimal]]:
    """Find the pair of outcomes with minimum margin.
    
    Useful for identifying "clear win" markets where one outcome
    has very high probability but margin is low (good value).
    
    Args:
        outcomes: List of outcomes.
    
    Returns:
        Tuple of (outcome1, outcome2, margin) or None if < 2 outcomes.
    """
    if len(outcomes) < 2:
        return None
    
    min_margin = Decimal("1.0")
    min_pair = None
    
    for i, outcome1 in enumerate(outcomes):
        for outcome2 in outcomes[i + 1:]:
            margin = calculate_margin(outcome1, outcome2)
            if margin < min_margin:
                min_margin = margin
                min_pair = (outcome1, outcome2, margin)
    
    return min_pair


def calculate_price_correlation(
    prices1: list[Decimal],
    prices2: list[Decimal],
) -> Optional[float]:
    """Calculate correlation between two price series.
    
    Useful for analyzing relationships between outcomes.
    
    Args:
        prices1: First price series.
        prices2: Second price series.
    
    Returns:
        Correlation coefficient (-1.0 to 1.0) or None if insufficient data.
    """
    if len(prices1) != len(prices2) or len(prices1) < 2:
        return None
    
    try:
        import numpy as np
        
        p1_array = np.array([float(p) for p in prices1])
        p2_array = np.array([float(p) for p in prices2])
        
        correlation = np.corrcoef(p1_array, p2_array)[0, 1]
        return float(correlation) if not np.isnan(correlation) else None
    except ImportError:
        # Fallback to manual calculation if numpy not available
        n = len(prices1)
        mean1 = sum(prices1) / Decimal(str(n))
        mean2 = sum(prices2) / Decimal(str(n))
        
        numerator = sum((p1 - mean1) * (p2 - mean2) for p1, p2 in zip(prices1, prices2))
        var1 = sum((p1 - mean1) ** 2 for p1 in prices1)
        var2 = sum((p2 - mean2) ** 2 for p2 in prices2)
        
        if var1 == 0 or var2 == 0:
            return None
        
        from decimal import Decimal as D
        denominator = D(str(var1)) * D(str(var2))
        if denominator == 0:
            return None
        
        correlation = float(numerator / (denominator ** D("0.5")))
        return correlation


def identify_clear_win_market(
    outcomes: list[Outcome],
    min_probability: Decimal = Decimal("0.85"),
    max_margin: Decimal = Decimal("0.10"),
) -> Optional[tuple[Outcome, Decimal, Decimal]]:
    """Identify "clear win" markets with high probability and low margin.
    
    Clear win markets have:
    - One outcome with very high probability (> min_probability)
    - Low margin between outcomes (< max_margin)
    
    These represent good value bets where outcome is likely but margin is small.
    
    Args:
        outcomes: List of outcomes.
        min_probability: Minimum probability to consider "clear win".
        max_margin: Maximum margin to consider good value.
    
    Returns:
        Tuple of (high_probability_outcome, probability, margin) or None.
    """
    if len(outcomes) < 2:
        return None
    
    # Find outcome with highest probability
    max_outcome = max(outcomes, key=lambda o: o.price)
    
    if max_outcome.price < min_probability:
        return None
    
    # Find minimum margin
    min_pair = find_min_margin_pair(outcomes)
    if not min_pair:
        return None
    
    _, _, margin = min_pair
    
    if margin > max_margin:
        return None
    
    return (max_outcome, max_outcome.price, margin)
