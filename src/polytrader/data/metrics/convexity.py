"""
Convexity and antifragility metrics.

"Antifragility is beyond resilience or robustness. The resilient resists shocks
and stays the same; the antifragile gets better." - Nassim Taleb

Measures how a strategy benefits from volatility and extreme events.
"""

from __future__ import annotations

import math
import statistics
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ConvexityAnalyzer:
    """Analyze payoff convexity and antifragility.
    
    Convex payoffs benefit from volatility (like options).
    Concave payoffs suffer from volatility (like short options).
    
    Taleb: "You want to be long volatility (convex), not short volatility (concave)."
    """

    @staticmethod
    def calculate_payoff_convexity(
        prices: list[float],
        payoffs: list[float]
    ) -> Optional[float]:
        """Calculate second derivative of payoff function (convexity).
        
        Convexity = d²P/dS² where P = payoff, S = underlying price
        
        Positive convexity = antifragile (benefits from volatility)
        Negative convexity = fragile (hurt by volatility)
        Zero convexity = linear (neutral to volatility)
        
        Args:
            prices: List of market prices.
            payoffs: Corresponding payoffs at those prices.
            
        Returns:
            Convexity measure (positive = antifragile).
        """
        if not prices or not payoffs or len(prices) != len(payoffs) or len(prices) < 3:
            return None
        
        # Sort by price
        sorted_data = sorted(zip(prices, payoffs))
        sorted_prices = [p for p, _ in sorted_data]
        sorted_payoffs = [pf for _, pf in sorted_data]
        
        # Calculate second differences (discrete second derivative)
        convexities = []
        
        for i in range(1, len(sorted_prices) - 1):
            # Central difference approximation
            h1 = sorted_prices[i] - sorted_prices[i-1]
            h2 = sorted_prices[i+1] - sorted_prices[i]
            
            if h1 == 0 or h2 == 0:
                continue
            
            # Second derivative approximation
            second_deriv = 2 * (
                (sorted_payoffs[i+1] - sorted_payoffs[i]) / h2 -
                (sorted_payoffs[i] - sorted_payoffs[i-1]) / h1
            ) / (h1 + h2)
            
            convexities.append(second_deriv)
        
        if not convexities:
            return None
        
        # Average convexity
        avg_convexity = statistics.mean(convexities)
        
        logger.debug(
            "payoff_convexity_calculated",
            convexity=avg_convexity,
            interpretation="antifragile" if avg_convexity > 0 else "fragile"
        )
        
        return avg_convexity

    @staticmethod
    def calculate_gamma_exposure(
        current_position: float,
        price_sensitivity: float,
        price_change: float = 0.01
    ) -> float:
        """Calculate gamma (rate of change of delta).
        
        Gamma measures convexity of position value.
        
        High gamma = high convexity = benefits from large moves
        Low/negative gamma = concave = hurt by large moves
        
        Args:
            current_position: Current position size.
            price_sensitivity: Delta (first derivative).
            price_change: Price change to measure over (default 1%).
            
        Returns:
            Gamma exposure.
        """
        # Simplified gamma as change in delta
        # In practice, would calculate delta at current_price + price_change
        # and subtract from current delta
        
        # For binary prediction markets:
        # Gamma is highest near 50% probability (max uncertainty)
        # Gamma is low near 0% or 100% (high certainty)
        
        gamma = abs(price_sensitivity) * (1 - abs(price_sensitivity))
        
        logger.debug("gamma_exposure_calculated", gamma=gamma)
        
        return gamma

    @staticmethod
    def calculate_tail_hedge_value(
        returns: list[float],
        extreme_threshold: float = 2.0
    ) -> Optional[float]:
        """Calculate value from extreme outcomes (tail hedging).
        
        Measures how much profit comes from tail events (extreme outcomes).
        
        Positive value = strategy profits from black swans (antifragile)
        Negative value = strategy loses in black swans (fragile)
        
        Args:
            returns: List of returns.
            extreme_threshold: Threshold in standard deviations (default 2.0).
            
        Returns:
            Tail hedge value (positive = antifragile).
        """
        if not returns or len(returns) < 10:
            return None
        
        mean = statistics.mean(returns)
        std = statistics.stdev(returns)
        
        if std == 0:
            return None
        
        # Identify extreme events (> 2 std from mean)
        extreme_returns = [
            r for r in returns
            if abs(r - mean) > extreme_threshold * std
        ]
        
        if not extreme_returns:
            return 0.0
        
        # Average return in extreme events
        avg_extreme_return = statistics.mean(extreme_returns)
        
        # Normalize by normal returns
        normal_returns = [
            r for r in returns
            if abs(r - mean) <= extreme_threshold * std
        ]
        
        if normal_returns:
            avg_normal_return = statistics.mean(normal_returns)
            tail_hedge_value = avg_extreme_return - avg_normal_return
        else:
            tail_hedge_value = avg_extreme_return
        
        logger.debug(
            "tail_hedge_value_calculated",
            value=tail_hedge_value,
            n_extreme=len(extreme_returns),
            interpretation="antifragile" if tail_hedge_value > 0 else "fragile"
        )
        
        return tail_hedge_value

    @staticmethod
    def calculate_antifragility_score(
        returns: list[float],
        volatility_buckets: int = 5
    ) -> Optional[float]:
        """Calculate Taleb's antifragility score.
        
        Antifragility = how much strategy benefits from increased volatility.
        
        Method:
        1. Bucket periods by volatility (low to high)
        2. Calculate average return in each bucket
        3. Measure if returns increase with volatility
        
        Positive score = antifragile (loves volatility)
        Negative score = fragile (hates volatility)
        Zero score = robust (neutral to volatility)
        
        Args:
            returns: List of returns.
            volatility_buckets: Number of volatility buckets (default 5).
            
        Returns:
            Antifragility score.
        """
        if not returns or len(returns) < volatility_buckets * 5:
            return None
        
        # Calculate rolling volatility (window of 10)
        window = 10
        volatilities = []
        windowed_returns = []
        
        for i in range(len(returns) - window):
            window_returns = returns[i:i+window]
            vol = statistics.stdev(window_returns)
            volatilities.append(vol)
            windowed_returns.append(returns[i+window])  # Next period return
        
        if not volatilities or not windowed_returns:
            return None
        
        # Bucket by volatility
        sorted_data = sorted(zip(volatilities, windowed_returns))
        bucket_size = len(sorted_data) // volatility_buckets
        
        bucket_returns = []
        bucket_vols = []
        
        for i in range(volatility_buckets):
            start = i * bucket_size
            end = start + bucket_size if i < volatility_buckets - 1 else len(sorted_data)
            
            bucket = sorted_data[start:end]
            bucket_vol = statistics.mean([v for v, _ in bucket])
            bucket_ret = statistics.mean([r for _, r in bucket])
            
            bucket_vols.append(bucket_vol)
            bucket_returns.append(bucket_ret)
        
        # Calculate correlation between volatility and returns
        # Positive correlation = antifragile
        if len(bucket_vols) < 2:
            return None
        
        # Simple linear regression slope
        mean_vol = statistics.mean(bucket_vols)
        mean_ret = statistics.mean(bucket_returns)
        
        numerator = sum(
            (v - mean_vol) * (r - mean_ret)
            for v, r in zip(bucket_vols, bucket_returns)
        )
        denominator = sum((v - mean_vol) ** 2 for v in bucket_vols)
        
        if denominator == 0:
            return None
        
        antifragility_score = numerator / denominator
        
        logger.info(
            "antifragility_score_calculated",
            score=antifragility_score,
            interpretation=(
                "antifragile" if antifragility_score > 0.1 else
                "fragile" if antifragility_score < -0.1 else
                "robust"
            )
        )
        
        return antifragility_score

    @staticmethod
    def calculate_volatility_smile_benefit(
        returns_low_vol: list[float],
        returns_high_vol: list[float]
    ) -> Optional[float]:
        """Calculate benefit from volatility smile (convexity indicator).
        
        Compares performance in low-volatility vs high-volatility regimes.
        
        Args:
            returns_low_vol: Returns in low-volatility periods.
            returns_high_vol: Returns in high-volatility periods.
            
        Returns:
            Volatility smile benefit (positive = benefits from volatility).
        """
        if not returns_low_vol or not returns_high_vol:
            return None
        
        if len(returns_low_vol) < 2 or len(returns_high_vol) < 2:
            return None
        
        avg_return_low_vol = statistics.mean(returns_low_vol)
        avg_return_high_vol = statistics.mean(returns_high_vol)
        
        # Benefit from volatility
        volatility_benefit = avg_return_high_vol - avg_return_low_vol
        
        logger.debug(
            "volatility_smile_benefit_calculated",
            benefit=volatility_benefit,
            low_vol_return=avg_return_low_vol,
            high_vol_return=avg_return_high_vol
        )
        
        return volatility_benefit

    @staticmethod
    def calculate_optionality_score(
        max_loss: float,
        max_gain: float,
        probability_of_max_gain: float
    ) -> Optional[float]:
        """Calculate optionality score (asymmetric payoff).
        
        Optionality = having more upside than downside (like options).
        
        Score = (max_gain * prob) / max_loss
        
        High score = good optionality (limited downside, unlimited upside)
        Low score = poor optionality (limited upside, large downside)
        
        Args:
            max_loss: Maximum possible loss (positive number).
            max_gain: Maximum possible gain (positive number).
            probability_of_max_gain: Probability of achieving max gain.
            
        Returns:
            Optionality score (higher is better).
        """
        if max_loss <= 0 or max_gain <= 0:
            return None
        
        # Expected gain / max loss
        expected_gain = max_gain * probability_of_max_gain
        optionality = expected_gain / max_loss
        
        logger.debug(
            "optionality_score_calculated",
            score=optionality,
            interpretation="good_optionality" if optionality > 2.0 else "poor_optionality"
        )
        
        return optionality

    @staticmethod
    def calculate_all_convexity_metrics(
        returns: list[float],
        prices: Optional[list[float]] = None,
        payoffs: Optional[list[float]] = None
    ) -> dict:
        """Calculate all convexity and antifragility metrics.
        
        Args:
            returns: List of returns.
            prices: List of prices (optional, for payoff convexity).
            payoffs: List of payoffs (optional, for payoff convexity).
            
        Returns:
            Dictionary with all convexity metrics.
        """
        metrics = {}
        
        if not returns or len(returns) < 2:
            return metrics
        
        # Antifragility score (core metric)
        metrics['antifragility_score'] = ConvexityAnalyzer.calculate_antifragility_score(returns)
        
        # Tail hedge value
        metrics['tail_hedge_value'] = ConvexityAnalyzer.calculate_tail_hedge_value(returns)
        
        # Payoff convexity (if price/payoff data provided)
        if prices and payoffs:
            metrics['payoff_convexity'] = ConvexityAnalyzer.calculate_payoff_convexity(
                prices, payoffs
            )
        
        # Classify strategy
        if metrics.get('antifragility_score'):
            score = metrics['antifragility_score']
            if score > 0.1:
                metrics['strategy_type'] = 'antifragile'
            elif score < -0.1:
                metrics['strategy_type'] = 'fragile'
            else:
                metrics['strategy_type'] = 'robust'
        
        # Convexity flags
        metrics['is_antifragile'] = (
            metrics.get('antifragility_score', 0) > 0 and
            metrics.get('tail_hedge_value', 0) > 0
        )
        
        metrics['is_fragile'] = (
            metrics.get('antifragility_score', 0) < 0 or
            metrics.get('tail_hedge_value', 0) < 0
        )
        
        logger.info(
            "convexity_metrics_calculated",
            antifragility=metrics.get('antifragility_score'),
            strategy_type=metrics.get('strategy_type')
        )
        
        return metrics
