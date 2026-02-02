"""
Market efficiency integration mixin for strategies.

Provides market efficiency filtering and prioritization for any strategy.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter
from polytrader.signals.polymarket.strategies.market_data import MarketData

logger = get_logger(__name__)


class MarketEfficiencyMixin:
    """Mixin to add market efficiency filtering to any strategy.
    
    Usage:
        class MyStrategy(MarketEfficiencyMixin, BaseStrategy):
            def analyze(self, market, market_data, context):
                # Check if market is tradeable
                if not self.should_trade_market(market, market_data):
                    return no_signal_result
                
                # Continue with normal strategy logic...
    """
    
    def __init__(self, *args, use_efficiency_filter=True, max_efficiency_score=0.7, 
                 min_priority_score=0.3, efficiency_threshold=0.7, bot_threshold=0.6, **kwargs):
        """Initialize market efficiency components."""
        # Don't call super().__init__() - let the strategy handle that
        
        # Initialize efficiency tools
        self.efficiency_scorer = MarketEfficiencyScorer(
            efficiency_threshold=efficiency_threshold,
            bot_threshold=bot_threshold,
        )
        self.arbitrage_filter = AntiArbitrageFilter()
        
        # Configuration
        self.use_efficiency_filter = use_efficiency_filter
        self.max_efficiency_score = max_efficiency_score
        self.min_priority_score = min_priority_score
        self.avoid_bot_dominated = kwargs.get('avoid_bot_dominated', True)
        
        logger.info(
            "efficiency_mixin_initialized",
            strategy=getattr(self, 'name', 'unknown'),
            use_filter=self.use_efficiency_filter,
            max_efficiency=self.max_efficiency_score,
            min_priority=self.min_priority_score,
        )
    
    def should_trade_market(
        self,
        market: Market,
        market_data: Optional[MarketData] = None,
    ) -> tuple[bool, str]:
        """Check if market passes efficiency filters.
        
        Args:
            market: Market to check
            market_data: Optional market data
        
        Returns:
            (should_trade, reason) tuple
        """
        if not self.use_efficiency_filter:
            return (True, "Efficiency filter disabled")
        
        # Quick filter: Arbitrage-dominated markets (use orderbook_history for persistence)
        if self.avoid_bot_dominated:
            is_dominated, reason = self.arbitrage_filter.should_skip_market(
                market,
                orderbook=market_data.orderbook if market_data else None,
                orderbook_history=(
                    market_data.orderbook_history if market_data else None
                ),
                min_opportunity_seconds=getattr(
                    self, "min_opportunity_seconds", 10.0
                ),
            )
            if is_dominated:
                logger.debug(
                    "market_skipped_bots",
                    strategy=getattr(self, 'name', 'unknown'),
                    market_id=market.id,
                    reason=reason,
                )
                return (False, f"Bot-dominated: {reason}")
        
        # Calculate full efficiency score (pass orderbook, history, OHLCV when available)
        efficiency_score = self.efficiency_scorer.calculate_efficiency_score(
            market=market,
            orderbook=market_data.orderbook if market_data else None,
            orderbook_history=market_data.orderbook_history if market_data else None,
            ohlcv=market_data.ohlcv if market_data else None,
        )
        
        # Check efficiency threshold
        if efficiency_score.efficiency_score > self.max_efficiency_score:
            logger.debug(
                "market_too_efficient",
                strategy=getattr(self, 'name', 'unknown'),
                market_id=market.id,
                efficiency=efficiency_score.efficiency_score,
                regime=efficiency_score.regime,
            )
            return (
                False,
                f"Too efficient ({efficiency_score.efficiency_score:.2f} > {self.max_efficiency_score}). Regime: {efficiency_score.regime}"
            )
        
        # Check priority threshold
        if efficiency_score.priority < self.min_priority_score:
            logger.debug(
                "market_low_priority",
                strategy=getattr(self, 'name', 'unknown'),
                market_id=market.id,
                priority=efficiency_score.priority,
            )
            return (
                False,
                f"Low priority ({efficiency_score.priority:.2f} < {self.min_priority_score})"
            )
        
        # Market passes all filters
        logger.debug(
            "market_passes_efficiency_filter",
            strategy=getattr(self, 'name', 'unknown'),
            market_id=market.id,
            efficiency=efficiency_score.efficiency_score,
            priority=efficiency_score.priority,
            regime=efficiency_score.regime,
        )
        
        return (True, f"Tradeable (efficiency: {efficiency_score.efficiency_score:.2f}, priority: {efficiency_score.priority:.2f})")
    
    def get_market_efficiency_score(
        self,
        market: Market,
        market_data: Optional[MarketData] = None,
    ):
        """Get full efficiency analysis for a market.
        
        Args:
            market: Market to analyze
            market_data: Optional market data
        
        Returns:
            EfficiencyScore object
        """
        return self.efficiency_scorer.calculate_efficiency_score(
            market=market,
            orderbook=market_data.orderbook if market_data else None,
        )
    
    def adjust_signal_confidence_by_efficiency(
        self,
        base_confidence: float,
        market: Market,
        market_data: Optional[MarketData] = None,
    ) -> float:
        """Adjust signal confidence based on market efficiency.
        
        More confident in inefficient markets, less in efficient ones.
        
        Args:
            base_confidence: Original signal confidence (0-1)
            market: Market being traded
            market_data: Optional market data
        
        Returns:
            Adjusted confidence (0-1)
        """
        if not self.use_efficiency_filter:
            return base_confidence
        
        efficiency_score = self.efficiency_scorer.calculate_efficiency_score(
            market=market,
            orderbook=market_data.orderbook if market_data else None,
            orderbook_history=market_data.orderbook_history if market_data else None,
            ohlcv=market_data.ohlcv if market_data else None,
        )

        # Boost confidence in inefficient markets
        # Reduce confidence in efficient markets
        efficiency_multiplier = 1.0 + (1.0 - efficiency_score.efficiency_score) * 0.5
        efficiency_multiplier = max(0.5, min(1.5, efficiency_multiplier))
        
        # Also consider priority
        priority_multiplier = 0.8 + (efficiency_score.priority * 0.4)
        priority_multiplier = max(0.8, min(1.2, priority_multiplier))
        
        adjusted_confidence = base_confidence * efficiency_multiplier * priority_multiplier
        adjusted_confidence = max(0.0, min(1.0, adjusted_confidence))
        
        logger.debug(
            "confidence_adjusted_by_efficiency",
            strategy=getattr(self, 'name', 'unknown'),
            market_id=market.id,
            base_confidence=base_confidence,
            adjusted_confidence=adjusted_confidence,
            efficiency_score=efficiency_score.efficiency_score,
            priority=efficiency_score.priority,
        )
        
        return adjusted_confidence
