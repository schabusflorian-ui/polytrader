"""
Example: Adaptive Strategy with Portfolio Context Awareness.

Demonstrates how strategies can use portfolio state and allocation feedback
to self-regulate and adapt their behavior.
"""

from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, Signal
from polytrader.portfolio.strategy_context import (
    PortfolioState,
    StrategyFeedbackManager,
    feedback_manager,
)

logger = get_logger(__name__)


class AdaptiveMomentumStrategy:
    """
    Momentum strategy that adapts based on portfolio state and allocation feedback.
    
    Features:
    - Adjusts confidence based on category exposure
    - Skips markets in crowded categories
    - Adapts thresholds based on allocation feedback
    - Self-regulates to find less crowded opportunities
    """
    
    def __init__(self):
        """Initialize adaptive momentum strategy."""
        self.name = "adaptive_momentum"
        
        # Base thresholds
        self.base_threshold = 0.6
        self.base_confidence = 0.75
        
        # Current thresholds (adjusted based on feedback)
        self.threshold = self.base_threshold
        self.confidence_multiplier = 1.0
        
        # Category-specific adjustments
        self.category_threshold_multipliers = {}
        
        # Feedback tracking
        self.last_feedback_update = None
    
    def generate_signal(
        self,
        market: Market,
        context,
        portfolio_state: Optional[PortfolioState] = None,
    ) -> Optional[Signal]:
        """Generate signal with portfolio awareness.
        
        Args:
            market: Market to analyze.
            context: Strategy context (data, indicators, etc.).
            portfolio_state: Current portfolio state (optional).
        
        Returns:
            Signal or None if market should be skipped.
        """
        # Calculate momentum (simplified)
        momentum = self._calculate_momentum(market, context)
        
        # Get category-specific threshold
        category = market.category
        threshold = self._get_category_threshold(category)
        
        # Pre-check: Should we even analyze this market?
        if portfolio_state and not self._should_analyze_market(market, portfolio_state):
            logger.debug(
                "strategy_skipping_market",
                strategy=self.name,
                market_id=market.id,
                category=category,
                reason="category_near_limit",
            )
            return None
        
        # Check if signal threshold met
        if momentum < threshold:
            return None
        
        # Calculate base confidence
        confidence = self._calculate_confidence(momentum, threshold)
        
        # Adjust confidence based on portfolio state
        if portfolio_state:
            confidence = self._adjust_confidence_for_portfolio(
                confidence,
                category,
                portfolio_state,
            )
        
        # Generate signal
        signal = Signal(
            market_id=market.id,
            outcome_id="yes",  # Simplified
            probability=0.6,  # Would calculate from momentum
            confidence=confidence,
            metadata={
                'strategy': self.name,
                'momentum': momentum,
                'threshold_used': threshold,
                'portfolio_aware': portfolio_state is not None,
            }
        )
        
        logger.info(
            "signal_generated",
            strategy=self.name,
            market_id=market.id,
            category=category,
            confidence=confidence,
            momentum=momentum,
            threshold=threshold,
        )
        
        return signal
    
    def _should_analyze_market(
        self,
        market: Market,
        portfolio_state: PortfolioState,
    ) -> bool:
        """Determine if market should be analyzed.
        
        Args:
            market: Market to check.
            portfolio_state: Current portfolio state.
        
        Returns:
            True if market should be analyzed.
        """
        category = market.category
        
        # Check if category near limit (90% of max)
        if portfolio_state.is_category_near_limit(category, threshold=0.90):
            logger.info(
                "category_near_limit",
                category=category,
                current=portfolio_state.category_exposure.get(category, 0.0),
                limit=portfolio_state.category_limits.get(category, 1.0),
            )
            return False
        
        # Check if overall portfolio nearly full
        if portfolio_state.total_exposure > 0.90:
            logger.info(
                "portfolio_near_full",
                total_exposure=portfolio_state.total_exposure,
            )
            return False
        
        return True
    
    def _get_category_threshold(self, category: str) -> float:
        """Get threshold for category (with adjustments).
        
        Args:
            category: Market category.
        
        Returns:
            Adjusted threshold.
        """
        multiplier = self.category_threshold_multipliers.get(category, 1.0)
        return self.threshold * multiplier
    
    def _calculate_confidence(self, momentum: float, threshold: float) -> float:
        """Calculate signal confidence.
        
        Args:
            momentum: Momentum value.
            threshold: Threshold used.
        
        Returns:
            Confidence score (0.0 to 1.0).
        """
        # Higher momentum = higher confidence
        excess = momentum - threshold
        confidence = self.base_confidence + (excess * 0.5)
        confidence = min(1.0, confidence)
        
        # Apply multiplier
        confidence *= self.confidence_multiplier
        
        return min(1.0, confidence)
    
    def _adjust_confidence_for_portfolio(
        self,
        confidence: float,
        category: str,
        portfolio_state: PortfolioState,
    ) -> float:
        """Adjust confidence based on portfolio state.
        
        Args:
            confidence: Base confidence.
            category: Market category.
            portfolio_state: Portfolio state.
        
        Returns:
            Adjusted confidence.
        """
        current_exposure = portfolio_state.category_exposure.get(category, 0.0)
        limit = portfolio_state.category_limits.get(category, 1.0)
        
        # If category has high exposure, reduce confidence
        if current_exposure > 0.30:
            exposure_ratio = current_exposure / limit
            reduction = exposure_ratio * 0.3  # Up to 30% reduction
            adjusted = confidence * (1.0 - reduction)
            
            logger.debug(
                "confidence_adjusted_for_exposure",
                category=category,
                original=confidence,
                adjusted=adjusted,
                exposure=current_exposure,
                reduction=reduction,
            )
            
            return adjusted
        
        # If category has low exposure, could boost confidence slightly
        elif current_exposure < 0.10:
            adjusted = confidence * 1.1  # 10% boost
            return min(1.0, adjusted)
        
        return confidence
    
    def update_from_feedback(self, feedback_mgr: Optional[StrategyFeedbackManager] = None):
        """Update strategy based on allocation feedback.
        
        Should be called periodically (e.g., daily) to adapt strategy.
        
        Args:
            feedback_mgr: Feedback manager (uses global if None).
        """
        if feedback_mgr is None:
            feedback_mgr = feedback_manager
        
        feedback = feedback_mgr.get_strategy_feedback(self.name)
        
        if feedback['n_signals'] < 10:
            logger.info(
                "insufficient_feedback",
                strategy=self.name,
                n_signals=feedback['n_signals'],
            )
            return
        
        logger.info(
            "strategy_feedback_update",
            strategy=self.name,
            allocation_rate=feedback['allocation_rate'],
            hrp_constraint_rate=feedback['hrp_constraint_rate'],
            kelly_constraint_rate=feedback['kelly_constraint_rate'],
        )
        
        # 1. If allocation rate very low, increase selectivity
        if feedback['allocation_rate'] < 0.30:
            self.threshold *= 1.2
            self.confidence_multiplier *= 0.9
            
            logger.info(
                "strategy_increased_selectivity",
                strategy=self.name,
                new_threshold=self.threshold,
                reason=f"low_allocation_rate_{feedback['allocation_rate']:.2f}",
            )
        
        # 2. If HRP constrains frequently, adjust category preferences
        if feedback['hrp_constraint_rate'] > 0.70:
            # Find which categories are being constrained
            top_reasons = feedback['top_constraint_reasons']
            
            for reason, count in top_reasons:
                if 'category' in reason:
                    # Extract category (e.g., "hrp_politics_category_limit")
                    category = reason.split('_')[1] if '_' in reason else 'unknown'
                    
                    # Increase threshold for this category
                    current = self.category_threshold_multipliers.get(category, 1.0)
                    self.category_threshold_multipliers[category] = current * 1.3
                    
                    logger.info(
                        "strategy_adjusted_category_threshold",
                        strategy=self.name,
                        category=category,
                        new_multiplier=self.category_threshold_multipliers[category],
                        reason="frequent_hrp_constraint",
                    )
        
        # 3. If Kelly constrains frequently, improve edge detection
        if feedback['kelly_constraint_rate'] > 0.70:
            # Kelly constraining means our edge estimates are weak
            # Increase selectivity
            self.threshold *= 1.15
            
            logger.info(
                "strategy_increased_edge_selectivity",
                strategy=self.name,
                new_threshold=self.threshold,
                reason="frequent_kelly_constraint",
            )
        
        # 4. Adjust per-category based on allocation rates
        for category, rate in feedback['category_allocation_rates'].items():
            if rate < 0.30:
                # Low allocation in this category, be more selective
                current = self.category_threshold_multipliers.get(category, 1.0)
                self.category_threshold_multipliers[category] = current * 1.2
            elif rate > 0.80:
                # High allocation in this category, can be more aggressive
                current = self.category_threshold_multipliers.get(category, 1.0)
                self.category_threshold_multipliers[category] = current * 0.9
        
        logger.info(
            "strategy_feedback_update_complete",
            strategy=self.name,
            threshold=self.threshold,
            confidence_multiplier=self.confidence_multiplier,
            category_multipliers=self.category_threshold_multipliers,
        )
    
    def _calculate_momentum(self, market: Market, context) -> float:
        """Calculate momentum (simplified for example).
        
        Args:
            market: Market.
            context: Strategy context.
        
        Returns:
            Momentum score.
        """
        # Simplified: would use actual price data, volume, etc.
        import random
        return random.uniform(0.4, 0.9)


# Example usage
def example_adaptive_strategy_usage():
    """Example of using adaptive strategy with portfolio context."""
    
    # Initialize strategy
    strategy = AdaptiveMomentumStrategy()
    
    # Simulate portfolio state
    from polytrader.portfolio.strategy_context import PortfolioState
    
    portfolio_state = PortfolioState(
        category_exposure={
            'politics': 0.35,  # High politics exposure
            'crypto': 0.20,
            'sports': 0.10,
        },
        category_limits={
            'politics': 0.40,
            'crypto': 0.35,
            'sports': 0.30,
        },
        total_exposure=0.65,
        n_positions=8,
    )
    
    # Example market
    market = Market(
        id="market1",
        question="Trump wins?",
        category="politics",
        active=True,
    )
    
    # Generate signal with portfolio awareness
    signal = strategy.generate_signal(market, context=None, portfolio_state=portfolio_state)
    
    if signal:
        print(f"Signal generated with confidence: {signal.confidence:.2f}")
        print(f"Strategy was aware of politics exposure: {portfolio_state.category_exposure['politics']:.1%}")
    else:
        print("Signal skipped (category near limit)")
    
    # Update strategy from feedback (would be called daily)
    strategy.update_from_feedback()
    
    print(f"\nStrategy adapted:")
    print(f"  Threshold: {strategy.threshold:.2f}")
    print(f"  Confidence multiplier: {strategy.confidence_multiplier:.2f}")
    print(f"  Category multipliers: {strategy.category_threshold_multipliers}")


if __name__ == "__main__":
    example_adaptive_strategy_usage()
