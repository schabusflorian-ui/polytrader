"""
Barbell Portfolio Constructor - Universa-Style Portfolio Construction.

Implements Nassim Taleb's barbell strategy for prediction markets:
- One end: Small positions in high-convexity tail bets (optionality)
- Other end: Larger positions in high-probability income plays (safety)
- Nothing in the middle (low optionality zone)

Key Principles:
1. Tail allocation (10-20%): Small bets on unlikely outcomes with high payoffs
2. Income allocation (80-90%): Safe bets on likely outcomes for steady returns
3. Avoid the middle: Moderate-probability outcomes have poor risk/reward

This construction:
- Limits downside (income leg provides stability)
- Maintains upside (tail leg provides optionality)
- Benefits from volatility (convexity in tail positions)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from polytrader.analytics.options_analogs.greeks_calculator import (
    GreeksCalculator,
    ConvexityMetrics,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PositionType(str, Enum):
    """Types of positions in the barbell."""
    TAIL = "tail"  # High convexity, low probability
    INCOME = "income"  # High probability, low convexity
    MIDDLE = "middle"  # Moderate probability (avoid)


@dataclass
class Signal:
    """Trading signal (simplified for barbell construction)."""
    market_id: str
    outcome_id: str
    direction: str  # "YES" or "NO"
    probability: float  # Model probability
    market_price: float  # Current market price
    edge: float  # Expected edge
    confidence: float  # Signal confidence
    category: str = ""


@dataclass
class Position:
    """Existing position (simplified)."""
    market_id: str
    outcome_id: str
    direction: str
    size: float  # Dollar amount
    entry_price: float
    current_price: float
    unrealized_pnl: float = 0.0


@dataclass
class BarbellAllocation:
    """
    Barbell portfolio allocation result.
    
    Describes the optimal allocation between tail and income positions,
    with all relevant metrics for monitoring.
    """
    # Allocation percentages
    tail_allocation: float  # % of capital to tail bets (typically 10-20%)
    income_allocation: float  # % of capital to income plays (typically 80-90%)
    middle_allocation: float  # Should be ~0 (avoid middle)
    
    # Position lists
    tail_positions: List[Signal] = field(default_factory=list)
    income_positions: List[Signal] = field(default_factory=list)
    
    # Sizing
    tail_position_sizes: dict = field(default_factory=dict)  # market_id -> size
    income_position_sizes: dict = field(default_factory=dict)  # market_id -> size
    
    # Expected returns
    expected_bleed: float = 0.0  # Expected theta decay from tail positions
    expected_income: float = 0.0  # Expected income from income leg
    net_expected_return: float = 0.0
    
    # Optionality
    tail_optionality_value: float = 0.0  # Potential upside from tail hits
    total_convexity: float = 0.0  # Aggregate portfolio convexity
    
    # Risk metrics
    max_loss_tail: float = 0.0  # Max loss if all tails fail
    max_loss_income: float = 0.0  # Max loss if all income positions fail
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class RebalanceAction:
    """Action to rebalance the barbell."""
    market_id: str
    outcome_id: str
    action: str  # "BUY", "SELL", "CLOSE"
    size: float
    reason: str
    position_type: PositionType


class BarbellPortfolioConstructor:
    """
    Constructs and manages Universa-style barbell portfolios.
    
    The barbell has two ends:
    1. Tail bets: High optionality (price < 0.15), small positions
    2. Income bets: High probability (price > 0.80), larger positions
    
    The middle (0.20 < price < 0.80) is avoided because:
    - Lower optionality than tails
    - Less certainty than income plays
    - Poor risk/reward ratio
    
    Construction Process:
    1. Filter signals into tail, income, and middle buckets
    2. Allocate capital: 15% to tails, 85% to income (default)
    3. Size individual positions using Kelly-based approach
    4. Monitor and rebalance based on regime changes
    """
    
    def __init__(
        self,
        tail_allocation_pct: float = 0.15,  # 15% to tails
        max_single_tail_pct: float = 0.02,  # 2% per tail bet
        min_tail_optionality: float = 5.0,  # 5x minimum payoff ratio
        max_tail_price: float = 0.15,  # Max price for tail positions
        min_income_price: float = 0.80,  # Min price for income positions
        max_single_income_pct: float = 0.10,  # 10% per income position
        min_income_edge: float = 0.01,  # 1% minimum edge for income
    ):
        """
        Initialize the BarbellPortfolioConstructor.
        
        Args:
            tail_allocation_pct: Percentage of capital for tail bets
            max_single_tail_pct: Maximum allocation per tail bet
            min_tail_optionality: Minimum gain/loss ratio for tails
            max_tail_price: Maximum price to qualify as tail
            min_income_price: Minimum price to qualify as income
            max_single_income_pct: Maximum allocation per income bet
            min_income_edge: Minimum edge for income positions
        """
        self.tail_allocation_pct = tail_allocation_pct
        self.max_single_tail_pct = max_single_tail_pct
        self.min_tail_optionality = min_tail_optionality
        self.max_tail_price = max_tail_price
        self.min_income_price = min_income_price
        self.max_single_income_pct = max_single_income_pct
        self.min_income_edge = min_income_edge
        
        self.greeks_calculator = GreeksCalculator()
        self.logger = logger
    
    def classify_signal(self, signal: Signal) -> PositionType:
        """
        Classify a signal into tail, income, or middle.
        
        Args:
            signal: Trading signal to classify
            
        Returns:
            PositionType classification
        """
        price = signal.market_price
        
        if price <= self.max_tail_price:
            # Check optionality (gain/loss ratio)
            if price > 0:
                optionality = (1 - price) / price
                if optionality >= self.min_tail_optionality:
                    return PositionType.TAIL
        
        if price >= self.min_income_price:
            # Check edge
            if signal.edge >= self.min_income_edge:
                return PositionType.INCOME
        
        return PositionType.MIDDLE
    
    def construct_barbell(
        self,
        available_capital: float,
        signals: List[Signal],
        current_positions: Optional[List[Position]] = None
    ) -> BarbellAllocation:
        """
        Construct a barbell portfolio from signals.
        
        Args:
            available_capital: Total capital to allocate
            signals: List of trading signals
            current_positions: Existing positions (optional)
            
        Returns:
            BarbellAllocation with full portfolio construction
        """
        current_positions = current_positions or []
        
        # Classify signals
        tail_signals = []
        income_signals = []
        
        for signal in signals:
            position_type = self.classify_signal(signal)
            if position_type == PositionType.TAIL:
                tail_signals.append(signal)
            elif position_type == PositionType.INCOME:
                income_signals.append(signal)
            # Middle signals are ignored
        
        self.logger.info(
            "barbell_signals_classified",
            tail_count=len(tail_signals),
            income_count=len(income_signals),
            middle_count=len(signals) - len(tail_signals) - len(income_signals)
        )
        
        # Calculate capital allocation
        tail_capital = available_capital * self.tail_allocation_pct
        income_capital = available_capital * (1 - self.tail_allocation_pct)
        
        # Size tail positions
        tail_sizes = self._size_tail_positions(tail_signals, tail_capital, available_capital)
        
        # Size income positions
        income_sizes = self._size_income_positions(income_signals, income_capital, available_capital)
        
        # Calculate expected metrics
        expected_bleed = self._calculate_expected_bleed(tail_signals, tail_sizes)
        expected_income = self._calculate_expected_income(income_signals, income_sizes)
        tail_optionality = self._calculate_tail_optionality(tail_signals, tail_sizes)
        
        # Calculate risk metrics
        max_loss_tail = sum(tail_sizes.values())
        max_loss_income = sum(income_sizes.values()) * 0.2  # Assume 20% max loss on income
        
        # Build allocation
        allocation = BarbellAllocation(
            tail_allocation=sum(tail_sizes.values()) / available_capital if available_capital > 0 else 0,
            income_allocation=sum(income_sizes.values()) / available_capital if available_capital > 0 else 0,
            middle_allocation=0.0,
            tail_positions=tail_signals,
            income_positions=income_signals,
            tail_position_sizes=tail_sizes,
            income_position_sizes=income_sizes,
            expected_bleed=expected_bleed,
            expected_income=expected_income,
            net_expected_return=expected_income - expected_bleed,
            tail_optionality_value=tail_optionality,
            total_convexity=self._calculate_total_convexity(tail_signals, tail_sizes),
            max_loss_tail=max_loss_tail,
            max_loss_income=max_loss_income,
            timestamp=datetime.now(timezone.utc)
        )
        
        return allocation
    
    def _size_tail_positions(
        self,
        signals: List[Signal],
        tail_capital: float,
        total_capital: float
    ) -> dict:
        """Size tail positions using equal weight with max cap."""
        if not signals:
            return {}
        
        max_per_position = total_capital * self.max_single_tail_pct
        
        # Score signals by optionality and confidence
        scored_signals = []
        for signal in signals:
            price = signal.market_price
            if price > 0:
                optionality = (1 - price) / price
                score = optionality * signal.confidence
                scored_signals.append((signal, score))
        
        # Sort by score descending
        scored_signals.sort(key=lambda x: x[1], reverse=True)
        
        # Allocate capital
        sizes = {}
        remaining_capital = tail_capital
        
        for signal, score in scored_signals:
            if remaining_capital <= 0:
                break
            
            # Size based on score, capped at max
            base_size = tail_capital / len(signals)
            score_multiplier = min(score / 5.0, 1.5)  # Up to 1.5x for high scores
            position_size = min(base_size * score_multiplier, max_per_position, remaining_capital)
            
            sizes[signal.market_id] = position_size
            remaining_capital -= position_size
        
        return sizes
    
    def _size_income_positions(
        self,
        signals: List[Signal],
        income_capital: float,
        total_capital: float
    ) -> dict:
        """Size income positions using Kelly-style approach."""
        if not signals:
            return {}
        
        max_per_position = total_capital * self.max_single_income_pct
        
        # Sort by edge * confidence
        scored_signals = [(s, s.edge * s.confidence) for s in signals]
        scored_signals.sort(key=lambda x: x[1], reverse=True)
        
        # Allocate capital
        sizes = {}
        remaining_capital = income_capital
        
        for signal, score in scored_signals:
            if remaining_capital <= 0:
                break
            
            # Kelly-style sizing: higher edge = larger position
            # But cap at max and ensure diversification
            base_size = income_capital / max(len(signals), 5)
            
            # Scale by edge (2% edge = 1x, 5% edge = 2x)
            edge_multiplier = 1 + (signal.edge / 0.03)
            edge_multiplier = min(edge_multiplier, 2.0)
            
            position_size = min(
                base_size * edge_multiplier,
                max_per_position,
                remaining_capital
            )
            
            sizes[signal.market_id] = position_size
            remaining_capital -= position_size
        
        return sizes
    
    def _calculate_expected_bleed(
        self,
        signals: List[Signal],
        sizes: dict
    ) -> float:
        """Calculate expected daily theta decay from tail positions."""
        total_bleed = 0.0
        
        for signal in signals:
            size = sizes.get(signal.market_id, 0)
            if size > 0:
                # Estimate theta decay
                # Tails typically decay at ~1-2% per week
                daily_decay_rate = 0.003  # 0.3% per day
                
                # Lower prices decay faster
                price_factor = signal.market_price / 0.10
                adjusted_decay = daily_decay_rate * (1 / price_factor) if price_factor > 0 else daily_decay_rate
                
                total_bleed += size * adjusted_decay
        
        return total_bleed
    
    def _calculate_expected_income(
        self,
        signals: List[Signal],
        sizes: dict
    ) -> float:
        """Calculate expected daily income from income positions."""
        total_income = 0.0
        
        for signal in signals:
            size = sizes.get(signal.market_id, 0)
            if size > 0:
                # Expected return = edge * probability of resolution in our favor
                daily_edge = signal.edge / 30  # Assume 30-day average hold
                total_income += size * daily_edge
        
        return total_income
    
    def _calculate_tail_optionality(
        self,
        signals: List[Signal],
        sizes: dict
    ) -> float:
        """Calculate total optionality value from tail positions."""
        total_optionality = 0.0
        
        for signal in signals:
            size = sizes.get(signal.market_id, 0)
            if size > 0 and signal.market_price > 0:
                # Optionality = potential gain if tail hits
                potential_gain = size * ((1 - signal.market_price) / signal.market_price)
                # Weight by estimated probability
                weighted_optionality = potential_gain * signal.market_price * 1.5  # 1.5x for convexity benefit
                total_optionality += weighted_optionality
        
        return total_optionality
    
    def _calculate_total_convexity(
        self,
        signals: List[Signal],
        sizes: dict
    ) -> float:
        """Calculate total portfolio convexity."""
        total_convexity = 0.0
        total_size = sum(sizes.values())
        
        if total_size == 0:
            return 0.0
        
        for signal in signals:
            size = sizes.get(signal.market_id, 0)
            if size > 0:
                convexity = self.greeks_calculator.calculate_convexity(
                    signal.market_price, size
                )
                weight = size / total_size
                total_convexity += convexity.convexity_ratio * weight
        
        return total_convexity
    
    def rebalance_barbell(
        self,
        current_allocation: BarbellAllocation,
        available_capital: float,
        market_regime: str,
        current_positions: List[Position]
    ) -> List[RebalanceAction]:
        """
        Rebalance the barbell based on market regime.
        
        Regime-based adjustments:
        - CRISIS: Increase tail allocation (volatility helps tails)
        - CALM: Increase income allocation (steady returns)
        - VOLATILE: Hold current allocation
        
        Args:
            current_allocation: Current barbell allocation
            available_capital: Total available capital
            market_regime: Current market regime
            current_positions: Existing positions
            
        Returns:
            List of rebalancing actions
        """
        actions = []
        
        # Determine target allocation based on regime
        if market_regime == "CRISIS":
            target_tail_pct = self.tail_allocation_pct * 1.5  # 50% more tails
            target_income_pct = 1 - target_tail_pct
        elif market_regime == "CALM":
            target_tail_pct = self.tail_allocation_pct * 0.7  # 30% fewer tails
            target_income_pct = 1 - target_tail_pct
        else:  # VOLATILE or default
            target_tail_pct = self.tail_allocation_pct
            target_income_pct = 1 - target_tail_pct
        
        # Calculate current allocation
        current_tail_value = sum(
            p.size for p in current_positions
            if p.current_price <= self.max_tail_price
        )
        current_income_value = sum(
            p.size for p in current_positions
            if p.current_price >= self.min_income_price
        )
        current_total = current_tail_value + current_income_value
        
        if current_total == 0:
            return actions
        
        current_tail_pct = current_tail_value / current_total
        current_income_pct = current_income_value / current_total
        
        # Check if rebalancing is needed (>5% drift)
        tail_drift = abs(current_tail_pct - target_tail_pct)
        
        if tail_drift > 0.05:
            if current_tail_pct > target_tail_pct:
                # Reduce tails
                reduction_needed = (current_tail_pct - target_tail_pct) * current_total
                
                # Find tail positions to reduce
                for pos in current_positions:
                    if pos.current_price <= self.max_tail_price and reduction_needed > 0:
                        sell_amount = min(pos.size * 0.3, reduction_needed)
                        actions.append(RebalanceAction(
                            market_id=pos.market_id,
                            outcome_id=pos.outcome_id,
                            action="SELL",
                            size=sell_amount,
                            reason=f"Rebalance: reduce tail allocation from {current_tail_pct:.1%} to {target_tail_pct:.1%}",
                            position_type=PositionType.TAIL
                        ))
                        reduction_needed -= sell_amount
            else:
                # Increase tails (would need to identify new tail opportunities)
                self.logger.info(
                    "tail_allocation_below_target",
                    current=current_tail_pct,
                    target=target_tail_pct,
                    regime=market_regime
                )
        
        return actions
    
    def get_barbell_summary(
        self,
        allocation: BarbellAllocation
    ) -> dict:
        """Get a summary of the barbell allocation."""
        return {
            "tail_allocation_pct": allocation.tail_allocation,
            "income_allocation_pct": allocation.income_allocation,
            "tail_position_count": len(allocation.tail_positions),
            "income_position_count": len(allocation.income_positions),
            "expected_daily_bleed": allocation.expected_bleed,
            "expected_daily_income": allocation.expected_income,
            "net_expected_daily": allocation.net_expected_return,
            "tail_optionality_value": allocation.tail_optionality_value,
            "total_convexity": allocation.total_convexity,
            "max_loss_tail": allocation.max_loss_tail,
            "max_loss_income": allocation.max_loss_income,
            "timestamp": allocation.timestamp.isoformat()
        }
