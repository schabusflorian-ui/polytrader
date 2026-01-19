"""
Correlation arbitrage detection for Polymarket.

Identifies mispriced correlations between related markets that present
trading opportunities.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional
import math

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


class CorrelationArbitrageDetector:
    """
    Detects correlation arbitrage opportunities.
    
    Arbitrage exists when:
    1. Implied correlation (from market prices) ≠ Historical correlation
    2. Market A + Market B prices imply impossible or unlikely joint outcomes
    3. Markets are mispriced relative to their dependency structure
    
    Example:
    - Market A: "Trump wins 2024" @ 60%
    - Market B: "Republicans win House" @ 70%
    - Historical correlation: 0.8 (very high)
    - Implied P(A ∩ B) = 0.42 (assuming independence: 0.60 × 0.70)
    - Expected P(A ∩ B) ≈ 0.52 given high correlation
    - Mispricing: 10% (0.52 - 0.42)
    - Signal: BUY both markets (joint probability underpriced)
    """
    
    def __init__(
        self,
        mispricing_threshold: float = 0.05,  # 5% mispricing to trigger signal
        min_correlation: float = 0.3,  # Only check markets with correlation > 0.3
    ):
        """Initialize detector.
        
        Args:
            mispricing_threshold: Minimum mispricing to generate signal.
            min_correlation: Minimum correlation to consider for arbitrage.
        """
        self.mispricing_threshold = mispricing_threshold
        self.min_correlation = min_correlation
    
    def detect_mispriced_correlation(
        self,
        market_a: Market,
        market_b: Market,
        historical_corr: float,
        price_a: Decimal,
        price_b: Decimal,
    ) -> Optional[dict]:
        """
        Check if two markets are mispriced relative to their correlation.
        
        Args:
            market_a: First market.
            market_b: Second market.
            historical_corr: Historical correlation between markets.
            price_a: Current price of market A (probability).
            price_b: Current price of market B (probability).
        
        Returns:
            Dictionary with arbitrage opportunity details, or None if no opportunity.
        """
        # Only check markets with meaningful correlation
        if abs(historical_corr) < self.min_correlation:
            return None
        
        # Convert prices to probabilities
        p_a = float(price_a)
        p_b = float(price_b)
        
        # Validate probabilities
        if not (0 < p_a < 1 and 0 < p_b < 1):
            logger.debug(
                "invalid_probabilities",
                market_a=market_a.id,
                market_b=market_b.id,
                p_a=p_a,
                p_b=p_b,
            )
            return None
        
        # Calculate implied joint probability (assuming independence)
        implied_joint = p_a * p_b
        
        # Calculate expected joint probability using correlation
        # For binary outcomes with correlation ρ:
        # P(A ∩ B) ≈ P(A) × P(B) + ρ × √(P(A)(1-P(A))P(B)(1-P(B)))
        #
        # This is an approximation based on the bivariate normal distribution
        # For binary outcomes, it's not exact but provides reasonable estimates
        
        variance_product = math.sqrt(
            p_a * (1 - p_a) * p_b * (1 - p_b)
        )
        
        expected_joint = p_a * p_b + historical_corr * variance_product
        
        # Clip to valid probability range
        expected_joint = max(0.0, min(1.0, expected_joint))
        
        # Calculate mispricing
        mispricing = abs(expected_joint - implied_joint)
        
        if mispricing < self.mispricing_threshold:
            return None
        
        # Determine trade direction
        if implied_joint < expected_joint:
            # Markets underpricing joint probability
            # Both markets should be higher
            signal = "BUY_BOTH"
            explanation = (
                f"Joint probability underpriced. "
                f"Implied: {implied_joint:.2%}, Expected: {expected_joint:.2%}. "
                f"Markets assume independence but correlation is {historical_corr:.2f}."
            )
        else:
            # Markets overpricing joint probability
            # At least one market should be lower
            signal = "SELL_SPREAD"
            explanation = (
                f"Joint probability overpriced. "
                f"Implied: {implied_joint:.2%}, Expected: {expected_joint:.2%}. "
                f"Markets overestimate joint occurrence given correlation {historical_corr:.2f}."
            )
        
        # Calculate implied correlation from prices
        # Reverse the formula: ρ_implied = (P(A∩B) - P(A)P(B)) / √(P(A)(1-P(A))P(B)(1-P(B)))
        if variance_product > 0:
            implied_corr = (implied_joint - p_a * p_b) / variance_product
            implied_corr = max(-1.0, min(1.0, implied_corr))  # Clip to [-1, 1]
        else:
            implied_corr = 0.0
        
        # Confidence: Higher mispricing = higher confidence
        confidence = min(1.0, mispricing * 10)  # Scale to [0, 1]
        
        opportunity = {
            'market_a_id': market_a.id,
            'market_a_question': market_a.question,
            'market_b_id': market_b.id,
            'market_b_question': market_b.question,
            'price_a': float(price_a),
            'price_b': float(price_b),
            'historical_correlation': historical_corr,
            'implied_correlation': implied_corr,
            'correlation_mispricing': historical_corr - implied_corr,
            'implied_joint_prob': implied_joint,
            'expected_joint_prob': expected_joint,
            'mispricing': mispricing,
            'signal': signal,
            'explanation': explanation,
            'confidence': confidence,
        }
        
        logger.info(
            "correlation_arbitrage_opportunity_detected",
            **opportunity,
        )
        
        return opportunity
    
    def detect_impossible_outcomes(
        self,
        market_a: Market,
        market_b: Market,
        price_a: Decimal,
        price_b: Decimal,
        relationship: str = "mutually_exclusive",
    ) -> Optional[dict]:
        """
        Detect markets with impossible outcome combinations.
        
        Example:
        - Market A: "Trump wins" @ 60%
        - Market B: "Biden wins" @ 50%
        - Relationship: mutually_exclusive
        - P(A) + P(B) = 1.10 > 1.0 (impossible!)
        - Arbitrage: Sell both (guaranteed profit)
        
        Args:
            market_a: First market.
            market_b: Second market.
            price_a: Price of market A.
            price_b: Price of market B.
            relationship: Type of relationship ("mutually_exclusive" or "dependent").
        
        Returns:
            Dictionary with arbitrage details, or None if no opportunity.
        """
        p_a = float(price_a)
        p_b = float(price_b)
        
        if relationship == "mutually_exclusive":
            # For mutually exclusive events: P(A) + P(B) ≤ 1
            total_prob = p_a + p_b
            
            if total_prob > 1.0 + self.mispricing_threshold:
                # Overpriced: Sell both
                mispricing = total_prob - 1.0
                
                opportunity = {
                    'market_a_id': market_a.id,
                    'market_a_question': market_a.question,
                    'market_b_id': market_b.id,
                    'market_b_question': market_b.question,
                    'price_a': p_a,
                    'price_b': p_b,
                    'total_probability': total_prob,
                    'mispricing': mispricing,
                    'signal': "SELL_BOTH",
                    'explanation': (
                        f"Mutually exclusive events priced at {total_prob:.2%} total. "
                        f"Maximum should be 100%. Guaranteed profit by selling both."
                    ),
                    'confidence': min(1.0, mispricing * 5),
                    'arbitrage_type': 'impossible_outcomes',
                }
                
                logger.warning(
                    "impossible_outcomes_detected",
                    **opportunity,
                )
                
                return opportunity
        
        return None
    
    def scan_portfolio_for_arbitrage(
        self,
        markets: list[Market],
        prices: dict[str, Decimal],
        correlations: dict[tuple[str, str], float],
    ) -> list[dict]:
        """
        Scan entire portfolio for correlation arbitrage opportunities.
        
        Args:
            markets: List of markets to scan.
            prices: Dictionary mapping market_id -> current_price.
            correlations: Dictionary mapping (market_id_1, market_id_2) -> correlation.
        
        Returns:
            List of arbitrage opportunities, sorted by confidence.
        """
        opportunities = []
        
        # Check all market pairs
        n = len(markets)
        for i in range(n):
            for j in range(i + 1, n):
                market_a = markets[i]
                market_b = markets[j]
                
                price_a = prices.get(market_a.id)
                price_b = prices.get(market_b.id)
                
                if price_a is None or price_b is None:
                    continue
                
                # Get correlation
                corr_key = tuple(sorted([market_a.id, market_b.id]))
                historical_corr = correlations.get(corr_key, 0.0)
                
                # Check for mispriced correlation
                opportunity = self.detect_mispriced_correlation(
                    market_a, market_b, historical_corr, price_a, price_b
                )
                
                if opportunity:
                    opportunities.append(opportunity)
        
        # Sort by confidence (highest first)
        opportunities.sort(key=lambda x: x['confidence'], reverse=True)
        
        logger.info(
            "portfolio_arbitrage_scan_complete",
            num_markets=len(markets),
            opportunities_found=len(opportunities),
        )
        
        return opportunities
    
    def calculate_arbitrage_profit(
        self,
        opportunity: dict,
        bet_size: Decimal,
    ) -> dict:
        """
        Calculate expected profit from arbitrage opportunity.
        
        Args:
            opportunity: Arbitrage opportunity from detect_mispriced_correlation.
            bet_size: Total bet size to allocate.
        
        Returns:
            Dictionary with profit calculations.
        """
        signal = opportunity['signal']
        mispricing = opportunity['mispricing']
        
        if signal == "BUY_BOTH":
            # Buy both markets
            # Expected profit ≈ mispricing × bet_size
            # (Simplified; actual profit depends on resolution)
            expected_profit = mispricing * float(bet_size)
            
            allocation = {
                'market_a_bet': float(bet_size) / 2,
                'market_b_bet': float(bet_size) / 2,
                'direction': 'BUY',
            }
            
        elif signal == "SELL_SPREAD":
            # Sell the spread (short both or long opposite)
            # More complex; requires ability to short
            expected_profit = mispricing * float(bet_size) * 0.5  # Conservative estimate
            
            allocation = {
                'market_a_bet': float(bet_size) / 2,
                'market_b_bet': float(bet_size) / 2,
                'direction': 'SELL_SPREAD',
            }
        
        else:
            expected_profit = 0.0
            allocation = {}
        
        return {
            'expected_profit': expected_profit,
            'expected_return': expected_profit / float(bet_size) if bet_size > 0 else 0.0,
            'allocation': allocation,
            'risk': 'LOW' if opportunity['confidence'] > 0.7 else 'MEDIUM',
        }
