"""
Data models for Kelly bet sizing engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from polytrader.risk.polymarket.edge_estimation_models import EdgeEstimate


@dataclass
class ActiveBet:
    """Represents an active bet in the portfolio.
    
    Tracks all information needed for Kelly optimization including
    calibrated probabilities, uncertainty, and current allocation.
    """

    bet_id: str
    """Unique identifier (market_id + outcome_id)."""
    
    market_id: str
    """Market ID."""
    
    outcome_id: str
    """Outcome ID."""
    
    entry_price: Decimal
    """Entry price of the bet."""
    
    calibrated_probability: float
    """Calibrated win probability [0.0, 1.0]."""
    
    uncertainty: float
    """Uncertainty in probability estimate (σ_p) [0.0, 1.0]."""
    
    expected_payoff: float
    """Expected payoff ratio (b in Kelly formula)."""
    
    current_fraction: float
    """Current Kelly fraction allocated to this bet [0.0, 1.0]."""
    
    entry_time: datetime
    """When this bet was entered."""
    
    settlement_time: Optional[datetime] = None
    """Expected or actual settlement time."""
    
    strategy_confidence: float = 1.0
    """Strategy confidence score [0.0, 1.0]."""
    
    category: Optional[str] = None
    """Market category for correlation estimation."""
    
    strategy_name: Optional[str] = None
    """Strategy/source that generated this bet (e.g. tail_risk_optionality). Used for strategy-level caps."""
    
    edge_estimate: Optional["EdgeEstimate"] = None
    """Edge estimate from Agent 10 (if available)."""
    
    def calculate_edge(self) -> float:
        """Calculate the edge (expected value) of this bet.
        
        For binary bets: edge = p - entry_price
        
        Returns:
            Edge as a float (can be negative if no edge).
        """
        return float(self.calibrated_probability) - float(self.entry_price)
    
    def calculate_kelly_fraction(self, transaction_cost_rate: float = 0.0) -> float:
        """Calculate the full Kelly fraction for this bet.

        For binary bets (pay c, receive 1 on win, 0 on loss):
            b = (1-c)/c  (payoff ratio)
            f* = (p*b - q) / b = (p - c) / (1 - c)

        With transaction costs subtracted from edge:
            f* = (p - c - fee) / (1 - c)

        Args:
            transaction_cost_rate: Transaction cost rate [0.0, 1.0].

        Returns:
            Kelly fraction [0.0, 1.0]. Returns 0.0 if no edge after fees.
        """
        edge = self.calculate_edge()

        # Adjust edge for transaction costs
        edge_after_fees = edge - transaction_cost_rate

        if edge_after_fees <= 0:
            return 0.0  # No edge after fees

        price = float(self.entry_price)
        if price <= 0 or price >= 1.0:
            return 0.0  # No valid bet at price 0 or >= 1

        # Kelly fraction = edge / (1 - price) for binary prediction market bets
        return max(0.0, min(1.0, edge_after_fees / (1.0 - price)))
    
    def calculate_edge_after_fees(self, transaction_cost_rate: float) -> float:
        """Calculate edge after transaction costs.
        
        Args:
            transaction_cost_rate: Transaction cost rate [0.0, 1.0].
        
        Returns:
            Edge after fees (can be negative).
        """
        edge = self.calculate_edge()
        return edge - transaction_cost_rate


@dataclass
class CorrelationMatrix:
    """Correlation matrix for active bets.
    
    Maintains pairwise correlations between bets and handles
    time-based decay.
    """

    bet_ids: list[str]
    """List of bet IDs in order of matrix rows/columns."""
    
    matrix: np.ndarray
    """Correlation matrix (symmetric, values in [-1, 1])."""
    
    last_updated: datetime
    """When this matrix was last updated."""
    
    decay_factor: float = 0.95
    """Decay factor per hour for time-based correlation decay."""
    
    _bet_id_index: dict[str, int] = field(default_factory=dict, repr=False)
    """O(1) lookup from bet_id to matrix index. Built in __post_init__."""

    def __post_init__(self) -> None:
        """Validate matrix dimensions and build index."""
        n = len(self.bet_ids)
        # Allow empty matrix (0x0) for empty bet list
        if n == 0:
            if self.matrix.size != 0 and self.matrix.shape != (0, 0):
                raise ValueError(
                    f"Matrix shape {self.matrix.shape} does not match "
                    f"empty bet list (expected 0x0)"
                )
        elif self.matrix.shape != (n, n):
            raise ValueError(
                f"Matrix shape {self.matrix.shape} does not match "
                f"number of bets {n}"
            )

        # Ensure matrix is symmetric
        if not np.allclose(self.matrix, self.matrix.T):
            raise ValueError("Correlation matrix must be symmetric")

        # Ensure diagonal is 1.0
        # Note: np.fill_diagonal requires at least 2-d array, so handle 1x1 case
        if self.matrix.shape == (1, 1):
            self.matrix[0, 0] = 1.0
        elif self.matrix.ndim >= 2:
            np.fill_diagonal(self.matrix, 1.0)

        # Build O(1) lookup index (replaces list.index() which is O(n))
        self._bet_id_index = {bid: idx for idx, bid in enumerate(self.bet_ids)}

    def get_correlation(self, bet_id_1: str, bet_id_2: str) -> float:
        """Get correlation between two bets.

        Args:
            bet_id_1: First bet ID.
            bet_id_2: Second bet ID.

        Returns:
            Correlation coefficient [-1.0, 1.0].
        """
        i = self._bet_id_index.get(bet_id_1)
        j = self._bet_id_index.get(bet_id_2)
        if i is None or j is None:
            return 0.0  # Default to uncorrelated if not in matrix
        return float(self.matrix[i, j])
    
    def apply_time_decay(self, hours_elapsed: float) -> None:
        """Apply time-based decay to correlations.
        
        Correlations decay exponentially over time as bets become
        less related (e.g., different events, different timeframes).
        
        Args:
            hours_elapsed: Hours since last update.
        """
        if hours_elapsed <= 0:
            return
        
        # Decay factor: corr(t) = corr(0) * decay_factor^hours
        decay = self.decay_factor ** hours_elapsed
        
        # Apply decay to off-diagonal elements
        # Diagonal stays at 1.0 (self-correlation)
        mask = ~np.eye(len(self.bet_ids), dtype=bool)
        self.matrix[mask] *= decay
        
        # Ensure values stay in valid range
        self.matrix = np.clip(self.matrix, -1.0, 1.0)
    
    def to_covariance(self, variances: np.ndarray) -> np.ndarray:
        """Convert correlation matrix to covariance matrix.
        
        Args:
            variances: Variance vector for each bet.
        
        Returns:
            Covariance matrix.
        """
        std_devs = np.sqrt(variances)
        return np.outer(std_devs, std_devs) * self.matrix
