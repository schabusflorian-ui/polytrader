"""
Strategy Portfolio Context Enhancement.

Provides strategies with portfolio state awareness and allocation feedback
to enable adaptive behavior and self-regulation.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class PortfolioState:
    """Current portfolio state for strategy context.
    
    Provides strategies with visibility into current portfolio allocations,
    enabling them to self-regulate and adapt to portfolio conditions.
    """
    
    # Category exposures
    category_exposure: dict[str, float]  # category -> exposure % (0.0 to 1.0)
    category_limits: dict[str, float]  # category -> max allowed % (e.g., 0.40)
    
    # Overall portfolio
    total_exposure: float  # Total portfolio exposure (0.0 to 1.0)
    n_positions: int  # Number of active positions
    
    # Risk metrics
    portfolio_variance: Optional[float] = None
    portfolio_sharpe: Optional[float] = None
    max_drawdown: Optional[float] = None
    
    # Recent rebalancing
    days_since_rebalance: Optional[int] = None
    last_rebalance_reason: Optional[str] = None
    
    def is_category_near_limit(self, category: str, threshold: float = 0.9) -> bool:
        """Check if category is near its limit.
        
        Args:
            category: Category name.
            threshold: Threshold as fraction of limit (0.9 = 90% of limit).
        
        Returns:
            True if category exposure > threshold * limit.
        """
        current = self.category_exposure.get(category, 0.0)
        limit = self.category_limits.get(category, 1.0)
        return current > (threshold * limit)
    
    def category_room_available(self, category: str) -> float:
        """Calculate room available in category.
        
        Args:
            category: Category name.
        
        Returns:
            Remaining room as fraction (0.0 to 1.0).
        """
        current = self.category_exposure.get(category, 0.0)
        limit = self.category_limits.get(category, 1.0)
        return max(0.0, limit - current)


@dataclass
class AllocationFeedback:
    """Feedback about how allocation changed from signal to final order.
    
    Helps strategies understand which signals get allocated and why,
    enabling adaptive threshold adjustment.
    """
    
    strategy_name: str
    signal_id: str
    market_id: str
    category: str
    timestamp: datetime
    
    # Original signal
    signal_confidence: float
    signal_suggested_size: Optional[Decimal] = None
    
    # Kelly adjustment
    kelly_fraction: float = 0.0
    kelly_size: Decimal = Decimal(0)
    kelly_was_constraint: bool = False
    
    # HRP adjustment
    hrp_weight: float = 0.0
    hrp_size: Decimal = Decimal(0)
    hrp_was_constraint: bool = False
    
    # Final
    final_size: Decimal = Decimal(0)
    reduction_pct: float = 0.0  # How much was reduced
    
    # Reasoning
    constraint_reason: str = "none"  # "hrp_category_limit", "kelly_edge_low", etc.
    was_allocated: bool = True  # False if signal rejected entirely


class StrategyFeedbackManager:
    """Manages feedback to strategies about allocations.
    
    Tracks how strategies' signals are allocated and provides feedback
    to enable adaptive behavior.
    """
    
    def __init__(self, feedback_window_days: int = 7):
        """Initialize feedback manager.
        
        Args:
            feedback_window_days: Days of feedback history to maintain.
        """
        self.feedback_window_days = feedback_window_days
        self.feedback_history: dict[str, list[AllocationFeedback]] = defaultdict(list)
    
    def record_allocation(
        self,
        strategy_name: str,
        signal,
        allocation,
        constraint_reason: str = "none",
    ):
        """Record how a signal was allocated.
        
        Args:
            strategy_name: Name of strategy that generated signal.
            signal: Original signal.
            allocation: Final allocation (or None if rejected).
            constraint_reason: Why allocation was constrained.
        """
        if allocation is None:
            # Signal was rejected
            feedback = AllocationFeedback(
                strategy_name=strategy_name,
                signal_id=signal.id if hasattr(signal, 'id') else "unknown",
                market_id=signal.market_id,
                category=getattr(signal, 'category', 'unknown'),
                timestamp=datetime.now(timezone.utc),
                signal_confidence=signal.confidence if hasattr(signal, 'confidence') else 0.0,
                was_allocated=False,
                constraint_reason=constraint_reason,
            )
        else:
            # Signal was allocated
            reduction_pct = 0.0
            if hasattr(signal, 'suggested_size') and signal.suggested_size:
                reduction_pct = float(
                    (signal.suggested_size - allocation.size) / signal.suggested_size
                )
            
            feedback = AllocationFeedback(
                strategy_name=strategy_name,
                signal_id=signal.id if hasattr(signal, 'id') else "unknown",
                market_id=signal.market_id,
                category=getattr(allocation, 'category', 'unknown'),
                timestamp=datetime.now(timezone.utc),
                signal_confidence=signal.confidence if hasattr(signal, 'confidence') else 0.0,
                kelly_fraction=getattr(allocation, 'kelly_fraction', 0.0),
                kelly_size=getattr(allocation, 'kelly_size', Decimal(0)),
                hrp_weight=getattr(allocation, 'hrp_weight', 0.0),
                hrp_size=getattr(allocation, 'hrp_size', Decimal(0)),
                final_size=allocation.size,
                reduction_pct=reduction_pct,
                constraint_reason=constraint_reason,
                was_allocated=True,
            )
        
        self.feedback_history[strategy_name].append(feedback)
        
        # Cleanup old feedback
        self._cleanup_old_feedback(strategy_name)
    
    def _cleanup_old_feedback(self, strategy_name: str):
        """Remove feedback older than window."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.feedback_window_days)
        self.feedback_history[strategy_name] = [
            f for f in self.feedback_history[strategy_name]
            if f.timestamp > cutoff
        ]
    
    def get_strategy_feedback(self, strategy_name: str) -> dict:
        """Get aggregated feedback for a strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Dictionary of feedback metrics.
        """
        recent = self.feedback_history[strategy_name]
        
        if not recent:
            return {
                'n_signals': 0,
                'allocation_rate': 0.0,
                'avg_reduction_pct': 0.0,
                'hrp_constraint_rate': 0.0,
                'kelly_constraint_rate': 0.0,
                'top_constraint_reasons': [],
                'category_allocation_rates': {},
            }
        
        # Aggregate metrics
        allocated = [f for f in recent if f.was_allocated]
        
        allocation_rate = len(allocated) / len(recent)
        avg_reduction = (
            sum(f.reduction_pct for f in allocated) / len(allocated)
            if allocated else 0.0
        )
        
        hrp_constraint_rate = (
            sum(f.hrp_was_constraint for f in allocated) / len(allocated)
            if allocated else 0.0
        )
        
        kelly_constraint_rate = (
            sum(f.kelly_was_constraint for f in allocated) / len(allocated)
            if allocated else 0.0
        )
        
        # Most common constraint reasons
        constraint_reasons = Counter([f.constraint_reason for f in recent])
        
        # Allocation rates by category
        category_signals = defaultdict(int)
        category_allocated = defaultdict(int)
        for f in recent:
            category_signals[f.category] += 1
            if f.was_allocated:
                category_allocated[f.category] += 1
        
        category_allocation_rates = {
            cat: (category_allocated[cat] / count if count > 0 else 0.0)
            for cat, count in category_signals.items()
        }
        
        return {
            'n_signals': len(recent),
            'allocation_rate': allocation_rate,
            'avg_reduction_pct': avg_reduction,
            'hrp_constraint_rate': hrp_constraint_rate,
            'kelly_constraint_rate': kelly_constraint_rate,
            'top_constraint_reasons': constraint_reasons.most_common(3),
            'category_allocation_rates': category_allocation_rates,
            'recent_signals': recent[-5:],  # Last 5 for inspection
        }
    
    def should_adjust_strategy(self, strategy_name: str) -> tuple[bool, str]:
        """Determine if strategy should adjust based on feedback.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Tuple of (should_adjust, reason).
        """
        feedback = self.get_strategy_feedback(strategy_name)
        
        if feedback['n_signals'] < 10:
            # Not enough data
            return (False, "insufficient_data")
        
        # If allocation rate very low (< 30%)
        if feedback['allocation_rate'] < 0.30:
            # Strategy generating signals that rarely get allocated
            top_reason = feedback['top_constraint_reasons'][0][0] if feedback['top_constraint_reasons'] else "unknown"
            return (True, f"low_allocation_rate_{top_reason}")
        
        # If HRP constrains frequently (> 70%)
        if feedback['hrp_constraint_rate'] > 0.70:
            # Strategy generating signals in crowded categories
            return (True, "frequent_hrp_constraint")
        
        # If Kelly constrains frequently (> 70%)
        if feedback['kelly_constraint_rate'] > 0.70:
            # Strategy generating low-edge signals
            return (True, "frequent_kelly_constraint")
        
        # No adjustment needed
        return (False, "performing_well")


# Global instances
feedback_manager = StrategyFeedbackManager()


def get_portfolio_state_from_positions(
    positions: list,
    category_limits: Optional[dict[str, float]] = None,
) -> PortfolioState:
    """Create PortfolioState from current positions.
    
    Args:
        positions: List of active positions.
        category_limits: Optional category limits dict.
    
    Returns:
        PortfolioState object.
    """
    if not positions:
        return PortfolioState(
            category_exposure={},
            category_limits=category_limits or {},
            total_exposure=0.0,
            n_positions=0,
        )
    
    # Calculate total value
    # Note: PositionModel uses 'quantity' not 'size'
    total_value = sum(float(getattr(p, 'quantity', 0) or 0) for p in positions)

    # Calculate category exposures
    category_exposure = {}
    category_sizes = defaultdict(float)

    for p in positions:
        cat = getattr(p, 'category', 'unknown')
        category_sizes[cat] += float(getattr(p, 'quantity', 0) or 0)
    
    if total_value > 0:
        category_exposure = {
            cat: size / total_value
            for cat, size in category_sizes.items()
        }
    
    return PortfolioState(
        category_exposure=category_exposure,
        category_limits=category_limits or {},
        total_exposure=min(1.0, total_value / 10000),  # Assume $10k bankroll
        n_positions=len(positions),
    )
