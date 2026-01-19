"""
Closing Line Value (CLV) tracker.

Tracks entry price vs closing line to measure betting skill and
adjust probability estimates.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class CLVMetrics:
    """CLV metrics for a bet or strategy."""
    
    clv: float
    """Closing Line Value: (closing_price - entry_price) / entry_price."""
    
    entry_price: Decimal
    """Entry price."""
    
    closing_price: Decimal
    """Closing line price (final market price before resolution)."""
    
    is_positive: bool
    """Whether CLV is positive (good)."""
    
    clv_percentage: float
    """CLV as percentage."""


class CLVTracker:
    """Track Closing Line Value (CLV) for bets.
    
    CLV measures betting skill: positive CLV means you got better
    odds than the closing line (sharp money).
    """
    
    def __init__(self, config: KellyConfig):
        """Initialize CLV tracker.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self._bet_clv: dict[str, CLVMetrics] = {}
        """CLV metrics by bet_id."""
        self._strategy_clv: dict[str, list[float]] = defaultdict(list)
        """Historical CLV by strategy."""
    
    def record_entry(
        self,
        bet_id: str,
        entry_price: Decimal,
        strategy_name: Optional[str] = None,
    ) -> None:
        """Record bet entry for CLV tracking.
        
        Args:
            bet_id: Unique bet identifier.
            entry_price: Entry price.
            strategy_name: Optional strategy name.
        """
        self._bet_clv[bet_id] = CLVMetrics(
            clv=0.0,
            entry_price=entry_price,
            closing_price=entry_price,  # Will be updated when closing line is known
            is_positive=False,
            clv_percentage=0.0,
        )
        logger.debug("clv_entry_recorded", bet_id=bet_id, entry_price=entry_price)
    
    def update_closing_line(
        self,
        bet_id: str,
        closing_price: Decimal,
        strategy_name: Optional[str] = None,
    ) -> Optional[CLVMetrics]:
        """Update closing line and calculate CLV.
        
        Args:
            bet_id: Bet identifier.
            closing_price: Closing line price.
            strategy_name: Optional strategy name.
        
        Returns:
            CLV metrics if bet was tracked, None otherwise.
        """
        if bet_id not in self._bet_clv:
            logger.warning("clv_bet_not_found", bet_id=bet_id)
            return None
        
        metrics = self._bet_clv[bet_id]
        metrics.closing_price = closing_price
        
        # Calculate CLV
        if metrics.entry_price > 0:
            clv = float((closing_price - metrics.entry_price) / metrics.entry_price)
            metrics.clv = clv
            metrics.is_positive = clv > 0
            metrics.clv_percentage = clv * 100.0
        else:
            metrics.clv = 0.0
            metrics.is_positive = False
            metrics.clv_percentage = 0.0
        
        # Track by strategy
        if strategy_name:
            self._strategy_clv[strategy_name].append(metrics.clv)
            # Keep only recent CLV (last 100 bets)
            if len(self._strategy_clv[strategy_name]) > 100:
                self._strategy_clv[strategy_name] = self._strategy_clv[strategy_name][-100:]
        
        logger.info(
            "clv_calculated",
            bet_id=bet_id,
            entry_price=metrics.entry_price,
            closing_price=closing_price,
            clv=metrics.clv,
            clv_percentage=metrics.clv_percentage,
            is_positive=metrics.is_positive,
        )
        
        return metrics
    
    def get_clv(self, bet_id: str) -> Optional[CLVMetrics]:
        """Get CLV metrics for a bet.
        
        Args:
            bet_id: Bet identifier.
        
        Returns:
            CLV metrics or None if not found.
        """
        return self._bet_clv.get(bet_id)
    
    def get_strategy_avg_clv(self, strategy_name: str) -> float:
        """Get average CLV for a strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Average CLV (0.0 if no data).
        """
        clv_history = self._strategy_clv.get(strategy_name, [])
        if not clv_history:
            return 0.0
        
        return float(np.mean(clv_history))
    
    def adjust_probability_for_clv(
        self,
        probability: float,
        entry_price: Decimal,
        current_price: Decimal,
        strategy_name: Optional[str] = None,
    ) -> float:
        """Adjust probability estimate based on CLV.
        
        If strategy has positive CLV, trust its probabilities more.
        If negative CLV, be more conservative.
        
        Args:
            probability: Original probability estimate.
            strategy_name: Strategy name.
            entry_price: Entry price.
            current_price: Current market price.
        
        Returns:
            Adjusted probability.
        """
        if strategy_name:
            avg_clv = self.get_strategy_avg_clv(strategy_name)
        else:
            # Use current CLV if available
            clv = float((current_price - entry_price) / entry_price) if entry_price > 0 else 0.0
            avg_clv = clv
        
        # Adjust probability based on CLV
        # Positive CLV: increase confidence (move probability towards strategy estimate)
        # Negative CLV: decrease confidence (move probability towards market price)
        if avg_clv > 0.05:  # Strong positive CLV (>5%)
            # Trust strategy more
            adjustment = min(0.1, avg_clv)  # Cap adjustment at 10%
            adjusted_prob = probability + adjustment
        elif avg_clv < -0.05:  # Strong negative CLV (<-5%)
            # Trust strategy less, move towards market
            market_prob = float(current_price)
            adjustment = abs(avg_clv) * 0.5
            adjusted_prob = probability * (1 - adjustment) + market_prob * adjustment
        else:
            # Neutral CLV, no adjustment
            adjusted_prob = probability
        
        # Clamp to valid range
        adjusted_prob = max(0.0, min(1.0, adjusted_prob))
        
        logger.debug(
            "probability_adjusted_for_clv",
            strategy_name=strategy_name,
            original_probability=probability,
            adjusted_probability=adjusted_prob,
            avg_clv=avg_clv,
        )
        
        return adjusted_prob
