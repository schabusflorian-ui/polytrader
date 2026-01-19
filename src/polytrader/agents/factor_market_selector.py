"""
Factor-Based Market Selector.

Uses factor analysis to intelligently select markets for trading strategies.
Different strategies require different market characteristics - this selector
filters markets based on factor profiles.

Key Use Cases:
- Value Strategy: Seeks oversold, high-quality markets with smart money
- Momentum Strategy: Seeks trending markets with positive flow
- Contrarian Strategy: Seeks overcrowded trades to fade
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class MarketSelectionCriteria:
    """Criteria for selecting markets based on factors."""
    
    # Liquidity constraints
    min_liquidity_percentile: Optional[float] = None
    max_liquidity_percentile: Optional[float] = None
    
    # Momentum constraints
    min_momentum_percentile: Optional[float] = None
    max_momentum_percentile: Optional[float] = None
    
    # Quality constraints
    min_quality_factor: Optional[float] = None
    max_manipulation_risk: Optional[float] = None
    
    # Smart money constraints
    min_smart_money_factor: Optional[float] = None
    
    # Flow constraints
    min_flow_imbalance: Optional[float] = None  # For momentum strategies
    max_flow_imbalance: Optional[float] = None  # For contrarian strategies


class FactorBasedMarketSelector:
    """
    Uses factor analysis to select markets for trading.
    
    This class implements various selection strategies based on market factors:
    - Value strategies: Look for oversold, quality markets
    - Momentum strategies: Look for trending markets with flow confirmation
    - Quality-first: Filter out low-quality/manipulated markets
    - Contrarian: Fade overcrowded trades
    """
    
    def __init__(self):
        """Initialize the market selector."""
        self.logger = logger
    
    def select_for_value_strategy(
        self,
        candidates: List[tuple[Market, MarketFactors]]
    ) -> List[tuple[Market, MarketFactors]]:
        """
        Select markets for value strategy.
        
        Value strategy wants:
        - High liquidity (can enter/exit easily)
        - Low momentum (oversold)
        - High quality (clean resolution history)
        - Smart money active (institutional interest)
        - Low manipulation risk
        
        Args:
            candidates: List of (Market, MarketFactors) tuples
            
        Returns:
            Filtered list of markets suitable for value strategy
        """
        criteria = MarketSelectionCriteria(
            min_liquidity_percentile=70,
            max_momentum_percentile=30,  # Oversold
            min_quality_factor=0.7,
            max_manipulation_risk=0.3,
            min_smart_money_factor=0.6
        )
        
        return self.select_by_criteria(candidates, criteria)
    
    def select_for_momentum_strategy(
        self,
        candidates: List[tuple[Market, MarketFactors]]
    ) -> List[tuple[Market, MarketFactors]]:
        """
        Select markets for momentum strategy.
        
        Momentum strategy wants:
        - Strong momentum (trending)
        - Positive flow (buy pressure)
        - Good liquidity (can scale position)
        - Low manipulation risk
        
        Args:
            candidates: List of (Market, MarketFactors) tuples
            
        Returns:
            Filtered list of markets suitable for momentum strategy
        """
        criteria = MarketSelectionCriteria(
            min_momentum_percentile=80,  # Strong uptrend
            min_flow_imbalance=0.3,  # Positive flow
            min_liquidity_percentile=50,
            max_manipulation_risk=0.2
        )
        
        return self.select_by_criteria(candidates, criteria)
    
    def select_for_contrarian_strategy(
        self,
        candidates: List[tuple[Market, MarketFactors]]
    ) -> List[tuple[Market, MarketFactors]]:
        """
        Select markets for contrarian/fade strategy.
        
        Contrarian strategy wants:
        - Extreme momentum (overbought or oversold)
        - High whale activity (crowded trade to fade)
        - Negative flow divergence (whales selling into strength)
        - Good liquidity for exit
        
        Args:
            candidates: List of (Market, MarketFactors) tuples
            
        Returns:
            Filtered list of markets suitable for contrarian strategy
        """
        selected = []
        
        for market, factors in candidates:
            # Look for overbought + whales selling
            if (factors.momentum_percentile and factors.momentum_percentile > 85 and
                factors.whale_activity_factor and factors.whale_activity_factor > 0.7 and
                factors.flow_imbalance_factor and factors.flow_imbalance_factor < -0.3):
                selected.append((market, factors))
            
            # Or oversold + smart money buying
            elif (factors.momentum_percentile and factors.momentum_percentile < 15 and
                  factors.smart_money_factor and factors.smart_money_factor > 0.7 and
                  factors.flow_imbalance_factor and factors.flow_imbalance_factor > 0.3):
                selected.append((market, factors))
        
        return selected
    
    def select_by_criteria(
        self,
        candidates: List[tuple[Market, MarketFactors]],
        criteria: MarketSelectionCriteria
    ) -> List[tuple[Market, MarketFactors]]:
        """
        Select markets based on custom criteria.
        
        Args:
            candidates: List of (Market, MarketFactors) tuples
            criteria: Selection criteria
            
        Returns:
            Filtered list of markets
        """
        selected = []
        
        for market, factors in candidates:
            if self._meets_criteria(factors, criteria):
                selected.append((market, factors))
        
        self.logger.info(
            "markets_selected",
            total_candidates=len(candidates),
            selected_count=len(selected),
            criteria=criteria
        )
        
        return selected
    
    def _meets_criteria(
        self,
        factors: MarketFactors,
        criteria: MarketSelectionCriteria
    ) -> bool:
        """Check if factors meet criteria."""
        
        # Liquidity checks
        if criteria.min_liquidity_percentile is not None:
            if factors.liquidity_percentile is None or factors.liquidity_percentile < criteria.min_liquidity_percentile:
                return False
        
        if criteria.max_liquidity_percentile is not None:
            if factors.liquidity_percentile is None or factors.liquidity_percentile > criteria.max_liquidity_percentile:
                return False
        
        # Momentum checks
        if criteria.min_momentum_percentile is not None:
            if factors.momentum_percentile is None or factors.momentum_percentile < criteria.min_momentum_percentile:
                return False
        
        if criteria.max_momentum_percentile is not None:
            if factors.momentum_percentile is None or factors.momentum_percentile > criteria.max_momentum_percentile:
                return False
        
        # Quality checks
        if criteria.min_quality_factor is not None:
            if factors.quality_factor is None or factors.quality_factor < criteria.min_quality_factor:
                return False
        
        if criteria.max_manipulation_risk is not None:
            if factors.manipulation_risk_factor is not None and factors.manipulation_risk_factor > criteria.max_manipulation_risk:
                return False
        
        # Smart money checks
        if criteria.min_smart_money_factor is not None:
            if factors.smart_money_factor is None or factors.smart_money_factor < criteria.min_smart_money_factor:
                return False
        
        # Flow checks
        if criteria.min_flow_imbalance is not None:
            if factors.flow_imbalance_factor is None or factors.flow_imbalance_factor < criteria.min_flow_imbalance:
                return False
        
        if criteria.max_flow_imbalance is not None:
            if factors.flow_imbalance_factor is not None and factors.flow_imbalance_factor > criteria.max_flow_imbalance:
                return False
        
        return True
    
    def rank_by_composite_score(
        self,
        candidates: List[tuple[Market, MarketFactors]],
        limit: Optional[int] = None
    ) -> List[tuple[Market, MarketFactors]]:
        """
        Rank markets by composite factor score.
        
        Args:
            candidates: List of (Market, MarketFactors) tuples
            limit: Maximum number to return (default: all)
            
        Returns:
            Sorted list, best markets first
        """
        # Sort by composite score
        sorted_candidates = sorted(
            candidates,
            key=lambda x: x[1].composite_score if x[1].composite_score else 0.0,
            reverse=True
        )
        
        if limit:
            sorted_candidates = sorted_candidates[:limit]
        
        return sorted_candidates
