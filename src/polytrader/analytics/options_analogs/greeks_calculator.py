"""
Greeks Calculator - Options-Style Risk Metrics for Prediction Markets.

Adapts the "Greeks" from options pricing to prediction markets:
- Delta: Price sensitivity (trivial for binary - always ~1)
- Gamma: Convexity - sensitivity to large moves
- Theta: Time decay - expected value bleed over time
- Vega: Volatility sensitivity - impact of uncertainty changes

For prediction markets (binary outcomes):
- Delta is approximately 1 (linear payoff at the position level)
- Gamma represents payoff convexity (benefit from large moves)
- Theta represents time decay toward 0 or 1 as resolution approaches
- Vega represents sensitivity to changes in market uncertainty

Key Insight (from Universa/Taleb):
- Tail positions (price < 0.10) have HIGH gamma (convexity)
- This means they benefit disproportionately from volatility
- Even if they lose slowly (negative theta), occasional big wins pay off
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class PredictionMarketGreeks:
    """
    Options-style Greeks adapted for prediction markets.
    
    For binary outcomes, these measure:
    - Delta: Directional sensitivity (always ~1 for long positions)
    - Gamma: Convexity - benefit from large price moves
    - Theta: Time decay per day (negative = position bleeds value)
    - Vega: Sensitivity to changes in implied volatility
    """
    delta: float  # Price sensitivity (approx 1 for binary)
    gamma: float  # Convexity (d²Value/dPrice²)
    theta: float  # Time decay per day (usually negative for tails)
    vega: float   # Sensitivity to volatility changes
    
    # Additional context
    current_price: float
    time_to_resolution_days: float
    implied_volatility: float


@dataclass
class ConvexityMetrics:
    """
    Measure payoff convexity for tail positions.
    
    Convexity is the key to Universa-style tail risk strategies:
    - High convexity = payoff accelerates with price movement
    - This is why small bets on tails can be profitable
    - You lose small (theta decay) but win big (convex payoff)
    """
    # Payoff structure
    convexity_ratio: float  # Payoff curvature measure
    optionality_value: float  # Value of the non-linear payoff
    
    # Break-even analysis
    breakeven_probability: float  # P(win) needed to break even
    
    # Payoff bounds
    max_loss: float  # Maximum loss (position cost)
    max_gain: float  # Maximum gain (1 - position cost)
    gain_loss_ratio: float  # max_gain / max_loss
    
    # Risk-adjusted
    expected_value: float  # EV given current price as probability
    kelly_optimal_fraction: float  # Optimal bet size


class GreeksCalculator:
    """
    Calculator for options-style Greeks in prediction markets.
    
    Methodology:
    1. Model prediction market prices as probability estimates
    2. Use price dynamics to estimate implied volatility
    3. Calculate Greeks based on binary option pricing theory
    
    Key Formulas:
    - For binary options, delta ≈ 1 (linear payoff)
    - Gamma peaks near ATM (price = 0.50) and falls toward extremes
    - Theta depends on distance to resolution and current price
    - Vega represents sensitivity to uncertainty
    """
    
    def __init__(
        self,
        risk_free_rate: float = 0.05,  # Annual risk-free rate
        base_volatility: float = 0.50,  # Default implied volatility
    ):
        """
        Initialize the GreeksCalculator.
        
        Args:
            risk_free_rate: Annual risk-free rate for discounting
            base_volatility: Default volatility when none is estimated
        """
        self.risk_free_rate = risk_free_rate
        self.base_volatility = base_volatility
        self.logger = logger
    
    def calculate_greeks(
        self,
        current_price: float,
        time_to_resolution_days: float,
        historical_volatility: Optional[float] = None
    ) -> PredictionMarketGreeks:
        """
        Calculate Greeks for a prediction market position.
        
        Args:
            current_price: Current market price (0-1)
            time_to_resolution_days: Days until market resolution
            historical_volatility: Observed price volatility (optional)
            
        Returns:
            PredictionMarketGreeks with all calculated values
        """
        # Use historical vol or default
        vol = historical_volatility if historical_volatility else self.base_volatility
        
        # Ensure valid inputs
        current_price = max(0.001, min(0.999, current_price))
        time_to_resolution_days = max(0.01, time_to_resolution_days)
        
        # Time in years
        t = time_to_resolution_days / 365.0
        
        # Calculate each Greek
        delta = self._calculate_delta(current_price)
        gamma = self._calculate_gamma(current_price, t, vol)
        theta = self._calculate_theta(current_price, t, vol)
        vega = self._calculate_vega(current_price, t, vol)
        
        return PredictionMarketGreeks(
            delta=delta,
            gamma=gamma,
            theta=theta,
            vega=vega,
            current_price=current_price,
            time_to_resolution_days=time_to_resolution_days,
            implied_volatility=vol
        )
    
    def _calculate_delta(self, price: float) -> float:
        """
        Calculate delta (price sensitivity).
        
        For binary options, delta is approximately 1 since payoff is linear
        with respect to the binary outcome.
        """
        # For a long binary position, delta ≈ 1
        return 1.0
    
    def _calculate_gamma(
        self,
        price: float,
        time_years: float,
        volatility: float
    ) -> float:
        """
        Calculate gamma (convexity).
        
        Gamma measures the curvature of the payoff function.
        For prediction markets:
        - High gamma at price extremes (tails) relative to position size
        - The payoff/cost ratio is highest for tail positions
        
        Formula based on binary option gamma:
        Gamma ∝ φ(d2) / (S * σ * √T)
        
        But for our purposes, we measure payoff convexity differently.
        """
        # Payoff-based convexity measure
        # At price p, buying costs p, pays 1 if YES, 0 if NO
        # Gain = 1 - p, Loss = p
        # Convexity = (1-p) / p = gain/loss ratio - 1
        
        if price <= 0 or price >= 1:
            return 0.0
        
        # Normalize by position size (how much gain per unit of risk)
        gain_loss_ratio = (1 - price) / price
        
        # Gamma peaks at low prices (high convexity)
        # Scale to reasonable range [0, 10]
        gamma = min(gain_loss_ratio - 1, 10.0)
        gamma = max(gamma, 0.0)
        
        return gamma
    
    def _calculate_theta(
        self,
        price: float,
        time_years: float,
        volatility: float
    ) -> float:
        """
        Calculate theta (time decay per day).
        
        For prediction markets, theta represents expected value decay
        as the market approaches resolution:
        
        - Tail positions (low price): Tend to decay toward 0
        - Favorite positions (high price): Tend to stay stable
        - Mid-range positions: Decay toward expected outcome
        
        Returns negative values for positions expected to lose value.
        """
        if time_years <= 0:
            return 0.0
        
        # Expected decay depends on distance from resolution
        # and the "pull" toward the final outcome
        
        # For tail positions (price < 0.2), theta is negative
        # because most tails resolve to 0
        
        # Model: theta ∝ -(price * (1-price)) / time_remaining
        # This captures that uncertainty (price*(1-price)) decays over time
        
        uncertainty = price * (1 - price)  # Maximum at 0.5
        
        # Normalize to daily decay
        daily_decay = -uncertainty / (time_years * 365)
        
        # Scale by volatility (higher vol = more rapid convergence)
        theta = daily_decay * volatility
        
        return theta
    
    def _calculate_vega(
        self,
        price: float,
        time_years: float,
        volatility: float
    ) -> float:
        """
        Calculate vega (volatility sensitivity).
        
        Vega measures how much the position value changes with
        changes in implied volatility.
        
        For tail positions:
        - Higher volatility = more chance of a big move = GOOD
        - So vega is positive for tail positions
        
        For favorites:
        - Higher volatility = more chance of upset = BAD
        - So vega is negative for favorites
        """
        if time_years <= 0:
            return 0.0
        
        # Vega is highest at-the-money (price = 0.5)
        # and depends on time remaining
        
        uncertainty = price * (1 - price)  # 0 at extremes, 0.25 at 0.5
        
        # For tails (price < 0.5): Vega is positive (vol helps)
        # For favorites (price > 0.5): Vega is negative (vol hurts)
        direction = 1 if price < 0.5 else -1
        
        # Scale by time (more time = more exposure to vol changes)
        vega = direction * uncertainty * math.sqrt(time_years) * 4
        
        return vega
    
    def calculate_theta_decay(
        self,
        current_price: float,
        time_to_resolution_days: float,
        price_at_purchase: float,
        days_held: int
    ) -> float:
        """
        Calculate expected time decay (negative bleed) for a position.
        
        This measures how much value we expect to lose due to time decay,
        which is the "cost" of holding a tail position.
        
        Args:
            current_price: Current market price
            time_to_resolution_days: Days until resolution
            price_at_purchase: Price when position was entered
            days_held: Days the position has been held
            
        Returns:
            Expected daily decay rate (negative = losing value)
        """
        if time_to_resolution_days <= 0:
            return 0.0
        
        # Calculate actual decay experienced
        actual_decay = (current_price - price_at_purchase) / days_held if days_held > 0 else 0
        
        # Calculate expected future decay
        greeks = self.calculate_greeks(current_price, time_to_resolution_days)
        expected_daily_decay = greeks.theta
        
        # Blend actual and expected
        if days_held >= 3:
            # Give more weight to actual decay with more data
            weight_actual = min(days_held / 10, 0.7)
            blended_decay = actual_decay * weight_actual + expected_daily_decay * (1 - weight_actual)
        else:
            blended_decay = expected_daily_decay
        
        return blended_decay
    
    def calculate_convexity(
        self,
        current_price: float,
        position_size: float
    ) -> ConvexityMetrics:
        """
        Calculate convexity metrics for a position.
        
        Convexity is the key to tail risk strategies:
        - Measure payoff asymmetry (how much more upside than downside)
        - Determine break-even probability
        - Calculate optimal position size
        
        Args:
            current_price: Current market price (0-1)
            position_size: Dollar amount invested
            
        Returns:
            ConvexityMetrics with full analysis
        """
        # Ensure valid price
        current_price = max(0.001, min(0.999, current_price))
        
        # Basic payoff analysis
        max_loss = position_size  # Lose entire position if NO
        max_gain = position_size * ((1 - current_price) / current_price)  # Profit if YES
        
        gain_loss_ratio = max_gain / max_loss if max_loss > 0 else 0
        
        # Convexity ratio: how much the payoff accelerates
        # At low prices, this is very high (small cost, large payoff)
        convexity_ratio = self._calculate_gamma(current_price, 0.1, 0.5)
        
        # Optionality value: value of the non-linear payoff structure
        # This is the "premium" you'd pay for the asymmetry
        # Approximated as: (gain_loss_ratio - 1) * position_size * probability_weight
        probability_weight = current_price  # Weight by probability of winning
        optionality_value = (gain_loss_ratio - 1) * position_size * probability_weight * 0.5
        
        # Break-even probability: what win rate makes this profitable
        # EV = P(win) * max_gain - P(lose) * max_loss >= 0
        # P(win) * max_gain >= (1 - P(win)) * max_loss
        # P(win) >= max_loss / (max_gain + max_loss)
        breakeven_probability = max_loss / (max_gain + max_loss) if (max_gain + max_loss) > 0 else 0.5
        
        # Expected value (using current price as probability estimate)
        ev_win = current_price * max_gain
        ev_loss = (1 - current_price) * max_loss
        expected_value = ev_win - ev_loss
        
        # Kelly optimal fraction
        # f* = (p * b - q) / b where b = gain/loss odds
        # For binary: f* = p - q/b = p - (1-p)/(max_gain/max_loss)
        p = current_price
        q = 1 - current_price
        b = max_gain / max_loss if max_loss > 0 else 1
        
        kelly = (p * b - q) / b if b > 0 else 0
        kelly = max(0, min(1, kelly))  # Clamp to [0, 1]
        
        return ConvexityMetrics(
            convexity_ratio=convexity_ratio,
            optionality_value=optionality_value,
            breakeven_probability=breakeven_probability,
            max_loss=max_loss,
            max_gain=max_gain,
            gain_loss_ratio=gain_loss_ratio,
            expected_value=expected_value,
            kelly_optimal_fraction=kelly
        )
    
    def is_high_convexity(
        self,
        current_price: float,
        min_gain_loss_ratio: float = 5.0
    ) -> bool:
        """
        Check if a position has high convexity (suitable for tail risk strategy).
        
        Args:
            current_price: Current market price
            min_gain_loss_ratio: Minimum gain/loss ratio to qualify
            
        Returns:
            True if high convexity (good for tail bets)
        """
        if current_price <= 0 or current_price >= 1:
            return False
        
        gain_loss_ratio = (1 - current_price) / current_price
        return gain_loss_ratio >= min_gain_loss_ratio
    
    def optimal_tail_price_range(
        self,
        min_optionality: float = 5.0,
        max_probability: float = 0.20
    ) -> tuple[float, float]:
        """
        Calculate the optimal price range for tail positions.
        
        Args:
            min_optionality: Minimum gain/loss ratio required
            max_probability: Maximum price (probability) for tails
            
        Returns:
            Tuple of (min_price, max_price) for tail positions
        """
        # At price p, gain/loss = (1-p)/p
        # (1-p)/p >= min_optionality
        # 1-p >= min_optionality * p
        # 1 >= p * (1 + min_optionality)
        # p <= 1 / (1 + min_optionality)
        
        max_price_for_optionality = 1 / (1 + min_optionality)
        
        # Also cap at max_probability
        max_price = min(max_price_for_optionality, max_probability)
        
        # Minimum price to avoid very low liquidity
        min_price = 0.01
        
        return (min_price, max_price)
