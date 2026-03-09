"""
Strategy selector meta-strategy.

Selects optimal strategies based on market conditions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.market_conditions import (
    MarketConditionAnalyzer,
    MarketConditions,
    MarketRegime,
    VolatilityLevel,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

# TYPE_CHECKING import to avoid circular dependency
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.analytics.ic_calculator import ICCalculator
    from polytrader.data.storage import Database

logger = get_logger(__name__)


@dataclass
class StrategySelection:
    """Strategy selection result."""

    strategy_name: str
    """Name of selected strategy."""
    
    priority_score: float
    """Priority score (0.0 to 1.0, higher = better fit)."""
    
    reason: str
    """Reason for selection."""


class StrategySelector:
    """Meta-strategy for selecting optimal strategies.
    
    This meta-strategy analyzes market conditions and selects the most
    appropriate strategies for the current market state.
    
    Selection modes:
    - Per Signal: Evaluate before each signal generation
    - Periodic: Re-evaluate every N minutes
    - Event-Driven: Re-evaluate on market condition changes
    - Hybrid: Combination of above
    """

    def __init__(
        self,
        registry: StrategyRegistry,
        condition_analyzer: Optional[MarketConditionAnalyzer] = None,
        ic_calculator: Optional["ICCalculator"] = None,
        database: Optional["Database"] = None,
        min_ic_threshold: float = 0.05,
        enable_ic_filtering: bool = True,
    ):
        """Initialize strategy selector.
        
        Args:
            registry: Strategy registry.
            condition_analyzer: Optional market condition analyzer.
            ic_calculator: Optional IC calculator for strategy performance analysis.
            database: Optional database for IC calculator initialization.
            min_ic_threshold: Minimum IC for strategy to be considered (default 0.05).
            enable_ic_filtering: Whether to filter strategies by IC (default True).
        """
        self.registry = registry
        self.condition_analyzer = condition_analyzer or MarketConditionAnalyzer()
        self.min_ic_threshold = min_ic_threshold
        self.enable_ic_filtering = enable_ic_filtering
        
        # Initialize IC calculator if enabled and provided
        self.ic_calculator = None
        if enable_ic_filtering:
            if ic_calculator:
                self.ic_calculator = ic_calculator
            elif database:
                # Lazy import to avoid circular dependency
                from polytrader.analytics.ic_calculator import ICCalculator
                self.ic_calculator = ICCalculator(database=database)
                logger.info("ic_calculator_initialized_for_strategy_selection")

    def select_strategies(
        self,
        market: Market,
        market_conditions: MarketConditions,
        available_strategies: Optional[list[str]] = None,
    ) -> list[StrategySelection]:
        """Select best strategies for current market conditions.
        
        Args:
            market: Market being analyzed.
            market_conditions: Analyzed market conditions.
            available_strategies: Optional list of strategy names to consider.
                If None, considers all registered strategies.
        
        Returns:
            List of selected strategies with priority scores, sorted by priority.
        """
        if available_strategies is None:
            available_strategies = self.registry.list_all()
        
        # Filter by IC first if enabled
        if self.enable_ic_filtering and self.ic_calculator:
            available_strategies = self._filter_by_ic_performance(available_strategies)
            logger.debug(
                "strategies_after_ic_filter",
                count=len(available_strategies),
                strategies=available_strategies,
            )
        
        selections = []
        
        for strategy_name in available_strategies:
            metadata = self.registry.get_metadata(strategy_name)
            if metadata is None:
                continue
            
            # Create temporary instance to evaluate
            try:
                strategy = self.registry.create_instance(strategy_name)
                fit_score = self.evaluate_strategy_fit(
                    strategy, market_conditions, metadata.tags
                )
                
                # Boost score if strategy has high IC
                if self.ic_calculator:
                    ic_boost = self._get_ic_score_boost(strategy_name)
                    fit_score = min(1.0, fit_score + ic_boost)
                
                if fit_score > 0.0:  # Only include strategies with positive fit
                    reason = self._generate_reason(
                        strategy_name, market_conditions, fit_score, metadata.tags
                    )
                    selections.append(
                        StrategySelection(
                            strategy_name=strategy_name,
                            priority_score=fit_score,
                            reason=reason,
                        )
                    )
            except Exception as e:
                logger.warning(
                    "strategy_evaluation_failed",
                    strategy_name=strategy_name,
                    error=str(e),
                )
                continue
        
        # Sort by priority score (highest first)
        selections.sort(key=lambda x: x.priority_score, reverse=True)
        
        logger.debug(
            "strategies_selected",
            market_id=market.id,
            count=len(selections),
            top_strategies=[s.strategy_name for s in selections[:3]],
        )
        
        return selections

    def evaluate_strategy_fit(
        self,
        strategy: BaseStrategy,
        market_conditions: MarketConditions,
        strategy_tags: Optional[list[str]] = None,
    ) -> float:
        """Evaluate how well strategy fits current conditions.
        
        Args:
            strategy: Strategy to evaluate.
            market_conditions: Current market conditions.
            strategy_tags: Optional tags for the strategy.
        
        Returns:
            Fit score (0.0 to 1.0, where 1.0 is perfect fit).
        """
        fit_score = 0.5  # Base score
        
        # Evaluate based on market regime
        # NOTE: Tags use hyphens (e.g. "mean-reversion") while some legacy
        # checks used underscores. Normalize by checking both forms.
        tags = set(strategy_tags or [])

        # Information-edge strategies (e.g. insider signals) derive alpha from
        # asymmetric information, not market regime. Always boost them so they
        # compete with regime-tagged strategies in the top-10 cutoff.
        if "information" in tags:
            fit_score += 0.3

        if market_conditions.market_regime == MarketRegime.TRENDING:
            if "trend" in tags:
                fit_score += 0.3
            elif "momentum" in tags:
                fit_score += 0.2
        elif market_conditions.market_regime == MarketRegime.RANGING:
            if "mean_reversion" in tags or "mean-reversion" in tags:
                fit_score += 0.3
            elif "arbitrage" in tags:
                fit_score += 0.2
        elif market_conditions.market_regime == MarketRegime.VOLATILE:
            if "volatility" in tags:
                fit_score += 0.3
            elif "arbitrage" in tags:
                fit_score += 0.2
        
        # Evaluate based on volatility
        if market_conditions.volatility_level == VolatilityLevel.HIGH:
            if "volatility" in (strategy_tags or []):
                fit_score += 0.2
        elif market_conditions.volatility_level == VolatilityLevel.LOW:
            if "trend" in (strategy_tags or []):
                fit_score += 0.2
        
        # Evaluate based on liquidity
        if market_conditions.liquidity_level.value == "high":
            # High liquidity is good for most strategies
            fit_score += 0.1
        elif market_conditions.liquidity_level.value == "low":
            # Low liquidity reduces fit for most strategies
            fit_score -= 0.2
        
        # Evaluate based on arbitrage opportunities
        if market_conditions.arbitrage_opportunities:
            if "arbitrage" in (strategy_tags or []):
                fit_score += 0.3

        # Crowding penalty/boost (Agent 22 competitive intelligence)
        # Penalise momentum strategies in crowded markets; reward contrarian ones.
        crowding_hhi = getattr(market_conditions, "crowding_hhi", None)
        if crowding_hhi is not None and crowding_hhi > 0.5:
            if "momentum" in tags:
                fit_score -= 0.20  # momentum likely to revert when crowded
            if "contrarian" in tags or "competitive-intelligence" in tags:
                fit_score += 0.15  # counter-strategy benefits from crowding

        # Normalize to [0.0, 1.0]
        fit_score = max(0.0, min(1.0, fit_score))
        
        return fit_score

    def _generate_reason(
        self,
        strategy_name: str,
        market_conditions: MarketConditions,
        fit_score: float,
        tags: Optional[list[str]],
    ) -> str:
        """Generate human-readable reason for selection.
        
        Args:
            strategy_name: Strategy name.
            market_conditions: Market conditions.
            fit_score: Fit score.
            tags: Strategy tags.
        
        Returns:
            Reason string.
        """
        reasons = []
        
        if market_conditions.market_regime == MarketRegime.TRENDING:
            reasons.append("trending market")
        elif market_conditions.market_regime == MarketRegime.RANGING:
            reasons.append("ranging market")
        elif market_conditions.market_regime == MarketRegime.VOLATILE:
            reasons.append("volatile market")
        
        if market_conditions.arbitrage_opportunities:
            reasons.append("arbitrage opportunities")
        
        if reasons:
            return f"Selected for {' and '.join(reasons)} (fit: {fit_score:.2f})"
        else:
            return f"General fit: {fit_score:.2f}"
    
    def _filter_by_ic_performance(self, strategy_names: list[str]) -> list[str]:
        """Filter strategies by Information Coefficient performance.

        Cold start bypass: Strategies with no IC history (ic_metrics=None) are
        allowed through to build a track record. Only strategies with proven
        negative IC are filtered out.

        Args:
            strategy_names: List of strategy names to filter.

        Returns:
            Filtered list of strategies with IC >= min_ic_threshold or no IC history.
        """
        if not self.ic_calculator:
            return strategy_names

        filtered = []
        for strategy_name in strategy_names:
            try:
                # Get IC metrics for strategy
                ic_metrics = self.ic_calculator.calculate_ic_for_strategy(strategy_name)

                # Cold start bypass: Allow strategies with no IC history
                # Only filter out strategies with proven negative IC
                if ic_metrics is None:
                    # No IC history - allow through (cold start)
                    filtered.append(strategy_name)
                    sampled_debug(
                        logger,
                        "strategy_passed_ic_filter_cold_start",
                        strategy=strategy_name,
                        reason="no_ic_history",
                    )
                elif ic_metrics.get("ic_score", 0.0) >= self.min_ic_threshold:
                    # Proven positive IC - allow through
                    filtered.append(strategy_name)
                    sampled_debug(
                        logger,
                        "strategy_passed_ic_filter",
                        strategy=strategy_name,
                        ic=ic_metrics.get("ic_score", 0.0),
                    )
                else:
                    # Proven negative IC - filter out
                    logger.info(
                        "strategy_filtered_by_ic",
                        strategy=strategy_name,
                        ic=ic_metrics.get("ic_score", 0.0),
                        threshold=self.min_ic_threshold,
                    )
            except Exception as e:
                # If IC calculation fails, include strategy (don't penalize)
                logger.warning(
                    "ic_calculation_failed_for_strategy",
                    strategy=strategy_name,
                    error=str(e),
                )
                filtered.append(strategy_name)

        return filtered if filtered else strategy_names  # Return all if none passed
    
    def _get_ic_score_boost(self, strategy_name: str) -> float:
        """Get score boost based on strategy IC performance.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Score boost (0.0 to 0.2).
        """
        if not self.ic_calculator:
            return 0.0
        
        try:
            ic_metrics = self.ic_calculator.calculate_ic_for_strategy(strategy_name)
            if not ic_metrics:
                return 0.0
            
            ic_score = ic_metrics.get("ic_score", 0.0)
            
            # Map IC to boost: IC of 0.1 = 0.1 boost, IC of 0.2 = 0.2 boost (capped at 0.2)
            boost = min(0.2, max(0.0, ic_score))
            
            return boost
        except Exception as e:
            logger.debug(
                "failed_to_get_ic_boost",
                strategy=strategy_name,
                error=str(e),
            )
            return 0.0

    def get_category_preferred_strategies(self, category: str) -> list[str]:
        """
        Get preferred strategies for a specific category based on IC analysis.
        
        Args:
            category: Market category (e.g., 'crypto', 'sports', 'politics')
        
        Returns:
            List of strategy names optimized for this category
        """
        # Map based on IC analysis results:
        # - Crypto: IC = 0.67 (momentum dominant)
        # - Sports: IC = 0.53 (momentum + time decay)
        # - NBA: IC = 0.65 (momentum + volume)
        # - US-Affairs: IC = 0.33 (moderate momentum)
        # - Pop-Culture: IC = 0.48 (momentum + liquidity contrarian)
        
        category_lower = category.lower().replace(' ', '-').replace('_', '-')
        
        category_strategy_map = {
            'crypto': ['momentum_long', 'breakout', 'trend_following', 'volume_surge'],
            'sports': ['momentum_long', 'time_decay', 'favorite_longshot', 'momentum_short'],
            'nba': ['momentum_long', 'volume_surge', 'orderbook_imbalance', 'momentum_short'],
            'nba-playoffs': ['momentum_long', 'volume_surge', 'orderbook_imbalance'],
            'politics': ['momentum_long', 'sentiment_divergence', 'news_momentum'],
            'us-current-affairs': ['momentum_long', 'sentiment_divergence'],
            'pop-culture': ['momentum_long', 'contrarian_liquidity', 'sentiment_divergence'],
            'business': ['momentum_long', 'fundamental_value'],
        }
        
        strategies = category_strategy_map.get(category_lower, ['momentum_long'])
        
        logger.debug(
            "category_strategies_selected",
            category=category,
            strategies=strategies
        )
        
        return strategies
    
    def adjust_strategy_priority_by_category(
        self,
        selections: list[StrategySelection],
        category: str
    ) -> list[StrategySelection]:
        """
        Adjust strategy priority scores based on category fit.
        
        Boosts priority for strategies that work well in this category.
        
        Args:
            selections: Original strategy selections
            category: Market category
        
        Returns:
            Adjusted strategy selections
        """
        preferred = self.get_category_preferred_strategies(category)
        
        adjusted = []
        for selection in selections:
            strategy_name = selection.strategy_name
            
            # Boost priority if in preferred list
            if strategy_name in preferred:
                boost_factor = 1.2  # 20% boost
                new_priority = min(1.0, selection.priority_score * boost_factor)
                
                adjusted_selection = StrategySelection(
                    strategy_name=strategy_name,
                    priority_score=new_priority,
                    reason=f"{selection.reason} + category_boost"
                )
                adjusted.append(adjusted_selection)
                
                logger.debug(
                    "strategy_priority_boosted",
                    strategy=strategy_name,
                    category=category,
                    original_priority=selection.priority_score,
                    adjusted_priority=new_priority
                )
            else:
                adjusted.append(selection)
        
        # Re-sort by adjusted priority
        adjusted.sort(key=lambda x: x.priority_score, reverse=True)
        
        return adjusted
