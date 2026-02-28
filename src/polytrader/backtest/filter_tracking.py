"""
Market filter tracking for bias detection.

Tracks which markets are filtered out by strategies to detect selection bias.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class FilterStats:
    """Statistics about market filtering."""

    total_markets: int = 0
    """Total markets available."""
    
    filtered_markets: int = 0
    """Markets filtered out."""
    
    filter_rate: float = 0.0
    """Percentage of markets filtered out."""
    
    filter_reasons: dict[str, int] = field(default_factory=dict)
    """Count of markets filtered by each reason."""
    
    filtered_market_ids: list[str] = field(default_factory=list)
    """IDs of filtered markets (for analysis)."""
    
    filter_effectiveness: Optional[dict[str, float]] = None
    """Performance metrics for filtered vs non-filtered markets."""


class MarketFilterTracker:
    """Tracks market filtering decisions to detect selection bias."""

    def __init__(self):
        """Initialize filter tracker."""
        self.filter_history: list[tuple[datetime, str, str, dict]] = []
        """History of filter decisions: (timestamp, market_id, reason, metadata)."""
        
        self.stats_by_strategy: dict[str, FilterStats] = {}
        """Filter statistics by strategy name."""

    def record_filter(
        self,
        market: Market,
        strategy_name: str,
        reason: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Record a market filter decision.
        
        Args:
            market: Market that was filtered.
            strategy_name: Name of strategy that filtered the market.
            reason: Reason for filtering (e.g., "low_liquidity", "category_excluded").
            metadata: Optional additional metadata about the filter decision.
        """
        timestamp = datetime.now(timezone.utc)
        self.filter_history.append((timestamp, market.id, reason, metadata or {}))
        
        # Update strategy stats
        if strategy_name not in self.stats_by_strategy:
            self.stats_by_strategy[strategy_name] = FilterStats()
        
        stats = self.stats_by_strategy[strategy_name]
        stats.filtered_markets += 1
        stats.filtered_market_ids.append(market.id)
        
        if reason not in stats.filter_reasons:
            stats.filter_reasons[reason] = 0
        stats.filter_reasons[reason] += 1
        
        logger.debug(
            "market_filtered",
            strategy=strategy_name,
            market_id=market.id,
            reason=reason,
            metadata=metadata,
        )

    def record_market_considered(
        self,
        strategy_name: str,
        total_markets: int,
    ) -> None:
        """Record total markets considered by a strategy.
        
        Args:
            strategy_name: Name of strategy.
            total_markets: Total number of markets considered.
        """
        if strategy_name not in self.stats_by_strategy:
            self.stats_by_strategy[strategy_name] = FilterStats()
        
        stats = self.stats_by_strategy[strategy_name]
        stats.total_markets = total_markets
        stats.filter_rate = (
            stats.filtered_markets / total_markets if total_markets > 0 else 0.0
        )

    def get_stats(self, strategy_name: str) -> Optional[FilterStats]:
        """Get filter statistics for a strategy.
        
        Args:
            strategy_name: Name of strategy.
        
        Returns:
            FilterStats or None if strategy not found.
        """
        return self.stats_by_strategy.get(strategy_name)

    def analyze_filter_bias(self, strategy_name: str) -> dict[str, any]:
        """Analyze potential filter bias for a strategy.
        
        Args:
            strategy_name: Name of strategy to analyze.
        
        Returns:
            Dictionary with bias analysis.
        """
        stats = self.stats_by_strategy.get(strategy_name)
        if not stats:
            return {"error": "Strategy not found"}
        
        analysis = {
            "total_markets": stats.total_markets,
            "filtered_markets": stats.filtered_markets,
            "filter_rate": stats.filter_rate,
            "filter_reasons": stats.filter_reasons,
            "warnings": [],
        }
        
        # Check for excessive filtering
        if stats.filter_rate > 0.8:
            analysis["warnings"].append(
                f"CRITICAL: {stats.filter_rate*100:.1f}% of markets filtered. "
                "Strategy may be cherry-picking markets based on historical performance."
            )
        elif stats.filter_rate > 0.5:
            analysis["warnings"].append(
                f"WARNING: {stats.filter_rate*100:.1f}% of markets filtered. "
                "Verify filters are based on ex-ante information only."
            )
        
        # Check for specific filter patterns
        if "low_performance" in stats.filter_reasons:
            analysis["warnings"].append(
                "CRITICAL: Markets filtered based on 'low_performance'. "
                "This is look-ahead bias - cannot know performance in advance."
            )
        
        return analysis

    def validate_filters_ex_ante(
        self,
        strategy_name: str,
        allowed_filter_types: Optional[list[str]] = None,
    ) -> bool:
        """Validate that all filters are based on ex-ante (known in advance) information.
        
        Args:
            strategy_name: Name of strategy to validate.
            allowed_filter_types: List of allowed filter types. If None, uses defaults.
        
        Returns:
            True if all filters are ex-ante, False otherwise.
        """
        if allowed_filter_types is None:
            # Default allowed filters (known in advance)
            allowed_filter_types = [
                "category_excluded",
                "category_preferred",
                "low_liquidity",
                "low_volume",
                "time_to_close",
                "market_type",
            ]
        
        # Disallowed filters (look-ahead bias)
        disallowed_filter_types = [
            "low_performance",
            "high_drawdown",
            "low_win_rate",
            "resolved_unfavorably",
        ]
        
        stats = self.stats_by_strategy.get(strategy_name)
        if not stats:
            return True  # No filters recorded
        
        for reason in stats.filter_reasons.keys():
            if reason in disallowed_filter_types:
                logger.error(
                    "look_ahead_bias_detected",
                    strategy=strategy_name,
                    filter_reason=reason,
                    message="Filter uses future information not available at decision time",
                )
                return False
            
            if reason not in allowed_filter_types:
                logger.warning(
                    "unknown_filter_type",
                    strategy=strategy_name,
                    filter_reason=reason,
                    message="Filter type not in allowed list - verify it's ex-ante",
                )
        
        return True

    def get_summary(self) -> dict[str, any]:
        """Get summary of all filter tracking.
        
        Returns:
            Dictionary with summary statistics.
        """
        total_strategies = len(self.stats_by_strategy)
        total_filters = sum(stats.filtered_markets for stats in self.stats_by_strategy.values())
        
        avg_filter_rate = (
            sum(stats.filter_rate for stats in self.stats_by_strategy.values()) / total_strategies
            if total_strategies > 0 else 0.0
        )
        
        return {
            "total_strategies": total_strategies,
            "total_filters": total_filters,
            "avg_filter_rate": avg_filter_rate,
            "strategies": {
                name: {
                    "total_markets": stats.total_markets,
                    "filtered_markets": stats.filtered_markets,
                    "filter_rate": stats.filter_rate,
                    "top_reasons": sorted(
                        stats.filter_reasons.items(),
                        key=lambda x: x[1],
                        reverse=True,
                    )[:3],
                }
                for name, stats in self.stats_by_strategy.items()
            },
        }
