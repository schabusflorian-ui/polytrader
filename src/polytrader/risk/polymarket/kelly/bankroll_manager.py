"""
Bankroll manager for Kelly bet sizing.

Tracks Kelly number, bankroll growth, and adjusts sizing based on
bankroll stage.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class BankrollMetrics:
    """Bankroll growth metrics."""
    
    current_equity: Decimal
    """Current account equity."""
    
    peak_equity: Decimal
    """Peak equity (all-time high)."""
    
    kelly_number: float
    """Kelly number: optimal bankroll fraction.
    
    This is the fraction of bankroll that should be allocated
    according to Kelly criterion.
    """
    
    kelly_optimal_growth: float
    """Expected growth rate with Kelly sizing."""
    
    actual_growth_rate: float
    """Actual growth rate (realized)."""
    
    growth_efficiency: float
    """Growth efficiency: actual / optimal [0.0, 1.0]."""
    
    bankroll_stage: str
    """Bankroll stage: 'small', 'medium', 'large'."""


class BankrollManager:
    """Manage bankroll growth and Kelly number tracking.
    
    Tracks:
    - Kelly number (optimal bankroll fraction)
    - Bankroll growth vs Kelly-optimal growth
    - Bankroll stage (affects sizing)
    - Rebalancing triggers
    """
    
    def __init__(self, config: KellyConfig):
        """Initialize bankroll manager.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self._equity_history: list[tuple[datetime, Decimal]] = []
        self._peak_equity: Optional[Decimal] = None
        self._initial_equity: Optional[Decimal] = None
        self._kelly_number_history: list[tuple[datetime, float]] = []
    
    def update_equity(self, equity: Decimal) -> None:
        """Update current equity.
        
        Args:
            equity: Current account equity.
        """
        now = datetime.now(timezone.utc)
        self._equity_history.append((now, equity))
        
        # Keep only recent history (last 1000 updates)
        if len(self._equity_history) > 1000:
            self._equity_history = self._equity_history[-1000:]
        
        # Update peak equity
        if self._peak_equity is None or equity > self._peak_equity:
            self._peak_equity = equity
        
        # Set initial equity if not set
        if self._initial_equity is None:
            self._initial_equity = equity
        
        logger.debug("equity_updated", equity=equity, peak_equity=self._peak_equity)
    
    def calculate_kelly_number(
        self,
        total_kelly_fraction: float,
        current_equity: Decimal,
    ) -> float:
        """Calculate Kelly number (optimal bankroll fraction).
        
        Kelly number is the sum of all active Kelly fractions.
        It should ideally be close to the optimal allocation.
        
        Args:
            total_kelly_fraction: Sum of all active Kelly fractions.
            current_equity: Current account equity.
        
        Returns:
            Kelly number.
        """
        # Kelly number is simply the total fraction allocated
        kelly_number = total_kelly_fraction
        
        # Track history
        now = datetime.now(timezone.utc)
        self._kelly_number_history.append((now, kelly_number))
        if len(self._kelly_number_history) > 1000:
            self._kelly_number_history = self._kelly_number_history[-1000:]
        
        return kelly_number
    
    def calculate_bankroll_metrics(
        self,
        current_equity: Decimal,
        total_kelly_fraction: float,
    ) -> BankrollMetrics:
        """Calculate comprehensive bankroll metrics.
        
        Args:
            current_equity: Current account equity.
            total_kelly_fraction: Total Kelly fraction allocated.
        
        Returns:
            Bankroll metrics.
        """
        # Update equity
        self.update_equity(current_equity)
        
        # Calculate Kelly number
        kelly_number = self.calculate_kelly_number(total_kelly_fraction, current_equity)
        
        # Calculate growth rates
        if self._initial_equity and self._initial_equity > 0:
            if len(self._equity_history) > 1:
                time_elapsed = (datetime.now(timezone.utc) - self._equity_history[0][0]).total_seconds() / 86400  # days
                if time_elapsed > 0.001:  # At least 1.44 minutes to avoid division issues
                    # Convert to float for power operation
                    equity_ratio = float(current_equity / self._initial_equity)
                    actual_growth_rate = float(equity_ratio ** (1.0 / time_elapsed) - 1.0)
                else:
                    # For very short time periods, use simple percentage change
                    actual_growth_rate = float((current_equity - self._initial_equity) / self._initial_equity)
            else:
                # No history yet, use simple percentage change
                actual_growth_rate = float((current_equity - self._initial_equity) / self._initial_equity) if self._initial_equity > 0 else 0.0
        else:
            actual_growth_rate = 0.0
        
        # Estimate Kelly-optimal growth (simplified)
        # Kelly optimal growth ≈ sum of (fraction * edge) for all bets
        kelly_optimal_growth = kelly_number * 0.1  # Rough estimate (10% edge assumption)
        
        # Growth efficiency
        if kelly_optimal_growth > 0:
            growth_efficiency = min(1.0, actual_growth_rate / kelly_optimal_growth)
        else:
            growth_efficiency = 0.0
        
        # Determine bankroll stage
        if self._initial_equity:
            equity_multiple = float(current_equity / self._initial_equity)
            if equity_multiple < 1.5:
                stage = "small"
            elif equity_multiple < 5.0:
                stage = "medium"
            else:
                stage = "large"
        else:
            stage = "small"
        
        return BankrollMetrics(
            current_equity=current_equity,
            peak_equity=self._peak_equity or current_equity,
            kelly_number=kelly_number,
            kelly_optimal_growth=kelly_optimal_growth,
            actual_growth_rate=actual_growth_rate,
            growth_efficiency=growth_efficiency,
            bankroll_stage=stage,
        )
    
    def get_stage_adjustment(self, stage: str) -> float:
        """Get Kelly adjustment factor for bankroll stage.
        
        Different stages may require different sizing:
        - small: More aggressive (grow faster)
        - medium: Balanced
        - large: More conservative (preserve capital)
        
        Args:
            stage: Bankroll stage.
        
        Returns:
            Adjustment factor.
        """
        adjustments = {
            "small": 1.1,  # 10% more aggressive
            "medium": 1.0,  # No adjustment
            "large": 0.9,  # 10% more conservative
        }
        
        return adjustments.get(stage, 1.0)
    
    def should_rebalance(
        self,
        current_kelly_number: float,
        previous_kelly_number: float,
        threshold: float = 0.05,
    ) -> bool:
        """Determine if rebalancing is needed.
        
        Rebalance if Kelly number has drifted significantly.
        
        Args:
            current_kelly_number: Current Kelly number.
            previous_kelly_number: Previous Kelly number.
            threshold: Drift threshold (default 5%).
        
        Returns:
            True if rebalancing is needed.
        """
        if previous_kelly_number == 0:
            return False
        
        drift = abs(current_kelly_number - previous_kelly_number) / previous_kelly_number
        return drift > threshold
