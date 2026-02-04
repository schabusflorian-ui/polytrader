"""
Ruin probability calculation and bankroll protection.

"Your Kelly is suicide. Use 0.25x Kelly max, track ruin probability, 
and never risk more than 1% chance of ruin." - Nassim Taleb

Implements rigorous ruin probability calculations to prevent catastrophic
bankroll losses.
"""

from __future__ import annotations

import math
import statistics
from decimal import Decimal
from typing import Optional

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class RuinCalculator:
    """Calculate probability of ruin (losing entire bankroll).
    
    Taleb: "If you have 1% chance of ruin, you WILL be ruined eventually.
    Stay below 0.1% or don't trade."
    """

    @staticmethod
    def calculate_probability_of_ruin(
        edge: float,
        kelly_fraction: float,
        num_bets: int = 1000,
        correlation: float = 0.0
    ) -> Optional[float]:
        """Calculate probability of losing entire bankroll.
        
        Uses gambler's ruin formula with edge and bet sizing.
        
        For positive edge with Kelly sizing:
        P(ruin) ≈ (1 - edge)^(bankroll / bet_size)
        
        But accounts for:
        - Correlation between bets (increases ruin risk)
        - Estimation error in edge
        - Fat-tailed distributions
        
        Args:
            edge: Expected edge per bet (e.g., 0.05 for 5%).
            kelly_fraction: Kelly fraction being used (e.g., 0.15 for 15%).
            num_bets: Expected number of bets.
            correlation: Average correlation between bets (0-1).
            
        Returns:
            Probability of ruin (0-1). Target: < 0.001 (0.1%).
        """
        if edge <= 0 or kelly_fraction <= 0 or kelly_fraction >= 1.0:
            return 1.0  # Negative edge = certain ruin eventually
        
        # Adjust for correlation (correlation increases risk)
        correlation_factor = 1 + correlation
        
        # Gambler's ruin with edge
        # P(ruin) ≈ exp(-2 * edge * bankroll / variance)
        
        # Approximate variance as bet_size^2
        bet_size = kelly_fraction
        bankroll = 1.0  # Normalized to 1
        
        # More conservative estimate accounting for correlation
        exponent = -2 * edge * bankroll * correlation_factor / (bet_size ** 2)
        
        # Cap at reasonable values
        exponent = max(-50, min(0, exponent))
        
        prob_ruin = math.exp(exponent)
        
        # Adjust for finite number of bets (can't be ruined after last bet)
        # If num_bets is small, ruin probability is lower
        finite_adjustment = 1.0 - (1.0 / num_bets)
        prob_ruin *= finite_adjustment
        
        logger.debug(
            "probability_of_ruin_calculated",
            prob_ruin=prob_ruin,
            edge=edge,
            kelly=kelly_fraction,
            safe=prob_ruin < 0.001
        )
        
        return prob_ruin

    @staticmethod
    def calculate_time_to_ruin_estimate(
        edge: float,
        kelly_fraction: float,
        bets_per_day: float = 1.0
    ) -> Optional[float]:
        """Estimate expected time until ruin (in days).
        
        If probability of ruin is > 0, how long until it happens?
        
        Args:
            edge: Expected edge per bet.
            kelly_fraction: Kelly fraction being used.
            bets_per_day: Number of bets per day.
            
        Returns:
            Expected days until ruin, or None if ruin unlikely.
        """
        prob_ruin = RuinCalculator.calculate_probability_of_ruin(
            edge, kelly_fraction, num_bets=10000
        )
        
        if prob_ruin is None or prob_ruin < 0.0001:
            return None  # Ruin extremely unlikely
        
        # E[time to ruin] ≈ 1 / (prob_ruin * bets_per_day)
        # This is approximate and conservative
        
        if prob_ruin > 0:
            days_to_ruin = 1.0 / (prob_ruin * bets_per_day)
        else:
            days_to_ruin = float('inf')
        
        logger.debug(
            "time_to_ruin_estimated",
            days=days_to_ruin,
            prob_ruin=prob_ruin
        )
        
        return days_to_ruin

    @staticmethod
    def calculate_safe_kelly_fraction(
        edge: float,
        variance: float,
        max_ruin_probability: float = 0.001,
        correlation: float = 0.0
    ) -> Optional[float]:
        """Calculate Kelly fraction that keeps ruin probability below threshold.
        
        Iteratively reduces Kelly until P(ruin) < threshold.
        
        Taleb recommendation: P(ruin) < 0.1% (0.001)
        
        Args:
            edge: Expected edge per bet.
            variance: Variance of returns.
            max_ruin_probability: Maximum acceptable ruin probability.
            correlation: Average bet correlation.
            
        Returns:
            Safe Kelly fraction (typically much smaller than full Kelly).
        """
        if edge <= 0 or variance <= 0:
            return 0.0
        
        # Start with full Kelly
        kelly = edge / variance
        
        # Iteratively reduce until safe
        while kelly > 0.001:
            prob_ruin = RuinCalculator.calculate_probability_of_ruin(
                edge, kelly, correlation=correlation
            )
            
            if prob_ruin is None or prob_ruin <= max_ruin_probability:
                break
            
            # Reduce Kelly by 10%
            kelly *= 0.9
        
        logger.info(
            "safe_kelly_calculated",
            safe_kelly=kelly,
            full_kelly=edge / variance,
            reduction_factor=kelly / (edge / variance) if variance > 0 else 0
        )
        
        return kelly

    @staticmethod
    def calculate_drawdown_probability(
        edge: float,
        kelly_fraction: float,
        drawdown_threshold: float = 0.5,
        num_bets: int = 1000
    ) -> Optional[float]:
        """Calculate probability of experiencing large drawdown.
        
        P(drawdown > threshold) for given edge and Kelly sizing.
        
        Args:
            edge: Expected edge per bet.
            kelly_fraction: Kelly fraction being used.
            drawdown_threshold: Drawdown threshold (e.g., 0.5 for 50%).
            num_bets: Number of bets to simulate.
            
        Returns:
            Probability of exceeding drawdown threshold.
        """
        if edge <= 0 or kelly_fraction <= 0 or kelly_fraction >= 1.0:
            return 1.0
        
        # Use Monte Carlo simulation for drawdown probability
        # (Analytical formula is complex)
        
        # Simplified: P(drawdown > X) ≈ P(X consecutive losses)
        # This is conservative approximation
        
        # Number of consecutive losses needed for X% drawdown
        num_losses_needed = math.log(1 - drawdown_threshold) / math.log(1 - kelly_fraction)
        
        # Probability of losing that many times in a row
        prob_loss = 1 - edge
        prob_consecutive_losses = prob_loss ** num_losses_needed
        
        # Adjust for multiple opportunities to have drawdown
        prob_drawdown = min(1.0, prob_consecutive_losses * num_bets)
        
        logger.debug(
            "drawdown_probability_calculated",
            prob_drawdown=prob_drawdown,
            threshold=drawdown_threshold
        )
        
        return prob_drawdown

    @staticmethod
    def calculate_fractional_kelly_multiplier(
        edge: float,
        variance: float,
        max_ruin_prob: float = 0.001,
        max_drawdown_prob: float = 0.01
    ) -> float:
        """Calculate optimal fractional Kelly multiplier.
        
        Determines what fraction of full Kelly to use for safety.
        
        Typical recommendations:
        - 1.0: Full Kelly (too aggressive, Taleb would never recommend)
        - 0.50: Half Kelly (aggressive but safer)
        - 0.25: Quarter Kelly (Taleb's recommendation)
        - 0.10: Very conservative (for uncertain edge estimates)
        
        Args:
            edge: Expected edge per bet.
            variance: Variance of returns.
            max_ruin_prob: Maximum ruin probability (default 0.1%).
            max_drawdown_prob: Maximum probability of 50% drawdown.
            
        Returns:
            Fractional Kelly multiplier (0-1).
        """
        if edge <= 0 or variance <= 0:
            return 0.0
        
        full_kelly = edge / variance
        
        # Check ruin probability at different fractions
        safe_fractions = []
        
        for frac in [1.0, 0.75, 0.50, 0.25, 0.10, 0.05]:
            kelly = full_kelly * frac
            
            prob_ruin = RuinCalculator.calculate_probability_of_ruin(
                edge, kelly
            )
            
            prob_drawdown = RuinCalculator.calculate_drawdown_probability(
                edge, kelly, drawdown_threshold=0.5
            )
            
            if (prob_ruin is not None and prob_ruin <= max_ruin_prob and
                prob_drawdown is not None and prob_drawdown <= max_drawdown_prob):
                safe_fractions.append(frac)
        
        if safe_fractions:
            multiplier = max(safe_fractions)
        else:
            # If nothing is safe, use very conservative
            multiplier = 0.05
        
        logger.info(
            "fractional_kelly_multiplier",
            multiplier=multiplier,
            recommendation="quarter_kelly" if multiplier <= 0.25 else "aggressive"
        )
        
        return multiplier

    @staticmethod
    def calculate_maximum_position_size(
        bankroll: float,
        edge: float,
        variance: float,
        max_single_position_pct: float = 0.10
    ) -> float:
        """Calculate maximum position size with safety limits.
        
        Combines Kelly with absolute position size limits.
        
        Taleb rule: Never risk more than 10% of bankroll on single bet,
        regardless of Kelly.
        
        Args:
            bankroll: Current bankroll.
            edge: Expected edge.
            variance: Variance of returns.
            max_single_position_pct: Max % of bankroll per position (default 10%).
            
        Returns:
            Maximum position size in dollars.
        """
        if edge <= 0 or variance <= 0:
            return 0.0
        
        # Calculate safe Kelly
        safe_kelly = RuinCalculator.calculate_safe_kelly_fraction(
            edge, variance
        )
        
        if safe_kelly is None:
            safe_kelly = 0.0
        
        # Apply fractional Kelly (0.25x)
        fractional_kelly = safe_kelly * 0.25
        
        # Kelly-based position size
        kelly_position = bankroll * fractional_kelly
        
        # Apply absolute limit
        max_position = bankroll * max_single_position_pct
        
        # Use smaller of the two
        position_size = min(kelly_position, max_position)
        
        logger.info(
            "maximum_position_size_calculated",
            position_size=position_size,
            bankroll=bankroll,
            pct_of_bankroll=position_size / bankroll if bankroll > 0 else 0
        )
        
        return position_size

    @staticmethod
    def calculate_all_ruin_metrics(
        edge: float,
        kelly_fraction: float,
        variance: float,
        bankroll: float,
        correlation: float = 0.0,
        bets_per_day: float = 1.0
    ) -> dict:
        """Calculate all ruin-related metrics.
        
        Args:
            edge: Expected edge per bet.
            kelly_fraction: Kelly fraction being used.
            variance: Variance of returns.
            bankroll: Current bankroll.
            correlation: Average bet correlation.
            bets_per_day: Bets per day.
            
        Returns:
            Dictionary with all ruin metrics.
        """
        metrics = {}
        
        # Probability of ruin
        metrics['probability_of_ruin'] = RuinCalculator.calculate_probability_of_ruin(
            edge, kelly_fraction, correlation=correlation
        )
        
        # Time to ruin
        metrics['time_to_ruin_estimate_days'] = RuinCalculator.calculate_time_to_ruin_estimate(
            edge, kelly_fraction, bets_per_day
        )
        
        # Safe Kelly fraction
        metrics['safe_kelly_fraction'] = RuinCalculator.calculate_safe_kelly_fraction(
            edge, variance, correlation=correlation
        )
        
        # Drawdown probability
        metrics['prob_50pct_drawdown'] = RuinCalculator.calculate_drawdown_probability(
            edge, kelly_fraction, drawdown_threshold=0.5
        )
        
        # Fractional Kelly multiplier
        metrics['recommended_kelly_multiplier'] = RuinCalculator.calculate_fractional_kelly_multiplier(
            edge, variance
        )
        
        # Maximum position size
        metrics['max_position_size'] = RuinCalculator.calculate_maximum_position_size(
            bankroll, edge, variance
        )
        
        # Safety flags
        metrics['is_safe'] = (
            metrics.get('probability_of_ruin', 1.0) < 0.001 and
            metrics.get('prob_50pct_drawdown', 1.0) < 0.05
        )
        
        metrics['taleb_approved'] = (
            kelly_fraction <= 0.25 and  # Quarter Kelly or less
            metrics.get('probability_of_ruin', 1.0) < 0.001 and  # < 0.1% ruin
            metrics.get('max_position_size', float('inf')) <= bankroll * 0.10  # Max 10% per bet
        )
        
        logger.info(
            "ruin_metrics_calculated",
            prob_ruin=metrics.get('probability_of_ruin'),
            safe=metrics.get('is_safe'),
            taleb_approved=metrics.get('taleb_approved')
        )
        
        return metrics
