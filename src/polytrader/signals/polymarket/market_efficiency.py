"""
Market efficiency analysis.

Calculates market efficiency scores, price deviation from fair value,
and historical accuracy tracking.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.models_polymarket import Market, Outcome
from polytrader.data.storage import Database, get_database


class MarketEfficiencyAnalyzer:
    """Analyzes market efficiency and price accuracy.
    
    Calculates:
    - Market efficiency scores (how well prices reflect true probabilities)
    - Price deviation from fair value
    - Historical accuracy tracking
    """

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize market efficiency analyzer.
        
        Args:
            database: Database instance.
        """
        self.database = database or get_database()

    def calculate_efficiency_score(
        self,
        outcomes: list[Outcome],
        historical_accuracy: Optional[float] = None,
    ) -> float:
        """Calculate market efficiency score.
        
        Efficiency score ranges from 0.0 (inefficient) to 1.0 (perfectly efficient).
        Based on:
        - Price sum deviation from 1.0 (arbitrage opportunities)
        - Historical accuracy (if available)
        
        Args:
            outcomes: List of outcomes for the market.
            historical_accuracy: Historical accuracy of this market category (optional).
        
        Returns:
            Efficiency score (0.0 to 1.0).
        """
        if not outcomes:
            return 0.0
        
        # Calculate price sum deviation
        total_price = sum(outcome.price for outcome in outcomes)
        price_deviation = abs(float(total_price - Decimal("1.0")))
        
        # Price efficiency: 1.0 if prices sum to 1.0, decreases with deviation
        price_efficiency = max(0.0, 1.0 - (price_deviation * 10))  # Penalize deviation
        
        # If historical accuracy available, incorporate it
        if historical_accuracy is not None:
            # Weighted average: 60% price efficiency, 40% historical accuracy
            efficiency = (0.6 * price_efficiency) + (0.4 * historical_accuracy)
        else:
            efficiency = price_efficiency
        
        return min(1.0, max(0.0, efficiency))

    def calculate_price_deviation(
        self,
        current_price: Decimal,
        fair_value: Decimal,
    ) -> float:
        """Calculate price deviation from fair value.
        
        Args:
            current_price: Current market price.
            fair_value: Estimated fair value (from model, historical data, etc.).
        
        Returns:
            Deviation as percentage (0.0 to 1.0).
        """
        if fair_value == Decimal("0"):
            return 1.0  # Maximum deviation if fair value is zero
        
        deviation = abs(float(current_price - fair_value))
        return min(1.0, deviation)

    def estimate_fair_value(
        self,
        outcomes: list[Outcome],
        method: str = "equal_weight",
    ) -> Optional[dict[str, Decimal]]:
        """Estimate fair value for each outcome.
        
        Args:
            outcomes: List of outcomes.
            method: Method for estimation ('equal_weight', 'historical', 'market').
        
        Returns:
            Dictionary mapping outcome_id to fair value, or None if cannot estimate.
        """
        if not outcomes:
            return None
        
        fair_values = {}
        
        if method == "equal_weight":
            # Equal probability for all outcomes
            fair_value = Decimal("1.0") / Decimal(str(len(outcomes)))
            for outcome in outcomes:
                fair_values[outcome.id] = fair_value
        
        elif method == "market":
            # Use current market prices as fair value estimate
            for outcome in outcomes:
                fair_values[outcome.id] = outcome.price
        
        elif method == "historical":
            # Would use historical resolution data (not implemented yet)
            # For now, fall back to equal weight
            fair_value = Decimal("1.0") / Decimal(str(len(outcomes)))
            for outcome in outcomes:
                fair_values[outcome.id] = fair_value
        
        return fair_values

    def calculate_historical_accuracy(
        self,
        market: Market,
    ) -> Optional[float]:
        """Calculate historical accuracy for market category.
        
        Looks at resolved markets in the same category and calculates
        how often the highest-priced outcome won.
        
        Args:
            market: Market to analyze.
        
        Returns:
            Historical accuracy (0.0 to 1.0) or None if insufficient data.
        """
        if not market.category:
            return None
        
        try:
            with self.database.session() as session:
                from polytrader.data.storage import MarketRepository, OutcomeRepository
                
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)
                
                # Get resolved markets in same category
                # Note: This is a simplified implementation
                # In production, would query resolved markets and check outcomes
                
                # For now, return None (would need more complex query)
                return None
        except (ValueError, KeyError, AttributeError) as e:
            logger.debug(f"Historical accuracy calculation skipped: {e}")
            return None

    def identify_mispricing(
        self,
        outcomes: list[Outcome],
        fair_values: dict[str, Decimal],
        threshold: float = 0.05,
    ) -> list[tuple[Outcome, Decimal, float]]:
        """Identify mispriced outcomes.
        
        Args:
            outcomes: List of outcomes.
            fair_values: Dictionary mapping outcome_id to fair value.
            threshold: Minimum deviation to consider mispricing (default 0.05 = 5%).
        
        Returns:
            List of tuples (outcome, current_price, deviation_percentage) for mispriced outcomes.
        """
        mispriced = []
        
        for outcome in outcomes:
            if outcome.id not in fair_values:
                continue
            
            fair_value = fair_values[outcome.id]
            deviation = abs(float(outcome.price - fair_value))
            
            if deviation >= threshold:
                mispriced.append((outcome, outcome.price, deviation))
        
        return mispriced
